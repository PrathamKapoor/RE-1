"""Pin the exact packaged build and its source commit before any acceptance run."""

from __future__ import annotations

from dataclasses import asdict, dataclass
import hashlib
import re
import subprocess
from pathlib import Path
from typing import Optional

from .errors import IntegrityError

SHA256 = re.compile(r"^[0-9a-f]{64}$")
COMMIT = re.compile(r"^[0-9a-f]{40}$")


@dataclass(frozen=True)
class BuildProvenance:
    source_root: str
    package: str
    executable: str
    package_sha256: str
    executable_sha256: str
    source_commit: str

    def as_dict(self) -> dict:
        return asdict(self)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _git_head(root: Path) -> str:
    try:
        result = subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=str(root),
            capture_output=True, text=True, check=False,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise IntegrityError(f"source commit unavailable: {exc}") from exc
    commit = result.stdout.strip() if result.returncode == 0 else ""
    if not COMMIT.fullmatch(commit):
        raise IntegrityError("source commit could not be resolved to a 40-hex git HEAD")
    return commit


def verify_build(root: Path, package: Path, executable: Path, *,
                 source_root: Optional[Path] = None,
                 expected_package_sha256: Optional[str] = None,
                 expected_executable_sha256: Optional[str] = None,
                 expected_source_commit: Optional[str] = None) -> BuildProvenance:
    """Hash the exact artifacts and read git HEAD; never accept unknown build inputs."""
    root = Path(root).resolve()
    git_root = Path(source_root or root).resolve()
    package = Path(package).resolve()
    executable = Path(executable).resolve()
    for label, path in (("package", package), ("executable", executable)):
        if not path.is_file():
            raise IntegrityError(f"{label} does not exist: {path}")
    package_hash = sha256_file(package)
    executable_hash = sha256_file(executable)
    if not SHA256.fullmatch(package_hash) or not SHA256.fullmatch(executable_hash):
        raise IntegrityError("artifact sha256 could not be computed")
    commit = _git_head(git_root)
    expected = (
        ("package sha256", package_hash, expected_package_sha256),
        ("executable sha256", executable_hash, expected_executable_sha256),
        ("source commit", commit, expected_source_commit),
    )
    for label, actual, wanted in expected:
        if wanted is not None and actual != wanted:
            raise IntegrityError(f"{label} mismatch: expected {wanted}, got {actual}")
    return BuildProvenance(
        source_root=str(git_root), package=str(package), executable=str(executable),
        package_sha256=package_hash, executable_sha256=executable_hash,
        source_commit=commit,
    )
