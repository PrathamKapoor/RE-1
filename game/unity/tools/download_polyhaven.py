"""Download selected Poly Haven CC0 assets with integrity metadata."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import urllib.request

API = "https://api.polyhaven.com"
LICENSE_URL = "https://polyhaven.com/license"
MODELS = (
    "dining_table", "dining_chair_02", "large_castle_door",
    "vintage_grandfather_clock_01", "brass_candleholders", "gothic_statue",
    "gothic_coffee_table", "lantern_chandelier_01", "vintage_cabinet_01",
    "wooden_candlestick", "mantel_clock_01", "painted_wooden_cabinet",
    "fancy_picture_frame_01", "hanging_picture_frame_01", "hanging_picture_frame_02",
    "vintage_oil_lamp", "wooden_bookshelf_worn", "decorative_book_set_01",
    "service_pistol",
)
TEXTURES = (
    "herringbone_parquet", "patterned_plaster_wall", "decrepit_wallpaper", "marble_tiles",
    "dark_paneled_wood", "lacquered_cherry_wood", "fabric_pattern_07", "marble_01",
)
MAX_BYTES = 256 * 1024 * 1024


class IntegrityError(ValueError):
    pass


def model_downloads(asset_id, data):
    package = data["fbx"]["2k"]["fbx"]
    entries = [(f"{asset_id}.fbx", package["url"], package.get("md5"))]
    entries.extend((name, item["url"], item.get("md5"))
                   for name, item in package.get("include", {}).items())
    return entries


def texture_downloads(asset_id, data):
    diffuse = next((kind for kind in ("Diffuse", "diff", "col_1") if kind in data), None)
    if diffuse is None:
        raise IntegrityError(f"no diffuse map published for {asset_id}")
    selections = ((diffuse, "jpg", "diffuse.jpg"), ("nor_gl", "jpg", "normal_gl.jpg"),
                  ("Rough", "jpg", "roughness.jpg"), ("AO", "jpg", "ao.jpg"),
                  ("Displacement", "png", "displacement.png"))
    return [(name, data[kind]["2k"][fmt]["url"], data[kind]["2k"][fmt].get("md5"))
            for kind, fmt, name in selections if kind in data]


def publish_bytes(payload, destination, expected_sha256, algorithm="sha256"):
    destination = Path(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_suffix(destination.suffix + ".part")
    try:
        temporary.write_bytes(payload)
        actual = hashlib.new(algorithm, temporary.read_bytes()).hexdigest()
        if expected_sha256 and actual.lower() != expected_sha256.lower():
            raise IntegrityError(f"hash mismatch for {destination.name}: {actual}")
        temporary.replace(destination)
    finally:
        temporary.unlink(missing_ok=True)


def open_url(url, timeout):
    request = urllib.request.Request(url, headers={"User-Agent": "RE1-Unity-Migration/1.0"})
    return urllib.request.urlopen(request, timeout=timeout)


def get_json(url):
    with open_url(url, 60) as response:
        return json.load(response)


def download_asset(asset_id, root, selector):
    api_url = f"{API}/files/{asset_id}"
    data = get_json(api_url)
    entries = selector(asset_id, data)
    files = []
    for relative, url, expected_md5 in entries:
        with open_url(url, 120) as response:
            payload = response.read(MAX_BYTES + 1)
        if len(payload) > MAX_BYTES:
            raise IntegrityError(f"asset exceeds {MAX_BYTES} bytes: {url}")
        destination = root / asset_id / relative
        publish_bytes(payload, destination, expected_md5, algorithm="md5")
        files.append({"path": str(destination.relative_to(root)), "url": url,
                      "sha256": hashlib.sha256(payload).hexdigest(), "bytes": len(payload)})
    return {"asset_id": asset_id, "api": api_url, "license": LICENSE_URL, "files": files}


def main():
    root = Path(__file__).resolve().parents[1] / "BlackwoodHouse/Assets/ThirdParty/PolyHaven"
    root.mkdir(parents=True, exist_ok=True)
    manifest = {"license": LICENSE_URL, "models": [], "textures": []}
    for asset_id in MODELS:
        manifest["models"].append(download_asset(asset_id, root, model_downloads))
        print(f"downloaded {asset_id}", flush=True)
    for asset_id in TEXTURES:
        manifest["textures"].append(download_asset(asset_id, root, texture_downloads))
        print(f"downloaded {asset_id}", flush=True)
    (root / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(json.dumps({"models": len(manifest["models"]), "textures": len(manifest["textures"]),
                      "files": sum(len(asset["files"]) for asset in manifest["models"] + manifest["textures"])}))


if __name__ == "__main__":
    main()
