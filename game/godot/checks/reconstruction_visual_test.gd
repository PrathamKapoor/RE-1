extends SceneTree

const Adapter = preload("res://reconstruction_environment.gd")
const ProgressionScene = preload("res://reconstruction_progression.tscn")

var failures := 0

func _initialize() -> void:
	call_deferred("run")

func run() -> void:
	# 1. Verify unseen purple sentinel repair on synthetic image.
	var img := Image.create(8, 8, false, Image.FORMAT_RGB8)
	img.fill(Color8(180, 175, 165))
	for y in range(2, 6):
		for x in range(2, 6):
			img.set_pixel(x, y, Color8(96, 88, 104))
	var tex := ImageTexture.create_from_image(img)
	var repaired := Adapter.repair_atlas_texture(tex)
	expect("repair_atlas_texture replaces sentinel block", repaired != null)
	if repaired != null:
		var out_img := repaired.get_image()
		var center := out_img.get_pixel(3, 3)
		expect("repaired pixel matches surrounding surface tone",
			absf(center.r - 180.0 / 255.0) < 0.02 and absf(center.g - 175.0 / 255.0) < 0.02)
	var clean_img := Image.create(4, 4, false, Image.FORMAT_RGB8)
	clean_img.fill(Color8(200, 190, 180))
	expect("clean atlas returns null without redundant copy",
		Adapter.repair_atlas_texture(ImageTexture.create_from_image(clean_img)) == null)

	# 1b. Verify 4-edge planar pinhole sealing on synthetic mesh.
	var hole_mesh := _make_ring_with_center_pinhole()
	var sealed_hole := Adapter.repair_mesh_pinholes_in_mesh(hole_mesh)
	expect("repair_mesh_pinholes_in_mesh seals 4-edge planar pinhole",
		sealed_hole != null and _ray_hits_mesh(sealed_hole, Vector3(-1.0, 0.15, 0.15), Vector3(1.0, 0.0, 0.0)))

	# 2. Verify live reconstruction progression scene lighting, z-fighting inset, and texture repair.
	var fixture := OS.get_cmdline_user_args()
	var idx := fixture.find("--reconstruction")
	if idx >= 0 and idx + 1 < fixture.size():
		var env := Adapter.new()
		env.display_baked_color = true
		env.repair_unseen_atlas = true
		var dir := fixture[idx + 1]
		var status := env.load_room(dir.path_join("reconstructed_scene.glb"), dir.path_join("collision.json"))
		expect("adapter loads authorised fixture", status == OK)
		if status == OK:
			var meshes := env.find_children("*", "MeshInstance3D", true, false)
			expect("repaired mesh material uses linear filter and no sentinel pixels",
				not meshes.is_empty() and _check_repaired_material(meshes[0] as MeshInstance3D))
			var lintel_origin := Vector3(1.88, 1.59, -2.42)
			var lintel_dir := (Vector3(2.9, 3.15, -2.35) - lintel_origin).normalized()
			expect("lintel center pinhole is sealed in loaded fixture mesh",
				not meshes.is_empty() and _ray_hits_mesh((meshes[0] as MeshInstance3D).mesh, lintel_origin, lintel_dir))
		env.free()

		# 1c. Verify multi-quad (2x2) wall boundary hole sealing on synthetic mesh.
		var multi_hole := _make_ring_with_2x2_hole()
		var sealed_multi := Adapter.repair_mesh_pinholes_in_mesh(multi_hole)
		expect("repair_mesh_pinholes_in_mesh seals 2x2 planar wall hole",
			sealed_multi != null and _ray_hits_mesh(sealed_multi, Vector3(-1.0, 0.25, 0.25), Vector3(1.0, 0.0, 0.0)))

		# 1d. Verify planar pinhole touching a perpendicular ceiling crease is sealed along wall plane.
		var crease_hole := _make_wall_ceiling_corner_pinhole()
		var sealed_crease := Adapter.repair_mesh_pinholes_in_mesh(crease_hole)
		expect("repair_mesh_pinholes_in_mesh seals planar pinhole adjacent to perpendicular ceiling",
			sealed_crease != null and _ray_hits_mesh(sealed_crease, Vector3(-1.0, 0.25, 0.15), Vector3(1.0, 0.0, 0.0)))

		var world_script := preload("res://reconstruction_progression_world.gd")
		var world: Node3D = world_script.new()
		root.add_child(world)
		await physics_frame
		var lights := world.find_children("*", "OmniLight3D", true, false)
		var max_energy := 0.0
		for l in lights:
			max_energy = maxf(max_energy, (l as OmniLight3D).light_energy)
		expect("balanced indoor lighting uses >= 4 lights without point-blank glare",
			lights.size() >= 4 and max_energy <= 1.15)
		var door := world.get_node_or_null("PartitionDoor") as StaticBody3D
		var door_shape: CollisionShape3D = null
		var door_meshes := []
		if door != null:
			for child in door.get_children():
				if child is CollisionShape3D:
					door_shape = child
				elif child is MeshInstance3D:
					door_meshes.append(child)
		var box := door_shape.shape as BoxShape3D if door_shape != null else null
		var leaf_mesh := (door_meshes[0] as MeshInstance3D).mesh as BoxMesh if not door_meshes.is_empty() else null
		var max_door_mesh_top := 0.0
		for m: MeshInstance3D in door_meshes:
			var bm := m.mesh as BoxMesh
			if bm != null:
				max_door_mesh_top = maxf(max_door_mesh_top, door.position.y + m.position.y + bm.size.y * 0.5)
		expect("PartitionDoor keeps exact collision bounds while visual leaf is inset and clear of lintel",
			box != null and box.size.is_equal_approx(Vector3(0.20, 2.10, 1.00))
			and leaf_mesh != null and leaf_mesh.size.x < box.size.x and leaf_mesh.size.z < box.size.z
			and max_door_mesh_top <= 2.085)

		# Verify both-side door indicator meshes and readable Label3D heights.
		var indicator_nodes := world.find_children("*Indicator*", "MeshInstance3D", true, false)
		expect("PartitionDoor exposes indicator visibility on west and east faces", indicator_nodes.size() >= 2)
		var labels := world.find_children("*", "Label3D", true, false)
		var relay_label_ok := false
		var pickup_labels_ok := true
		var pickup_label_count := 0
		for lbl: Label3D in labels:
			if "Fuse socket" in lbl.text:
				relay_label_ok = lbl.global_position.y >= 1.35
			else:
				pickup_label_count += 1
				if lbl.global_position.y < 0.85:
					pickup_labels_ok = false
		expect("Interaction labels sit clear of HUD and plinth obstruction",
			relay_label_ok and pickup_label_count >= 4 and pickup_labels_ok)
		world.free()

	print("ENV-VIS adapter checks failures: ", failures)
	quit(0 if failures == 0 else 1)

