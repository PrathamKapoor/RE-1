"""Binary glTF 2.0 (.glb) export, collision metadata export, and deep binary validation."""

import io
import json
from pathlib import Path
import struct
import numpy as np
from PIL import Image

from reconstruction.collision import GeneratedCollision
from reconstruction.depth_recon import ReconstructedMesh


GLB_MAGIC = b"glTF"
GLB_VERSION = 2
CHUNK_JSON = 0x4E4F534A
CHUNK_BIN = 0x004E4942


def _zup_to_yup(arr: np.ndarray) -> np.ndarray:
    """Convert right-handed Z-up (x, y, z) to glTF right-handed Y-up (x, z, -y)."""
    out = np.empty_like(arr)
    out[:, 0] = arr[:, 0]
    out[:, 1] = arr[:, 2]
    out[:, 2] = -arr[:, 1]
    return out


def _pad4(data: bytes, pad_byte: bytes) -> bytes:
    rem = len(data) % 4
    if rem == 0:
        return data
    return data + pad_byte * (4 - rem)


def export_glb_and_collision(
    recon: ReconstructedMesh,
    uvs: np.ndarray,
    atlas_img: Image.Image,
    collision: GeneratedCollision,
    glb_path: Path,
    collision_json_path: Path,
) -> None:
    """Export textured mesh to GLB (glTF 2.0) and write explicit collision metadata JSON."""
    glb_path = Path(glb_path)
    collision_json_path = Path(collision_json_path)
    glb_path.parent.mkdir(parents=True, exist_ok=True)
    collision_json_path.parent.mkdir(parents=True, exist_ok=True)

    pos_yup = _zup_to_yup(recon.vertices).astype(np.float32)
    nrm_yup = _zup_to_yup(recon.normals).astype(np.float32)
    uv_f32 = np.asarray(uvs, dtype=np.float32)
    idx_u32 = np.asarray(recon.faces, dtype=np.uint32).ravel()

    png_buf = io.BytesIO()
    atlas_img.save(png_buf, format="PNG")
    png_bytes = png_buf.getvalue()

    chunks: list[tuple[int, int]] = []
    bin_parts: list[bytes] = []
    cursor = 0

    def append_part(raw: bytes) -> tuple[int, int]:
        nonlocal cursor
        padded = _pad4(raw, b"\x00")
        offset = cursor
        bin_parts.append(padded)
        cursor += len(padded)
        return offset, len(raw)

    pos_bytes = pos_yup.tobytes()
    nrm_bytes = nrm_yup.tobytes()
    uv_bytes = uv_f32.tobytes()
    idx_bytes = idx_u32.tobytes()

    pos_off, pos_len = append_part(pos_bytes)
    nrm_off, nrm_len = append_part(nrm_bytes)
    uv_off, uv_len = append_part(uv_bytes)
    idx_off, idx_len = append_part(idx_bytes)
    img_off, img_len = append_part(png_bytes)

    bin_blob = b"".join(bin_parts)

    coll_boxes_payload = []
    for box in collision.boxes:
        bmin = np.array(box.min_pt, dtype=np.float64)
        bmax = np.array(box.max_pt, dtype=np.float64)
        # Map Z-up min/max to Y-up min/max properly (y_yup = z, z_yup = -y).
        yup_min = [float(bmin[0]), float(bmin[2]), float(-bmax[1])]
        yup_max = [float(bmax[0]), float(bmax[2]), float(-bmin[1])]
        coll_boxes_payload.append(
            {
                "id": box.id,
                "role": box.role,
                "min_z_up": list(box.min_pt),
                "max_z_up": list(box.max_pt),
                "min_gltf_y_up": yup_min,
                "max_gltf_y_up": yup_max,
            }
        )

    collision_doc = {
        "format": "RECON-001-collision-v1",
        "coordinate_systems": {
            "world_z_up": "right_handed_z_up_meters",
            "gltf_y_up": "right_handed_y_up_meters (x, z, -y)",
        },
        "voxel_size_m": collision.voxel_size,
        "detected_stair_levels_z_m": [round(z, 4) for z in collision.detected_stair_levels],
        "boxes": coll_boxes_payload,
    }
    collision_json_path.write_text(json.dumps(collision_doc, indent=2), encoding="utf-8")

    pos_min = [float(x) for x in np.min(pos_yup, axis=0)]
    pos_max = [float(x) for x in np.max(pos_yup, axis=0)]
    v_count = int(pos_yup.shape[0])
    i_count = int(idx_u32.size)

    gltf_json = {
        "asset": {
            "version": "2.0",
            "generator": "reconstruction.gltf_export",
        },
        "scene": 0,
        "scenes": [{"name": "ReconstructedScene", "nodes": [0]}],
        "nodes": [
            {
                "name": "ReconstructedEnvironment",
                "mesh": 0,
                "extras": {
                    "RECON_collision": {
                        "collision_file": collision_json_path.name,
                        "box_count": len(coll_boxes_payload),
                        "detected_stair_levels_z_m": collision_doc["detected_stair_levels_z_m"],
                    }
                },
            }
        ],
        "meshes": [
            {
                "name": "ReconstructedMesh",
                "primitives": [
                    {
                        "attributes": {
                            "POSITION": 0,
                            "NORMAL": 1,
                            "TEXCOORD_0": 2,
                        },
                        "indices": 3,
                        "material": 0,
                        "mode": 4,
                    }
                ],
            }
        ],
        "materials": [
            {
                "name": "ProjectedAtlasMaterial",
                "pbrMetallicRoughness": {
                    "baseColorTexture": {"index": 0},
                    "metallicFactor": 0.0,
                    "roughnessFactor": 0.85,
                },
                "doubleSided": False,
            }
        ],
        "textures": [{"sampler": 0, "source": 0}],
        "samplers": [
            {
                "magFilter": 9729,
                "minFilter": 9987,
                "wrapS": 33071,
                "wrapT": 33071,
            }
        ],
        "images": [{"bufferView": 4, "mimeType": "image/png", "name": "projected_atlas"}],
        "bufferViews": [
            {"buffer": 0, "byteOffset": pos_off, "byteLength": pos_len, "target": 34962},
            {"buffer": 0, "byteOffset": nrm_off, "byteLength": nrm_len, "target": 34962},
            {"buffer": 0, "byteOffset": uv_off, "byteLength": uv_len, "target": 34962},
            {"buffer": 0, "byteOffset": idx_off, "byteLength": idx_len, "target": 34963},
            {"buffer": 0, "byteOffset": img_off, "byteLength": img_len},
        ],
        "accessors": [
            {
                "bufferView": 0,
                "componentType": 5126,
                "count": v_count,
                "type": "VEC3",
                "min": pos_min,
                "max": pos_max,
            },
            {
                "bufferView": 1,
                "componentType": 5126,
                "count": v_count,
                "type": "VEC3",
            },
            {
                "bufferView": 2,
                "componentType": 5126,
                "count": v_count,
                "type": "VEC2",
            },
            {
                "bufferView": 3,
                "componentType": 5125,
                "count": i_count,
                "type": "SCALAR",
            },
        ],
        "buffers": [{"byteLength": len(bin_blob)}],
    }

    json_bytes = _pad4(json.dumps(gltf_json, separators=(",", ":")).encode("utf-8"), b" ")
    total_len = 12 + 8 + len(json_bytes) + 8 + len(bin_blob)
    header = struct.pack("<4sII", GLB_MAGIC, GLB_VERSION, total_len)
    json_hdr = struct.pack("<II", len(json_bytes), CHUNK_JSON)
    bin_hdr = struct.pack("<II", len(bin_blob), CHUNK_BIN)

    glb_path.write_bytes(header + json_hdr + json_bytes + bin_hdr + bin_blob)


