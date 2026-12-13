"""Build provenance must pin the exact package hash and source commit."""

from __future__ import annotations

import hashlib
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from game.acceptance.errors import IntegrityError
from game.acceptance.provenance import verify_build

ROOT = Path(__file__).resolve().parents[3]
COMMIT = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT,
                        capture_output=True, text=True, check=True).stdout.strip()


def make_files(tmp: Path, pack: bytes = b"pack", exe: bytes = b"exe") -> tuple[Path, Path]:
    (tmp / "build").mkdir(exist_ok=True)
    package = tmp / "build" / "Reconstruction.pck"
    executable = tmp / "build" / "Godot.exe"
    package.write_bytes(pack)
    executable.write_bytes(exe)
    return package, executable


class ProvenanceTests(unittest.TestCase):
    def test_records_exact_hashes_and_git_head(self):
        with tempfile.TemporaryDirectory() as name:
            tmp = Path(name)
            package, executable = make_files(tmp)
            provenance = verify_build(tmp, package, executable, source_root=ROOT)
            self.assertEqual(provenance.package_sha256, hashlib.sha256(b"pack").hexdigest())
            self.assertEqual(provenance.executable_sha256, hashlib.sha256(b"exe").hexdigest())
            self.assertEqual(provenance.source_commit, COMMIT)
            self.assertEqual(len(provenance.package_sha256), 64)
            self.assertEqual(len(provenance.source_commit), 40)

    def test_rejects_wrong_expected_package_hash(self):
        with tempfile.TemporaryDirectory() as name:
            tmp = Path(name)
            package, executable = make_files(tmp)
            with self.assertRaises(IntegrityError) as ctx:
                verify_build(tmp, package, executable, source_root=ROOT,
                             expected_package_sha256="0" * 64)
            self.assertIn("package sha256", str(ctx.exception).lower())

    def test_rejects_wrong_expected_source_commit(self):
        with tempfile.TemporaryDirectory() as name:
            tmp = Path(name)
            package, executable = make_files(tmp)
            with self.assertRaises(IntegrityError) as ctx:
                verify_build(tmp, package, executable, source_root=ROOT,
                             expected_source_commit="f" * 40)
            self.assertIn("source commit", str(ctx.exception).lower())

    def test_rejects_missing_package_and_non_git_source(self):
        with tempfile.TemporaryDirectory() as name:
            tmp = Path(name)
            package, executable = make_files(tmp)
            package.unlink()
            with self.assertRaises(IntegrityError):
                verify_build(tmp, package, executable, source_root=ROOT)
            package.write_bytes(b"pack")
            with patch("game.acceptance.provenance.subprocess.run", side_effect=OSError("no git")):
                with self.assertRaises(IntegrityError) as ctx:
                    verify_build(tmp, package, executable, source_root=ROOT)
            self.assertIn("source commit", str(ctx.exception).lower())

    def test_does_not_mutate_packaged_files(self):
        with tempfile.TemporaryDirectory() as name:
            tmp = Path(name)
            package, executable = make_files(tmp)
            before = [(p, hashlib.sha256(p.read_bytes()).hexdigest())
                      for p in (package, executable)]
            verify_build(tmp, package, executable, source_root=ROOT)
            after = [(p, hashlib.sha256(p.read_bytes()).hexdigest())
                     for p in (package, executable)]
            self.assertEqual(before, after)


if __name__ == "__main__":
    unittest.main()

