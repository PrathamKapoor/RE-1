"""Depth-based volumetric TSDF surface reconstruction and ground-truth evaluation."""

from dataclasses import dataclass
import numpy as np
from scipy.spatial import cKDTree

from reconstruction.renderer import RenderedView


@dataclass
class ReconstructedMesh:
    """Reconstructed surface mesh and underlying volumetric TSDF grid."""

    vertices: np.ndarray
    faces: np.ndarray
    normals: np.ndarray
    face_normals: np.ndarray
    tsdf: np.ndarray
    weight: np.ndarray
    grid_min: np.ndarray
    voxel_size: float


def _depth_discontinuity_mask(depth: np.ndarray, max_jump: float = 0.35) -> np.ndarray:
    """Reject silhouette depth pixels with large neighbor discontinuities."""
    valid = np.isfinite(depth) & (depth > 0.1)
    padded = np.pad(depth, 1, mode="edge")
    d_up = np.abs(depth - padded[:-2, 1:-1])
    d_dn = np.abs(depth - padded[2:, 1:-1])
    d_lf = np.abs(depth - padded[1:-1, :-2])
    d_rt = np.abs(depth - padded[1:-1, 2:])
    jump = np.nanmax(np.stack([d_up, d_dn, d_lf, d_rt], axis=0), axis=0)
    return valid & np.isfinite(jump) & (jump <= max_jump)


def backproject_depth_views(views: list[RenderedView], stride: int = 2) -> tuple[np.ndarray, np.ndarray]:
    """Back-project valid depth pixels from all views into world points and per-point view indices."""
    if not views:
        raise ValueError("views must be non-empty")
    pts_list: list[np.ndarray] = []
    cam_ids: list[np.ndarray] = []
    for idx, view in enumerate(views):
        clean_mask = _depth_discontinuity_mask(view.depth)
        h, w = view.depth.shape
        uu, vv = np.meshgrid(np.arange(w, dtype=np.float64), np.arange(h, dtype=np.float64))
        sub = np.zeros_like(clean_mask)
        sub[::stride, ::stride] = True
        mask = clean_mask & sub
        if not np.any(mask):
            continue
        z = view.depth[mask].astype(np.float64)
        x = (uu[mask] - view.K[0, 2]) * z / view.K[0, 0]
        y = (vv[mask] - view.K[1, 2]) * z / view.K[1, 1]
        pc = np.stack([x, y, z], axis=1)
        pw = (pc - view.t[None, :]) @ view.R
        pts_list.append(pw)
        cam_ids.append(np.full(pw.shape[0], idx, dtype=np.int32))
    if not pts_list:
        return np.zeros((0, 3), dtype=np.float64), np.zeros((0,), dtype=np.int32)
    return np.vstack(pts_list), np.concatenate(cam_ids)