def validate_glb(glb_path: Path) -> dict:
    """Parse and validate a binary glTF 2.0 (.glb) file, geometry buffers, and embedded texture."""
    path = Path(glb_path)
    if not path.exists():
        raise ValueError(f"GLB file does not exist: {path}")
    raw = path.read_bytes()
    if len(raw) < 20:
        raise ValueError("GLB file too short to contain header")

    magic, version, total_len = struct.unpack("<4sII", raw[:12])
    if magic != GLB_MAGIC:
        raise ValueError(f"Invalid GLB magic: {magic!r}")
    if version != GLB_VERSION:
        raise ValueError(f"Unsupported GLB version: {version}")
    if total_len != len(raw):
        raise ValueError(f"GLB declared length {total_len} != actual file size {len(raw)}")

    offset = 12
    json_chunk = None
    bin_chunk = None
    while offset + 8 <= len(raw):
        chunk_len, chunk_type = struct.unpack("<II", raw[offset : offset + 8])
        offset += 8
        if offset + chunk_len > len(raw):
            raise ValueError("GLB chunk extends past end of file")
        chunk_data = raw[offset : offset + chunk_len]
        offset += chunk_len
        if chunk_type == CHUNK_JSON:
            json_chunk = chunk_data
        elif chunk_type == CHUNK_BIN:
            bin_chunk = chunk_data

    if offset != len(raw) or json_chunk is None or bin_chunk is None:
        raise ValueError("GLB missing required JSON/BIN chunks or trailing bytes present")

    try:
        doc = json.loads(json_chunk.decode("utf-8"))
    except Exception as exc:
        raise ValueError(f"Invalid GLB JSON chunk: {exc}") from exc

    if doc.get("asset", {}).get("version") != "2.0":
        raise ValueError("glTF asset.version must be 2.0")

    meshes = doc.get("meshes", [])
    if not meshes or not meshes[0].get("primitives"):
        raise ValueError("glTF has no mesh primitives")
    prim = meshes[0]["primitives"][0]
    attrs = prim.get("attributes", {})
    accessors = doc.get("accessors", [])
    buffer_views = doc.get("bufferViews", [])

    def read_accessor(acc_idx: int) -> np.ndarray:
        acc = accessors[acc_idx]
        bv = buffer_views[acc["bufferView"]]
        start = bv.get("byteOffset", 0) + acc.get("byteOffset", 0)
        comp_type = acc["componentType"]
        acc_type = acc["type"]
        count = acc["count"]
        dtype_map = {5126: np.float32, 5125: np.uint32, 5123: np.uint16}
        width_map = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4}
        dt = dtype_map[comp_type]
        k = width_map[acc_type]
        byte_len = count * k * np.dtype(dt).itemsize
        if start + byte_len > len(bin_chunk):
            raise ValueError(f"Accessor {acc_idx} exceeds BIN chunk bounds")
        arr = np.frombuffer(bin_chunk, dtype=dt, count=count * k, offset=start)
        return arr.reshape((count, k)) if k > 1 else arr

    pos = read_accessor(attrs["POSITION"])
    nrm = read_accessor(attrs["NORMAL"])
    uv = read_accessor(attrs["TEXCOORD_0"])
    indices = read_accessor(prim["indices"])

    if pos.shape[0] == 0 or indices.size == 0 or indices.size % 3 != 0:
        raise ValueError("Empty geometry or non-triangular indices")
    if not (np.all(np.isfinite(pos)) and np.all(np.isfinite(nrm)) and np.all(np.isfinite(uv))):
        raise ValueError("Non-finite vertex attributes in GLB")
    if int(np.max(indices)) >= pos.shape[0]:
        raise ValueError("Triangle index out of vertex bounds")

    pos_acc = accessors[attrs["POSITION"]]
    if not np.allclose(np.min(pos, axis=0), pos_acc["min"], atol=1e-4):
        raise ValueError("POSITION accessor min mismatch")
    if not np.allclose(np.max(pos, axis=0), pos_acc["max"], atol=1e-4):
        raise ValueError("POSITION accessor max mismatch")

    nrm_norms = np.linalg.norm(nrm, axis=1)
    if not np.allclose(nrm_norms, 1.0, atol=1e-3):
        raise ValueError("Non-unit vertex normals in GLB")

    # Verify embedded PNG image is readable and valid.
    images = doc.get("images", [])
    if not images:
        raise ValueError("GLB contains no embedded images")
    img_bv = buffer_views[images[0]["bufferView"]]
    img_start = img_bv.get("byteOffset", 0)
    img_end = img_start + img_bv["byteLength"]
    if img_end > len(bin_chunk):
        raise ValueError("Embedded image bufferView out of bounds")
    img_bytes = bin_chunk[img_start:img_end]

    with Image.open(io.BytesIO(img_bytes)) as im:
        im.verify()
    with Image.open(io.BytesIO(img_bytes)) as im2:
        tex_w, tex_h = im2.size
    if tex_w <= 0 or tex_h <= 0:
        raise ValueError("Embedded PNG texture has invalid dimensions")

    return {
        "valid": True,
        "gltf_version": doc["asset"]["version"],
        "file_size_bytes": len(raw),
        "vertex_count": int(pos.shape[0]),
        "triangle_count": int(indices.size // 3),
        "texture_width": int(tex_w),
        "texture_height": int(tex_h),
        "bounds_min_yup": [float(v) for v in np.min(pos, axis=0)],
        "bounds_max_yup": [float(v) for v in np.max(pos, axis=0)],
    }
