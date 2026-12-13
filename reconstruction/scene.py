"""Original synthetic indoor architectural scene with ground-truth geometry."""

from dataclasses import dataclass
import math
import numpy as np


@dataclass(frozen=True)
class CollisionBox:
    """Axis-aligned solid collision box in world Z-up coordinates."""

    id: str
    min_pt: tuple[float, float, float]
    max_pt: tuple[float, float, float]
    role: str
    material: str


@dataclass(frozen=True)
class ArchitecturalPlane:
    """Ground-truth architectural plane equation n . x + d = 0 with bounds."""

    id: str
    kind: str
    normal: tuple[float, float, float]
    d: float
    min_pt: tuple[float, float, float]
    max_pt: tuple[float, float, float]


@dataclass(frozen=True)
class StairStep:
    """Ground-truth stair tread metadata."""

    index: int
    box_id: str
    min_pt: tuple[float, float, float]
    max_pt: tuple[float, float, float]
    riser_height: float
    tread_depth: float


@dataclass(frozen=True)
class DoorOpening:
    """Ground-truth traversable doorway opening."""

    id: str
    min_pt: tuple[float, float, float]
    max_pt: tuple[float, float, float]

    @property
    def width(self) -> float:
        return self.max_pt[1] - self.min_pt[1]

    @property
    def height(self) -> float:
        return self.max_pt[2] - self.min_pt[2]

    @property
    def center(self) -> tuple[float, float, float]:
        return (
            0.5 * (self.min_pt[0] + self.max_pt[0]),
            0.5 * (self.min_pt[1] + self.max_pt[1]),
            0.5 * (self.min_pt[2] + self.max_pt[2]),
        )


@dataclass(frozen=True)
class CameraSpec:
    """Calibrated pinhole camera specification in OpenCV world-to-cam frame."""

    id: str
    eye: tuple[float, float, float]
    target: tuple[float, float, float]
    fov_x_deg: float
    width: int
    height: int

    def intrinsics(self, width: int | None = None, height: int | None = None) -> np.ndarray:
        w = self.width if width is None else width
        h = self.height if height is None else height
        fx = 0.5 * w / math.tan(math.radians(self.fov_x_deg) * 0.5)
        fy = fx
        cx = 0.5 * (w - 1.0)
        cy = 0.5 * (h - 1.0)
        return np.array([[fx, 0.0, cx], [0.0, fy, cy], [0.0, 0.0, 1.0]], dtype=np.float64)

    def extrinsics(self) -> tuple[np.ndarray, np.ndarray]:
        eye = np.asarray(self.eye, dtype=np.float64)
        target = np.asarray(self.target, dtype=np.float64)
        forward = target - eye
        forward = forward / np.linalg.norm(forward)
        world_up = np.array([0.0, 0.0, 1.0], dtype=np.float64)
        right = np.cross(forward, world_up)
        right = right / np.linalg.norm(right)
        down = np.cross(forward, right)
        down = down / np.linalg.norm(down)
        rot = np.stack([right, down, forward], axis=0)
        trans = -rot @ eye
        return rot, trans


