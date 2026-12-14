"""Download the Apache-2.0 Unity PeopleSansPeople character and locomotion subset."""
from pathlib import Path
import hashlib
import json
import urllib.parse

from download_polyhaven import open_url, publish_bytes

REVISION = "0026dedf5fe7364db4f60a5c22a91d90e1c7b2f5"
TREE = f"https://api.github.com/repos/Unity-Technologies/PeopleSansPeople/git/trees/{REVISION}?recursive=1"
RAW = f"https://raw.githubusercontent.com/Unity-Technologies/PeopleSansPeople/{REVISION}/"
PREFIXES = (
    "peoplesanspeople_unity_env/Assets/People/",
    "peoplesanspeople_unity_env/Assets/Animations_all/",
)
ROOT = Path(__file__).resolve().parents[3] / "game/unity/BlackwoodHouse/Assets/ThirdParty/PeopleSansPeople"


def git_blob_sha1(payload):
    return hashlib.sha1(f"blob {len(payload)}\0".encode("ascii") + payload).hexdigest()


def main():
    ROOT.mkdir(parents=True, exist_ok=True)
    with open_url(TREE, 60) as response:
        tree = json.load(response)["tree"]
    selected = [item for item in tree if item["type"] == "blob" and item["path"].startswith(PREFIXES)]
    manifest = {"source": "https://github.com/Unity-Technologies/PeopleSansPeople", "revision": REVISION,
                "license": "Apache-2.0", "files": []}
    for item in selected:
        relative = item["path"].removeprefix("peoplesanspeople_unity_env/Assets/")
        url = RAW + urllib.parse.quote(item["path"], safe="/")
        with open_url(url, 120) as response:
            payload = response.read()
        actual = git_blob_sha1(payload)
        if actual != item["sha"]:
            raise RuntimeError(f"Git blob mismatch: {item['path']}")
        destination = ROOT / relative
        publish_bytes(payload, destination, hashlib.sha256(payload).hexdigest())
        manifest["files"].append({"path": relative, "git_sha1": actual, "sha256": hashlib.sha256(payload).hexdigest(), "bytes": len(payload)})
        print(relative, flush=True)
    with open_url(RAW + "LICENSE.md", 60) as response:
        license_payload = response.read()
    publish_bytes(license_payload, ROOT / "LICENSE.md", hashlib.sha256(license_payload).hexdigest())
    (ROOT / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"files": len(selected), "bytes": sum(item["bytes"] for item in manifest["files"])}))


if __name__ == "__main__":
    main()
