"""Directly model the doorway using a one-image architectural blockout."""

import argparse
from pathlib import Path

from reconstruction.planar_experiment import export_partition
from reconstruction.scene import CollisionBox


def build(output):
    # Nominal single-view takeoff in metres. See RESEARCH.md for the scale cue.
    # Dimensioned independently of the stereo output and evaluation files.
    boxes = [
        CollisionBox("panel_low_y", (2.80, 0.10, 0.0), (2.98, 1.93, 3.05), "wall", "atlas"),
        CollisionBox("panel_high_y", (2.80, 2.87, 0.0), (2.98, 4.80, 3.05), "wall", "atlas"),
        CollisionBox("lintel", (2.80, 1.93, 1.98), (2.98, 2.87, 3.05), "lintel", "atlas"),
    ]
    export_partition(boxes, output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    build(parser.parse_args().output)
