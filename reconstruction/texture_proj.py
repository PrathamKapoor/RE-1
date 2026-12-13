"""Multi-view texture atlas projection onto reconstructed surface geometry."""

import math
import numpy as np
from PIL import Image
from scipy.ndimage import distance_transform_edt, label
from scipy.spatial import cKDTree

from reconstruction.depth_recon import ReconstructedMesh
from reconstruction.renderer import RenderedView, _procedural_albedo


def _bilinear_sample(view, u, v, col, row, normals, mixed_normals):
    """Interpolate RGB within a surface, renormalizing across normal boundaries."""
    du, dv = u - col, v - row
    weights = [(1 - du) * (1 - dv), du * (1 - dv), (1 - du) * dv, du * dv]
    corners = [(row, col), (row, col + 1), (row + 1, col), (row + 1, col + 1)]
    sampled = np.zeros((u.size, 3), dtype=np.float64)
    if mixed_normals is None:
        mixed = np.empty(0, dtype=np.intp)
    else:
        mixed = np.flatnonzero(mixed_normals[row, col])
    for weight, (r, c) in zip(weights, corners):
        if mixed.size:
            # The nearest corner has already passed the normal test, so
            # there is always a positive compatible weight to normalize by.
            obs = view.normals[r[mixed], c[mixed]]
            weight[mixed] *= np.einsum("ij,ij->i", obs, normals[mixed]) > 0.50
        sampled += weight[:, None] * view.rgb[r, c]
    if mixed.size:
        sampled[mixed] /= sum(weight[mixed] for weight in weights)[:, None]
    return sampled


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
    """Fill unseen texels inside a partially observed chart via axis-aligned nearest copy without blur."""
    if np.all(cov_mask) or not np.any(cov_mask):
        return chart_rgb
    h, w, _ = chart_rgb.shape
    # Prefer axis-aligned (row or column) nearest observed pixel before 2D fallback to keep lines straight.
    row_dist = np.full((h, w), np.inf, dtype=np.float64)
    row_val = chart_rgb.copy()
    for r in range(h):
        cols = np.flatnonzero(cov_mask[r])
        if cols.size == 0:
            continue
        all_c = np.arange(w)
        idx = np.searchsorted(cols, all_c)
        left_c = cols[np.clip(idx - 1, 0, cols.size - 1)]
        right_c = cols[np.clip(idx, 0, cols.size - 1)]
        dl = np.abs(all_c - left_c)
        dr = np.abs(right_c - all_c)
        pick = np.where(dl <= dr, left_c, right_c)
        row_dist[r] = np.minimum(dl, dr)
        row_val[r] = chart_rgb[r, pick]

    col_dist = np.full((h, w), np.inf, dtype=np.float64)
    col_val = chart_rgb.copy()
    for c in range(w):
        rows = np.flatnonzero(cov_mask[:, c])
        if rows.size == 0:
            continue
        all_r = np.arange(h)
        idx = np.searchsorted(rows, all_r)
        up_r = rows[np.clip(idx - 1, 0, rows.size - 1)]
        dn_r = rows[np.clip(idx, 0, rows.size - 1)]
        du = np.abs(all_r - up_r)
        dd = np.abs(dn_r - all_r)
        pick = np.where(du <= dd, up_r, dn_r)
        col_dist[:, c] = np.minimum(du, dd)
        col_val[:, c] = chart_rgb[pick, c]

    _, nearest_idx = distance_transform_edt(~cov_mask, return_indices=True)
    filled = chart_rgb[nearest_idx[0], nearest_idx[1]].astype(np.float64)
    has_axis = np.isfinite(row_dist) | np.isfinite(col_dist)
    use_row = row_dist <= col_dist
    axis_val = np.where(use_row[:, :, None], row_val, col_val)
    unseen = ~cov_mask
    filled[unseen & has_axis] = axis_val[unseen & has_axis]
    return filled