func _check_repaired_material(mesh: MeshInstance3D) -> bool:
	var mat := mesh.get_active_material(0) as StandardMaterial3D
	if mat == null or mat.texture_filter != BaseMaterial3D.TEXTURE_FILTER_LINEAR:
		return false
	if mat.albedo_texture == null:
		return false
	var img := mat.albedo_texture.get_image()
	if img == null or img.is_empty():
		return false
	if img.get_format() != Image.FORMAT_RGB8:
		img.convert(Image.FORMAT_RGB8)
	var data := img.get_data()
	for i in range(0, data.size(), 3):
		if absi(data[i] - 96) <= 2 and absi(data[i + 1] - 88) <= 2 and absi(data[i + 2] - 104) <= 2:
			return false
	return true

func _make_ring_with_center_pinhole() -> ArrayMesh:
	var verts := PackedVector3Array()
	var nrms := PackedVector3Array()
	var uvs := PackedVector2Array()
	var indices := PackedInt32Array()
	for r in 3:
		for c in 3:
			if r == 1 and c == 1:
				continue
			var y0 := r * 0.1
			var y1 := (r + 1) * 0.1
			var z0 := c * 0.1
			var z1 := (c + 1) * 0.1
			var base := verts.size()
			verts.append_array([
				Vector3(0.0, y0, z0),
				Vector3(0.0, y1, z0),
				Vector3(0.0, y1, z1),
				Vector3(0.0, y0, z1),
			])
			for _k in 4:
				nrms.append(Vector3(-1.0, 0.0, 0.0))
				uvs.append(Vector2(0.5, 0.5))
			# Godot CW front-facing for normal (-1, 0, 0)
			indices.append_array([base, base + 1, base + 2, base, base + 2, base + 3])
	var arrays := []
	arrays.resize(Mesh.ARRAY_MAX)
	arrays[Mesh.ARRAY_VERTEX] = verts
	arrays[Mesh.ARRAY_NORMAL] = nrms
	arrays[Mesh.ARRAY_TEX_UV] = uvs
	arrays[Mesh.ARRAY_INDEX] = indices
	var mesh := ArrayMesh.new()
	mesh.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, arrays)
	return mesh

