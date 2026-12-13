"""Deterministic vectorized raycast renderer for synthetic ground-truth views."""

from dataclasses import dataclass
import json
from pathlib import Path
import numpy as np
from PIL import Image

from reconstruction.scene import CollisionBox, SyntheticScene


@dataclass
class RenderedView:
    """Rendered RGB, ground-truth depth, and camera calibration for one view."""

    camera_id: str
    width: int
    height: int
    K: np.ndarray
    R: np.ndarray
    t: np.ndarray
    rgb_path: Path
    depth_path: Path
    rgb: np.ndarray
    depth: np.ndarray
    normals: np.ndarray


def _procedural_albedo(
    hit_pts: np.ndarray,
    normals: np.ndarray,
    material: str,
) -> np.ndarray:
    """Compute crisp deterministic procedural surface albedo with rich visual features."""
    x = hit_pts[:, 0]
    y = hit_pts[:, 1]
    z = hit_pts[:, 2]
    n = hit_pts.shape[0]
    rgb = np.zeros((n, 3), dtype=np.float64)

    if material == "tile":
        # Checkerboard stone tiles with dark grout lines + calibration grid dots.
        tx = np.floor(x * 2.5).astype(int)
        ty = np.floor(y * 2.5).astype(int)
        checker = ((tx + ty) & 1) == 0
        fx = np.abs(x * 2.5 - np.round(x * 2.5))
        fy = np.abs(y * 2.5 - np.round(y * 2.5))
        grout = (fx < 0.035) | (fy < 0.035)
        rgb[checker] = np.array([208.0, 200.0, 186.0])
        rgb[~checker] = np.array([154.0, 148.0, 138.0])
        # Embedded corner accent tiles + subtle spatial stone variation so tiles are uniquely identifiable.
        accent = ((np.floor(x * 5.0).astype(int) % 3 == 0) & (np.floor(y * 5.0).astype(int) % 3 == 0))
        rgb[accent] = np.array([120.0, 132.0, 140.0])
        rgb[:, 0] = np.clip(rgb[:, 0] + 18.0 * np.sin(x * 1.1 + y * 0.7), 20.0, 245.0)
        rgb[:, 2] = np.clip(rgb[:, 2] + 16.0 * np.cos(x * 0.8 - y * 1.2), 20.0, 245.0)
        rgb[grout] = np.array([62.0, 60.0, 58.0])
    elif material == "wood":
        # Plank stripes + dark nosing on step edges with crisp contrast.
        plank = (np.floor(x * 6.0).astype(int) & 1) == 0
        plank_seam = np.abs(x * 6.0 - np.round(x * 6.0)) < 0.045
        grain = 14.0 * np.sin(y * 38.0 + x * 4.0)
        base = np.where(plank[:, None], np.array([192.0, 142.0, 88.0]), np.array([154.0, 108.0, 62.0]))
        rgb = np.clip(base + grain[:, None], 25.0, 240.0)
        rgb[plank_seam] *= 0.72
        # Vertical riser face vs horizontal tread face contrast.
        vertical = np.abs(normals[:, 2]) < 0.5
        rgb[vertical] *= 0.80
        # Tread nosing marker strips near z multiples of 0.2.
        nosing = (np.abs(z - np.round(z / 0.2) * 0.2) < 0.035) & (z > 0.05)
        rgb[nosing] = np.array([64.0, 48.0, 36.0])
    elif material == "partition":
        # Architectural partition with warm dado rail, trim, and high-contrast panel markers.
        rgb[:] = np.array([196.0, 188.0, 172.0])
        dado = z < 0.90
        rgb[dado] = np.array([112.0, 124.0, 118.0])
        rail = np.abs(z - 0.90) < 0.045
        rgb[rail] = np.array([68.0, 58.0, 48.0])
        # Distinct checkerboard calibration band along y and z with spatial color gradient.
        band = (z > 1.30) & (z < 1.95)
        pat = (((np.floor(y * 4.0).astype(int) + np.floor(z * 4.0).astype(int)) & 1) == 0)
        rgb[band & pat] = np.array([164.0, 146.0, 122.0])
        rgb[band & (~pat)] = np.array([86.0, 96.0, 108.0])
        rgb[:, 0] = np.clip(rgb[:, 0] + 18.0 * np.sin(y * 1.3 + z * 1.7), 20.0, 245.0)
        rgb[:, 2] = np.clip(rgb[:, 2] + 16.0 * np.cos(y * 0.9 - z * 1.5), 20.0, 245.0)
    elif material == "slate":
        # Plinth with crisp geometric checkerboard strip for strong parallax corners.
        pat = (((np.floor(x * 6.0).astype(int) + np.floor(y * 6.0).astype(int) + np.floor(z * 6.0).astype(int)) & 1) == 0)
        rgb[pat] = np.array([92.0, 108.0, 122.0])
        rgb[~pat] = np.array([168.0, 178.0, 184.0])
    elif material == "plaster":
        # Ceiling with subtle coffered beam lines.
        grid = (np.abs(x - np.round(x)) < 0.04) | (np.abs(y - np.round(y)) < 0.04)
        rgb[:] = np.array([224.0, 222.0, 216.0])
        rgb[grid] = np.array([175.0, 172.0, 166.0])
    else:
        # Outer walls: brick/panel pattern + trim.
        u_coord = np.where(np.abs(normals[:, 0]) > 0.5, y, x)
        row = np.floor(z * 3.5).astype(int)
        col = np.floor(u_coord * 2.5 + 0.5 * (row & 1)).astype(int)
        checker = ((row + col) & 1) == 0
        mortar = (np.abs(z * 3.5 - np.round(z * 3.5)) < 0.04) | (
            np.abs((u_coord * 2.5 + 0.5 * (row & 1)) - np.round(u_coord * 2.5 + 0.5 * (row & 1))) < 0.04
        )
        rgb[checker] = np.array([186.0, 168.0, 148.0])
        rgb[~checker] = np.array([164.0, 148.0, 130.0])
        rgb[:, 0] = np.clip(rgb[:, 0] + 16.0 * np.sin(u_coord * 1.2 + z * 1.4), 20.0, 245.0)
        rgb[:, 1] = np.clip(rgb[:, 1] + 14.0 * np.cos(u_coord * 0.9 - z * 1.1), 20.0, 245.0)
        rgb[z < 0.25] = np.array([78.0, 74.0, 70.0])
        rgb[mortar] = np.array([124.0, 118.0, 110.0])

    return rgb


