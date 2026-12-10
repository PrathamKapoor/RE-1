"""Multi-view texture atlas projection onto reconstructed surface geometry."""

import math
import numpy as np
from PIL import Image
from scipy.ndimage import distance_transform_edt
from scipy.spatial import cKDTree

from reconstruction.depth_recon import ReconstructedMesh
from reconstruction.renderer import RenderedView


def _bilinear_sample(rgb: np.ndarray, u: np.ndarray, v: np.ndarray) -> np.ndarray:
    """Vectorized bilinear RGB sampling for floating pixel coordinates (u, v)."""
    h, w, _ = rgb.shape
    u0 = np.clip(np.floor(u).astype(np.int32), 0, w - 2)
    v0 = np.clip(np.floor(v).astype(np.int32), 0, h - 2)
    du = (u - u0)[:, None]
    dv = (v - v0)[:, None]

    c00 = rgb[v0, u0].astype(np.float64)
    c10 = rgb[v0, u0 + 1].astype(np.float64)
    c01 = rgb[v0 + 1, u0].astype(np.float64)
    c11 = rgb[v0 + 1, u0 + 1].astype(np.float64)

    return (
        (1.0 - du) * (1.0 - dv) * c00
        + du * (1.0 - dv) * c10
        + (1.0 - du) * dv * c01
        + du * dv * c11
    )


def _build_coplanar_charts(
    quads: np.ndarray,
    quad_normals: np.ndarray,
    grid_min: np.ndarray,
    voxel_size: float,
    quad_grid_coords: np.ndarray | None = None,
) -> list[dict]:
    """Group contiguous coplanar quads along axis-aligned layers into 2D rectangular UV charts."""
    charts: list[dict] = []

    if quad_grid_coords is not None and quad_grid_coords.shape == (quads.shape[0], 5):
        for ax in range(3):
            for direction in (1, -1):
                q_ids = np.flatnonzero(
                    (quad_grid_coords[:, 0] == ax) & (quad_grid_coords[:, 1] == direction)
                )
                if q_ids.size == 0:
                    continue
                layer_i = quad_grid_coords[q_ids, 2]
                i1 = quad_grid_coords[q_ids, 3]
                i2 = quad_grid_coords[q_ids, 4]
                for l_val in np.unique(layer_i):
                    lm = layer_i == l_val
                    lq = q_ids[lm]
                    li1 = i1[lm]
                    li2 = i2[lm]
                    min1, max1 = int(li1.min()), int(li1.max())
                    min2, max2 = int(li2.min()), int(li2.max())
                    s1 = max1 - min1 + 1
                    s2 = max2 - min2 + 1
                    grid = np.full((s1, s2), -1, dtype=np.int32)
                    grid[li1 - min1, li2 - min2] = lq

                    used = grid < 0
                    for r0 in range(s1):
                        for c0 in range(s2):
                            if used[r0, c0]:
                                continue
                            c1 = c0 + 1
                            while c1 < s2 and not used[r0, c1]:
                                c1 += 1
                            r1 = r0 + 1
                            while r1 < s1 and np.all(~used[r1, c0:c1]):
                                r1 += 1
                            used[r0:r1, c0:c1] = True
                            charts.append(
                                {
                                    "dir": direction,
                                    "w_q": c1 - c0,
                                    "h_q": r1 - r0,
                                    "grid": grid[r0:r1, c0:c1].copy(),
                                }
                            )
        return charts

    q_centers = np.mean(quads, axis=1)
    axis_pairs = [(0, 1, 2), (1, 2, 0), (2, 0, 1)]

    for ax, a1, a2 in axis_pairs:
        for direction in (1, -1):
            q_ids = np.flatnonzero((quad_normals[:, ax] * direction) > 0.9)
            if q_ids.size == 0:
                continue
            layer_i = np.round((q_centers[q_ids, ax] - grid_min[ax]) / voxel_size).astype(np.int32)
            i1 = np.floor((q_centers[q_ids, a1] - grid_min[a1]) / voxel_size).astype(np.int32)
            i2 = np.floor((q_centers[q_ids, a2] - grid_min[a2]) / voxel_size).astype(np.int32)

            for l_val in np.unique(layer_i):
                lm = layer_i == l_val
                lq = q_ids[lm]
                li1 = i1[lm]
                li2 = i2[lm]
                min1, max1 = int(li1.min()), int(li1.max())
                min2, max2 = int(li2.min()), int(li2.max())
                s1 = max1 - min1 + 1
                s2 = max2 - min2 + 1
                grid = np.full((s1, s2), -1, dtype=np.int32)
                for qid, g1, g2 in zip(lq, li1 - min1, li2 - min2):
                    if grid[g1, g2] == -1:
                        grid[g1, g2] = qid
                    else:
                        charts.append({"dir": direction, "w_q": 1, "h_q": 1, "grid": np.array([[qid]], dtype=np.int32)})

                used = grid < 0
                for r0 in range(s1):
                    for c0 in range(s2):
                        if used[r0, c0]:
                            continue
                        c1 = c0 + 1
                        while c1 < s2 and not used[r0, c1]:
                            c1 += 1
                        r1 = r0 + 1
                        while r1 < s1 and np.all(~used[r1, c0:c1]):
                            r1 += 1
                        used[r0:r1, c0:c1] = True
                        charts.append(
                            {
                                "dir": direction,
                                "w_q": c1 - c0,
                                "h_q": r1 - r0,
                                "grid": grid[r0:r1, c0:c1].copy(),
                            }
                        )
    return charts


