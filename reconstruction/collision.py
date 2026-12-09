"""Engine-ready collision generation and traversability validation from reconstructed TSDF."""

from dataclasses import dataclass
import numpy as np

from reconstruction.depth_recon import ReconstructedMesh
from reconstruction.scene import CollisionBox, SyntheticScene


@dataclass
class GeneratedCollision:
    """Merged AABB colliders and semantic stair/doorway detections."""

    boxes: list[CollisionBox]
    detected_stair_levels: list[float]
    voxel_size: float


def _greedy_merge_voxels(
    solid: np.ndarray,
    grid_min: np.ndarray,
    voxel_size: float,
) -> list[CollisionBox]:
    """Greedily merge contiguous occupied voxels into maximal axis-aligned boxes."""
    occ = solid.copy()
    nx, ny, nz = occ.shape
    boxes: list[CollisionBox] = []
    box_idx = 0

    for ix in range(nx):
        for iy in range(ny):
            for iz in range(nz):
                if not occ[ix, iy, iz]:
                    continue
                x_end = ix + 1
                while x_end < nx and occ[x_end, iy, iz]:
                    x_end += 1
                y_end = iy + 1
                while y_end < ny and np.all(occ[ix:x_end, y_end, iz]):
                    y_end += 1
                z_end = iz + 1
                while z_end < nz and np.all(occ[ix:x_end, iy:y_end, z_end]):
                    z_end += 1

                occ[ix:x_end, iy:y_end, iz:z_end] = False
                min_pt = tuple(float(round(v, 5)) for v in (grid_min + np.array([ix, iy, iz]) * voxel_size))
                max_pt = tuple(float(round(v, 5)) for v in (grid_min + np.array([x_end, y_end, z_end]) * voxel_size))

                # Tag role heuristically from dimensions and vertical elevation.
                dx = max_pt[0] - min_pt[0]
                dy = max_pt[1] - min_pt[1]
                dz = max_pt[2] - min_pt[2]
                if max_pt[2] <= 0.15 and dx > 2.0 and dy > 2.0:
                    role = "floor"
                elif min_pt[2] >= 2.9 and dx > 2.0 and dy > 2.0:
                    role = "ceiling"
                elif max_pt[2] <= 1.2 and min_pt[2] <= 0.15 and min(dx, dy) >= 0.25 and dz <= 1.1:
                    role = "step_or_landing"
                else:
                    role = "wall_or_obstacle"

                boxes.append(
                    CollisionBox(
                        id=f"recon_coll_{box_idx}",
                        min_pt=min_pt,
                        max_pt=max_pt,
                        role=role,
                        material="collision",
                    )
                )
                box_idx += 1

    return boxes


def _detect_stair_levels(recon: ReconstructedMesh) -> list[float]:
    """Detect distinct ascending horizontal tread levels from upward-facing triangles."""
    up_mask = recon.face_normals[:, 2] > 0.9
    if not np.any(up_mask):
        return []
    up_faces = recon.faces[up_mask]
    tri_z = np.mean(recon.vertices[up_faces, 2], axis=1)
    cand = tri_z[(tri_z > 0.12) & (tri_z <= 1.15)]
    if cand.size == 0:
        return []

    # Histogram peak detection (5 cm bins) avoids single-linkage chaining across step edges.
    bin_w = 0.05
    bins = np.arange(0.10, 1.25 + bin_w, bin_w)
    counts, edges = np.histogram(cand, bins=bins)
    levels: list[float] = []
    for i in range(counts.size):
        if counts[i] < 4:
            continue
        left = counts[i - 1] if i > 0 else 0
        right = counts[i + 1] if i + 1 < counts.size else 0
        if counts[i] >= left and counts[i] > right:
            lo, hi = edges[i], edges[i + 1]
            in_bin = cand[(cand >= lo) & (cand < hi)]
            z_mean = float(np.mean(in_bin))
            if not levels or (z_mean - levels[-1]) >= 0.12:
                levels.append(z_mean)
    return levels