def _intersect_ray_box(
    origin: np.ndarray,
    dirs: np.ndarray,
    box: CollisionBox,
) -> tuple[np.ndarray, np.ndarray]:
    """Vectorized slab ray-AABB intersection returning (t_hit, normals)."""
    bmin = np.asarray(box.min_pt, dtype=np.float64)
    bmax = np.asarray(box.max_pt, dtype=np.float64)
    inv_d = np.where(np.abs(dirs) > 1e-12, 1.0 / np.where(np.abs(dirs) > 1e-12, dirs, 1e-12), 1e12)

    t0 = (bmin[None, :] - origin[None, :]) * inv_d
    t1 = (bmax[None, :] - origin[None, :]) * inv_d
    tmin_axes = np.minimum(t0, t1)
    tmax_axes = np.maximum(t0, t1)

    t_enter = np.max(tmin_axes, axis=1)
    t_exit = np.min(tmax_axes, axis=1)
    hit = (t_exit >= np.maximum(t_enter, 1e-4))

    t_hit = np.where(hit, np.where(t_enter > 1e-4, t_enter, t_exit), np.inf)
    hit_axis = np.argmax(tmin_axes, axis=1)
    normals = np.zeros_like(dirs)
    for ax in range(3):
        mask = hit & (hit_axis == ax)
        if np.any(mask):
            normals[mask, ax] = -np.sign(dirs[mask, ax])
    return t_hit, normals


