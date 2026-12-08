"""Multi-view texture atlas projection onto reconstructed surface geometry."""

import math
import numpy as np
from PIL import Image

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


def project_textures_to_mesh(
    recon: ReconstructedMesh,
    views: list[RenderedView],
    inner_res: int = 6,
) -> tuple[np.ndarray, Image.Image, dict]:
    """Pack per-quad UV atlas and project visibility-weighted camera RGB views."""
    if not views:
        raise ValueError("views must be non-empty")
    if recon.vertices.shape[0] % 4 != 0:
        raise ValueError("Expected quad-structured mesh vertices (multiple of 4)")

    num_quads = recon.vertices.shape[0] // 4
    cell_size = inner_res + 2
    cols = max(1, int(math.ceil(math.sqrt(num_quads))))
    rows = max(1, int(math.ceil(num_quads / cols)))
    tex_w = cols * cell_size
    tex_h = rows * cell_size

    quads = recon.vertices.reshape(num_quads, 4, 3)
    quad_normals = recon.normals.reshape(num_quads, 4, 3)[:, 0, :]

    # Build UVs for all quad corners (matches glTF top-left origin +V down).
    q_idx = np.arange(num_quads)
    q_col = q_idx % cols
    q_row = q_idx // cols

    u0 = (q_col * cell_size + 1.0) / tex_w
    u1 = (q_col * cell_size + 1.0 + inner_res) / tex_w
    v0 = (q_row * cell_size + 1.0) / tex_h
    v1 = (q_row * cell_size + 1.0 + inner_res) / tex_h

    uv_quads = np.zeros((num_quads, 4, 2), dtype=np.float32)
    uv_quads[:, 0] = np.column_stack([u0, v0])
    uv_quads[:, 1] = np.column_stack([u1, v0])
    uv_quads[:, 2] = np.column_stack([u1, v1])
    uv_quads[:, 3] = np.column_stack([u0, v1])
    uvs = uv_quads.reshape(-1, 2)

    # Compute 3D world positions for all (num_quads * inner_res * inner_res) interior texels.
    lin = (np.arange(inner_res, dtype=np.float64) + 0.5) / inner_res
    aa, bb = np.meshgrid(lin, lin, indexing="xy")  # (inner_res, inner_res)
    a_flat = aa.ravel()[None, :, None]
    b_flat = bb.ravel()[None, :, None]

    p3d = (
        (1.0 - a_flat) * (1.0 - b_flat) * quads[:, 0:1, :]
        + a_flat * (1.0 - b_flat) * quads[:, 1:2, :]
        + a_flat * b_flat * quads[:, 2:3, :]
        + (1.0 - a_flat) * b_flat * quads[:, 3:4, :]
    ).reshape(-1, 3)

    nrm_rep = np.repeat(quad_normals, inner_res * inner_res, axis=0)
    n_texels = p3d.shape[0]

    color_accum = np.zeros((n_texels, 3), dtype=np.float64)
    weight_accum = np.zeros(n_texels, dtype=np.float64)
    best_weight = np.zeros(n_texels, dtype=np.float64)
    best_rgb = np.zeros((n_texels, 3), dtype=np.float64)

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

        ui = np.round(uf[idx]).astype(np.int32)
        vi = np.round(vf[idx]).astype(np.int32)
        d_obs = view.depth[vi, ui]
        unoccluded = np.isfinite(d_obs) & (np.abs(d_obs - zc[idx]) <= 0.18)
        idx = idx[unoccluded]
        if idx.size == 0:
            continue

        to_cam = cam_center[None, :] - p3d[idx]
        dist = np.linalg.norm(to_cam, axis=1)
        cos_theta = np.sum(nrm_rep[idx] * (to_cam / np.maximum(dist[:, None], 1e-6)), axis=1)
        facing = cos_theta > 0.12
        idx = idx[facing]
        if idx.size == 0:
            continue

        cos_f = cos_theta[facing]
        dist_f = dist[facing]
        w = (cos_f ** 2) / np.maximum(dist_f ** 2, 0.25)
        sampled = _bilinear_sample(view.rgb, uf[idx], vf[idx])

        color_accum[idx] += sampled * w[:, None]
        weight_accum[idx] += w

        better = w > best_weight[idx]
        if np.any(better):
            b_idx = idx[better]
            best_weight[b_idx] = w[better]
            best_rgb[b_idx] = sampled[better]

    covered = weight_accum > 0.0
    final_rgb = np.full((n_texels, 3), np.array([96.0, 88.0, 104.0]), dtype=np.float64)
    final_rgb[covered] = color_accum[covered] / weight_accum[covered, None]
    final_u8 = np.clip(np.round(final_rgb), 0, 255).astype(np.uint8)

    # Assemble atlas with 1px clamped gutter padding around every cell.
    atlas = np.full((tex_h, tex_w, 3), 48, dtype=np.uint8)
    blocks = final_u8.reshape(num_quads, inner_res, inner_res, 3)
    for q in range(num_quads):
        c0 = (q % cols) * cell_size
        r0 = (q // cols) * cell_size
        blk = blocks[q]
        atlas[r0 + 1 : r0 + 1 + inner_res, c0 + 1 : c0 + 1 + inner_res] = blk
        atlas[r0, c0 + 1 : c0 + 1 + inner_res] = blk[0]
        atlas[r0 + 1 + inner_res, c0 + 1 : c0 + 1 + inner_res] = blk[-1]
        atlas[r0 : r0 + cell_size, c0] = atlas[r0 : r0 + cell_size, c0 + 1]
        atlas[r0 : r0 + cell_size, c0 + 1 + inner_res] = atlas[r0 : r0 + cell_size, c0 + inner_res]

    atlas_img = Image.fromarray(atlas, mode="RGB")

    # Compute photometric consistency against best observing view on covered texels.
    if np.any(covered):
        diff = final_rgb[covered] - best_rgb[covered]
        mae = float(np.mean(np.abs(diff)))
        mse = float(np.mean(diff ** 2))
        psnr = float(10.0 * math.log10((255.0 ** 2) / max(mse, 1e-6)))
    else:
        mae = float("nan")
        psnr = 0.0

    metrics = {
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
