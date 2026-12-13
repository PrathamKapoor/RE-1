"""Reconstruct an axis-aligned doorway partition from RGB and surveyed control points."""

import argparse
import json
from pathlib import Path

import numpy as np
from PIL import Image

from reconstruction.calibration import calibrate_camera_from_correspondences
from reconstruction.collision import GeneratedCollision
from reconstruction.depth_recon import ReconstructedMesh
from reconstruction.gltf_export import export_glb_and_collision, validate_glb
from reconstruction.multiview import triangulate_two_view_points
from reconstruction.scene import CollisionBox


TILE = 96
THICKNESS_M = 0.18
AUTHORED_COLORS = ((161, 144, 119), (118, 108, 93), (128, 119, 105),
                  (128, 119, 105), (118, 108, 93), (157, 147, 131))


def read_observations(path):
    data = json.loads(path.read_text(encoding="utf-8"))
    if set(data) != {"targets", "left", "right"}:
        raise ValueError("Expected surveyed targets and left/right image corners")
    for target in data["targets"]:
        if set(target) != {"xyz_m", "rgb"}:
            raise ValueError("Expected surveyed marker position and RGB identity")
    return data


def calibrate(image, targets):
    centroids = []
    for target in targets:
        rows, cols = np.where(np.all(image == target["rgb"], axis=2))
        if not rows.size:
            raise ValueError(f"Missing calibration marker {target['rgb']}")
        centroids.append([cols.mean(), rows.mean()])
    world = np.array([target["xyz_m"] for target in targets])
    return calibrate_camera_from_correspondences(world, np.asarray(centroids))


def fit_partition(points, thickness):
    """Fit the west face to six ordered 3D corners under Manhattan constraints."""
    if points.shape != (6, 3) or not np.all(np.isfinite(points)):
        raise ValueError("All six corner correspondences must triangulate")
    x = float(points[:, 0].mean())
    wall_min, wall_max = points[:2, 1]
    door_min = float(points[[2, 4], 1].mean())
    door_max = float(points[[3, 5], 1].mean())
    floor = float(points[4:, 2].mean())
    lintel = float(points[2:4, 2].mean())
    top = float(points[:2, 2].mean())
    if not (wall_min < door_min < door_max < wall_max and floor < lintel < top and thickness > 0):
        raise ValueError("Corner ordering does not describe a rectangular opening")
    boxes = [
        CollisionBox("panel_low_y", (x, float(wall_min), floor), (x + thickness, door_min, top), "wall", "atlas"),
        CollisionBox("panel_high_y", (x, door_max, floor), (x + thickness, float(wall_max), top), "wall", "atlas"),
        CollisionBox("lintel", (x, door_min, lintel), (x + thickness, door_max, top), "lintel", "atlas"),
    ]
    return boxes, {"opening_width": door_max - door_min, "opening_height": lintel - floor,
                   "partition_width": float(wall_max - wall_min), "partition_height": top - floor,
                   "west_face_x": x, "thickness_authored": thickness}


def atlas_uv(box_index, face_index, s, t, box_count):
    return ((face_index * TILE + 0.5 + s * (TILE - 1)) / (6 * TILE),
            (box_index * TILE + 0.5 + t * (TILE - 1)) / (box_count * TILE))


def export_partition(boxes, output, rgb=None, camera=None):
    """Export the same solids as render meshes and static box colliders."""
    vertices, normals, faces, uv = [], [], [], []
    atlas = Image.new("RGB", (6 * TILE, len(boxes) * TILE))
    st = np.array([[0, 0], [1, 0], [1, 1], [0, 1]])
    s, t = np.meshgrid(*[np.linspace(0.02, 0.98, TILE)] * 2)
    for box_index, box in enumerate(boxes):
        lo, hi = np.asarray(box.min_pt), np.asarray(box.max_pt)
        for face_index, color in enumerate(AUTHORED_COLORS):
            axis, side = divmod(face_index, 2)
            a, b = (axis + 1) % 3, (axis + 2) % 3
            points = np.tile(lo, (4, 1))
            points[:, axis] = (lo, hi)[side][axis]
            points[:, a] += st[:, 0] * (hi[a] - lo[a])
            points[:, b] += st[:, 1] * (hi[b] - lo[b])
            normal = np.eye(3)[axis] * (2 * side - 1)
            indices = np.array([[0, 1, 2], [0, 2, 3]])
            faces.extend((indices if side else indices[:, ::-1]) + len(vertices))
            vertices.extend(points)
            normals.extend([normal] * 4)
            uv.extend(atlas_uv(box_index, face_index, u, v, len(boxes)) for u, v in st)
            tile = Image.new("RGB", (TILE, TILE), color)
            if face_index == 0 and rgb is not None:
                world = points[0] + s[..., None] * (points[1] - points[0]) + t[..., None] * (points[3] - points[0])
                q = world @ camera.P[:, :3].T + camera.P[:, 3]
                pixel = np.rint(q[..., :2] / q[..., 2:]).astype(int)
                if np.any(pixel < 0) or np.any(pixel >= rgb.shape[1::-1]) or np.any(q[..., 2] <= 0):
                    raise ValueError("Estimated west face projects outside the source view")
                tile = Image.fromarray(rgb[pixel[..., 1], pixel[..., 0]])
            atlas.paste(tile, (face_index * TILE, box_index * TILE))
    vertices, faces, normals = map(np.asarray, (vertices, faces, normals))
    mesh = ReconstructedMesh(vertices, faces, normals, normals[faces[:, 0]],
                             np.empty(0), np.empty(0), np.zeros(3), 0.0)
    output.mkdir(parents=True, exist_ok=True)
    atlas.save(output / "atlas.png")
    export_glb_and_collision(mesh, np.asarray(uv), atlas, GeneratedCollision(boxes, [], 0.0),
                             output / "partition.glb", output / "collision.json")
    return validate_glb(output / "partition.glb")


def reconstruct(bundle, output):
    data = read_observations(bundle / "observations.json")
    cameras, corners = [], []
    for name in ("left", "right"):
        with Image.open(bundle / f"{name}_calibration.png") as image:
            cameras.append(calibrate(np.asarray(image.convert("RGB")), data["targets"]))
        uv = np.asarray(data[name], dtype=float)
        if uv.shape != (6, 2) or not np.all(np.isfinite(uv)):
            raise ValueError("Each view requires six finite 2D corners")
        corners.append(uv)
    left, right = cameras
    points, errors = triangulate_two_view_points(left.K, left.R, left.t, right.K, right.R, right.t,
                                                *corners, max_reproj_px=2.0)
    boxes, dimensions = fit_partition(points, THICKNESS_M)
    with Image.open(bundle / "left.png") as image:
        export = export_partition(boxes, output, np.asarray(image.convert("RGB")), left)
    result = {
        "dimensions_m": dimensions,
        "triangulated_points_m": points.tolist(),
        "triangulation_reprojection_errors_px": errors.tolist(),
        "west_plane_residual_rmse_m": float(np.std(points[:, 0])),
        "cameras": {name: {"K": camera.K.tolist(), "R": camera.R.tolist(), "t": camera.t.tolist(),
                           "target_reprojection_rmse_px": camera.reprojection_rmse_px}
                    for name, camera in zip(("left", "right"), cameras)},
        "glb_validation": export,
    }
    (output / "estimate.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("observations", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    reconstruct(args.observations, args.output)
