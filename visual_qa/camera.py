"""Pinhole camera model shared by the synthetic renderer and the detectors.

Both sides use identical math so depth maps, normals and world-space
reconstruction produced by the renderer can be consumed by the detectors
without any calibration guesswork.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Tuple


def _normalize(v: Tuple[float, float, float]) -> Tuple[float, float, float]:
    x, y, z = v
    n = math.sqrt(x * x + y * y + z * z)
    if n == 0.0:
        raise ValueError("cannot normalize zero vector")
    return (x / n, y / n, z / n)


def _cross(a: Tuple[float, float, float], b: Tuple[float, float, float]
           ) -> Tuple[float, float, float]:
    ax, ay, az = a
    bx, by, bz = b
    return (ay * bz - az * by, az * bx - ax * bz, ax * by - ay * bx)


def _dot(a: Tuple[float, float, float], b: Tuple[float, float, float]) -> float:
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _sub(a, b):
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def _add(a, b):
    return (a[0] + b[0], a[1] + b[1], a[2] + b[2])


def _scale(v, s):
    return (v[0] * s, v[1] * s, v[2] * s)


@dataclass
class Camera:
    """Pinhole camera.

    Coordinates are world-space. The camera looks along its local -Z direction:
    the viewing direction is ``normalize(target - position)`` and the image
    plane sits at distance 1 in front of the camera along that direction.
    """

    position: Tuple[float, float, float]
    target: Tuple[float, float, float]
    world_up: Tuple[float, float, float]
    fov_y_deg: float
    near: float
    far: float
    width: int
    height: int

    def __post_init__(self) -> None:
        forward = _normalize(_sub(self.target, self.position))
        world_up = _normalize(self.world_up)
        right = _normalize(_cross(forward, world_up))
        cam_up = _cross(right, forward)
        self._forward = forward
        self._right = right
        self._up = cam_up
        self._tan_fov = math.tan(math.radians(self.fov_y_deg) / 2.0)
        self._aspect = self.width / self.height

    @property
    def forward(self) -> Tuple[float, float, float]:
        return self._forward

    @property
    def right(self) -> Tuple[float, float, float]:
        return self._right

    @property
    def up(self) -> Tuple[float, float, float]:
        return self._up

    @property
    def aspect(self) -> float:
        return self._aspect

    @property
    def tan_fov(self) -> float:
        return self._tan_fov

    def as_dict(self) -> dict:
        return {
            "position": list(self.position),
            "target": list(self.target),
            "up": list(self.world_up),
            "fov_y_deg": self.fov_y_deg,
            "near": self.near,
            "far": self.far,
            "width": self.width,
            "height": self.height,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "Camera":
        return cls(
            position=tuple(data["position"]),
            target=tuple(data["target"]),
            world_up=tuple(data.get("up", data.get("world_up", [0.0, 1.0, 0.0]))),
            fov_y_deg=float(data["fov_y_deg"]),
            near=float(data["near"]),
            far=float(data["far"]),
            width=int(data["width"]),
            height=int(data["height"]),
        )

    def ray_direction(self, px: float, py: float) -> Tuple[float, float, float]:
        """Normalized world-space ray direction through normalized image coords.

        ``px, py`` are in [-1, 1] with py positive upward in the image.
        """
        ndc_x = px * self._aspect * self._tan_fov
        ndc_y = py * self._tan_fov
        dir_xyz = _add(
            _add(_scale(self._forward, 1.0), _scale(self._right, ndc_x)),
            _scale(self._up, ndc_y),
        )
        return _normalize(dir_xyz)

    def pixel_ray_direction(self, x: int, y: int) -> Tuple[float, float, float]:
        px = 2.0 * (x + 0.5) / self.width - 1.0
        py = 1.0 - 2.0 * (y + 0.5) / self.height
        return self.ray_direction(px, py)

    def project(self, point: Tuple[float, float, float]) -> Tuple[float, float, float]:
        """Project a world point to (px, py, depth) in camera space.

        depth is the signed distance along the forward axis (positive in front
        of the camera). px/py are normalized image coordinates.
        """
        rel = _sub(point, self.position)
        depth = _dot(rel, self._forward)
        rx = _dot(rel, self._right)
        ry = _dot(rel, self._up)
        if depth == 0.0:
            return (0.0, 0.0, 0.0)
        px = rx / (depth * self._aspect * self._tan_fov)
        py = ry / (depth * self._tan_fov)
        return (px, py, depth)
