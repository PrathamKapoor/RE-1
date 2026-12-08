"""A single inspected frame: decoded image plus registered auxiliary maps and
declared scene/camera metadata.

Color pixels are the photograph/screenshot under test. Depth, normals, object
ids and UV maps are auxiliary synthetic renders *about* the same view; they are
evidence, not image detections. Camera pose and scene geometry are declared
ground truth used only for metadata-derived validation.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from .camera import Camera
from .png import PNGImage, decode_png


@dataclass
class Frame:
    index: int
    image_path: str
    color: PNGImage
    depth: Optional[PNGImage] = None        # grayscale 16-bit, millimetres
    normals: Optional[PNGImage] = None      # RGB 8-bit, normal mapped to 0..255
    object_ids: Optional[PNGImage] = None   # grayscale 8-bit
    uv_u: Optional[PNGImage] = None         # grayscale 16-bit, 0..65535
    uv_v: Optional[PNGImage] = None         # grayscale 16-bit, 0..65535
    camera: Optional[Camera] = None         # declared camera pose
    scene: Dict[str, Any] = field(default_factory=dict)  # declared scene geometry
    materials: Dict[int, Dict[str, Any]] = field(default_factory=dict)  # id -> material
    sidecar_path: Optional[str] = None

    @property
    def width(self) -> int:
        return self.color.width

    @property
    def height(self) -> int:
        return self.color.height

    @classmethod
    def load(cls, index: int, image_path: str, sidecar_path: Optional[str] = None,
             directory: Optional[str] = None) -> "Frame":
        """Load registered inputs. The legacy directory argument is ignored."""
        with open(image_path, "rb") as fh:
            color = decode_png(fh.read())
        if color.color_type != 2:
            raise ValueError(f"color image {image_path} must be RGB")

        depth = normals = object_ids = uv_u = uv_v = None
        camera = None
        scene: Dict[str, Any] = {}
        materials: Dict[int, Dict[str, Any]] = {}
        if sidecar_path is None:
            candidate = cls._default_sidecar(image_path)
            if os.path.exists(candidate):
                sidecar_path = candidate

        def check_size(label: str, width: int, height: int) -> None:
            if (width, height) != color.size:
                raise ValueError(f"{label} is {width}x{height}; expected {color.width}x{color.height} to match color")

        if sidecar_path is not None:
            with open(sidecar_path, "r", encoding="utf-8") as fh:
                sidecar = json.load(fh)
            if "camera" in sidecar:
                data = sidecar["camera"]
                check_size("camera", int(data["width"]), int(data["height"]))
                camera = Camera.from_dict(data)
            scene = sidecar.get("scene", {})
            raw_materials = sidecar.get("materials")
            if raw_materials is None:
                raw_materials = scene.get("materials", {})
            if isinstance(raw_materials, list):
                materials = {int(m.get("id", m.get("mat_id", 0))): m for m in raw_materials}
            else:
                materials = {int(k): v for k, v in raw_materials.items()}

            def load_map(key: str) -> Optional[PNGImage]:
                rel = sidecar.get(key)
                if not rel:
                    return None
                path = os.path.join(os.path.dirname(sidecar_path), rel)
                with open(path, "rb") as fh:
                    image = decode_png(fh.read())
                check_size(f"{key} map {path}", image.width, image.height)
                return image

            depth = load_map("depth")
            normals = load_map("normals")
            object_ids = load_map("object_ids")
            uv_u = load_map("uv_u")
            uv_v = load_map("uv_v")

        return cls(index=index, image_path=image_path, color=color, depth=depth,
                   normals=normals, object_ids=object_ids, uv_u=uv_u, uv_v=uv_v,
                   camera=camera, scene=scene, materials=materials,
                   sidecar_path=sidecar_path)

    @staticmethod
    def _default_sidecar(image_path: str) -> str:
        base = os.path.splitext(image_path)[0]
        return base + "_meta.json"

    def summary_dict(self) -> Dict[str, Any]:
        return {
            "image": os.path.basename(self.image_path),
            "size": [self.width, self.height],
            "has_depth": self.depth is not None,
            "has_normals": self.normals is not None,
            "has_object_ids": self.object_ids is not None,
            "has_uv": self.uv_u is not None and self.uv_v is not None,
            "has_camera_metadata": self.camera is not None,
            "sidecar": os.path.basename(self.sidecar_path) if self.sidecar_path else None,
        }


def flat_grayscale(png: PNGImage) -> List[int]:
    if png.channels != 1:
        raise ValueError("expected a single-channel map")
    return list(png.pixels)


def flat_rgb(png: PNGImage) -> List[int]:
    if png.channels != 3:
        raise ValueError("expected an RGB map")
    return list(png.pixels)


def normal_vector(png: PNGImage, x: int, y: int) -> tuple:
    """Decode an 8-bit normal map pixel to a unit (x, y, z) normal."""
    rx, gy, bz = png.pixel(x, y)
    return ((rx / 127.5) - 1.0, (gy / 127.5) - 1.0, (bz / 127.5) - 1.0)