def _fill_unseen_grounded_cores(recon: ReconstructedMesh, solid: np.ndarray) -> np.ndarray:
    """Fill unseen interior cores beneath floor-grounded solids (stairs, landing, plinth) without closing overhangs."""
    filled = solid.copy()
    nx, ny, nz = filled.shape
    floor_iz = max(0, int(round((0.0 - recon.grid_min[2]) / recon.voxel_size)))
    max_ground_iz = min(nz - 1, int(round((2.0 - recon.grid_min[2]) / recon.voxel_size)))

    for ix in range(nx):
        for iy in range(ny):
            for iz in range(max_ground_iz, floor_iz, -1):
                if not filled[ix, iy, iz]:
                    continue
                # Only fill downward if the column below to the floor contains NO observed free space.
                below_weights = recon.weight[ix, iy, floor_iz:iz]
                below_tsdf = recon.tsdf[ix, iy, floor_iz:iz]
                has_free_below = np.any((below_weights > 0.0) & (below_tsdf > 0.0))
                if not has_free_below:
                    filled[ix, iy, floor_iz:iz] = True
                break
    return filled


def _align_boxes_to_tsdf(
    boxes: list[CollisionBox],
    recon: ReconstructedMesh,
    solid: np.ndarray,
) -> list[CollisionBox]:
    """Align exposed solid-to-free box faces with the TSDF zero-crossing surface."""
    tsdf = recon.tsdf
    free = (recon.weight > 0.0) & (tsdf > 0.0)
    v = recon.voxel_size
    gmin = recon.grid_min
    nx, ny, nz = solid.shape
    dims = (nx, ny, nz)
    aligned: list[CollisionBox] = []

    for box in boxes:
        bounds_idx = [
            (
                int(round((box.min_pt[ax] - gmin[ax]) / v)),
                int(round((box.max_pt[ax] - gmin[ax]) / v)),
            )
            for ax in range(3)
        ]
        new_min = list(box.min_pt)
        new_max = list(box.max_pt)

        for ax in range(3):
            i_start, i_end = bounds_idx[ax]
            if i_start > 0:
                sl_s = [slice(bounds_idx[k][0], bounds_idx[k][1]) for k in range(3)]
                sl_f = list(sl_s)
                sl_s[ax] = i_start
                sl_f[ax] = i_start - 1
                # Never shift a face that shares an interior boundary with neighboring solid voxels.
                if not np.any(solid[tuple(sl_f)]):
                    m = solid[tuple(sl_s)] & free[tuple(sl_f)]
                    if np.any(m) and float(np.mean(free[tuple(sl_f)])) >= 0.5:
                        vs = tsdf[tuple(sl_s)][m].astype(np.float64)
                        vf = tsdf[tuple(sl_f)][m].astype(np.float64)
                        alpha = np.clip(vf / np.maximum(vf - vs, 1e-6), 0.02, 0.98)
                        s_c = gmin[ax] + (i_start + 0.5) * v
                        f_c = gmin[ax] + (i_start - 0.5) * v
                        zc_med = float(np.median(f_c + alpha * (s_c - f_c)))
                        if new_max[ax] - zc_med >= 0.25 * v:
                            new_min[ax] = round(zc_med, 5)

            if i_end < dims[ax]:
                sl_s = [slice(bounds_idx[k][0], bounds_idx[k][1]) for k in range(3)]
                sl_f = list(sl_s)
                sl_s[ax] = i_end - 1
                sl_f[ax] = i_end
                if not np.any(solid[tuple(sl_f)]):
                    m = solid[tuple(sl_s)] & free[tuple(sl_f)]
                    if np.any(m) and float(np.mean(free[tuple(sl_f)])) >= 0.5:
                        vs = tsdf[tuple(sl_s)][m].astype(np.float64)
                        vf = tsdf[tuple(sl_f)][m].astype(np.float64)
                        alpha = np.clip(vf / np.maximum(vf - vs, 1e-6), 0.02, 0.98)
                        s_c = gmin[ax] + (i_end - 0.5) * v
                        f_c = gmin[ax] + (i_end + 0.5) * v
                        zc_med = float(np.median(f_c + alpha * (s_c - f_c)))
                        if zc_med - new_min[ax] >= 0.25 * v:
                            new_max[ax] = round(zc_med, 5)

        aligned.append(
            CollisionBox(
                id=box.id,
                min_pt=(float(new_min[0]), float(new_min[1]), float(new_min[2])),
                max_pt=(float(new_max[0]), float(new_max[1]), float(new_max[2])),
                role=box.role,
                material=box.material,
            )
        )
    return aligned


