"""Machine-readable report schema for the VISQA visual QA analyzer.

Schema: visual_qa.report, version 1.0.0. Every finding carries:
  category, check, pass, severity, measured, threshold, evidence, limitations
where ``evidence.source`` is one of ``pixels`` (derived from the color image),
``auxiliary_maps`` (depth/normals/object-id/UV renders), ``scene_metadata``
(declared scene geometry), ``camera_metadata`` (declared camera poses), or
``fused`` (a mix), or ``none`` (unmeasured). Auxiliary maps and declared metadata are never labelled as
image detections.
"""

from __future__ import annotations

import copy
import datetime
import json
import os
from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List, Optional

SCHEMA = "visual_qa.report"
VERSION = "1.0.0"

REQUIRED_FINDING_KEYS = [
    "category",
    "check",
    "pass",
    "severity",
    "measured",
    "threshold",
    "evidence",
    "limitations",
]

VALID_SOURCES = {"pixels", "auxiliary_maps", "scene_metadata",
                 "camera_metadata", "fused", "none"}

# Default severity used when a check fails, per category.
DEFAULT_FAILURE_SEVERITY = {
    "camera_obstruction": "high",
    "geometry_clipping": "high",
    "wall_alignment": "medium",
    "stair_alignment": "medium",
    "texture_distortion": "low",
    "incorrect_occlusion": "high",
    "animation_camera_consistency": "medium",
}

# Default thresholds (overridable via CLI --thresholds).
DEFAULT_THRESHOLDS = {
    "camera_obstruction": {
        "obstruction_depth_m": 0.6,
        "max_near_fraction": 0.02,
    },
    "geometry_clipping": {
        "near_plane_margin_m": 0.001,
        "max_clipped_fraction": 0.001,
        "floor_penetration_tolerance_m": 0.02,
    },
    "wall_alignment": {
        "max_vertical_deviation": 0.097,  # |n·up|, sin(5deg) + 8-bit normal quantisation margin
        "max_grid_deviation_deg": 8.0,
    },
    "stair_alignment": {
        "max_rise_deviation_m": 0.04,
    },
    "texture_distortion": {
        "max_uv_stretch": 2.5,
    },
    "incorrect_occlusion": {
        "max_violation_fraction": 0.005,
        "depth_match_tolerance_mm": 2,
    },
    "material_color_consistency": {
        "color_match_tolerance": 40,
        "max_violation_fraction": 0.005,
    },
    "animation_camera_consistency": {
        "max_position_delta_m": 0.5,
        "max_look_angle_delta_deg": 15.0,
        "max_roll_delta_deg": 15.0,
        "max_fov_delta_deg": 2.0,
    },
}


@dataclass
class Finding:
    category: str
    check: str
    pass_: bool
    severity: str
    measured: Dict[str, Any]
    threshold: Dict[str, Any]
    evidence: Dict[str, Any]
    limitations: str

    def to_dict(self) -> Dict[str, Any]:
        d = {
            "category": self.category,
            "check": self.check,
            "pass": self.pass_,
            "severity": self.severity,
            "measured": self.measured,
            "threshold": self.threshold,
            "evidence": self.evidence,
            "limitations": self.limitations,
        }
        return d


@dataclass
class Report:
    schema: str = SCHEMA
    version: str = VERSION
    generated_at: str = ""
    inputs: List[Dict[str, Any]] = field(default_factory=list)
    thresholds_used: Dict[str, Any] = field(default_factory=dict)
    findings: List[Finding] = field(default_factory=list)
    summary: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "schema": self.schema,
            "version": self.version,
            "generated_at": self.generated_at,
            "inputs": self.inputs,
            "thresholds_used": self.thresholds_used,
            "summary": self.summary,
            "findings": [f.to_dict() for f in self.findings],
        }

    def to_json(self, indent: int = 2) -> str:
        return json.dumps(self.to_dict(), indent=indent, allow_nan=False)

    def write(self, path: str) -> None:
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(self.to_json(indent=2))
            fh.write("\n")

    @staticmethod
    def write_report(path: str, report: "Report") -> None:
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(report.to_json(indent=2))
            fh.write("\n")


def new_report() -> Report:
    return Report(
        generated_at=datetime.datetime.now(datetime.timezone.utc)
        .isoformat(timespec="seconds")
        .replace("+00:00", "Z"),
    )


def finding(category: str, check: str, pass_: bool, measured: dict,
            threshold: dict, evidence: dict, limitations: str,
            severity: Optional[str] = None) -> Finding:
    if severity is None:
        severity = DEFAULT_FAILURE_SEVERITY.get(category, "medium") if not pass_ else "info"
    if evidence.get("source") not in VALID_SOURCES:
        raise ValueError(f"invalid evidence source: {evidence.get('source')}")
    return Finding(category=category, check=check, pass_=pass_, severity=severity,
                   measured=dict(measured), threshold=dict(threshold),
                   evidence=dict(evidence), limitations=limitations)


def summarise(report: Report) -> Dict[str, Any]:
    by_category: Dict[str, Dict[str, int]] = {}
    by_severity: Dict[str, int] = {}
    fail_count = 0
    for f in report.findings:
        cat = by_category.setdefault(f.category, {"pass": 0, "fail": 0})
        cat["fail" if not f.pass_ else "pass"] += 1
        by_severity[f.severity] = by_severity.get(f.severity, 0) + 1
        if not f.pass_:
            fail_count += 1
    return {
        "total_findings": len(report.findings),
        "failed_findings": fail_count,
        "pass": fail_count == 0,
        "by_category": by_category,
        "by_severity": by_severity,
    }
