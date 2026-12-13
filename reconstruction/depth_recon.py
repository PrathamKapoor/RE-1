"""Depth-based volumetric TSDF surface reconstruction and ground-truth evaluation."""

from dataclasses import dataclass
import numpy as np
from scipy.ndimage import binary_propagation
from scipy.spatial import cKDTree

from reconstruction.calibration import extract_planes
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
    quad_grid_coords: np.ndarray | None = None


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


def _compute_smooth_depth_normals_cam(
    depth: np.ndarray,
    K: np.ndarray,
    max_jump: float = 0.25,
) -> tuple[np.ndarray, np.ndarray]:
    """Estimate unit surface normals in camera frame from edge-preserving 3x3 smoothed depth."""
    h, w = depth.shape
    d = depth.astype(np.float64)
    fin = np.isfinite(d) & (d > 0.1)
    padded = np.pad(np.where(fin, d, np.nan), 1, mode="edge")
    acc = np.zeros_like(d)
    cnt = np.zeros_like(d)
    for dy in (-1, 0, 1):
        for dx in (-1, 0, 1):
            nbr = padded[1 + dy : 1 + dy + h, 1 + dx : 1 + dx + w]
            ok = fin & np.isfinite(nbr) & (np.abs(nbr - d) <= 0.15)
            acc[ok] += nbr[ok]
            cnt[ok] += 1.0
    d_smooth = np.where(cnt > 0, acc / np.maximum(cnt, 1.0), d)

    uu, vv = np.meshgrid(np.arange(w, dtype=np.float64), np.arange(h, dtype=np.float64))
    x = (uu - K[0, 2]) * d_smooth / K[0, 0]
    y = (vv - K[1, 2]) * d_smooth / K[1, 1]
    pts = np.stack([x, y, d_smooth], axis=-1)

    p_l = np.pad(pts, ((0, 0), (1, 0), (0, 0)), mode="edge")[:, :-1, :]
    p_r = np.pad(pts, ((0, 0), (0, 1), (0, 0)), mode="edge")[:, 1:, :]
    p_u = np.pad(pts, ((1, 0), (0, 0), (0, 0)), mode="edge")[:-1, :, :]
    p_d = np.pad(pts, ((0, 1), (0, 0), (0, 0)), mode="edge")[1:, :, :]

    valid_n = (
        fin
        & np.isfinite(p_l[:, :, 2])
        & np.isfinite(p_r[:, :, 2])
        & np.isfinite(p_u[:, :, 2])
        & np.isfinite(p_d[:, :, 2])
        & (np.abs(p_r[:, :, 2] - p_l[:, :, 2]) < max_jump)
        & (np.abs(p_d[:, :, 2] - p_u[:, :, 2]) < max_jump)
    )
    nrm = np.cross(p_d - p_u, p_r - p_l)
    norm_len = np.linalg.norm(nrm, axis=-1, keepdims=True)
    valid_n &= norm_len[:, :, 0] > 1e-8
    nrm = np.where(valid_n[:, :, None], nrm / np.maximum(norm_len, 1e-8), 0.0)
    flip = np.sum(nrm * (-pts), axis=-1) < 0
    nrm[flip] = -nrm[flip]
    return nrm, valid_n