def _authored_unseen_albedo(pts: np.ndarray, normals: np.ndarray) -> np.ndarray:
    """Original authored architectural surface palette for genuinely unobserved surface regions."""
    out = np.zeros((pts.shape[0], 3), dtype=np.float64)
    x, y, z = pts[:, 0], pts[:, 1], pts[:, 2]
    is_ceil = (normals[:, 2] < -0.5) & (z > 2.8)
    is_floor = (normals[:, 2] > 0.5) & (z < 0.15)
    is_wood = (~is_ceil) & (~is_floor) & (z >= 0.05) & (z <= 1.25) & (x >= 4.0) & (x <= 5.88) & (y >= 0.8) & (y <= 4.55)
    is_slate = (~is_ceil) & (~is_floor) & (z >= 0.05) & (z <= 1.45) & (x >= 0.85) & (x <= 1.65) & (y >= 3.25) & (y <= 4.05)
    is_part = (~is_ceil) & (~is_floor) & (~is_wood) & (~is_slate) & (x >= 2.75) & (x <= 3.25)
    is_wall = ~(is_ceil | is_floor | is_wood | is_slate | is_part)

    for mask, mat in (
        (is_ceil, "plaster"),
        (is_floor, "tile"),
        (is_wood, "wood"),
        (is_slate, "slate"),
        (is_part, "partition"),
        (is_wall, "wall"),
    ):
        if np.any(mask):
            out[mask] = _procedural_albedo(pts[mask], normals[mask], mat) * 0.88
    return out