@dataclass
class SyntheticScene:
    """Complete ground-truth synthetic indoor scene."""

    name: str
    room_bounds: tuple[tuple[float, float, float], tuple[float, float, float]]
    collision_boxes: list[CollisionBox]
    planes: list[ArchitecturalPlane]
    stairs: list[StairStep]
    door_openings: list[DoorOpening]
    cameras: list[CameraSpec]

    def sample_interior_surface_points(self, spacing: float = 0.12) -> tuple[np.ndarray, np.ndarray]:
        """Sample dense ground-truth interior surface points and outward normals."""
        pts: list[np.ndarray] = []
        nrms: list[np.ndarray] = []
        room_min, room_max = self.room_bounds
        eps = 1e-4

        for box in self.collision_boxes:
            bmin = np.asarray(box.min_pt, dtype=np.float64)
            bmax = np.asarray(box.max_pt, dtype=np.float64)
            faces = [
                (0, bmin[0], (-1.0, 0.0, 0.0), (1, 2)),
                (0, bmax[0], (1.0, 0.0, 0.0), (1, 2)),
                (1, bmin[1], (0.0, -1.0, 0.0), (0, 2)),
                (1, bmax[1], (0.0, 1.0, 0.0), (0, 2)),
                (2, bmin[2], (0.0, 0.0, -1.0), (0, 1)),
                (2, bmax[2], (0.0, 0.0, 1.0), (0, 1)),
            ]
            for axis, coord, nrm, (a1, a2) in faces:
                # Skip exterior faces outside the interior room volume.
                if coord < room_min[axis] - eps or coord > room_max[axis] + eps:
                    continue
                if abs(coord - room_min[axis]) < eps and nrm[axis] < 0:
                    continue
                if abs(coord - room_max[axis]) < eps and nrm[axis] > 0:
                    continue
                if box.role == "floor" and axis == 2 and nrm[2] < 0:
                    continue
                if box.role == "ceiling" and axis == 2 and nrm[2] > 0:
                    continue
                n1 = max(2, int(round((bmax[a1] - bmin[a1]) / spacing)) + 1)
                n2 = max(2, int(round((bmax[a2] - bmin[a2]) / spacing)) + 1)
                u = np.linspace(bmin[a1] + 0.02, bmax[a1] - 0.02, n1)
                v = np.linspace(bmin[a2] + 0.02, bmax[a2] - 0.02, n2)
                uu, vv = np.meshgrid(u, v, indexing="ij")
                grid = np.zeros((uu.size, 3), dtype=np.float64)
                grid[:, axis] = coord
                grid[:, a1] = uu.ravel()
                grid[:, a2] = vv.ravel()
                # Filter out points buried inside another solid box.
                visible = np.ones(grid.shape[0], dtype=bool)
                test_pt = grid + 1e-3 * np.asarray(nrm)
                for other in self.collision_boxes:
                    if other.id == box.id:
                        continue
                    omin = np.asarray(other.min_pt) - 1e-4
                    omax = np.asarray(other.max_pt) + 1e-4
                    inside = np.all((test_pt >= omin) & (test_pt <= omax), axis=1)
                    visible &= ~inside
                if np.any(visible):
                    pts.append(grid[visible])
                    nrms.append(np.repeat(np.asarray(nrm)[None, :], int(np.sum(visible)), axis=0))

        return np.vstack(pts), np.vstack(nrms)

    def to_gt_dict(self) -> dict:
        return {
            "name": self.name,
            "coordinate_system": "right_handed_z_up_meters",
            "room_bounds": {"min": list(self.room_bounds[0]), "max": list(self.room_bounds[1])},
            "planes": [
                {
                    "id": p.id,
                    "kind": p.kind,
                    "normal": list(p.normal),
                    "d": p.d,
                    "min_pt": list(p.min_pt),
                    "max_pt": list(p.max_pt),
                }
                for p in self.planes
            ],
            "stairs": [
                {
                    "index": s.index,
                    "box_id": s.box_id,
                    "min_pt": list(s.min_pt),
                    "max_pt": list(s.max_pt),
                    "riser_height": s.riser_height,
                    "tread_depth": s.tread_depth,
                }
                for s in self.stairs
            ],
            "door_openings": [
                {
                    "id": d.id,
                    "min_pt": list(d.min_pt),
                    "max_pt": list(d.max_pt),
                    "width": d.width,
                    "height": d.height,
                }
                for d in self.door_openings
            ],
            "collision_boxes": [
                {
                    "id": b.id,
                    "min_pt": list(b.min_pt),
                    "max_pt": list(b.max_pt),
                    "role": b.role,
                    "material": b.material,
                }
                for b in self.collision_boxes
            ],
            "cameras": [
                {
                    "id": c.id,
                    "eye": list(c.eye),
                    "target": list(c.target),
                    "fov_x_deg": c.fov_x_deg,
                    "width": c.width,
                    "height": c.height,
                }
                for c in self.cameras
            ],
        }