def _bilinear_depth_and_clean(
    depth: np.ndarray,
    uf: np.ndarray,
    vf: np.ndarray,
    max_jump: float = 0.25,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Sample bilinear depth on continuous 2x2 footprints alongside nearest-pixel fallback."""
    h, w = depth.shape
    u0 = np.clip(np.floor(uf).astype(np.int32), 0, w - 2)
    v0 = np.clip(np.floor(vf).astype(np.int32), 0, h - 2)
    du = uf - u0
    dv = vf - v0

    d00 = depth[v0, u0].astype(np.float64)
    d10 = depth[v0, u0 + 1].astype(np.float64)
    d01 = depth[v0 + 1, u0].astype(np.float64)
    d11 = depth[v0 + 1, u0 + 1].astype(np.float64)

    all_fin = np.isfinite(d00) & np.isfinite(d10) & np.isfinite(d01) & np.isfinite(d11)
    stack = np.stack([d00, d10, d01, d11], axis=0)
    bilin_ok = all_fin & ((np.nanmax(stack, axis=0) - np.nanmin(stack, axis=0)) <= max_jump)
    d_bilin = (
        (1.0 - du) * (1.0 - dv) * d00
        + du * (1.0 - dv) * d10
        + (1.0 - du) * dv * d01
        + du * dv * d11
    )
    ui = np.clip(np.round(uf).astype(np.int32), 0, w - 1)
    vi = np.clip(np.round(vf).astype(np.int32), 0, h - 1)
    d_near = depth[vi, ui].astype(np.float64)
    return d_bilin, bilin_ok, d_near, ui, vi


def _complete_observed_planes(
    tsdf: np.ndarray,
    weight: np.ndarray,
    gx: np.ndarray,
    gy: np.ndarray,
    gz: np.ndarray,
    views: list[RenderedView],
    voxel_size: float,
    trunc_pos: float,
) -> None:
    """Complete unobserved floor/ceiling slabs solely from observed planes and free-space column evidence."""
    cloud, _ = backproject_depth_views(views, stride=2)
    if cloud.shape[0] < 120:
        return
    planes = extract_planes(cloud, distance_threshold=0.04, min_inliers=100, max_planes=14, seed=42)
    if not planes:
        return

    floor_planes = [p for p in planes if p.kind == "floor" and p.inlier_count >= 300 and abs(p.normal[2]) > 0.96]
    ceil_planes = [p for p in planes if p.kind == "ceiling" and p.inlier_count >= 300 and abs(p.normal[2]) > 0.96]
    all_bmin = np.min(np.vstack([p.bounds_min for p in planes]), axis=0)
    all_bmax = np.max(np.vstack([p.bounds_max for p in planes]), axis=0)
    in_xy = (
        (gx[:, :, 0] >= float(all_bmin[0]) - 0.02)
        & (gx[:, :, 0] <= float(all_bmax[0]) + 0.02)
        & (gy[:, :, 0] >= float(all_bmin[1]) - 0.02)
        & (gy[:, :, 0] <= float(all_bmax[1]) + 0.02)
    )

    if floor_planes:
        fp = max(floor_planes, key=lambda p: p.inlier_count)
        z_floor = float(-fp.d / fp.normal[2])
        above_z = gz > z_floor + 0.5 * voxel_size
        obs_above = (weight > 0) & above_z
        has_free_above = np.any(obs_above & (tsdf > 0), axis=2)
        has_solid_below_2m = np.any(obs_above & (gz <= z_floor + 2.0) & (tsdf <= 0), axis=2)
        col_ok = in_xy & has_free_above & (~has_solid_below_2m)
        # Propagate floor completion into unseen room corners bounded by floor-grounded solids.
        floor_open_mask = in_xy & (~has_solid_below_2m)
        col_ok = binary_propagation(col_ok, mask=floor_open_mask)
        slab_solid = (gz >= z_floor - 1.5 * voxel_size) & (gz < z_floor)
        slab_free = (gz >= z_floor) & (gz <= z_floor + 0.85 * voxel_size)
        fill_solid = col_ok[:, :, None] & slab_solid & (weight == 0)
        fill_free = col_ok[:, :, None] & slab_free & (weight == 0)
        tsdf[fill_solid] = np.clip((gz[fill_solid] - z_floor) / trunc_pos, -1.0, 1.0).astype(np.float32)
        tsdf[fill_free] = np.clip((gz[fill_free] - z_floor) / trunc_pos, -1.0, 1.0).astype(np.float32)
        weight[fill_solid | fill_free] = 0.5

    if ceil_planes:
        cp = max(ceil_planes, key=lambda p: p.inlier_count)
        z_ceil = float(-cp.d / cp.normal[2])
        below_z = (gz > 0.25) & (gz < z_ceil - 0.2 * voxel_size)
        obs_below = (weight > 0) & below_z
        has_free_below = np.any(obs_below & (tsdf > 0), axis=2)
        has_solid_near_ceil = np.any(obs_below & (gz >= z_ceil - 0.6) & (tsdf <= 0), axis=2)
        col_ok = in_xy & has_free_below & (~has_solid_near_ceil)
        # Propagate ceiling completion into unobserved room corners without crossing full-height walls.
        col_ok = binary_propagation(col_ok, mask=in_xy & (~has_solid_near_ceil))
        slab_solid = (gz > z_ceil) & (gz <= z_ceil + 1.5 * voxel_size)
        slab_free = (gz >= z_ceil - 0.85 * voxel_size) & (gz <= z_ceil)
        fill_solid = col_ok[:, :, None] & slab_solid & (weight == 0)
        fill_free = col_ok[:, :, None] & slab_free & (weight == 0)
        tsdf[fill_solid] = np.clip((z_ceil - gz[fill_solid]) / trunc_pos, -1.0, 1.0).astype(np.float32)
        tsdf[fill_free] = np.clip((z_ceil - gz[fill_free]) / trunc_pos, -1.0, 1.0).astype(np.float32)
        weight[fill_solid | fill_free] = 0.5

        # Seal perimeter gaps on observed outer bounding walls up to the completed ceiling.
        floor_z_lo = float(-max(floor_planes, key=lambda p: p.inlier_count).d / max(floor_planes, key=lambda p: p.inlier_count).normal[2]) if floor_planes else float(all_bmin[2])
        wall_z_upper = (gz >= z_ceil - 4.5 * voxel_size) & (gz <= z_ceil + 0.5 * voxel_size)
        wall_z_full = (gz >= floor_z_lo - 0.5 * voxel_size) & (gz <= z_ceil + 0.5 * voxel_size)
        x_coords = gx[:, 0, 0]
        y_coords = gy[0, :, 0]
        for wp in planes:
            if wp.kind != "wall" or wp.inlier_count < 400:
                continue
            ax = int(np.argmax(np.abs(wp.normal[:2])))
            if abs(wp.normal[ax]) <= 0.96:
                continue
            pos = float(-wp.d / wp.normal[ax])
            is_lo = abs(pos - float(all_bmin[ax])) <= 0.15
            is_hi = abs(pos - float(all_bmax[ax])) <= 0.15
            if not (is_lo or is_hi):
                continue
            coords_ax = x_coords if ax == 0 else y_coords
            # Outward sign: at min boundary, solid is < pos; at max boundary, solid is > pos.
            sgn = -1.0 if is_lo else 1.0
            perp_solid = (coords_ax >= pos - 1.5 * voxel_size) & (coords_ax < pos) if is_lo else (
                (coords_ax > pos) & (coords_ax <= pos + 1.5 * voxel_size)
            )
            perp_free = (coords_ax >= pos) & (coords_ax <= pos + 0.85 * voxel_size) if is_lo else (
                (coords_ax >= pos - 0.85 * voxel_size) & (coords_ax <= pos)
            )
            orth_ok = (gy[0, :, 0] >= float(all_bmin[1]) - 0.02) & (gy[0, :, 0] <= float(all_bmax[1]) + 0.02) if ax == 0 else (
                (gx[:, 0, 0] >= float(all_bmin[0]) - 0.02) & (gx[:, 0, 0] <= float(all_bmax[0]) + 0.02)
            )
            # Fill outer perimeter walls full-height up to the completed ceiling for open interior columns.
            if ax == 0:
                ix_adj = int(np.clip(np.searchsorted(x_coords, pos) + (0 if is_lo else -1), 0, x_coords.size - 1))
                col_adj = col_ok[ix_adj, :] & orth_ok
                solid_mask = perp_solid[:, None, None] & col_adj[None, :, None] & wall_z_full & (weight == 0)
                free_mask = perp_free[:, None, None] & col_adj[None, :, None] & wall_z_full & (weight == 0)
                tsdf[solid_mask] = np.clip(sgn * (pos - gx[solid_mask]) / trunc_pos, -1.0, 1.0).astype(np.float32)
                tsdf[free_mask] = np.clip(sgn * (pos - gx[free_mask]) / trunc_pos, -1.0, 1.0).astype(np.float32)
                weight[solid_mask | free_mask] = 0.5
            else:
                iy_adj = int(np.clip(np.searchsorted(y_coords, pos) + (0 if is_lo else -1), 0, y_coords.size - 1))
                col_adj = col_ok[:, iy_adj] & orth_ok
                solid_mask = orth_ok[:, None, None] & perp_solid[None, :, None] & wall_z_full & (weight == 0)
                free_mask = orth_ok[:, None, None] & perp_free[None, :, None] & wall_z_full & (weight == 0)
                tsdf[solid_mask] = np.clip(sgn * (pos - gy[solid_mask]) / trunc_pos, -1.0, 1.0).astype(np.float32)
                tsdf[free_mask] = np.clip(sgn * (pos - gy[free_mask]) / trunc_pos, -1.0, 1.0).astype(np.float32)
                weight[solid_mask | free_mask] = 0.5


def _fill_unseen_grounded_mesh_cores(
    tsdf: np.ndarray,
    weight: np.ndarray,
    grid_min: np.ndarray,
    voxel_size: float,
) -> None:
    """Seal unseen interior cores beneath floor-grounded solids (plinth, stairs, landing) without closing overhangs."""
    nx, ny, nz = tsdf.shape
    floor_iz = max(0, int(round((0.0 - grid_min[2]) / voxel_size)))
    max_ground_iz = min(nz - 1, int(round((1.6 - grid_min[2]) / voxel_size)))
    solid = (weight > 0.0) & (tsdf <= 0.0)
    free = (weight > 0.0) & (tsdf > 0.0)

    for ix in range(nx):
        for iy in range(ny):
            for iz in range(max_ground_iz, floor_iz, -1):
                if not solid[ix, iy, iz]:
                    continue
                if np.any(free[ix, iy, floor_iz:iz]):
                    break
                fill_sl = weight[ix, iy, floor_iz:iz] == 0.0
                if np.any(fill_sl):
                    tsdf_sl = tsdf[ix, iy, floor_iz:iz]
                    w_sl = weight[ix, iy, floor_iz:iz]
                    tsdf_sl[fill_sl] = -0.35
                    w_sl[fill_sl] = 0.5
                break


def _extract_connected_dual_quads(
    tsdf: np.ndarray,
    weight: np.ndarray,
    bmin: np.ndarray,
    voxel_size: float,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Extract watertight dual-vertex quads sharing grid-corner zero-crossings across edges."""
    nx, ny, nz = tsdf.shape
    solid = (weight > 0.0) & (tsdf <= 0.0)
    free = (weight > 0.0) & (tsdf > 0.0)

    vx_coords = bmin[0] + np.arange(nx + 1) * voxel_size
    vy_coords = bmin[1] + np.arange(ny + 1) * voxel_size
    vz_coords = bmin[2] + np.arange(nz + 1) * voxel_size
    corner_grid = np.stack(np.meshgrid(vx_coords, vy_coords, vz_coords, indexing="ij"), axis=-1)

    sum_axis = [np.zeros((nx + 1, ny + 1, nz + 1), dtype=np.float64) for _ in range(3)]
    cnt_axis = [np.zeros((nx + 1, ny + 1, nz + 1), dtype=np.int32) for _ in range(3)]
    sum_dir = {(ax, d): np.zeros((nx + 1, ny + 1, nz + 1), dtype=np.float64) for ax in range(3) for d in (1, -1)}
    cnt_dir = {(ax, d): np.zeros((nx + 1, ny + 1, nz + 1), dtype=np.int32) for ax in range(3) for d in (1, -1)}

    quad_records: list[tuple[int, int, np.ndarray, np.ndarray]] = []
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

            coords = np.argwhere(s_slice & f_slice)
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
            alpha = np.clip(val_f / np.maximum(val_f - val_s, 1e-6), 0.02, 0.98)
            s_c = bmin[ax] + (s_coords[:, ax] + 0.5) * voxel_size
            f_c = bmin[ax] + (f_coords[:, ax] + 0.5) * voxel_size
            ax_pos = f_c + alpha * (s_c - f_c)

            plane_idx = coords[:, ax] + 1
            offsets = [(0, 0), (1, 0), (1, 1), (0, 1)] if direction == 1 else [(0, 0), (0, 1), (1, 1), (1, 0)]
            corner_idx = np.zeros((coords.shape[0], 4, 3), dtype=np.int32)
            corner_idx[:, :, ax] = plane_idx[:, None]
            for ci, (da1, da2) in enumerate(offsets):
                corner_idx[:, ci, a1] = coords[:, a1] + da1
                corner_idx[:, ci, a2] = coords[:, a2] + da2
                c0, c1, c2 = corner_idx[:, ci, 0], corner_idx[:, ci, 1], corner_idx[:, ci, 2]
                np.add.at(sum_axis[ax], (c0, c1, c2), ax_pos)
                np.add.at(cnt_axis[ax], (c0, c1, c2), 1)
                np.add.at(sum_dir[(ax, direction)], (c0, c1, c2), ax_pos)
                np.add.at(cnt_dir[(ax, direction)], (c0, c1, c2), 1)

            q_meta = np.column_stack(
                [
                    np.full(coords.shape[0], ax, dtype=np.int32),
                    np.full(coords.shape[0], direction, dtype=np.int32),
                    plane_idx,
                    coords[:, a1],
                    coords[:, a2],
                ]
            )
            quad_records.append((ax, direction, corner_idx, q_meta))

    if not quad_records:
        raise RuntimeError("No surface geometry extracted from TSDF volume")

    for ax in range(3):
        m = cnt_axis[ax] > 0
        corner_grid[m, ax] = sum_axis[ax][m] / cnt_axis[ax][m]

    verts_list: list[np.ndarray] = []
    faces_list: list[np.ndarray] = []
    face_normals_list: list[np.ndarray] = []
    q_meta_list: list[np.ndarray] = []
    v_offset = 0
    for ax, direction, corner_idx, q_meta in quad_records:
        m = corner_idx.shape[0]
        c0, c1, c2 = corner_idx[:, :, 0], corner_idx[:, :, 1], corner_idx[:, :, 2]
        quad = corner_grid[c0, c1, c2].copy()
        has_both = (cnt_dir[(ax, 1)][c0, c1, c2] > 0) & (cnt_dir[(ax, -1)][c0, c1, c2] > 0)
        if np.any(has_both):
            c_dir = cnt_dir[(ax, direction)][c0, c1, c2]
            s_dir = sum_dir[(ax, direction)][c0, c1, c2]
            quad[has_both, ax] = s_dir[has_both] / np.maximum(c_dir[has_both], 1)

        verts_list.append(quad.reshape(-1, 3))
        q_meta_list.append(q_meta)
        base = v_offset + np.arange(m, dtype=np.int32) * 4
        t1 = np.column_stack([base, base + 1, base + 2])
        t2 = np.column_stack([base, base + 2, base + 3])
        faces_list.append(np.vstack([t1, t2]))

        nrm_vec = np.zeros(3, dtype=np.float64)
        nrm_vec[ax] = float(direction)
        face_normals_list.append(np.repeat(nrm_vec[None, :], 2 * m, axis=0))
        v_offset += 4 * m

    vertices = np.vstack(verts_list)
    faces = np.vstack(faces_list)
    face_normals = np.vstack(face_normals_list)
    quad_grid_coords = np.vstack(q_meta_list)
    normals = np.zeros_like(vertices)
    for k in range(3):
        normals[faces[:, k]] = face_normals
    return vertices, faces, normals, face_normals, quad_grid_coords


def reconstruct_surface_from_depth(
    views: list[RenderedView],
    room_bounds: tuple[tuple[float, float, float], tuple[float, float, float]],
    voxel_size: float = 0.10,
) -> ReconstructedMesh:
    """Fuse multi-view depth maps into a TSDF volume and extract connected zero-crossing surface quads."""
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
    carve_count_flat = np.zeros(centers.shape[0], dtype=np.int32)
    trunc_pos = 2.0 * voxel_size
    # Restrict negative band behind surfaces so thin walls do not bleed into opposite rooms.
    trunc_neg = 1.2 * voxel_size

    for view in views:
        nrm_cam, nrm_ok = _compute_smooth_depth_normals_cam(view.depth, view.K, max_jump=0.25)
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

        in_img = (uf >= 0.0) & (uf <= view.width - 1.0) & (vf >= 0.0) & (vf <= view.height - 1.0)
        idx_img = idx_front[in_img]
        uf_i, vf_i, pc_i, z_i = uf[in_img], vf[in_img], pc_f[in_img], z_f[in_img]

        d_bilin, bilin_ok, d_near, ui, vi = _bilinear_depth_and_clean(view.depth, uf_i, vf_i, max_jump=0.25)
        # Allow silhouette-adjacent pixels to carve unambiguous free space well in front of background hits.
        carve_only = (~bilin_ok) & np.isfinite(d_near) & ((d_near - z_i) > trunc_pos)
        use = bilin_ok | carve_only
        if not np.any(use):
            continue

        idx_u = idx_img[use]
        d_use = np.where(bilin_ok[use], d_bilin[use], d_near[use])
        uf_u, vf_u, pc_u, z_u = uf_i[use], vf_i[use], pc_i[use], z_i[use]
        ui_u, vi_u, is_bilin = ui[use], vi[use], bilin_ok[use]

        sdf_z = d_use - z_u
        xh = (uf_u - view.K[0, 2]) * d_use / view.K[0, 0]
        yh = (vf_u - view.K[1, 2]) * d_use / view.K[1, 1]
        p_hit = np.column_stack([xh, yh, d_use])
        n_u = nrm_cam[vi_u, ui_u]
        has_n = is_bilin & nrm_ok[vi_u, ui_u]

        ray_dir = p_hit / np.maximum(np.linalg.norm(p_hit, axis=1, keepdims=True), 1e-6)
        cos_inc = np.sum(n_u * (-ray_dir), axis=1)
        use_perp = has_n & (cos_inc > 0.20)
        sdf_perp = np.sum((pc_u - p_hit) * n_u, axis=1)
        sdf = np.where(use_perp & (np.abs(sdf_z) <= trunc_pos * 1.5), sdf_perp, sdf_z)

        # Far-field free space (sdf > trunc_pos) is tracked separately so distant rays
        # carve empty space without diluting near-surface zero-crossing gradients.
        far_free = sdf > trunc_pos
        if np.any(far_free):
            np.add.at(carve_count_flat, idx_u[far_free], 1)

        grazing_behind = has_n & (cos_inc <= 0.20) & (sdf_z < 0.0)
        keep = (~far_free) & (sdf >= -trunc_neg) & (~grazing_behind)
        if not np.any(keep):
            continue

        idx_k = idx_u[keep]
        sdf_k = sdf[keep]
        w_obs = np.where(use_perp[keep], np.clip(cos_inc[keep] ** 2, 0.15, 1.0), 0.35).astype(np.float32)
        tsdf_obs = np.clip(sdf_k / trunc_pos, -1.0, 1.0).astype(np.float32)

        w_old = weight_flat[idx_k]
        w_new = w_old + w_obs
        tsdf_flat[idx_k] = (tsdf_flat[idx_k] * w_old + tsdf_obs * w_obs) / w_new
        weight_flat[idx_k] = w_new

    # Apply far-field free-space carving to unobserved voxels and weak spurious solid outliers.
    carve_only_vox = (carve_count_flat > 0) & (weight_flat == 0.0)
    tsdf_flat[carve_only_vox] = 1.0
    weight_flat[carve_only_vox] = carve_count_flat[carve_only_vox].astype(np.float32)
    carve_override = (carve_count_flat >= 1) & (weight_flat > 0.0) & (tsdf_flat <= 0.0) & (weight_flat < 0.8 * carve_count_flat)
    tsdf_flat[carve_override] = 1.0
    weight_flat[carve_override] = np.maximum(weight_flat[carve_override], carve_count_flat[carve_override].astype(np.float32))

    tsdf = tsdf_flat.reshape(nx, ny, nz)
    weight = weight_flat.reshape(nx, ny, nz)

    # Remove isolated single-voxel solid speckles (0 solid 6-neighbors).
    solid_raw = (weight > 0.0) & (tsdf <= 0.0)
    nbr_cnt = np.zeros_like(solid_raw, dtype=np.int32)
    nbr_cnt[1:, :, :] += solid_raw[:-1, :, :]
    nbr_cnt[:-1, :, :] += solid_raw[1:, :, :]
    nbr_cnt[:, 1:, :] += solid_raw[:, :-1, :]
    nbr_cnt[:, :-1, :] += solid_raw[:, 1:, :]
    nbr_cnt[:, :, 1:] += solid_raw[:, :, :-1]
    nbr_cnt[:, :, :-1] += solid_raw[:, :, 1:]
    tsdf[solid_raw & (nbr_cnt == 0)] = 0.5

    _complete_observed_planes(tsdf, weight, gx, gy, gz, views, voxel_size, trunc_pos)
    _fill_unseen_grounded_mesh_cores(tsdf, weight, bmin, voxel_size)

    # Seal tiny unseen (weight == 0) interior wall/lintel core voxels pinched between opposite solid voxels.
    for _ in range(2):
        solid_cur = (weight > 0.0) & (tsdf <= 0.0)
        opp_x = np.zeros_like(solid_cur)
        opp_y = np.zeros_like(solid_cur)
        opp_z = np.zeros_like(solid_cur)
        opp_x[1:-1, :, :] = solid_cur[:-2, :, :] & solid_cur[2:, :, :]
        opp_y[:, 1:-1, :] = solid_cur[:, :-2, :] & solid_cur[:, 2:, :]
        opp_z[:, :, 1:-1] = solid_cur[:, :, :-2] & solid_cur[:, :, 2:]
        nbr_cnt = np.zeros_like(tsdf, dtype=np.int32)
        nbr_cnt[1:, :, :] += solid_cur[:-1, :, :]
        nbr_cnt[:-1, :, :] += solid_cur[1:, :, :]
        nbr_cnt[:, 1:, :] += solid_cur[:, :-1, :]
        nbr_cnt[:, :-1, :] += solid_cur[:, 1:, :]
        nbr_cnt[:, :, 1:] += solid_cur[:, :, :-1]
        nbr_cnt[:, :, :-1] += solid_cur[:, :, 1:]
        pinched = (weight == 0.0) & (opp_x | opp_y | opp_z | (nbr_cnt >= 4))
        if not np.any(pinched):
            break
        tsdf[pinched] = -0.25
        weight[pinched] = 0.5

    vertices, faces, normals, face_normals, quad_grid_coords = _extract_connected_dual_quads(
        tsdf, weight, bmin, voxel_size
    )

    return ReconstructedMesh(
        vertices=vertices,
        faces=faces,
        normals=normals,
        face_normals=face_normals,
        tsdf=tsdf,
        weight=weight,
        grid_min=bmin,
        voxel_size=voxel_size,
        quad_grid_coords=quad_grid_coords,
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
