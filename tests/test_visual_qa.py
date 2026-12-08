"""Focused tests for the VISQA visual QA detectors.

Each test proves a detector catches its intended consumer-visible defect on the
defective synthetic fixture and does not fire on its clean control. Boundary
cases sit at (or just inside) the declared threshold.

Fixtures live under ``visual_qa/fixtures/`` and are originally synthesized (no
game assets are inspected or used).
"""

from __future__ import annotations

import json
import math
import struct
import subprocess
import sys
import tempfile
import unittest
import zlib
from dataclasses import replace
from pathlib import Path

from visual_qa.camera import Camera
from visual_qa.cli import build_report
from visual_qa.frame import Frame
from visual_qa.png import PNGImage, decode_png, encode_grayscale16, encode_rgb
from visual_qa.scene import Box, Material, Scene, _hit_box, render
from visual_qa.detectors import (
    detect_camera_obstruction,
    detect_geometry_clipping,
    detect_wall_alignment,
    detect_stair_alignment,
    detect_texture_distortion,
    detect_incorrect_occlusion,
    detect_animation_consistency,
)
from visual_qa.report import SCHEMA, VERSION, new_report, summarise

FIXTURES = Path(__file__).resolve().parents[1] / "visual_qa" / "fixtures"


def load(stem: str) -> Frame:
    return Frame.load(
        0,
        str(FIXTURES / f"{stem}_color.png"),
        str(FIXTURES / f"{stem}_meta.json"),
        directory=str(FIXTURES),
    )


def finding_by_check(findings, check: str):
    for f in findings:
        if f.check == check:
            return f
    raise AssertionError(f"no finding with check={check!r}; got {[f.check for f in findings]}")