def reconstruct_surface_from_depth(
    views: list[RenderedView],
    room_bounds: tuple[tuple[float, float, float], tuple[float, float, float]],
    voxel_size: float = 0.10,
) -> ReconstructedMesh:
    """Fuse multi-view depth maps into a TSDF volume and extract zero-crossing surface triangles."""
    if not views:
        raise ValueError("views must be non-empty")
    if voxel_size <= 0.0 or not np.isfinite(voxel_size):
        raise ValueError("voxel_size must be a positive finite number")

    margin = 2.0 * voxel_size
    bmin = np.asarray(room_bounds[0], dtype=np.float64) - margin
    bmax = np.asarray(room_bounds[1], dtype=np.float64) + margin
    dims = np.ceil((bmax - bmin) / voxel_size).astype(int)
    nx, ny, nz = int(dims[0]), int(dims[1]), int(dims[2])

    xs = bmin[0] + (np.arange(nx) + 0.5) * voxel_size
    ys = bmin[1] + (np.arange(ny) + 0.5) * voxel_size
    zs = bmin[2] + (np.arange(nz) + 0.5) * voxel_size
    gx, gy, gz = np.meshgrid(xs, ys, zs, indexing="ij")
    centers = np.column_stack([gx.ravel(), gy.ravel(), gz.ravel()])

    tsdf_flat = np.ones(centers.shape[0], dtype=np.float32)
    weight_flat = np.zeros(centers.shape[0], dtype=np.float32)
    trunc = 2.0 * voxel_size

    for view in views:
        clean_mask = _depth_discontinuity_mask(view.depth)
        pc = (view.R @ centers.T + view.t[:, None]).T
        zc = pc[:, 2]
        in_front = zc > 0.15
        idx_front = np.flatnonzero(in_front)
        if idx_front.size == 0:
            continue

        pc_f = pc[idx_front]
        z_f = pc_f[:, 2]
        uf = view.K[0, 0] * (pc_f[:, 0] / z_f) + view.K[0, 2]
        vf = view.K[1, 1] * (pc_f[:, 1] / z_f) + view.K[1, 2]
        ui = np.round(uf).astype(np.int32)
        vi = np.round(vf).astype(np.int32)

        in_img = (ui >= 0) & (ui < view.width) & (vi >= 0) & (vi < view.height)
        idx_img = idx_front[in_img]
        ui = ui[in_img]
        vi = vi[in_img]
        z_f = z_f[in_img]

        valid_px = clean_mask[vi, ui]
        idx_v = idx_img[valid_px]
        d_obs = view.depth[vi[valid_px], ui[valid_px]].astype(np.float64)
        z_v = z_f[valid_px]

        sdf = d_obs - z_v
        keep = sdf >= -trunc
        if not np.any(keep):
            continue

        idx_k = idx_v[keep]
        tsdf_obs = np.clip(sdf[keep] / trunc, -1.0, 1.0).astype(np.float32)
        w_old = weight_flat[idx_k]
        w_new = w_old + 1.0
        tsdf_flat[idx_k] = (tsdf_flat[idx_k] * w_old + tsdf_obs) / w_new
        weight_flat[idx_k] = w_new

    tsdf = tsdf_flat.reshape(nx, ny, nz)
    weight = weight_flat.reshape(nx, ny, nz)
    solid = (weight > 0.0) & (tsdf <= 0.0)
    free = (weight > 0.0) & (tsdf > 0.0)

    verts_list: list[np.ndarray] = []
    faces_list: list[np.ndarray] = []
    face_normals_list: list[np.ndarray] = []
    v_offset = 0
    half = 0.5 * voxel_size

    # Extract surface quads along all 6 oriented axis directions with TSDF zero-crossing shift.
    axis_pairs = [(0, 1, 2), (1, 2, 0), (2, 0, 1)]
    for ax, a1, a2 in axis_pairs:
        for direction in (1, -1):
            if ax == 0:
                s_slice = solid[:-1, :, :] if direction == 1 else solid[1:, :, :]
                f_slice = free[1:, :, :] if direction == 1 else free[:-1, :, :]
                ts_s = tsdf[:-1, :, :] if direction == 1 else tsdf[1:, :, :]
                ts_f = tsdf[1:, :, :] if direction == 1 else tsdf[:-1, :, :]
            elif ax == 1:
                s_slice = solid[:, :-1, :] if direction == 1 else solid[:, 1:, :]
                f_slice = free[:, 1:, :] if direction == 1 else free[:, :-1, :]
                ts_s = tsdf[:, :-1, :] if direction == 1 else tsdf[:, 1:, :]
                ts_f = tsdf[:, 1:, :] if direction == 1 else tsdf[:, :-1, :]
            else:
                s_slice = solid[:, :, :-1] if direction == 1 else solid[:, :, 1:]
                f_slice = free[:, :, 1:] if direction == 1 else free[:, :, :-1]
                ts_s = tsdf[:, :, :-1] if direction == 1 else tsdf[:, :, 1:]
                ts_f = tsdf[:, :, 1:] if direction == 1 else tsdf[:, :, :-1]

            mask = s_slice & f_slice
            coords = np.argwhere(mask)
            if coords.shape[0] == 0:
                continue

            s_coords = coords.copy()
            f_coords = coords.copy()
            if direction == 1:
                f_coords[:, ax] += 1
            else:
                s_coords[:, ax] += 1

            val_s = ts_s[coords[:, 0], coords[:, 1], coords[:, 2]].astype(np.float64)
            val_f = ts_f[coords[:, 0], coords[:, 1], coords[:, 2]].astype(np.float64)
            alpha = np.clip(val_f / np.maximum(val_f - val_s, 1e-6), 0.0, 1.0)

            s_center = bmin[None, :] + (s_coords + 0.5) * voxel_size
            f_center = bmin[None, :] + (f_coords + 0.5) * voxel_size
            ax_pos = f_center[:, ax] + alpha * (s_center[:, ax] - f_center[:, ax])

            c_a1 = s_center[:, a1]
            c_a2 = s_center[:, a2]
            m = coords.shape[0]

            quad = np.zeros((m, 4, 3), dtype=np.float64)
            quad[:, :, ax] = ax_pos[:, None]

            if direction == 1:
                offsets = [(-half, -half), (half, -half), (half, half), (-half, half)]
            else:
                offsets = [(-half, -half), (-half, half), (half, half), (half, -half)]

            for corner_i, (da1, da2) in enumerate(offsets):
                quad[:, corner_i, a1] = c_a1 + da1
                quad[:, corner_i, a2] = c_a2 + da2

            verts_list.append(quad.reshape(-1, 3))
            base = v_offset + np.arange(m, dtype=np.int32) * 4
            t1 = np.column_stack([base, base + 1, base + 2])
            t2 = np.column_stack([base, base + 2, base + 3])
            faces_list.append(np.vstack([t1, t2]))

            nrm_vec = np.zeros(3, dtype=np.float64)
            nrm_vec[ax] = float(direction)
            face_normals_list.append(np.repeat(nrm_vec[None, :], 2 * m, axis=0))
            v_offset += 4 * m

    if not verts_list:
        raise RuntimeError("No surface geometry extracted from TSDF volume")

    vertices = np.vstack(verts_list)
    faces = np.vstack(faces_list)
    face_normals = np.vstack(face_normals_list)

    # Per-vertex normals match their quad face normal (each quad has unique 4 vertices).
    normals = np.zeros_like(vertices)
    for k in range(3):
        normals[faces[:, k]] = face_normals

    return ReconstructedMesh(
        vertices=vertices,
        faces=faces,
        normals=normals,
        face_normals=face_normals,
        tsdf=tsdf,
        weight=weight,
        grid_min=bmin,
        voxel_size=voxel_size,
    )