func _make_ring_with_2x2_hole() -> ArrayMesh:
	var verts := PackedVector3Array()
	var nrms := PackedVector3Array()
	var uvs := PackedVector2Array()
	var indices := PackedInt32Array()
	for r in 4:
		for c in 4:
			if r in [1, 2] and c in [1, 2]:
				continue
			var y0 := r * 0.1
			var y1 := (r + 1) * 0.1
			var z0 := c * 0.1
			var z1 := (c + 1) * 0.1
			var base := verts.size()
			verts.append_array([
				Vector3(0.0, y0, z0),
				Vector3(0.0, y1, z0),
				Vector3(0.0, y1, z1),
				Vector3(0.0, y0, z1),
			])
			for _k in 4:
				nrms.append(Vector3(-1.0, 0.0, 0.0))
				uvs.append(Vector2(0.5, 0.5))
			indices.append_array([base, base + 1, base + 2, base, base + 2, base + 3])
	var arrays := []
	arrays.resize(Mesh.ARRAY_MAX)
	arrays[Mesh.ARRAY_VERTEX] = verts
	arrays[Mesh.ARRAY_NORMAL] = nrms
	arrays[Mesh.ARRAY_TEX_UV] = uvs
	arrays[Mesh.ARRAY_INDEX] = indices
	var mesh := ArrayMesh.new()
	mesh.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, arrays)
	return mesh

func _make_wall_ceiling_corner_pinhole() -> ArrayMesh:
	var verts := PackedVector3Array()
	var nrms := PackedVector3Array()
	var uvs := PackedVector2Array()
	var indices := PackedInt32Array()
	# 3 columns along Z, 3 rows along Y; top row (r == 2) shares top edge y=0.3 with perpendicular ceiling.
	for r in 3:
		for c in 3:
			if r == 2 and c == 1:
				continue
			var y0 := r * 0.1
			var y1 := (r + 1) * 0.1
			var z0 := c * 0.1
			var z1 := (c + 1) * 0.1
			var base := verts.size()
			verts.append_array([
				Vector3(0.0, y0, z0),
				Vector3(0.0, y1, z0),
				Vector3(0.0, y1, z1),
				Vector3(0.0, y0, z1),
			])
			for _k in 4:
				nrms.append(Vector3(-1.0, 0.0, 0.0))
				uvs.append(Vector2(0.5, 0.5))
			indices.append_array([base, base + 1, base + 2, base, base + 2, base + 3])
	# Perpendicular ceiling strip at y=0.3 touching the top edge of the wall pinhole (r=2, c=1).
	for c in 3:
		var z0 := c * 0.1
		var z1 := (c + 1) * 0.1
		var base := verts.size()
		verts.append_array([
			Vector3(0.0, 0.3, z0),
			Vector3(-0.1, 0.3, z0),
			Vector3(-0.1, 0.3, z1),
			Vector3(0.0, 0.3, z1),
		])
		for _k in 4:
			nrms.append(Vector3(0.0, -1.0, 0.0))
			uvs.append(Vector2(0.5, 0.5))
		indices.append_array([base, base + 1, base + 2, base, base + 2, base + 3])
	var arrays := []
	arrays.resize(Mesh.ARRAY_MAX)
	arrays[Mesh.ARRAY_VERTEX] = verts
	arrays[Mesh.ARRAY_NORMAL] = nrms
	arrays[Mesh.ARRAY_TEX_UV] = uvs
	arrays[Mesh.ARRAY_INDEX] = indices
	var mesh := ArrayMesh.new()
	mesh.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, arrays)
	return mesh

func _ray_hits_mesh(mesh: Mesh, origin: Vector3, dir: Vector3) -> bool:
	if mesh == null:
		return false
	var faces := mesh.get_faces()
	for i in range(0, faces.size(), 3):
		if Geometry3D.ray_intersects_triangle(origin, dir, faces[i], faces[i + 1], faces[i + 2]) != null:
			return true
	return false

func expect(label: String, passed: bool) -> void:
	print(("PASS " if passed else "FAIL ") + label)
	failures += int(not passed)