class DetectorTests(unittest.TestCase):
    # --- camera obstruction ---------------------------------------------- #
    def test_camera_obstruction_clean_control_passes(self):
        f = load("obs_clean")
        r = finding_by_check(detect_camera_obstruction(f, {}), "near_foreground_coverage")
        self.assertTrue(r.pass_)
        self.assertEqual(r.evidence["source"], "auxiliary_maps")
        self.assertLessEqual(r.measured["near_pixel_fraction"], r.threshold["max_near_fraction"])

    def test_camera_obstruction_catches_defect(self):
        f = load("obs_defective")
        r = finding_by_check(detect_camera_obstruction(f, {}), "near_foreground_coverage")
        self.assertFalse(r.pass_)
        self.assertGreater(r.measured["near_pixel_fraction"], r.threshold["max_near_fraction"])

    def test_camera_obstruction_boundary_at_threshold_passes(self):
        f = load("obs_boundary")
        r = finding_by_check(detect_camera_obstruction(f, {}), "near_foreground_coverage")
        self.assertTrue(r.pass_)
        self.assertAlmostEqual(r.measured["near_pixel_fraction"],
                               r.threshold["max_near_fraction"], places=6)

    def test_camera_obstruction_without_depth_is_unmeasured(self):
        f = load("obs_clean")
        f.depth = None
        r = finding_by_check(detect_camera_obstruction(f, {}), "near_foreground_coverage")
        self.assertTrue(r.pass_)
        self.assertEqual(r.evidence["source"], "none")
        self.assertIsNone(r.measured["near_pixel_fraction"])
        self.assertIn("cannot be measured from color alone", r.limitations)

    # --- geometry clipping ---------------------------------------------- #
    def test_geometry_clipping_clean_control_passes(self):
        f = load("clip_clean")
        near = finding_by_check(detect_geometry_clipping(f, {}), "near_plane_clip")
        pen = finding_by_check(detect_geometry_clipping(f, {}), "floor_penetration")
        self.assertTrue(near.pass_)
        self.assertTrue(pen.pass_)

    def test_geometry_clipping_catches_near_plane_clip(self):
        f = load("clip_defective_near_clip")
        near = finding_by_check(detect_geometry_clipping(f, {}), "near_plane_clip")
        self.assertFalse(near.pass_)
        self.assertEqual(near.evidence["source"], "fused")

    def test_geometry_clipping_catches_floor_penetration(self):
        f = load("clip_defective_penetration")
        pen = finding_by_check(detect_geometry_clipping(f, {}), "floor_penetration")
        self.assertFalse(pen.pass_)
        self.assertEqual(pen.evidence["source"], "scene_metadata")
        self.assertGreater(pen.measured["floor_penetration_m"],
                           pen.threshold["floor_penetration_tolerance_m"])

    def test_geometry_clipping_boundary_penetration_passes(self):
        f = load("clip_boundary_penetration")
        pen = finding_by_check(detect_geometry_clipping(f, {}), "floor_penetration")
        self.assertTrue(pen.pass_)
        self.assertLessEqual(pen.measured["floor_penetration_m"],
                             pen.threshold["floor_penetration_tolerance_m"])

    # --- wall alignment -------------------------------------------------- #
    def test_wall_alignment_clean_control_passes(self):
        f = load("wall_clean")
        r = finding_by_check(detect_wall_alignment(f, {}), "wall_vertical_and_grid_aligned")
        self.assertTrue(r.pass_)
        self.assertEqual(r.evidence["source"], "fused")

    def test_wall_alignment_catches_tilted_wall(self):
        f = load("wall_defective")
        r = finding_by_check(detect_wall_alignment(f, {}), "wall_vertical_and_grid_aligned")
        self.assertFalse(r.pass_)
        self.assertGreater(r.measured["max_vertical_deviation"],
                           r.threshold["max_vertical_deviation"])

    def test_wall_alignment_boundary_passes(self):
        f = load("wall_boundary")
        r = finding_by_check(detect_wall_alignment(f, {}), "wall_vertical_and_grid_aligned")
        self.assertTrue(r.pass_)

    # --- stair alignment ------------------------------------------------- #
    def test_stair_alignment_clean_control_passes(self):
        f = load("stair_clean")
        r = finding_by_check(detect_stair_alignment(f, {}), "stair_rise_uniformity")
        self.assertTrue(r.pass_)

    def test_stair_alignment_catches_uneven_rises(self):
        f = load("stair_defective")
        r = finding_by_check(detect_stair_alignment(f, {}), "stair_rise_uniformity")
        self.assertFalse(r.pass_)
        self.assertGreater(r.measured["max_rise_deviation_m"],
                           r.threshold["max_rise_deviation_m"])

    def test_stair_alignment_boundary_passes(self):
        f = load("stair_boundary")
        r = finding_by_check(detect_stair_alignment(f, {}), "stair_rise_uniformity")
        self.assertTrue(r.pass_)

    # --- texture distortion --------------------------------------------- #
    def test_texture_distortion_clean_control_passes(self):
        f = load("tex_clean")
        r = finding_by_check(detect_texture_distortion(f, {}), "uv_stretch_and_shear")
        self.assertTrue(r.pass_)
        self.assertEqual(r.evidence["source"], "fused")

    def test_texture_distortion_catches_stretch(self):
        f = load("tex_defective")
        r = finding_by_check(detect_texture_distortion(f, {}), "uv_stretch_and_shear")
        self.assertFalse(r.pass_)
        self.assertGreater(r.measured["max_stretch"], r.threshold["max_uv_stretch"])

    def test_texture_distortion_boundary_passes(self):
        f = load("tex_boundary")
        r = finding_by_check(detect_texture_distortion(f, {}), "uv_stretch_and_shear")
        self.assertTrue(r.pass_)
        self.assertLessEqual(r.measured["max_stretch"], r.threshold["max_uv_stretch"])

    # --- incorrect occlusion -------------------------------------------- #
    def test_incorrect_occlusion_clean_control_passes(self):
        f = load("occ_clean")
        r = finding_by_check(detect_incorrect_occlusion(f, {}), "depth_vs_color_occlusion_order")
        self.assertTrue(r.pass_)
        self.assertEqual(r.evidence["source"], "fused")
        self.assertEqual(r.measured["tested_pixel_count"], 800)

    def test_incorrect_occlusion_catches_wrong_layering(self):
        f = load("occ_defective")
        r = finding_by_check(detect_incorrect_occlusion(f, {}), "depth_vs_color_occlusion_order")
        self.assertFalse(r.pass_)
        self.assertGreater(r.measured["violation_fraction"],
                           r.threshold["max_violation_fraction"])

    def test_incorrect_occlusion_boundary_passes(self):
        f = load("occ_boundary")
        r = finding_by_check(detect_incorrect_occlusion(f, {}), "depth_vs_color_occlusion_order")
        self.assertTrue(r.pass_)

    # --- animation / camera consistency --------------------------------- #
    def test_camera_consistency_clean_pair_passes(self):
        r = detect_animation_consistency([load("cons_clean_a"), load("cons_clean_b")], {})[0]
        self.assertTrue(r.pass_)
        self.assertEqual(r.evidence["source"], "fused")
        self.assertLessEqual(r.measured["position_delta_m"],
                             r.threshold["max_position_delta_m"])

    def test_camera_consistency_catches_large_motion(self):
        r = detect_animation_consistency([load("cons_def_a"), load("cons_def_b")], {})[0]
        self.assertFalse(r.pass_)
        self.assertGreater(r.measured["position_delta_m"],
                           r.threshold["max_position_delta_m"])

    # --- report schema --------------------------------------------------- #
    def test_report_has_schema_version_and_summary(self):
        f = load("obs_defective")
        findings = detect_camera_obstruction(f, {})
        from visual_qa.report import new_report
        report = new_report()
        report.findings.extend(findings)
        report.summary = summarise(report)
        d = report.to_dict()
        self.assertEqual(d["schema"], SCHEMA)
        self.assertEqual(d["version"], VERSION)
        self.assertIn("generated_at", d)
        self.assertIn("summary", d)
        self.assertIsInstance(d["findings"], list)
        for finding_dict in d["findings"]:
            for key in ("category", "check", "pass", "severity", "measured",
                        "threshold", "evidence", "limitations"):
                self.assertIn(key, finding_dict)
            self.assertIn("source", finding_dict["evidence"])


