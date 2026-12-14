import hashlib
import json
from pathlib import Path
import tempfile
import unittest

import download_polyhaven as subject


class DownloadSelectionTests(unittest.TestCase):
    def test_model_selects_fbx_and_embedded_texture_dependencies(self):
        data = {
            "fbx": {"2k": {"fbx": {"url": "https://example/model.fbx", "md5": "abc", "include": {
                "textures/diff.jpg": {"url": "https://example/diff.jpg", "md5": "def"},
                "textures/nor.exr": {"url": "https://example/nor.exr", "md5": "ghi"},
            }}}},
            "Diffuse": {"2k": {"jpg": {"url": "https://example/wrong.jpg"}}},
        }
        entries = subject.model_downloads("dining_table", data)
        self.assertEqual(entries, [
            ("dining_table.fbx", "https://example/model.fbx", "abc"),
            ("textures/diff.jpg", "https://example/diff.jpg", "def"),
            ("textures/nor.exr", "https://example/nor.exr", "ghi"),
        ])

    def test_texture_selects_pbr_maps_at_2k(self):
        data = {name: {"2k": {fmt: {"url": f"https://example/{name}.{fmt}", "md5": name}}}
                for name, fmt in (("Diffuse", "jpg"), ("nor_gl", "jpg"),
                                  ("Rough", "jpg"), ("AO", "jpg"), ("Displacement", "png"))}
        entries = subject.texture_downloads("decrepit_wallpaper", data)
        self.assertEqual([entry[0] for entry in entries],
                         ["diffuse.jpg", "normal_gl.jpg", "roughness.jpg", "ao.jpg", "displacement.png"])

    def test_texture_accepts_colour_variant_and_omits_unavailable_displacement(self):
        data = {name: {"2k": {fmt: {"url": f"https://example/{name}.{fmt}", "md5": name}}}
                for name, fmt in (("col_1", "jpg"), ("nor_gl", "jpg"), ("Rough", "jpg"), ("AO", "jpg"))}
        entries = subject.texture_downloads("fabric_pattern_07", data)
        self.assertEqual([entry[0] for entry in entries],
                         ["diffuse.jpg", "normal_gl.jpg", "roughness.jpg", "ao.jpg"])

    def test_hash_mismatch_never_publishes_partial_file(self):
        with tempfile.TemporaryDirectory() as name:
            destination = Path(name) / "asset.fbx"
            with self.assertRaises(subject.IntegrityError):
                subject.publish_bytes(b"bad", destination, "wrong")
            self.assertFalse(destination.exists())
            self.assertFalse(list(destination.parent.glob("*.part")))

    def test_valid_bytes_are_published_atomically(self):
        with tempfile.TemporaryDirectory() as name:
            destination = Path(name) / "asset.fbx"
            payload = b"valid"
            subject.publish_bytes(payload, destination, hashlib.sha256(payload).hexdigest())
            self.assertEqual(destination.read_bytes(), payload)

    def test_polyhaven_md5_is_verified_with_the_declared_algorithm(self):
        with tempfile.TemporaryDirectory() as name:
            destination = Path(name) / "asset.fbx"
            payload = b"valid"
            subject.publish_bytes(payload, destination, hashlib.md5(payload).hexdigest(), algorithm="md5")
            self.assertEqual(destination.read_bytes(), payload)


if __name__ == "__main__":
    unittest.main()