def build_synthetic_scene(width: int = 320, height: int = 240) -> SyntheticScene:
    """Create the deterministic original two-zone indoor scene with stairs and door."""
    boxes = [
        CollisionBox("floor", (-0.2, -0.2, -0.2), (6.2, 5.2, 0.0), "floor", "tile"),
        CollisionBox("ceiling", (-0.2, -0.2, 3.2), (6.2, 5.2, 3.4), "ceiling", "plaster"),
        CollisionBox("wall_west", (-0.2, 0.0, 0.0), (0.0, 5.0, 3.2), "wall", "wall"),
        CollisionBox("wall_east", (6.0, 0.0, 0.0), (6.2, 5.0, 3.2), "wall", "wall"),
        CollisionBox("wall_south", (0.0, -0.2, 0.0), (6.0, 0.0, 3.2), "wall", "wall"),
        CollisionBox("wall_north", (0.0, 5.0, 0.0), (6.0, 5.2, 3.2), "wall", "wall"),
        CollisionBox("partition_south", (2.9, 0.0, 0.0), (3.1, 1.9, 3.2), "wall", "partition"),
        CollisionBox("partition_north", (2.9, 2.9, 0.0), (3.1, 5.0, 3.2), "wall", "partition"),
        CollisionBox("partition_lintel", (2.9, 1.9, 2.1), (3.1, 2.9, 3.2), "lintel", "partition"),
        CollisionBox("west_plinth", (1.0, 3.4, 0.0), (1.5, 3.9, 1.3), "obstacle", "slate"),
    ]

    stairs: list[StairStep] = []
    riser = 0.20
    tread = 0.36
    y0 = 1.00
    for idx in range(5):
        ymin = round(y0 + idx * tread, 4)
        ymax = round(ymin + tread, 4)
        zmax = round((idx + 1) * riser, 4)
        box_id = f"stair_step_{idx + 1}"
        boxes.append(CollisionBox(box_id, (4.2, ymin, 0.0), (5.6, ymax, zmax), "stair", "wood"))
        stairs.append(
            StairStep(
                index=idx + 1,
                box_id=box_id,
                min_pt=(4.2, ymin, 0.0),
                max_pt=(5.6, ymax, zmax),
                riser_height=riser,
                tread_depth=tread,
            )
        )

    boxes.append(CollisionBox("landing", (4.2, 2.80, 0.0), (5.8, 4.40, 1.00), "landing", "wood"))

    planes = [
        ArchitecturalPlane("plane_floor", "floor", (0.0, 0.0, 1.0), 0.0, (0.0, 0.0, 0.0), (6.0, 5.0, 0.0)),
        ArchitecturalPlane("plane_ceiling", "ceiling", (0.0, 0.0, -1.0), 3.2, (0.0, 0.0, 3.2), (6.0, 5.0, 3.2)),
        ArchitecturalPlane("plane_wall_west", "wall", (1.0, 0.0, 0.0), 0.0, (0.0, 0.0, 0.0), (0.0, 5.0, 3.2)),
        ArchitecturalPlane("plane_wall_east", "wall", (-1.0, 0.0, 0.0), 6.0, (6.0, 0.0, 0.0), (6.0, 5.0, 3.2)),
        ArchitecturalPlane("plane_wall_south", "wall", (0.0, 1.0, 0.0), 0.0, (0.0, 0.0, 0.0), (6.0, 0.0, 3.2)),
        ArchitecturalPlane("plane_wall_north", "wall", (0.0, -1.0, 0.0), 5.0, (0.0, 5.0, 0.0), (6.0, 5.0, 3.2)),
        ArchitecturalPlane("plane_partition_west", "wall", (-1.0, 0.0, 0.0), 2.9, (2.9, 0.0, 0.0), (2.9, 5.0, 3.2)),
        ArchitecturalPlane("plane_partition_east", "wall", (1.0, 0.0, 0.0), -3.1, (3.1, 0.0, 0.0), (3.1, 5.0, 3.2)),
        ArchitecturalPlane("plane_landing_top", "landing", (0.0, 0.0, 1.0), -1.0, (4.2, 2.8, 1.0), (5.8, 4.4, 1.0)),
    ]

    doors = [DoorOpening("door_main", (2.9, 1.9, 0.0), (3.1, 2.9, 2.1))]

    cameras = [
        CameraSpec("cam_0_west_door", (0.6, 1.1, 1.55), (3.2, 2.4, 1.35), 86.0, width, height),
        CameraSpec("cam_1_west_diag", (0.7, 4.2, 1.75), (3.0, 2.2, 1.25), 86.0, width, height),
        CameraSpec("cam_2_west_cross", (2.4, 0.6, 1.45), (1.0, 3.7, 1.30), 86.0, width, height),
        CameraSpec("cam_3_east_stairs", (3.4, 0.5, 1.65), (4.9, 2.6, 1.00), 86.0, width, height),
        CameraSpec("cam_4_east_diag", (3.5, 4.5, 1.85), (4.8, 1.8, 0.90), 86.0, width, height),
        CameraSpec("cam_5_door_lookback", (5.5, 0.7, 1.50), (2.7, 2.4, 1.35), 86.0, width, height),
        # Complement the eye-level sweep with views of the landing, ceilings, and east clearance.
        CameraSpec("cam_6_landing_reverse", (5.86, 4.61, 2.52), (4.33, 3.04, 1.12), 86.0, width, height),
        CameraSpec("cam_7_east_ceiling", (3.60, 0.60, 1.45), (5.00, 2.65, 2.95), 86.0, width, height),
        CameraSpec("cam_8_west_ceiling", (2.40, 4.55, 1.45), (0.65, 2.10, 2.85), 86.0, width, height),
        CameraSpec("cam_9_landing_clearance", (5.91, 4.76, 1.85), (5.61, 2.85, 0.65), 86.0, width, height),
    ]

    return SyntheticScene(
        name="synthetic_indoor_stair_door_v1",
        room_bounds=((0.0, 0.0, 0.0), (6.0, 5.0, 3.2)),
        collision_boxes=boxes,
        planes=planes,
        stairs=stairs,
        door_openings=doors,
        cameras=cameras,
    )
