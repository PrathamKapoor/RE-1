extends SceneTree


func _initialize() -> void:
	call_deferred("_run")


func _run() -> void:
	var args := OS.get_cmdline_user_args()
	if args.size() != 1:
		push_error("Pass the absolute experiment run directory after --")
		quit(1)
		return
	var reports := {}
	for label in ["stereo", "direct"]:
		var directory := args[0].path_join(label)
		var start := Time.get_ticks_usec()
		var doc := GLTFDocument.new()
		var state := GLTFState.new()
		if doc.append_from_file(directory.path_join("partition.glb"), state) != OK:
			push_error("GLB load failed for " + label)
			quit(1)
			return
		var model := doc.generate_scene(state) as Node3D
		var mesh_node := model.find_child("ReconstructedEnvironment", true, false) as MeshInstance3D
		if model is MeshInstance3D:
			mesh_node = model
		if mesh_node == null:
			push_error("No mesh instance for " + label)
			model.free()
			quit(1)
			return
		var material := mesh_node.mesh.surface_get_material(0) as StandardMaterial3D
		if material == null or material.albedo_texture == null:
			push_error("Embedded atlas failed to load for " + label)
			model.free()
			quit(1)
			return
		var collision: Dictionary = JSON.parse_string(FileAccess.get_file_as_string(directory.path_join("collision.json")))
		for box in collision["boxes"]:
			var lo := _vector(box["min_gltf_y_up"])
			var hi := _vector(box["max_gltf_y_up"])
			var body := StaticBody3D.new()
			var shape := CollisionShape3D.new()
			var bounds := BoxShape3D.new()
			bounds.size = hi - lo
			shape.shape = bounds
			model.add_child(body)
			body.position = (hi + lo) * 0.5
			body.add_child(shape)
		root.add_child(model)
		var setup_ms := (Time.get_ticks_usec() - start) / 1000.0
		await physics_frame
		await physics_frame
		var checks := {
			"clear_opening": not _ray(1.0, 2.4),
			"solid_low_y_panel": _ray(1.0, 1.0),
			"solid_high_y_panel": _ray(1.0, 3.8),
			"solid_lintel": _ray(2.5, 2.4),
		}
		var arrays := mesh_node.mesh.surface_get_arrays(0)
		reports[label] = {
			"setup_ms": setup_ms,
			"checks": checks,
			"triangles": arrays[Mesh.ARRAY_INDEX].size() / 3.0,
			"collision_boxes": collision["boxes"].size(),
			"atlas_size": [material.albedo_texture.get_width(), material.albedo_texture.get_height()],
		}
		root.remove_child(model)
		model.free()
		if false in checks.values():
			push_error("Collision checks failed for " + label + ": " + str(checks))
			quit(1)
			return
	var result := FileAccess.open(args[0].path_join("godot_headless.json"), FileAccess.WRITE)
	result.store_string(JSON.stringify(reports, "  "))
	print(JSON.stringify(reports))
	quit()


func _vector(values: Array) -> Vector3:
	return Vector3(values[0], values[1], values[2])


func _ray(height: float, world_y: float) -> bool:
	var query := PhysicsRayQueryParameters3D.create(Vector3(1.5, height, -world_y), Vector3(4.0, height, -world_y))
	return not root.world_3d.direct_space_state.intersect_ray(query).is_empty()
