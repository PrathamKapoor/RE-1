"""Headless Blender (bpy) automation for importing, adding collision, and exporting GLB.

Invoke inside Blender:
    blender -b --python-exit-code 1 --python reconstruction/blender_automation.py -- \
        --input-glb runs/recon/reconstructed_scene.glb \
        --collision-json runs/recon/collision.json \
        --output-glb runs/recon/blender_roundtrip.glb \
        --report-json runs/recon/blender_report.json
"""

import argparse
import json
from pathlib import Path
import sys


def _parse_args() -> argparse.Namespace:
    argv = sys.argv
    if "--" in argv:
        argv = argv[argv.index("--") + 1 :]
    else:
        argv = argv[1:]
    parser = argparse.ArgumentParser(description="Blender glTF import/collision/export automation")
    parser.add_argument("--input-glb", required=True)
    parser.add_argument("--collision-json", required=True)
    parser.add_argument("--output-glb", required=True)
    parser.add_argument("--report-json", required=True)
    return parser.parse_args(argv)


def _create_box_mesh(bpy, bmesh, name: str, min_pt: list[float], max_pt: list[float], role: str, collection):
    cx = 0.5 * (min_pt[0] + max_pt[0])
    cy = 0.5 * (min_pt[1] + max_pt[1])
    cz = 0.5 * (min_pt[2] + max_pt[2])
    sx = max(1e-4, max_pt[0] - min_pt[0])
    sy = max(1e-4, max_pt[1] - min_pt[1])
    sz = max(1e-4, max_pt[2] - min_pt[2])

    mesh = bpy.data.meshes.new(name)
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    bmesh.ops.scale(bm, vec=(sx, sy, sz), verts=bm.verts)
    bm.to_mesh(mesh)
    bm.free()

    obj = bpy.data.objects.new(name, mesh)
    obj.location = (cx, cy, cz)
    obj.display_type = "WIRE"
    obj["collider_role"] = role
    obj["source"] = "RECON-001"
    collection.objects.link(obj)
    return obj


def main() -> None:
    import bpy  # type: ignore
    import bmesh  # type: ignore

    args = _parse_args()
    bpy.ops.wm.read_factory_settings(use_empty=True)

    bpy.ops.import_scene.gltf(filepath=str(Path(args.input_glb).resolve()))
    imported_meshes = [obj for obj in bpy.context.scene.objects if obj.type == "MESH"]

    # Create dedicated Collision collection from collision.json (world Z-up in Blender).
    coll_data = json.loads(Path(args.collision_json).read_text(encoding="utf-8"))
    coll_group = bpy.data.collections.new("Collision")
    bpy.context.scene.collection.children.link(coll_group)
    created_colliders = []
    for box in coll_data.get("boxes", []):
        obj = _create_box_mesh(
            bpy,
            bmesh,
            f"COLL_{box['id']}",
            box["min_z_up"],
            box["max_z_up"],
            box.get("role", "solid"),
            coll_group,
        )
        created_colliders.append(obj.name)

    out_glb = Path(args.output_glb).resolve()
    out_glb.parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.export_scene.gltf(
        filepath=str(out_glb),
        export_format="GLB",
        use_selection=False,
        export_extras=True,
    )

    report = {
        "blender_version": bpy.app.version_string,
        "imported_mesh_count": len(imported_meshes),
        "imported_vertices": sum(len(o.data.vertices) for o in imported_meshes),
        "imported_polygons": sum(len(o.data.polygons) for o in imported_meshes),
        "collider_objects_created": len(created_colliders),
        "output_glb": str(out_glb),
    }
    Path(args.report_json).write_text(json.dumps(report, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