def sample_camera(width=3, height=3):
    return Camera((0, 0, 0), (0, 0, -1), (0, 1, 0), 90, 0.1, 50, width, height)


def sample_image(width, height, pixels, channels=1, bit_depth=16):
    return PNGImage(width, height, pixels, bit_depth, 2 if channels == 3 else 0, channels)


def strict_constant(value):
    raise ValueError(f"non-finite JSON constant: {value}")


class ReviewRegressions(unittest.TestCase):
    def test_filtered_png_reconstructs_bytes_modulo_256(self):
        def chunk(kind, payload):
            return (struct.pack(">I", len(payload)) + kind + payload
                    + struct.pack(">I", zlib.crc32(kind + payload)))

        for name, rows, expected in (
            ("Sub", [1, 10, 5], [10, 15]),
            ("Up", [0, 250, 10, 2, 10, 5], [250, 10, 4, 15]),
            ("Average", [0, 20, 10, 3, 20, 5], [20, 10, 30, 25]),
            ("Paeth", [0, 20, 10, 4, 10, 5], [20, 10, 30, 25]),
        ):
            with self.subTest(filter=name):
                png = (b"\x89PNG\r\n\x1a\n"
                       + chunk(b"IHDR", struct.pack(">IIBBBBB", 2, len(rows) // 3, 8, 0, 0, 0, 0))
                       + chunk(b"IDAT", zlib.compress(bytes(rows))) + chunk(b"IEND", b""))
                self.assertEqual(decode_png(png).pixels, expected)

    def occlusion_frame(self, depth=3500, object_id=2, rgb=(0, 0, 255)):
        return Frame(0, "overlap.png", sample_image(1, 1, list(rgb), 3, 8),
                     depth=sample_image(1, 1, [depth]), object_ids=sample_image(1, 1, [object_id]),
                     camera=sample_camera(1, 1), scene={"objects": [
                         {"id": 1, "kind": "box", "mat_id": 1, "center": [0, 0, -2], "size": [1, 1, 1]},
                         {"id": 2, "kind": "box", "mat_id": 2, "center": [0, 0, -4], "size": [2, 2, 1]},
                     ]}, materials={1: {"base_color": [255, 0, 0]}, 2: {"base_color": [0, 0, 255]}})

    def test_coherent_far_layer_violates_near_depth(self):
        result = finding_by_check(detect_incorrect_occlusion(self.occlusion_frame(), {}),
                                  "depth_vs_color_occlusion_order")
        self.assertFalse(result.pass_)
        self.assertEqual(result.measured["violation_pixel_count"], 1)

        # The same far ID and color without its registered depth provide no
        # coherent farther surface. A clear ray must also be a clean control.
        inconsistent = self.occlusion_frame(depth=1500)
        clear = self.occlusion_frame()
        clear.scene["objects"][0]["center"][0] = 3
        for frame in (inconsistent, clear):
            result = finding_by_check(detect_incorrect_occlusion(frame, {}),
                                      "depth_vs_color_occlusion_order")
            self.assertEqual(result.measured["tested_pixel_count"], 0)
            self.assertIsNone(result.measured["violation_pixel_count"])

    def test_wrong_material_color_is_separate_from_occlusion(self):
        frame = self.occlusion_frame(depth=1500, object_id=1)
        findings = detect_incorrect_occlusion(frame, {})
        self.assertEqual(finding_by_check(findings, "depth_vs_color_occlusion_order")
                         .measured["violation_pixel_count"], 0)
        mismatch = finding_by_check(findings, "material_color_mismatch")
        self.assertEqual(mismatch.category, "material_color_consistency")
        self.assertFalse(mismatch.pass_)
        self.assertEqual(mismatch.measured["violation_pixel_count"], 1)

    def test_material_threshold_override_is_independent(self):
        frame = self.occlusion_frame(rgb=(255, 0, 0))
        material = "material_color_consistency"
        occlusion = "incorrect_occlusion"
        relaxed_fraction = {"max_violation_fraction": 2.0}
        relaxed_color = {"color_match_tolerance": 400}
        for overrides, material_pass, occlusion_pass, mismatches in (
            ({material: relaxed_fraction}, True, False, 1),
            ({occlusion: relaxed_fraction}, False, True, 1),
            ({material: relaxed_color}, True, False, 0),
            ({occlusion: relaxed_color}, False, False, 1),
        ):
            with self.subTest(overrides=overrides):
                findings = detect_incorrect_occlusion(frame, overrides)
                mismatch = finding_by_check(findings, "material_color_mismatch")
                order = finding_by_check(findings, "depth_vs_color_occlusion_order")
                self.assertEqual(mismatch.pass_, material_pass, mismatch.to_dict())
                self.assertEqual(order.pass_, occlusion_pass, order.to_dict())
                self.assertEqual(mismatch.measured["violation_pixel_count"], mismatches)

    def test_material_thresholds_are_reported(self):
        frame = self.occlusion_frame(depth=1500, object_id=1)
        material = "material_color_consistency"
        for overrides, expected_fraction in (({}, 0.005),
                                            ({material: {"max_violation_fraction": 2.0}}, 2.0)):
            with self.subTest(overrides=overrides):
                report = build_report([frame], overrides)
                expected = {"max_violation_fraction": expected_fraction, "color_match_tolerance": 40}
                self.assertEqual(report.to_dict()["thresholds_used"].get(material), expected)
                self.assertEqual(finding_by_check(report.findings, "material_color_mismatch").threshold,
                                 expected)

    def test_explicit_missing_sidecar_is_cli_input_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            missing = Path(tmp) / "missing.json"
            result = run_cli(FIXTURES / "obs_clean_color.png", missing)
            self.assertEqual(result.returncode, 2, result.stdout)
            self.assertIn("missing.json", result.stderr)
            self.assertEqual(result.stdout, "")

    def test_camera_axes_and_pixel_rays_use_conventional_orientation(self):
        camera = sample_camera()
        self.assertEqual(camera.right, (1, 0, 0))
        self.assertEqual(camera.up, (0, 1, 0))
        self.assertEqual(camera.pixel_ray_direction(1, 1), (0, 0, -1))
        for actual, expected in zip(camera.pixel_ray_direction(2, 0), (2, 2, -3)):
            self.assertAlmostEqual(actual, expected / math.sqrt(17))

    def test_stairs_with_overlapping_depths_and_unequal_tread_areas(self):
        width, height = 21, 15
        camera = replace(sample_camera(width, height), position=(0, 4, 0), target=(0, 4, -1))
        depth, ids = [0] * (width * height), [0] * (width * height)
        for level, first_row, half_width in ((3, 8, 8), (2, 10, 5), (1, 12, 2)):
            for y in range(first_row, first_row + 2):
                for x in range(10 - half_width, 11 + half_width):
                    # Independent 90-degree pinhole ray (dx, dy, -1).
                    dx, dy = (2 * x + 1 - width) / height, (height - 2 * y - 1) / height
                    distance = (level - 4) / dy * math.sqrt(dx * dx + dy * dy + 1)
                    depth[y * width + x] = round(distance * 1000)
                    ids[y * width + x] = 4
        frame = Frame(0, "stairs.png", sample_image(width, height, [0] * (width * height * 3), 3, 8),
                      depth=sample_image(width, height, depth), object_ids=sample_image(width, height, ids),
                      camera=camera, scene={"stairs": [{"id": 4, "step_count": 3}]})
        result = detect_stair_alignment(frame, {})[0]
        self.assertEqual(result.measured["steps"], 3)
        self.assertEqual(len(result.measured["rises_m"]), 2)
        for rise in result.measured["rises_m"]:
            self.assertAlmostEqual(rise, 1, delta=0.001)
        self.assertTrue(result.pass_)

    def test_registered_input_dimensions_are_checked_at_load(self):
        with tempfile.TemporaryDirectory() as tmp:
            meta_path = Path(tmp) / "frame.json"
            tiny_map = Path(tmp) / "map.png"
            for key in ("depth", "normals", "object_ids", "uv_u", "uv_v", "camera"):
                with self.subTest(input=key):
                    tiny_map.write_bytes(encode_rgb([0, 0, 0], 1, 1) if key == "normals"
                                         else encode_grayscale16([1000], 1, 1))
                    meta = {key: sample_camera(1, 1).as_dict() if key == "camera" else tiny_map.name}
                    meta_path.write_text(json.dumps(meta), encoding="utf-8")
                    with self.assertRaisesRegex(ValueError, rf"{key}.*1x1.*160x120"):
                        Frame.load(0, str(FIXTURES / "obs_clean_color.png"), str(meta_path))

    def test_relative_auxiliary_paths_are_sidecar_relative(self):
        with tempfile.TemporaryDirectory() as tmp:
            shots, metadata = Path(tmp) / "shots", Path(tmp) / "metadata"
            shots.mkdir()
            metadata.mkdir()
            image = shots / "color.png"
            image.write_bytes(encode_rgb([0, 0, 0], 1, 1))
            (metadata / "depth.png").write_bytes(encode_grayscale16([300], 1, 1))
            meta = metadata / "frame.json"
            meta.write_text(json.dumps({"depth": "depth.png"}), encoding="utf-8")
            result = run_cli(image, meta)
            self.assertEqual(result.returncode, 0, result.stderr)
            frame = Frame.load(0, str(image), str(meta), directory=str(shots))
            self.assertEqual(frame.depth.pixels, [300])
            self.assertEqual(json.loads(result.stdout)["findings"][0]["measured"]["near_pixel_count"], 1)

    def test_texture_uses_top_level_materials(self):
        frame = load("tex_defective")
        frame.scene.pop("materials")
        result = detect_texture_distortion(frame, {})[0]
        self.assertFalse(result.pass_)
        self.assertGreater(result.measured["max_stretch"], 2.5)

    def test_clean_uv_derivatives_stay_on_the_same_surface(self):
        width, height = 8, 4
        frame = Frame(0, "uv.png", sample_image(width, height, [0] * (width * height * 3), 3, 8),
                      object_ids=sample_image(width, height, ([5] * 4 + [6] * 4) * height),
                      uv_u=sample_image(width, height, [1000, 2000, 3000, 4000,
                                                       23000, 24000, 25000, 26000] * height),
                      uv_v=sample_image(width, height, [y * 1000 for y in range(height) for _ in range(width)]),
                      scene={"objects": [{"id": 5, "mat_id": 5}, {"id": 6, "mat_id": 6}],
                             "materials": [{"id": i, "checkerboard": True} for i in (5, 6)]},
                      materials={i: {"checkerboard": True} for i in (5, 6)})
        result = detect_texture_distortion(frame, {})[0]
        self.assertTrue(result.pass_, result.measured)
        self.assertAlmostEqual(result.measured["max_stretch"], 1)
        self.assertGreaterEqual(result.measured["pixel_count"], 8)

    def same_object_uv_frame(self, u_line, *, vertical=False):
        width, height = (4, len(u_line)) if vertical else (len(u_line), 4)
        along, across = [], []
        for y in range(height):
            for x in range(width):
                a, b = (y, x) if vertical else (x, y)
                along.append(u_line[a])
                across.append(b * 1000)
        count = width * height
        return Frame(0, "uv.png", sample_image(width, height, [0] * (count * 3), 3, 8),
                     object_ids=sample_image(width, height, [5] * count),
                     normals=sample_image(width, height, [128, 128, 255] * count, 3, 8),
                     uv_u=sample_image(width, height, along),
                     uv_v=sample_image(width, height, across),
                     scene={"objects": [{"id": 5, "mat_id": 5}]},
                     materials={5: {"checkerboard": True}})

    def test_clean_same_object_uv_islands(self):
        for u_line, vertical in (
            ([1000, 2000, 3000, 4000, 23000, 24000, 25000, 26000], False),
            ([62000, 63000, 64000, 65000, 45000, 46000, 47000, 48000], True),
        ):
            with self.subTest(vertical=vertical):
                result = detect_texture_distortion(self.same_object_uv_frame(u_line, vertical=vertical), {})[0]
                self.assertTrue(result.pass_, result.measured)
                self.assertAlmostEqual(result.measured["max_stretch"], 1)
                self.assertEqual(result.measured["pixel_count"], 32)

    def test_same_object_uv_distortion_stays_measurable(self):
        for name, u_line, expected in (
            ("sustained", [1000, 5000, 9000, 13000, 17000, 21000, 25000, 29000], 4),
            ("wide stretch", [1000, 2000, 3000, 15000, 27000, 28000, 29000, 30000], 12),
            ("non-affine", [1000, 2000, 4000, 7000, 26000, 29000, 31000, 32000], 11),
            ("stretched island", [1000, 2000, 3000, 4000, 23000, 27000, 31000, 35000], 4),
        ):
            with self.subTest(distortion=name):
                result = detect_texture_distortion(self.same_object_uv_frame(u_line), {})[0]
                self.assertFalse(result.pass_, result.measured)
                self.assertGreaterEqual(result.measured["max_stretch"], expected - 1e-9)
                self.assertEqual(result.measured["pixel_count"], 32)

    def test_singular_uv_reports_strict_json(self):
        frame = load("tex_clean")
        frame.uv_v.pixels = [0] * (frame.width * frame.height)
        report = new_report()
        report.findings = detect_texture_distortion(frame, {})
        measured = json.loads(report.to_json(), parse_constant=strict_constant)["findings"][0]["measured"]
        self.assertFalse(report.findings[0].pass_)
        self.assertIsNone(measured["max_stretch"])
        self.assertEqual(measured["stretch_status"], "singular")
        self.assertGreater(measured["singular_pixel_count"], 0)

    def test_camera_consistency_detects_reversed_up(self):
        a = self.occlusion_frame()
        b = replace(a, camera=replace(a.camera, world_up=(0, -1, 0)))
        result = detect_animation_consistency([a, b], {})[0]
        self.assertFalse(result.pass_)
        self.assertEqual(result.measured["look_angle_delta_deg"], 0)
        self.assertAlmostEqual(result.measured["roll_delta_deg"], 180)

    def test_box_hits_entry_and_exit_faces(self):
        box = Box(7, 1, (0, 0, -3), (3, 3, 2))
        depth, normal, _ = _hit_box((0, 0, 0), (0, 0, -1), box)
        self.assertEqual((depth, normal), (2, (0, 0, 1)))
        depth, normal, _ = _hit_box((0, 0, -3), (0, 0, -1), box)
        self.assertEqual((depth, normal), (1, (0, 0, -1)))
        depth, normal, _ = _hit_box((0.9, 0, -3), (1, 0, -1), box)
        self.assertAlmostEqual(depth, 0.6)
        self.assertEqual(normal, (1, 0, 0))
        self.assertIsNone(_hit_box((2, 0, 0), (0, 0, -1), box))

    def test_rendered_box_has_expected_id_coverage(self):
        scene = Scene(sample_camera(5, 5), [Material(1)], boxes=[Box(7, 1, (0, 0, -3), (2, 2, 2))])
        pixels = render(scene)["object_id"]
        self.assertEqual(pixels[12], 7)
        self.assertEqual(pixels.count(7), 9)

    def test_provenance_names_inputs_that_produced_measurements(self):
        frame = load("obs_clean")
        for result, source in (
            (detect_camera_obstruction(frame, {})[0], "auxiliary_maps"),
            (detect_geometry_clipping(frame, {})[0], "fused"),
            (detect_geometry_clipping(load("clip_defective_penetration"), {})[1], "scene_metadata"),
            (detect_wall_alignment(frame, {})[0], "fused"),
            (detect_stair_alignment(load("stair_defective"), {})[0], "fused"),
            (detect_texture_distortion(load("tex_clean"), {})[0], "fused"),
            (detect_incorrect_occlusion(self.occlusion_frame(), {})[0], "fused"),
            (detect_animation_consistency([frame, frame], {})[0], "fused"),
            (detect_animation_consistency([frame, self.occlusion_frame()], {})[0], "camera_metadata"),
        ):
            with self.subTest(check=result.check, source=source):
                self.assertEqual(result.evidence["source"], source)
        frame.depth = None
        result = detect_camera_obstruction(frame, {})[0]
        self.assertEqual(result.evidence["source"], "none")
        self.assertIsNone(result.measured["near_pixel_fraction"])

    def test_color_diff_counts_pixels_once_across_rgb_channels(self):
        a = self.occlusion_frame(rgb=(0, 0, 0))
        b = replace(a, color=sample_image(1, 1, [255, 0, 0], 3, 8))
        self.assertEqual(detect_animation_consistency([a, b], {})[0].measured["color_diff_fraction"], 1)

    def test_stair_controls_measure_each_expected_rise(self):
        for stem, expected in (("stair_clean", (0.15, 0.15)),
                               ("stair_boundary", (0.15, 0.189)),
                               ("stair_defective", (0.15, 0.22))):
            with self.subTest(fixture=stem):
                measured = detect_stair_alignment(load(stem), {})[0].measured
                self.assertEqual(measured["steps"], 3)
                self.assertEqual(len(measured["rises_m"]), 2)
                for actual, want in zip(measured["rises_m"], expected):
                    self.assertTrue(math.isfinite(actual))
                    self.assertAlmostEqual(actual, want, delta=0.001)
                deviation = expected[1] - expected[0]
                self.assertAlmostEqual(measured["max_rise_deviation_m"], deviation, delta=0.001)

    def test_wall_boundary_measures_nonzero_vertical_and_grid_deviations(self):
        result = detect_wall_alignment(load("wall_boundary"), {})[0]
        # Independent expected values from the quantized normal for a wall
        # tilted 5.55 degrees vertically and 8 degrees off the grid.
        self.assertEqual(result.measured["wall_pixel_count"], 19200)
        self.assertAlmostEqual(result.measured["max_vertical_deviation"], 0.0901960784)
        self.assertAlmostEqual(result.measured["max_grid_deviation_deg"], 7.956, delta=0.04)
        self.assertTrue(result.pass_)

    def test_occlusion_boundary_has_real_below_threshold_violations(self):
        result = detect_incorrect_occlusion(load("occ_boundary"), {})[0]
        self.assertEqual(result.measured["violation_pixel_count"], 32)
        self.assertEqual(result.measured["violation_fraction"], 32 / 19200)
        self.assertEqual(result.measured["tested_pixel_count"], 800)
        self.assertTrue(result.pass_)


def run_cli(image, meta):
    return subprocess.run([sys.executable, "-m", "visual_qa.cli", "--input", str(image),
                           "--meta", str(meta)], capture_output=True, text=True, encoding="utf-8")


class CliTests(unittest.TestCase):
    def test_cli_emits_json_report(self):
        repo_root = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "cli_report.json"
            result = subprocess.run(
                [sys.executable, "-m", "visual_qa.cli",
                 "--input", str(FIXTURES / "obs_defective_color.png"),
                 "--meta", str(FIXTURES / "obs_defective_meta.json"),
                 "--out", str(out)],
                capture_output=True, text=True, encoding="utf-8", cwd=str(repo_root),
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            data = json.loads(out.read_text(encoding="utf-8"), parse_constant=strict_constant)
        self.assertEqual(data["schema"], SCHEMA)
        self.assertEqual(data["version"], VERSION)
        self.assertEqual(data["summary"]["failed_findings"], 1)
        self.assertEqual(data["summary"]["pass"], False)


if __name__ == "__main__":
    unittest.main()
