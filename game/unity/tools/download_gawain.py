"""Restore the pinned Gawain source package locally with Git LFS verification."""
from pathlib import Path
import shutil
import subprocess

ROOT = Path(__file__).resolve().parents[3]
REVISION = "15e3fe2c88fe5c5064ad753ee9d121060eab867a"
REPOSITORY = "https://github.com/Unity-Technologies/com.unity.demoteam.digital-human.sample.git"
CHECKOUT = ROOT / ".runtime" / "digital-human-sample"
DESTINATION = ROOT / "game/unity/BlackwoodHouse/Assets/ThirdParty/Gawain"


def run(*args, cwd=None):
    subprocess.run(list(args), cwd=cwd or ROOT, check=True)


def main():
    if not (CHECKOUT / ".git").exists():
        run("git", "clone", "--depth", "1", "--filter=blob:none", "--sparse", REPOSITORY, str(CHECKOUT))
    else:
        run("git", "fetch", "--depth", "1", "origin", REVISION, cwd=CHECKOUT)
        run("git", "checkout", REVISION, cwd=CHECKOUT)
    actual = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=CHECKOUT, text=True).strip()
    if actual != REVISION:
        raise RuntimeError(f"Gawain revision mismatch: {actual}")
    run("git", "sparse-checkout", "set", "--no-cone", "/Runtime/Gawain", "/LICENSE.md", cwd=CHECKOUT)
    run("git", "lfs", "pull", "--include=Runtime/Gawain/**", cwd=CHECKOUT)
    source = CHECKOUT / "Runtime/Gawain"
    DESTINATION.mkdir(parents=True, exist_ok=True)
    shutil.copytree(
        source,
        DESTINATION,
        dirs_exist_ok=True,
        ignore=shutil.ignore_patterns("AdditionalCode", "AdditionalData", "Snappers", "DiffusionProfiles", "Detail"),
    )
    notices = ROOT / "game/unity/BlackwoodHouse/ThirdPartyNotices"
    notices.mkdir(parents=True, exist_ok=True)
    shutil.copy2(CHECKOUT / "LICENSE.md", notices / "Gawain-LICENSE.md")
    files = [path for path in DESTINATION.rglob("*") if path.is_file()]
    print({"revision": actual, "files": len(files), "bytes": sum(path.stat().st_size for path in files)})


if __name__ == "__main__":
    main()