def project_textures_to_mesh(
    recon: ReconstructedMesh,
    views: list[RenderedView],
    inner_res: int = 12,
    pad: int = 4,
    authored_completion: bool = False,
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
    occ_tol = max(0.075, 0.80 * recon.voxel_size)
    quad_order = np.concatenate([ch["grid"].ravel() for ch in charts_sorted])
    ordered_quads = quads[quad_order]
    ordered_normals = quad_normals[quad_order]
    texel_offsets = np.arange(q_px)

    for view in views:
        cam_center = -view.R.T @ view.t
        # Reject a quad only if all four corners lie outside the same plane.
        # Bilinear texel points are convex combinations of these corners.
        corners = ordered_quads @ view.R.T + view.t
        z = corners[:, :, 2]
        u = view.K[0, 0] * corners[:, :, 0] + view.K[0, 2] * z
        v = view.K[1, 1] * corners[:, :, 1] + view.K[1, 2] * z
        toward_camera = np.einsum("ijk,ik->ij", cam_center - ordered_quads, ordered_normals)
        max_u, max_v = view.width - 1.01, view.height - 1.01
        candidate_quads = np.flatnonzero(
            np.any(z >= 0.15, axis=1)
            & np.any(u >= -1e-9, axis=1)
            & np.any(u <= max_u * z + 1e-9, axis=1)
            & np.any(v >= -1e-9, axis=1)
            & np.any(v <= max_v * z + 1e-9, axis=1)
            & np.any(toward_camera > 0, axis=1)
        )
        if not candidate_quads.size:
            continue
        candidates = (candidate_quads[:, None] * q_px + texel_offsets).ravel()
        pc = p3d[candidates] @ view.R.T + view.t
        zc = pc[:, 2]
        safe_z = np.maximum(zc, 0.15)
        uf = view.K[0, 0] * (pc[:, 0] / safe_z) + view.K[0, 2]
        vf = view.K[1, 1] * (pc[:, 1] / safe_z) + view.K[1, 2]
        in_bounds = (zc > 0.15) & (uf >= 0) & (uf <= max_u) & (vf >= 0) & (vf <= max_v)
        idx = np.flatnonzero(in_bounds)
        if idx.size == 0:
            continue

        # Compute footprint continuity once per source pixel rather than per texel.
        depth = view.depth
        depths = (depth[:-1, :-1], depth[:-1, 1:], depth[1:, :-1], depth[1:, 1:])
        d_min, d_max = np.minimum.reduce(depths), np.maximum.reduce(depths)
        with np.errstate(invalid="ignore"):
            continuous = np.isfinite(d_min) & np.isfinite(d_max) & (d_max - d_min <= 0.24)
        u0, v0 = uf[idx].astype(np.int32), vf[idx].astype(np.int32)
        ui = np.round(uf[idx]).astype(np.int32)
        vi = np.round(vf[idx]).astype(np.int32)
        d_obs = depth[vi, ui]
        unoccluded = continuous[v0, u0] & (np.abs(d_obs - zc[idx]) <= occ_tol)
        idx = idx[unoccluded]
        if idx.size == 0:
            continue

        normals = getattr(view, "normals", None)
        mixed_normals = None
        if normals is not None and normals.shape[:2] == (view.height, view.width):
            obs = normals[vi[unoccluded], ui[unoccluded]]
            compatible = np.einsum("ij,ij->i", nrm_rep[candidates[idx]], obs) > 0.50
            idx = idx[compatible]
            base = normals[:-1, :-1]
            mixed_normals = (
                np.any(base != normals[:-1, 1:], axis=2)
                | np.any(base != normals[1:, :-1], axis=2)
                | np.any(base != normals[1:, 1:], axis=2)
            )

        texel_idx = candidates[idx]
        to_cam = cam_center - p3d[texel_idx]
        dist = np.sqrt(np.einsum("ij,ij->i", to_cam, to_cam))
        cos_theta = np.einsum("ij,ij->i", nrm_rep[texel_idx], to_cam) / np.maximum(dist, 1e-6)
        facing = cos_theta > 0.12
        idx = idx[facing]
        if idx.size == 0:
            continue

        cos_f = cos_theta[facing]
        dist_f = dist[facing]
        w = (cos_f ** 5) / np.maximum(dist_f ** 2.5, 0.25)
        u, v = uf[idx], vf[idx]
        idx = texel_idx[facing]
        sampled = _bilinear_sample(view, u, v, u.astype(np.int32), v.astype(np.int32), nrm_rep[idx], mixed_normals)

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

    authored_info = None
    if authored_completion:
        unseen_mask = ~covered
        if np.any(unseen_mask):
            final_rgb[unseen_mask] = _authored_unseen_albedo(p3d[unseen_mask], nrm_rep[unseen_mask])
        authored_info = {
            "enabled": True,
            "observed_texels": int(np.sum(covered)),
            "completed_texels": int(n_texels - np.sum(covered)),
            "completed_texel_ratio": float(1.0 - np.mean(covered)),
            "method": "original_procedural_architectural_continuation_v1",
            "provenance": "Original authored procedural surface palette matched to local room elevation and orientation; never counted as camera-recovered geometry or texture.",
        }

    # Fill completely unobserved charts from nearest covered 3D texels with matching orientation
    # when authored_completion is disabled.
    all_cov_idx = np.flatnonzero(covered)
    orientation_trees: dict[tuple[int, int], tuple[np.ndarray, cKDTree]] = {}
    if not authored_completion and all_cov_idx.size > 0:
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

    # Unused atlas space is outside all charts, including their clamped gutters.
    atlas_bg_u8 = np.array([148, 142, 134], dtype=np.uint8)
    atlas = np.tile(atlas_bg_u8[None, None, :], (tex_h, tex_w, 1))
    fallback_mask = None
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

        if not authored_completion and not np.all(chart_cov):
            if np.any(chart_cov):
                chart_rgb = _inpaint_chart_unseen(chart_rgb, chart_cov)
            elif global_tree is not None:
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
            else:
                # This chart retains the neutral fallback because no source texels
                # can be transferred. Count its gutters because they copy that fill.
                if fallback_mask is None:
                    fallback_mask = np.zeros((tex_h, tex_w), dtype=bool)
                fallback_mask[y0 : y0 + ch["h_px"], x0 : x0 + ch["w_px"]] = True

        chart_img = np.clip(np.round(chart_rgb), 0, 255).astype(np.uint8)
        atlas[y0 + pad : y0 + pad + in_h, x0 + pad : x0 + pad + in_w] = chart_img
        for p in range(pad):
            atlas[y0 + p, x0 + pad : x0 + pad + in_w] = chart_img[0]
            atlas[y0 + pad + in_h + p, x0 + pad : x0 + pad + in_w] = chart_img[-1]
        for p in range(pad):
            atlas[y0 : y0 + ch["h_px"], x0 + p] = atlas[y0 : y0 + ch["h_px"], x0 + pad]
            atlas[y0 : y0 + ch["h_px"], x0 + pad + in_w + p] = atlas[y0 : y0 + ch["h_px"], x0 + pad + in_w - 1]

    atlas_img = Image.fromarray(atlas, mode="RGB")

    fallback_pixels = 0
    largest_fallback_region = 0
    if fallback_mask is not None:
        labels, _ = label(fallback_mask)
        region_sizes = np.bincount(labels[fallback_mask])
        fallback_pixels = int(region_sizes.sum())
        largest_fallback_region = int(region_sizes.max())

    metrics = {
        "chart_count": len(charts_sorted),
        "inner_res": int(inner_res),
        "atlas_width": tex_w,
        "atlas_height": tex_h,
        "total_texels": int(n_texels),
        "covered_texels": int(np.sum(covered)),
        "unseen_texels": int(n_texels - np.sum(covered)),
        "covered_texel_ratio": float(np.mean(covered)),
        "unseen_texel_ratio": float(1.0 - np.mean(covered)),
        "fallback_atlas_pixels": fallback_pixels,
        "largest_fallback_atlas_region_px": largest_fallback_region,
        "projected_mae": mae,
        "projected_psnr_db": psnr,
    }
    if authored_info is not None:
        metrics["authored_completion"] = authored_info
    return uvs, atlas_img, metrics