def render_single_view(
    scene: SyntheticScene,
    cam_index: int,
    width: int | None = None,
    height: int | None = None,
    noise_std: float = 0.0,
    seed: int = 42,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Raycast one camera view returning (rgb, depth_z, normals, K, R, t)."""
    cam = scene.cameras[cam_index]
    w = cam.width if width is None else width
    h = cam.height if height is None else height
    K = cam.intrinsics(w, h)
    R, t = cam.extrinsics()
    origin = -R.T @ t

    uu, vv = np.meshgrid(np.arange(w, dtype=np.float64), np.arange(h, dtype=np.float64))
    xc = (uu - K[0, 2]) / K[0, 0]
    yc = (vv - K[1, 2]) / K[1, 1]
    zc = np.ones_like(xc)
    dirs_cam = np.stack([xc, yc, zc], axis=-1).reshape(-1, 3)
    ray_norms = np.linalg.norm(dirs_cam, axis=1, keepdims=True)
    dirs_cam_unit = dirs_cam / ray_norms
    dirs_world = dirs_cam_unit @ R  # (R.T @ dirs_cam_unit.T).T

    n_rays = dirs_world.shape[0]
    best_t = np.full(n_rays, np.inf, dtype=np.float64)
    best_norm = np.zeros((n_rays, 3), dtype=np.float64)
    best_box_idx = np.full(n_rays, -1, dtype=np.int32)

    for idx, box in enumerate(scene.collision_boxes):
        t_box, n_box = _intersect_ray_box(origin, dirs_world, box)
        closer = t_box < best_t
        best_t[closer] = t_box[closer]
        best_norm[closer] = n_box[closer]
        best_box_idx[closer] = idx

    rgb_flat = np.full((n_rays, 3), 20.0, dtype=np.float64)
    valid = np.isfinite(best_t)
    hit_pts = origin[None, :] + best_t[:, None] * dirs_world

    # Balanced soft interior lighting so projected albedo avoids harsh baked glare or dark corners.
    lights = [
        (np.array([1.6, 2.5, 2.85]), np.array([1.0, 0.98, 0.94]), 0.36),
        (np.array([4.6, 2.4, 2.85]), np.array([0.96, 0.98, 1.0]), 0.34),
    ]

    for idx, box in enumerate(scene.collision_boxes):
        mask = valid & (best_box_idx == idx)
        if not np.any(mask):
            continue
        pts_m = hit_pts[mask]
        nrm_m = best_norm[mask]
        albedo = _procedural_albedo(pts_m, nrm_m, box.material)
        illum = np.full((pts_m.shape[0], 3), 0.74, dtype=np.float64)
        for lpos, lcol, lpow in lights:
            lvec = lpos[None, :] - pts_m
            ldist2 = np.sum(lvec ** 2, axis=1, keepdims=True)
            ldir = lvec / np.sqrt(np.maximum(ldist2, 1e-6))
            ndotl = np.maximum(0.0, np.sum(nrm_m * ldir, axis=1, keepdims=True))
            atten = lpow / (1.0 + 0.04 * ldist2)
            illum += lcol[None, :] * ndotl * atten
        rgb_flat[mask] = np.clip(albedo * np.clip(illum, 0.72, 1.06), 0.0, 255.0)

    # Convert ray distance along unit ray to camera-Z depth.
    cos_ray = dirs_cam_unit[:, 2]
    depth_z = np.where(valid, best_t * cos_ray, np.nan)

    if noise_std > 0.0:
        rng = np.random.default_rng(seed + cam_index)
        depth_z = np.where(np.isfinite(depth_z), np.maximum(0.05, depth_z + rng.normal(0.0, noise_std, size=depth_z.shape)), np.nan)

    rgb_img = np.clip(np.round(rgb_flat), 0, 255).astype(np.uint8).reshape(h, w, 3)
    depth_img = depth_z.astype(np.float32).reshape(h, w)
    normals_img = best_norm.astype(np.float32).reshape(h, w, 3)
    return rgb_img, depth_img, normals_img, K, R, t


def render_scene_views(
    scene: SyntheticScene,
    output_dir: Path,
    width: int | None = None,
    height: int | None = None,
    noise_std: float = 0.0,
    seed: int = 42,
) -> list[RenderedView]:
    """Render all scene cameras to PNG + NPY depth + metadata JSON."""
    views_dir = Path(output_dir)
    views_dir.mkdir(parents=True, exist_ok=True)
    rendered: list[RenderedView] = []
    manifest_cameras: list[dict] = []

    for idx, cam in enumerate(scene.cameras):
        rgb, depth, normals, K, R, t = render_single_view(
            scene, idx, width=width, height=height, noise_std=noise_std, seed=seed
        )
        h, w = depth.shape
        rgb_path = views_dir / f"{cam.id}.png"
        depth_path = views_dir / f"{cam.id}_depth.npy"
        depth_vis_path = views_dir / f"{cam.id}_depth_vis.png"

        Image.fromarray(rgb, mode="RGB").save(rgb_path)
        np.save(depth_path, depth)

        valid = np.isfinite(depth)
        d_vis = np.zeros_like(depth, dtype=np.uint8)
        if np.any(valid):
            d_norm = np.clip(depth[valid] / 7.5, 0.0, 1.0)
            d_vis[valid] = np.round((1.0 - d_norm) * 255.0).astype(np.uint8)
        Image.fromarray(d_vis, mode="L").save(depth_vis_path)

        rendered.append(
            RenderedView(
                camera_id=cam.id,
                width=w,
                height=h,
                K=K,
                R=R,
                t=t,
                rgb_path=rgb_path,
                depth_path=depth_path,
                rgb=rgb,
                depth=depth,
                normals=normals,
            )
        )
        manifest_cameras.append(
            {
                "id": cam.id,
                "width": w,
                "height": h,
                "K": K.tolist(),
                "R": R.tolist(),
                "t": t.tolist(),
                "rgb_file": rgb_path.name,
                "depth_file": depth_path.name,
            }
        )

    (views_dir / "ground_truth_scene.json").write_text(
        json.dumps(scene.to_gt_dict(), indent=2), encoding="utf-8"
    )
    (views_dir / "cameras_gt.json").write_text(
        json.dumps(manifest_cameras, indent=2), encoding="utf-8"
    )
    return rendered
