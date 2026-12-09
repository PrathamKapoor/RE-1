extends Node3D
## Imports an authorised GLB and its paired RECON-001 v1 collision sidecar.

const COLLISION_FORMAT := "RECON-001-collision-v1"

@export_flags_3d_physics var world_layer := 1
@export_flags_3d_physics var camera_mesh_layer := 0
@export var display_baked_color := false

static func z_up_to_y_up(point: Vector3) -> Vector3:
	return Vector3(point.x, point.z, -point.y)

static func read_point(value: Variant) -> Variant:
	if not value is Array or value.size() != 3:
		return null
	for coordinate in value:
		if typeof(coordinate) not in [TYPE_FLOAT, TYPE_INT] or not is_finite(float(coordinate)):
			return null
	return Vector3(value[0], value[1], value[2])

func load_room(glb_path: String, collision_path: String) -> Error:
	if get_child_count() != 0:
		return ERR_ALREADY_IN_USE
	var file := FileAccess.open(collision_path, FileAccess.READ)
	if file == null:
		return FileAccess.get_open_error()
	var payload: Variant = JSON.parse_string(file.get_as_text())
	if not payload is Dictionary or payload.get("format") != COLLISION_FORMAT:
		return ERR_FILE_UNRECOGNIZED
	var boxes: Variant = payload.get("boxes")
	if not boxes is Array or boxes.is_empty():
		return ERR_INVALID_DATA

	var solid := StaticBody3D.new()
	solid.name = "Collision"
	solid.collision_layer = world_layer
	solid.collision_mask = 0
	for box in boxes:
		if not box is Dictionary or not append_collision_box(solid, box):
			solid.free()
			return ERR_INVALID_DATA

	var document := GLTFDocument.new()
	var state := GLTFState.new()
	var status := document.append_from_file(glb_path, state)
	if status != OK:
		solid.free()
		return status
	var visual := document.generate_scene(state) as Node3D
	if visual == null:
		solid.free()
		return ERR_CANT_CREATE
	visual.name = "Visual"
	var meshes := visual.find_children("*", "MeshInstance3D", true, false)
	if visual is MeshInstance3D:
		meshes.push_front(visual)
	for child in meshes:
		var mesh := child as MeshInstance3D
		if mesh.mesh == null:
			continue
		if display_baked_color:
			for surface in mesh.mesh.get_surface_count():
				var material := mesh.get_active_material(surface) as BaseMaterial3D
				if material != null:
					var baked := material.duplicate() as BaseMaterial3D
					baked.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
					mesh.set_surface_override_material(surface, baked)
		if camera_mesh_layer != 0:
			add_camera_surface(mesh)
	add_child(visual)
	add_child(solid)
	return OK

func add_camera_surface(mesh: MeshInstance3D) -> void:
	var surface := mesh.mesh.create_trimesh_shape()
	if surface == null:
		return
	surface.backface_collision = true
	var shape := CollisionShape3D.new()
	shape.shape = surface
	var body := StaticBody3D.new()
	body.name = "CameraSurface"
	body.collision_layer = camera_mesh_layer
	body.collision_mask = 0
	body.add_child(shape)
	mesh.add_child(body)

func append_collision_box(solid: StaticBody3D, box: Dictionary) -> bool:
	var source_min: Variant = read_point(box.get("min_z_up"))
	var source_max: Variant = read_point(box.get("max_z_up"))
	var declared_min: Variant = read_point(box.get("min_gltf_y_up"))
	var declared_max: Variant = read_point(box.get("max_gltf_y_up"))
	if source_min == null or source_max == null or declared_min == null or declared_max == null:
		return false
	var source_size: Vector3 = source_max - source_min
	if source_size.x <= 0.0 or source_size.y <= 0.0 or source_size.z <= 0.0:
		return false
	# The sign flip reverses the source Y interval when it becomes Godot Z.
	var corner_a := z_up_to_y_up(source_min)
	var corner_b := z_up_to_y_up(source_max)
	var minimum := corner_a.min(corner_b)
	var maximum := corner_a.max(corner_b)
	if not minimum.is_equal_approx(declared_min) or not maximum.is_equal_approx(declared_max):
		return false
	var shape := BoxShape3D.new()
	shape.size = maximum - minimum
	var collider := CollisionShape3D.new()
	collider.shape = shape
	collider.position = (minimum + maximum) * 0.5
	collider.set_meta("source_id", box.get("id", ""))
	collider.set_meta("source_role", box.get("role", ""))
	solid.add_child(collider)
	return true
