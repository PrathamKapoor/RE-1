"""Capture RGB from the existing synthetic scene. Private camera specs stay here."""

import argparse
from dataclasses import replace
import json
from pathlib import Path
import shutil

import numpy as np
from PIL import Image

from reconstruction.renderer import render_single_view
from reconstruction.scene import CameraSpec, build_synthetic_scene


WIDTH, HEIGHT = 640, 480
OBSERVATIONS = Path(__file__).with_name("planar_observations.json")


def capture_scene():
    scene = build_synthetic_scene()
    cameras = [
        CameraSpec("left", (0.30, 1.95, 1.55), (3.0, 2.18, 1.56), 111.0, WIDTH, HEIGHT),
        CameraSpec("right", (0.42, 2.94, 1.63), (3.0, 2.73, 1.54), 109.0, WIDTH, HEIGHT),
        CameraSpec("held_out", (0.45, 1.35, 1.45), (3.0, 2.35, 1.60), 122.0, WIDTH, HEIGHT),
    ]
    return replace(scene, cameras=cameras)


def capture(output: Path):
    output.mkdir(parents=True, exist_ok=True)
    scene = capture_scene()
    targets = json.loads(OBSERVATIONS.read_text(encoding="utf-8"))["targets"]
    shutil.copyfile(OBSERVATIONS, output / "observations.json")
    columns, rows = np.meshgrid(np.arange(WIDTH), np.arange(HEIGHT))
    for index, camera in enumerate(scene.cameras[:2]):
        rgb, _, _, K, R, t = render_single_view(scene, index)
        Image.fromarray(rgb).save(output / f"{camera.id}.png")
        # An independent, removable surveyed target. Rasterise marker centres into
        # a separate exposure with the room removed and the rig locked in place.
        calibration = np.zeros_like(rgb)
        for target in targets:
            q = K @ (R @ target["xyz_m"] + t)
            u, v = q[:2] / q[2]
            disk = (columns - u) ** 2 + (rows - v) ** 2 <= 6 ** 2
            if not disk.any() or np.any(calibration[disk]):
                raise ValueError("Calibration target is outside the image or overlaps")
            calibration[disk] = target["rgb"]
        Image.fromarray(calibration).save(output / f"{camera.id}_calibration.png")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    capture(parser.parse_args().output)