def generate_collision_from_tsdf(recon: ReconstructedMesh) -> GeneratedCollision:
    """Generate merged AABB collision primitives and stair detections from TSDF."""
    solid = (recon.weight > 0.0) & (recon.tsdf <= 0.0)
    solid = _fill_unseen_grounded_cores(recon, solid)
    boxes = _greedy_merge_voxels(solid, recon.grid_min, recon.voxel_size)
    boxes = _align_boxes_to_tsdf(boxes, recon, solid)
    stair_levels = _detect_stair_levels(recon)
    return GeneratedCollision(
        boxes=boxes,
        detected_stair_levels=stair_levels,
        voxel_size=recon.voxel_size,
    )


def _boxes_occupancy_on_grid(boxes: list[CollisionBox], pts: np.ndarray) -> np.ndarray:
    occ = np.zeros(pts.shape[0], dtype=bool)
    for box in boxes:
        bmin = np.asarray(box.min_pt, dtype=np.float64)
        bmax = np.asarray(box.max_pt, dtype=np.float64)
        occ |= np.all((pts >= bmin[None, :]) & (pts <= bmax[None, :]), axis=1)
    return occ


def _aabb_overlap(min_a: tuple[float, float, float], max_a: tuple[float, float, float], box: CollisionBox) -> bool:
    return (
        min_a[0] < box.max_pt[0]
        and max_a[0] > box.min_pt[0]
        and min_a[1] < box.max_pt[1]
        and max_a[1] > box.min_pt[1]
        and min_a[2] < box.max_pt[2]
        and max_a[2] > box.min_pt[2]
    )


def evaluate_collision_against_gt(
    coll: GeneratedCollision,
    scene: SyntheticScene,
    eval_spacing: float = 0.10,
) -> dict:
    """Evaluate reconstructed collision IoU, free-space preservation, and doorway passability."""
    rmin = np.asarray(scene.room_bounds[0], dtype=np.float64) + 0.05
    rmax = np.asarray(scene.room_bounds[1], dtype=np.float64) - 0.05
    xs = np.arange(rmin[0], rmax[0], eval_spacing)
    ys = np.arange(rmin[1], rmax[1], eval_spacing)
    zs = np.arange(rmin[2], rmax[2], eval_spacing)
    gx, gy, gz = np.meshgrid(xs, ys, zs, indexing="ij")
    pts = np.column_stack([gx.ravel(), gy.ravel(), gz.ravel()])

    gt_solid = _boxes_occupancy_on_grid(scene.collision_boxes, pts)
    rec_solid = _boxes_occupancy_on_grid(coll.boxes, pts)

    solid_inter = int(np.sum(gt_solid & rec_solid))
    solid_union = int(np.sum(gt_solid | rec_solid))
    solid_iou = solid_inter / max(1, solid_union)

    gt_free = ~gt_solid
    rec_free = ~rec_solid
    free_inter = int(np.sum(gt_free & rec_free))
    free_union = int(np.sum(gt_free | rec_free))
    free_iou = free_inter / max(1, free_union)

    false_solid = int(np.sum(gt_free & rec_solid)) / max(1, int(np.sum(gt_free)))

    # Test doorway traversability with a human-sized bounding box (0.45m x 0.45m x 1.75m).
    door = scene.door_openings[0]
    door_y = 0.5 * (door.min_pt[1] + door.max_pt[1])
    traversable = True
    for x_pos in np.linspace(door.min_pt[0] - 0.45, door.max_pt[0] + 0.45, 11):
        agent_min = (float(x_pos - 0.225), float(door_y - 0.225), 0.12)
        agent_max = (float(x_pos + 0.225), float(door_y + 0.225), 1.87)
        if any(_aabb_overlap(agent_min, agent_max, b) for b in coll.boxes):
            traversable = False
            break

    return {
        "collision_box_count": len(coll.boxes),
        "gt_collision_box_count": len(scene.collision_boxes),
        "interior_solid_iou": float(solid_iou),
        "interior_free_space_iou": float(free_iou),
        "false_solid_in_free_space_ratio": float(false_solid),
        "doorway_traversable": traversable,
        "detected_stair_steps": len(coll.detected_stair_levels),
        "gt_stair_steps": len(scene.stairs),
        "detected_stair_heights_m": [round(z, 3) for z in coll.detected_stair_levels],
    }