def evaluate_mesh_against_gt(
    recon: ReconstructedMesh,
    gt_surface_points: np.ndarray,
    views: list[RenderedView],
) -> dict:
    """Measure surface accuracy and unseen-surface completeness against ground truth."""
    # Sample centers of reconstructed triangles for accurate surface-to-surface comparison.
    tri_centers = np.mean(recon.vertices[recon.faces], axis=1)
    recon_samples = np.vstack([recon.vertices, tri_centers])

    gt_tree = cKDTree(gt_surface_points)
    r2g_dists, _ = gt_tree.query(recon_samples)

    # Determine which ground-truth surface points were observed by at least one camera.
    observed = np.zeros(gt_surface_points.shape[0], dtype=bool)
    for view in views:
        pc = (view.R @ gt_surface_points.T + view.t[:, None]).T
        zc = pc[:, 2]
        in_front = zc > 0.15
        uf = np.where(in_front, view.K[0, 0] * (pc[:, 0] / np.where(in_front, zc, 1.0)) + view.K[0, 2], -1.0)
        vf = np.where(in_front, view.K[1, 1] * (pc[:, 1] / np.where(in_front, zc, 1.0)) + view.K[1, 2], -1.0)
        ui = np.round(uf).astype(np.int32)
        vi = np.round(vf).astype(np.int32)
        in_img = in_front & (ui >= 0) & (ui < view.width) & (vi >= 0) & (vi < view.height)
        idx_i = np.flatnonzero(in_img)
        if idx_i.size == 0:
            continue
        d_obs = view.depth[vi[idx_i], ui[idx_i]]
        vis = np.isfinite(d_obs) & (np.abs(d_obs - zc[idx_i]) <= 0.18)
        observed[idx_i[vis]] = True

    recon_tree = cKDTree(recon_samples)
    g2r_all, _ = recon_tree.query(gt_surface_points)
    g2r_obs = g2r_all[observed] if np.any(observed) else g2r_all
    g2r_unseen = g2r_all[~observed] if np.any(~observed) else np.array([], dtype=np.float64)

    return {
        "vertex_count": int(recon.vertices.shape[0]),
        "triangle_count": int(recon.faces.shape[0]),
        "recon_to_gt_mean_m": float(np.mean(r2g_dists)),
        "recon_to_gt_median_m": float(np.median(r2g_dists)),
        "recon_to_gt_rmse_m": float(np.sqrt(np.mean(r2g_dists ** 2))),
        "recon_to_gt_p95_m": float(np.percentile(r2g_dists, 95)),
        "observed_surface_fraction": float(np.mean(observed)),
        "unseen_surface_fraction": float(1.0 - np.mean(observed)),
        "gt_observed_to_recon_mean_m": float(np.mean(g2r_obs)),
        "gt_all_to_recon_mean_m": float(np.mean(g2r_all)),
        "gt_unseen_to_recon_mean_m": float(np.mean(g2r_unseen)) if g2r_unseen.size else 0.0,
        "observed_voxel_fraction": float(np.mean(recon.weight > 0)),
    }