def _inpaint_chart_unseen(chart_rgb: np.ndarray, cov_mask: np.ndarray) -> np.ndarray:
    """Fill unseen texels inside a partially observed coplanar chart by nearest-neighbor + harmonic smoothing."""
    if np.all(cov_mask) or not np.any(cov_mask):
        return chart_rgb
    _, nearest_idx = distance_transform_edt(~cov_mask, return_indices=True)
    filled = chart_rgb[nearest_idx[0], nearest_idx[1]].astype(np.float64)
    unseen = ~cov_mask
    # Smooth filled interior pixels while keeping observed texels fixed.
    for _ in range(20):
        padded = np.pad(filled, ((1, 1), (1, 1), (0, 0)), mode="edge")
        avg = 0.25 * (padded[:-2, 1:-1] + padded[2:, 1:-1] + padded[1:-1, :-2] + padded[1:-1, 2:])
        filled[unseen] = avg[unseen]
    return filled


def project_textures_to_mesh(
    recon: ReconstructedMesh,
    views: list[RenderedView],
    inner_res: int = 8,
    pad: int = 4,
) -> tuple[np.ndarray, Image.Image, dict]:
    """Pack coplanar UV charts with clamped gutters and project visibility-weighted camera RGB views."""
    if not views:
        raise ValueError("views must be non-empty")
    if recon.vertices.shape[0] % 4 != 0:
        raise ValueError("Expected quad-structured mesh vertices (multiple of 4)")

    num_quads = recon.vertices.shape[0] // 4
    quads = recon.vertices.reshape(num_quads, 4, 3)
    quad_normals = recon.normals.reshape(num_quads, 4, 3)[:, 0, :]

    charts = _build_coplanar_charts(
        quads,
        quad_normals,
        recon.grid_min,
        recon.voxel_size,
        getattr(recon, "quad_grid_coords", None),
    )
    for ch in charts:
        ch["w_px"] = ch["w_q"] * inner_res + 2 * pad
        ch["h_px"] = ch["h_q"] * inner_res + 2 * pad

    total_area = sum(ch["w_px"] * ch["h_px"] for ch in charts)
    target_w = max(max(ch["w_px"] for ch in charts), int(math.ceil(math.sqrt(total_area * 1.15))))
    target_w = ((target_w + 15) // 16) * 16

    charts_sorted = sorted(charts, key=lambda c: (-c["h_px"], -c["w_px"]))
    cur_x = 0
    cur_y = 0
    row_h = 0
    for ch in charts_sorted:
        if cur_x + ch["w_px"] > target_w:
            cur_x = 0
            cur_y += row_h
            row_h = 0
        ch["x0"] = cur_x
        ch["y0"] = cur_y
        cur_x += ch["w_px"]
        row_h = max(row_h, ch["h_px"])

    tex_w = target_w
    tex_h = max(1, cur_y + row_h)

    uv_quads = np.zeros((num_quads, 4, 2), dtype=np.float32)
    lin = (np.arange(inner_res, dtype=np.float64) + 0.5) / inner_res
    aa, bb = np.meshgrid(lin, lin, indexing="xy")

    p3d_list: list[np.ndarray] = []
    nrm_list: list[np.ndarray] = []
    q_px = inner_res * inner_res

    for ch in charts_sorted:
        sub = ch["grid"]
        h_q, w_q = sub.shape
        x0, y0 = ch["x0"], ch["y0"]
        direction = ch["dir"]
        for r in range(h_q):
            for c in range(w_q):
                qid = int(sub[r, c])
                u_lo = (x0 + pad + c * inner_res) / tex_w
                u_hi = (x0 + pad + (c + 1) * inner_res) / tex_w
                v_lo = (y0 + pad + r * inner_res) / tex_h
                v_hi = (y0 + pad + (r + 1) * inner_res) / tex_h
                if direction == 1:
                    uv_quads[qid, 0] = [u_lo, v_lo]
                    uv_quads[qid, 1] = [u_lo, v_hi]
                    uv_quads[qid, 2] = [u_hi, v_hi]
                    uv_quads[qid, 3] = [u_hi, v_lo]
                    a_grid, b_grid = bb, aa
                else:
                    uv_quads[qid, 0] = [u_lo, v_lo]
                    uv_quads[qid, 1] = [u_hi, v_lo]
                    uv_quads[qid, 2] = [u_hi, v_hi]
                    uv_quads[qid, 3] = [u_lo, v_hi]
                    a_grid, b_grid = aa, bb

                q_v = quads[qid]
                a_f = a_grid.ravel()[:, None]
                b_f = b_grid.ravel()[:, None]
                pts_q = (
                    (1.0 - a_f) * (1.0 - b_f) * q_v[0:1]
                    + a_f * (1.0 - b_f) * q_v[1:2]
                    + a_f * b_f * q_v[2:3]
                    + (1.0 - a_f) * b_f * q_v[3:4]
                )
                p3d_list.append(pts_q)
                nrm_list.append(np.repeat(quad_normals[qid : qid + 1], q_px, axis=0))

    uvs = uv_quads.reshape(-1, 2)
    p3d = np.vstack(p3d_list)
    nrm_rep = np.vstack(nrm_list)
    n_texels = p3d.shape[0]

    color_accum = np.zeros((n_texels, 3), dtype=np.float64)
    weight_accum = np.zeros(n_texels, dtype=np.float64)
    best_weight = np.zeros(n_texels, dtype=np.float64)
    best_rgb = np.zeros((n_texels, 3), dtype=np.float64)
    occ_tol = max(0.04, 0.45 * recon.voxel_size)

    for view in views:
        cam_center = -view.R.T @ view.t
        pc = (view.R @ p3d.T + view.t[:, None]).T
        zc = pc[:, 2]
        in_front = zc > 0.15
        if not np.any(in_front):
            continue

        uf = np.where(in_front, view.K[0, 0] * (pc[:, 0] / np.where(in_front, zc, 1.0)) + view.K[0, 2], -1.0)
        vf = np.where(in_front, view.K[1, 1] * (pc[:, 1] / np.where(in_front, zc, 1.0)) + view.K[1, 2], -1.0)
        in_bounds = in_front & (uf >= 0.0) & (uf <= view.width - 1.01) & (vf >= 0.0) & (vf <= view.height - 1.01)
        idx = np.flatnonzero(in_bounds)
        if idx.size == 0:
            continue

        # Require depth continuity across the 2x2 bilinear footprint to avoid silhouette bleed.
        u0 = np.clip(np.floor(uf[idx]).astype(np.int32), 0, view.width - 2)
        v0 = np.clip(np.floor(vf[idx]).astype(np.int32), 0, view.height - 2)
        d_stack = np.stack(
            [view.depth[v0, u0], view.depth[v0, u0 + 1], view.depth[v0 + 1, u0], view.depth[v0 + 1, u0 + 1]],
            axis=0,
        )
        d_cont = np.all(np.isfinite(d_stack), axis=0) & ((np.max(d_stack, axis=0) - np.min(d_stack, axis=0)) <= 0.14)

        ui = np.round(uf[idx]).astype(np.int32)
        vi = np.round(vf[idx]).astype(np.int32)
        d_obs = view.depth[vi, ui]
        unoccluded = np.isfinite(d_obs) & (np.abs(d_obs - zc[idx]) <= occ_tol) & d_cont
        if getattr(view, "normals", None) is not None and view.normals.shape[:2] == (view.height, view.width):
            obs_nrm = view.normals[vi, ui]
            unoccluded &= np.sum(nrm_rep[idx] * obs_nrm, axis=1) > 0.65
        idx = idx[unoccluded]
        if idx.size == 0:
            continue

        to_cam = cam_center[None, :] - p3d[idx]
        dist = np.linalg.norm(to_cam, axis=1)
        cos_theta = np.sum(nrm_rep[idx] * (to_cam / np.maximum(dist[:, None], 1e-6)), axis=1)
        facing = cos_theta > 0.22
        idx = idx[facing]
        if idx.size == 0:
            continue

        cos_f = cos_theta[facing]
        dist_f = dist[facing]
        w = (cos_f ** 3) / np.maximum(dist_f ** 2, 0.25)
        sampled = _bilinear_sample(view.rgb, uf[idx], vf[idx])

        color_accum[idx] += sampled * w[:, None]
        weight_accum[idx] += w

        better = w > best_weight[idx]
        if np.any(better):
            b_idx = idx[better]
            best_weight[b_idx] = w[better]
            best_rgb[b_idx] = sampled[better]

    covered = weight_accum > 0.0
    neutral_bg = (
        np.median(color_accum[covered] / weight_accum[covered, None], axis=0)
        if np.any(covered)
        else np.array([148.0, 142.0, 134.0])
    )
    final_rgb = np.tile(neutral_bg[None, :], (n_texels, 1))
    final_rgb[covered] = color_accum[covered] / weight_accum[covered, None]

    # Compute photometric consistency against best observing view on directly covered texels
    # before filling unseen regions for visual coherence.
    if np.any(covered):
        diff = final_rgb[covered] - best_rgb[covered]
        mae = float(np.mean(np.abs(diff)))
        mse = float(np.mean(diff ** 2))
        psnr = float(10.0 * math.log10((255.0 ** 2) / max(mse, 1e-6)))
    else:
        mae = float("nan")
        psnr = 0.0

    # Fill completely unobserved charts from nearest covered 3D texels with matching orientation.
    all_cov_idx = np.flatnonzero(covered)
    orientation_trees: dict[tuple[int, int], tuple[np.ndarray, cKDTree]] = {}
    if all_cov_idx.size > 0:
        global_tree = cKDTree(p3d[all_cov_idx])
        cov_ax = np.argmax(np.abs(nrm_rep[all_cov_idx]), axis=1)
        cov_dir = np.where(nrm_rep[all_cov_idx, cov_ax] >= 0.0, 1, -1)
        for ax in range(3):
            for direction in (1, -1):
                sub_idx = all_cov_idx[(cov_ax == ax) & (cov_dir == direction)]
                if sub_idx.size > 0:
                    orientation_trees[(ax, direction)] = (sub_idx, cKDTree(p3d[sub_idx]))
    else:
        global_tree = None

    # Keep unused atlas background visibly distinct from the unseen-sentinel RGB.
    # Observed and inpainted chart texels are left unchanged.
    atlas_bg_u8 = np.array([148, 142, 134], dtype=np.uint8)
    atlas = np.tile(atlas_bg_u8[None, None, :], (tex_h, tex_w, 1))
    offset = 0
    for ch in charts_sorted:
        h_q, w_q = ch["grid"].shape
        x0, y0 = ch["x0"], ch["y0"]
        in_w = w_q * inner_res
        in_h = h_q * inner_res
        chart_rgb = np.zeros((in_h, in_w, 3), dtype=np.float64)
        chart_cov = np.zeros((in_h, in_w), dtype=bool)
        chart_start = offset
        for r in range(h_q):
            for c in range(w_q):
                blk_rgb = final_rgb[offset : offset + q_px].reshape(inner_res, inner_res, 3)
                blk_cov = covered[offset : offset + q_px].reshape(inner_res, inner_res)
                chart_rgb[r * inner_res : (r + 1) * inner_res, c * inner_res : (c + 1) * inner_res] = blk_rgb
                chart_cov[r * inner_res : (r + 1) * inner_res, c * inner_res : (c + 1) * inner_res] = blk_cov
                offset += q_px

        if np.any(chart_cov) and not np.all(chart_cov):
            chart_rgb = _inpaint_chart_unseen(chart_rgb, chart_cov)
        elif not np.any(chart_cov) and global_tree is not None:
            chart_end = offset
            ch_nrm = nrm_rep[chart_start]
            ax = int(np.argmax(np.abs(ch_nrm)))
            direction = 1 if ch_nrm[ax] >= 0.0 else -1
            if (ax, direction) in orientation_trees:
                sub_idx, tree = orientation_trees[(ax, direction)]
                _, nn = tree.query(p3d[chart_start:chart_end])
                transferred = final_rgb[sub_idx[nn]]
            else:
                _, nn = global_tree.query(p3d[chart_start:chart_end])
                transferred = final_rgb[all_cov_idx[nn]]
            idx_local = 0
            for r in range(h_q):
                for c in range(w_q):
                    chart_rgb[r * inner_res : (r + 1) * inner_res, c * inner_res : (c + 1) * inner_res] = (
                        transferred[idx_local : idx_local + q_px].reshape(inner_res, inner_res, 3)
                    )
                    idx_local += q_px

        chart_img = np.clip(np.round(chart_rgb), 0, 255).astype(np.uint8)
        atlas[y0 + pad : y0 + pad + in_h, x0 + pad : x0 + pad + in_w] = chart_img
        for p in range(pad):
            atlas[y0 + p, x0 + pad : x0 + pad + in_w] = chart_img[0]
            atlas[y0 + pad + in_h + p, x0 + pad : x0 + pad + in_w] = chart_img[-1]
        for p in range(pad):
            atlas[y0 : y0 + ch["h_px"], x0 + p] = atlas[y0 : y0 + ch["h_px"], x0 + pad]
            atlas[y0 : y0 + ch["h_px"], x0 + pad + in_w + p] = atlas[y0 : y0 + ch["h_px"], x0 + pad + in_w - 1]

    atlas_img = Image.fromarray(atlas, mode="RGB")

    metrics = {
        "chart_count": len(charts_sorted),
        "atlas_width": tex_w,
        "atlas_height": tex_h,
        "total_texels": int(n_texels),
        "covered_texels": int(np.sum(covered)),
        "unseen_texels": int(n_texels - np.sum(covered)),
        "covered_texel_ratio": float(np.mean(covered)),
        "unseen_texel_ratio": float(1.0 - np.mean(covered)),
        "projected_mae": mae,
        "projected_psnr_db": psnr,
    }
    return uvs, atlas_img, metrics
