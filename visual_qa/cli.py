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
from pathlib import Path
from typing import Dict, List, Optional, Union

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


def failed_findings(report: Union[Report, dict]) -> Optional[List[dict]]:
    """Return failed findings, or None when the report itself is untrustworthy.

    The self-reported ``summary`` is never used to accept a report: a forged
    ``summary.pass`` with failing findings still yields a failure. A summary
    that claims failures while no findings are present fails closed too.
    """
    data = report.to_dict() if isinstance(report, Report) else report
    if not isinstance(data, dict):
        return None
    findings = data.get("findings")
    if not isinstance(findings, list) or not findings:
        return None
    failed: List[dict] = []
    for finding in findings:
        if not isinstance(finding, dict) or type(finding.get("pass")) is not bool:
            return None
        if finding["pass"] is False:
            failed.append(finding)
    summary = data.get("summary", {})
    if not isinstance(summary, dict):
        return None
    if not failed:
        verdict = summary.get("pass", True)
        claimed = summary.get("failed_findings", 0)
        total = summary.get("total_findings", len(findings))
        if (verdict is not True or type(claimed) is not int or claimed != 0
                or type(total) is not int or total != len(findings)):
            return None
    return failed


def strict_exit_code(report: Union[Report, dict]) -> int:
    """0 = accept, 1 = failed findings, 2 = malformed/unreadable report."""
    failed = failed_findings(report)
    if failed is None:
        return 2
    if failed:
        print(f"strict acceptance failed: {len(failed)} failed finding(s)", file=sys.stderr)
        for finding in failed:
            print(f"  {finding.get('category', '?')}/{finding.get('check', '?')} "
                  f"[{finding.get('severity', '?')}]", file=sys.stderr)
        return 1
    return 0


def check_report(path: str) -> int:
    """Strict wrapper for an already-generated report; never edits the report."""
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        print(f"error: cannot read report {path}: {exc}", file=sys.stderr)
        return 2
    return strict_exit_code(data)


def main(argv: List[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="VISQA measurable screenshot-based visual QA analyzer")
    parser.add_argument("--input", action="append", default=[],
                        help="screenshot/color image (repeatable)")
    parser.add_argument("--meta", action="append", default=[],
                        help="sidecar metadata JSON for the preceding --input (repeatable)")
    parser.add_argument("--out", default=None, help="write JSON report to this path")
    parser.add_argument("--thresholds", default=None,
                        help="JSON thresholds object or path to a thresholds JSON file")
    parser.add_argument("--strict", action="store_true",
                        help="exit nonzero when any finding fails; report generation is unchanged")
    parser.add_argument("--check-report", default=None, metavar="PATH",
                        help="strict wrapper: check an existing JSON report without analysis")
    args = parser.parse_args(argv)
    if args.check_report:
        return check_report(args.check_report)
    if not args.input:
        parser.error("--input is required unless --check-report is given")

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
    if args.strict:
        return strict_exit_code(report)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
