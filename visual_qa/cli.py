"""Command-line interface for the VISQA visual QA analyzer.

Usage:

    python -m visual_qa.cli --input frame_a.png --meta frame_a_meta.json \
        --input frame_b.png --meta frame_b_meta.json \
        --thresholds thresholds.json --out report.json

Pure standard library: runs on Windows ARM64 with no third-party packages.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from typing import Dict, List

from .detectors import (ALL_CATEGORIES, DETECTOR_ORDER, detect_animation_consistency,
                        detect_camera_obstruction, detect_geometry_clipping,
                        detect_incorrect_occlusion, detect_stair_alignment,
                        detect_texture_distortion, detect_wall_alignment)
from .frame import Frame
from .report import DEFAULT_THRESHOLDS, Report, new_report, summarise


def _load_thresholds(raw: str) -> Dict[str, dict]:
    thresholds: Dict[str, dict] = {}
    if not raw:
        return thresholds
    if os.path.exists(raw):
        with open(raw, "r", encoding="utf-8") as fh:
            data = json.load(fh)
    else:
        data = json.loads(raw)
    for category, values in data.items():
        thresholds[category] = dict(values)
    return thresholds


def build_report(frames: List[Frame], thresholds: Dict[str, dict]) -> Report:
    report = new_report()
    for frame in frames:
        report.inputs.append(frame.summary_dict())

    detectors = {
        "camera_obstruction": detect_camera_obstruction,
        "geometry_clipping": detect_geometry_clipping,
        "wall_alignment": detect_wall_alignment,
        "stair_alignment": detect_stair_alignment,
        "texture_distortion": detect_texture_distortion,
        "incorrect_occlusion": detect_incorrect_occlusion,
    }
    for category in DETECTOR_ORDER:
        for frame in frames:
            report.findings.extend(detectors[category](frame, thresholds))

    report.findings.extend(detect_animation_consistency(frames, thresholds))

    report.thresholds_used = {c: dict(DEFAULT_THRESHOLDS.get(c, {}), **thresholds.get(c, {}))
                              for c in ALL_CATEGORIES}
    report.summary = summarise(report)
    return report


def main(argv: List[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="VISQA measurable screenshot-based visual QA analyzer")
    parser.add_argument("--input", action="append", required=True,
                        help="screenshot/color image (repeatable)")
    parser.add_argument("--meta", action="append", default=[],
                        help="sidecar metadata JSON for the preceding --input (repeatable)")
    parser.add_argument("--out", default=None, help="write JSON report to this path")
    parser.add_argument("--thresholds", default=None,
                        help="JSON thresholds object or path to a thresholds JSON file")
    args = parser.parse_args(argv)

    if len(args.meta) not in (0, len(args.input)):
        parser.error("--meta count must be 0 or match --input count")

    try:
        thresholds = _load_thresholds(args.thresholds or "")
    except (json.JSONDecodeError, OSError) as exc:
        print(f"error: invalid --thresholds: {exc}", file=sys.stderr)
        return 2

    frames: List[Frame] = []
    for index, image_path in enumerate(args.input):
        sidecar = args.meta[index] if args.meta else None
        try:
            frames.append(Frame.load(index, image_path, sidecar))
        except (OSError, ValueError) as exc:
            print(f"error: cannot load {image_path}: {exc}", file=sys.stderr)
            return 2

    try:
        report = build_report(frames, thresholds)
        output = report.to_json(indent=2)
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    if args.out:
        with open(args.out, "w", encoding="utf-8") as fh:
            fh.write(output)
            fh.write("\n")
    else:
        print(output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
