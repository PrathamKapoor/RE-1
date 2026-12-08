"""Host-side runner and provenance manifest for headless Blender automation."""

import json
from pathlib import Path
import shutil
import subprocess

from reconstruction.gltf_export import validate_glb


BLENDER_PROVENANCE = {
    "version": "4.5.17",
    "package": "blender-4.5.17-windows-arm64.zip",
    "source_url": "https://download.blender.org/release/Blender4.5/blender-4.5.17-windows-arm64.zip",
    "checksum_url": "https://download.blender.org/release/Blender4.5/blender-4.5.17.sha256",
    "sha256": "300c2e1e4fb5c2bb8eefcc843169690e2787bd9495b38589d780bc37b5de7b72",
    "license": "GPL-3.0-or-later (bundled third-party licenses in .runtime/blender-4.5.17-windows-arm64/license/licenses.json)",
    "local_path": ".runtime/blender-4.5.17-windows-arm64/blender.exe",
}


def find_blender_executable(repo_root: Path | None = None) -> Path | None:
    """Locate Blender in .runtime/ or on PATH without modifying system configuration."""
    root = Path(__file__).resolve().parents[1] if repo_root is None else Path(repo_root)
    runtime_bin = root / BLENDER_PROVENANCE["local_path"]
    if runtime_bin.exists():
        return runtime_bin
    on_path = shutil.which("blender")
    return Path(on_path) if on_path else None


def run_blender_automation(
    input_glb: Path,
    collision_json: Path,
    output_glb: Path,
    report_json: Path | None = None,
    blender_bin: Path | None = None,
) -> dict:
    """Run headless Blender automation; report exact blocker if binary is absent or blocked by OS."""
    exe = find_blender_executable() if blender_bin is None else Path(blender_bin)
    if exe is None or not exe.exists():
        return {
            "status": "blocked",
            "provenance": BLENDER_PROVENANCE,
            "executable": str(exe) if exe else None,
            "exit_code": None,
            "blocker": "Blender executable not found on PATH or in .runtime/blender-4.5.17-windows-arm64/",
        }

    script_path = Path(__file__).resolve().parent / "blender_automation.py"
    rep_path = Path(output_glb).with_suffix(".blender_report.json") if report_json is None else Path(report_json)
    cmd = [
        str(exe),
        "-b",
        "--python-exit-code",
        "1",
        "--python",
        str(script_path),
        "--",
        "--input-glb",
        str(Path(input_glb).resolve()),
        "--collision-json",
        str(Path(collision_json).resolve()),
        "--output-glb",
        str(Path(output_glb).resolve()),
        "--report-json",
        str(rep_path.resolve()),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if proc.returncode != 0:
        hex_code = hex(proc.returncode & 0xFFFFFFFF)
        detail = (proc.stderr or proc.stdout).strip()
        if (proc.returncode & 0xFFFFFFFF) == 0xC0E90002:
            blocker = (
                f"Blender process terminated with NTSTATUS {hex_code} "
                "(STATUS_SYSTEM_INTEGRITY_POLICY_VIOLATION / Windows Application Control policy "
                "blocking unsigned bundled DLLs in portable Blender)."
            )
        else:
            blocker = f"Blender exited with code {proc.returncode} ({hex_code}): {detail}"
        return {
            "status": "blocked",
            "provenance": BLENDER_PROVENANCE,
            "executable": str(exe),
            "exit_code": proc.returncode,
            "exit_code_hex": hex_code,
            "blocker": blocker,
        }

    if not Path(output_glb).exists():
        return {
            "status": "blocked",
            "provenance": BLENDER_PROVENANCE,
            "executable": str(exe),
            "exit_code": proc.returncode,
            "blocker": "Blender exited 0 but did not produce output GLB",
        }

    glb_validation = validate_glb(output_glb)
    blender_report = json.loads(rep_path.read_text(encoding="utf-8")) if rep_path.exists() else {}
    return {
        "status": "executed",
        "provenance": BLENDER_PROVENANCE,
        "executable": str(exe),
        "exit_code": 0,
        "blender_report": blender_report,
        "glb_validation": glb_validation,
        "blocker": None,
    }
