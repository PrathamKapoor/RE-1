import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parent
EDITOR = Path("C:/Pratham/RE-1/agent-bootstrap/state/engines/godot-4.6.3/editor/Godot_v4.6.3-stable_windows_arm64_console.exe")
EVIDENCE = ROOT / "runs" / "B-CHAR-001"
RESULT = {"task_id": "B-CHAR-001", "tests": {}, "errors": []}


def run(name, argv, cwd=ROOT, timeout=240):
    started = time.monotonic()
    log = EVIDENCE / f"{name}.log"
    with log.open("w", encoding="utf-8") as handle:
        process = subprocess.run(argv, cwd=cwd, stdout=handle, stderr=subprocess.STDOUT, timeout=timeout)
    seconds = round(time.monotonic() - started, 3)
    RESULT["tests"][name] = {"exit_code": process.returncode, "seconds": seconds, "log": str(log.relative_to(ROOT))}
    print(f"{name} exit {process.returncode} ({log})")
    text = log.read_text(encoding="utf-8", errors="replace")
    if process.returncode or "SCRIPT ERROR:" in text or "ERROR:" in text:
        RESULT["errors"].append(f"{name} failed; inspect {log}")


def main():
    if EVIDENCE.exists():
        shutil.rmtree(EVIDENCE)
    EVIDENCE.mkdir(parents=True, exist_ok=True)
    run("import", [str(EDITOR), "--headless", "--path", "game/godot", "--import"], timeout=120)
    run("controller", [str(EDITOR), "--headless", "--path", "game/godot", "--script", "res://checks/character_controller.gd", "--fixed-fps", "60", "--quit-after", "3600"])
    if "CHAR-001 controller failures: 0" not in (EVIDENCE / "controller.log").read_text(encoding="utf-8", errors="replace"):
        RESULT["errors"].append("controller completion marker missing")
    character_dir = EVIDENCE / "character"
    character_dir.mkdir(exist_ok=True)
    run("rendered", [str(EDITOR), "--path", "game/godot", "--resolution", "1280x720", "--script", "res://checks/character_render.gd", "--", "--evidence", str(character_dir)])
    report_path = character_dir / "character-render.json"
    if not report_path.is_file():
        RESULT["errors"].append("missing character-render.json")
    else:
        report = json.loads(report_path.read_text(encoding="utf-8"))
        if not report.get("checks") or not all(report["checks"].values()):
            RESULT["errors"].append("rendered character checks failed")
        expected = {f"0{index}-{name}.png" for index, name in enumerate(
            ["idle", "walk", "run", "aim", "fire", "hit", "death"], start=1)}
        if set(report.get("screenshots", [])) != expected:
            RESULT["errors"].append("rendered evidence must contain all seven character states")
        for filename in report.get("screenshots", []):
            image = character_dir / filename
            if not image.is_file() or image.stat().st_size < 10000:
                RESULT["errors"].append(f"missing or empty evidence image {filename}")
    run("package", ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", "game/godot/package.ps1"], timeout=240)
    package_dir = EVIDENCE / "package"
    package_dir.mkdir(exist_ok=True)
    pack = ROOT / "build" / "RelayAnnex" / "RelayAnnex.pck"
    if not pack.is_file():
        RESULT["errors"].append("packaged RelayAnnex.pck is missing")
    else:
        run("packaged-smoke", [str(EDITOR), "--main-pack", str(pack), "--log-file", str(EVIDENCE / "packaged-smoke.log"), "--", "--smoke", str(package_dir)], cwd=pack.parent)
    route_path = package_dir / "route.json"
    if not route_path.is_file():
        RESULT["errors"].append("packaged smoke route report is missing")
    else:
        route = json.loads(route_path.read_text(encoding="utf-8"))
        if route.get("failures") != [] or route.get("samples", 0) <= 0:
            RESULT["errors"].append("packaged smoke route failed or has no frame samples")
    if pack.is_file():
        RESULT["package"] = {"path": str(pack.relative_to(ROOT)), "sha256": hashlib.sha256(pack.read_bytes()).hexdigest()}
    RESULT["status"] = "failed" if RESULT["errors"] else "accepted"
    RESULT["result"] = {"task_id": "B-CHAR-001", "status": RESULT["status"], "tests": RESULT["tests"], "errors": RESULT["errors"]}
    (EVIDENCE / "acceptance.json").write_text(json.dumps(RESULT, indent=2), encoding="utf-8")
    print(EVIDENCE / "acceptance.json")
    return 1 if RESULT["errors"] else 0


if __name__ == "__main__":
    sys.exit(main())
