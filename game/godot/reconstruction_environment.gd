extends Node3D
## Imports an authorised GLB and its paired RECON-001 v1 collision sidecar.

const COLLISION_FORMAT := "RECON-001-collision-v1"

@export_flags_3d_physics var world_layer := 1
@export_flags_3d_physics var camera_mesh_layer := 0
@export var display_baked_color := false
@export var repair_unseen_atlas := false
@export var repair_mesh_pinholes := true

const UNSEEN_FALLBACK_RGB := Vector3i(96, 88, 104)
const UNSEEN_TOLERANCE := 2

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
		if repair_mesh_pinholes:
			var sealed := repair_mesh_pinholes_in_mesh(mesh.mesh)
			if sealed != null:
				mesh.mesh = sealed
		for surface in mesh.mesh.get_surface_count():
			var material := mesh.get_active_material(surface) as BaseMaterial3D
			if material == null:
				continue
			var updated := material.duplicate() as BaseMaterial3D
			updated.texture_filter = BaseMaterial3D.TEXTURE_FILTER_LINEAR
			if updated is StandardMaterial3D:
				(updated as StandardMaterial3D).roughness = 0.90
				(updated as StandardMaterial3D).metallic = 0.0
			if repair_unseen_atlas and updated is StandardMaterial3D:
				var std := updated as StandardMaterial3D
				if std.albedo_texture != null:
					var repaired := repair_atlas_texture(std.albedo_texture)
					if repaired != null:
						std.albedo_texture = repaired
			if display_baked_color:
				updated.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
			mesh.set_surface_override_material(surface, updated)
		if camera_mesh_layer != 0:
			add_camera_surface(mesh)
	add_child(visual)
	add_child(solid)
	return OK

static func add_indoor_lighting(parent: Node3D) -> void:
	# Balanced multi-zone rig: two shadow-casting room keys plus fill for far-west fuse alcove and east landing.
	var specs := [
		[Vector3(1.55, 2.78, -2.25), Color("#fff3e2"), 6.2, 0.92, true],
		[Vector3(0.95, 2.55, -4.10), Color("#dceaf8"), 5.0, 0.68, false],
		[Vector3(1.15, 2.48, -1.05), Color("#e6f0fa"), 4.8, 0.54, false],
		[Vector3(4.45, 2.82, -2.15), Color("#eef5ff"), 6.4, 0.95, true],
		[Vector3(4.95, 2.65, -3.75), Color("#ffe8cc"), 5.2, 0.62, false],
	]
	for spec in specs:
		var light := OmniLight3D.new()
		light.position = spec[0]
		light.light_color = spec[1]
		light.omni_range = spec[2]
		light.light_energy = spec[3]
		light.omni_attenuation = 0.90
		light.shadow_enabled = spec[4]
		if spec[4]:
			light.shadow_bias = 0.04
		parent.add_child(light)

static func repair_atlas_texture(texture: Texture2D) -> Texture2D:
	var src := texture.get_image()
	if src == null or src.is_empty():
		return null
	var img := src.duplicate() as Image
	if img.is_compressed() and img.decompress() != OK:
		return null
	if img.get_format() != Image.FORMAT_RGB8:
		img.convert(Image.FORMAT_RGB8)
	var width := img.get_width()
	var height := img.get_height()
	var total := width * height
	if total <= 0:
		return null
	var data := img.get_data()
	var state := PackedByteArray()
	state.resize(total)
	var unseen_indices := PackedInt32Array()
	unseen_indices.resize(total)
	var unseen_count := 0
	for i in total:
		var o := i * 3
		var is_unseen := (
			absi(data[o] - UNSEEN_FALLBACK_RGB.x) <= UNSEEN_TOLERANCE
			and absi(data[o + 1] - UNSEEN_FALLBACK_RGB.y) <= UNSEEN_TOLERANCE
			and absi(data[o + 2] - UNSEEN_FALLBACK_RGB.z) <= UNSEEN_TOLERANCE
		)
		if is_unseen:
			state[i] = 0
			unseen_indices[unseen_count] = i
			unseen_count += 1
		else:
			state[i] = 1
	if unseen_count == 0 or unseen_count == total:
		return null
	var queue := PackedInt32Array()
	queue.resize(total)
	var head := 0
	var tail := 0
	for i in total:
		if state[i] != 1:
			continue
		var x := i % width
		var y := i / width
		if (x > 0 and state[i - 1] == 0) or (x + 1 < width and state[i + 1] == 0) \
				or (y > 0 and state[i - width] == 0) or (y + 1 < height and state[i + width] == 0):
			queue[tail] = i
			tail += 1
	while head < tail:
		var idx := queue[head]
		head += 1
		var x := idx % width
		var y := idx / width
		var so := idx * 3
		var r := data[so]
		var g := data[so + 1]
		var b := data[so + 2]
		if x > 0 and state[idx - 1] == 0:
			var n := idx - 1
			state[n] = 1
			var no := n * 3
			data[no] = r
			data[no + 1] = g
			data[no + 2] = b
			queue[tail] = n
			tail += 1
		if x + 1 < width and state[idx + 1] == 0:
			var n := idx + 1
			state[n] = 1
			var no := n * 3
			data[no] = r
			data[no + 1] = g
			data[no + 2] = b
			queue[tail] = n
			tail += 1
		if y > 0 and state[idx - width] == 0:
			var n := idx - width
			state[n] = 1
			var no := n * 3
			data[no] = r
			data[no + 1] = g
			data[no + 2] = b
			queue[tail] = n
			tail += 1
		if y + 1 < height and state[idx + width] == 0:
			var n := idx + width
			state[n] = 1
			var no := n * 3
			data[no] = r
			data[no + 1] = g
			data[no + 2] = b
			queue[tail] = n
			tail += 1
	var repaired := Image.create_from_data(width, height, false, Image.FORMAT_RGB8, data)
	return ImageTexture.create_from_image(repaired)

static func repair_mesh_pinholes_in_mesh(src_mesh: Mesh) -> ArrayMesh:
	if not src_mesh is ArrayMesh or src_mesh.get_surface_count() != 1:
		return null
	var arrays := src_mesh.surface_get_arrays(0)
	if arrays.size() <= Mesh.ARRAY_INDEX:
		return null
	var verts: PackedVector3Array = arrays[Mesh.ARRAY_VERTEX]
	var normals: PackedVector3Array = arrays[Mesh.ARRAY_NORMAL]
	var uvs: PackedVector2Array = arrays[Mesh.ARRAY_TEX_UV]
	var indices: PackedInt32Array = arrays[Mesh.ARRAY_INDEX]
	if verts.is_empty() or normals.size() != verts.size() or uvs.size() != verts.size() or indices.is_empty():
		return null

	var canon_map := {}
	var canon_pos: Array[Vector3] = []
	var vert_canon := PackedInt32Array()
	vert_canon.resize(verts.size())
	for i in verts.size():
		var v := verts[i]
		var key := Vector3i(roundi(v.x * 10000.0), roundi(v.y * 10000.0), roundi(v.z * 10000.0))
		var cid: int = canon_map.get(key, -1)
		if cid < 0:
			cid = canon_pos.size()
			canon_map[key] = cid
			canon_pos.append(v)
		vert_canon[i] = cid

	var edge_counts := {}
	var edge_tri := {}
	var ref_sign := 0.0
	var tri_count := indices.size() / 3
	for t in tri_count:
		var i0 := indices[t * 3]
		var i1 := indices[t * 3 + 1]
		var i2 := indices[t * 3 + 2]
		if ref_sign == 0.0:
			var fn := (verts[i1] - verts[i0]).cross(verts[i2] - verts[i0])
			var d := fn.dot(normals[i0])
			if absf(d) > 1e-6:
				ref_sign = 1.0 if d > 0.0 else -1.0
		var cs := [vert_canon[i0], vert_canon[i1], vert_canon[i2]]
		if cs[0] == cs[1] or cs[1] == cs[2] or cs[2] == cs[0]:
			continue
		for e in 3:
			var a: int = cs[e]
			var b: int = cs[(e + 1) % 3]
			var ukey := Vector2i(mini(a, b), maxi(a, b))
			var cnt: int = edge_counts.get(ukey, 0) + 1
			edge_counts[ukey] = cnt
			if cnt == 1:
				edge_tri[ukey] = t
	if ref_sign == 0.0:
		ref_sign = 1.0

	var adj := {}
	for ukey: Vector2i in edge_counts:
		if edge_counts[ukey] != 1:
			continue
		var a := ukey.x
		var b := ukey.y
		if not adj.has(a):
			adj[a] = []
		if not adj.has(b):
			adj[b] = []
		adj[a].append(b)
		adj[b].append(a)

	var visited := {}
	var added := false
	for start_id: int in adj:
		if visited.has(start_id):
			continue
		var comp: Array[int] = []
		var stack: Array[int] = [start_id]
		visited[start_id] = true
		while not stack.is_empty():
			var cur: int = stack.pop_back()
			comp.append(cur)
			for nxt: int in adj[cur]:
				if not visited.has(nxt):
					visited[nxt] = true
					stack.append(nxt)
		if comp.size() < 3 or comp.size() > 32:
			continue
		var valid_deg := true
		for cid in comp:
			if adj[cid].size() != 2:
				valid_deg = false
				break
		if not valid_deg:
			continue
		var cycle: Array[int] = [comp[0]]
		var prev_id := -1
		var cur_id := comp[0]
		var loop_ok := true
		while cycle.size() < comp.size():
			var nbrs: Array = adj[cur_id]
			var nxt_id: int = nbrs[0] if nbrs[0] != prev_id else nbrs[1]
			if nxt_id == comp[0] or nxt_id in cycle:
				loop_ok = false
				break
			cycle.append(nxt_id)
			prev_id = cur_id
			cur_id = nxt_id
		if not loop_ok or not (comp[0] in adj[cur_id]):
			continue

		var loop_pts: Array[Vector3] = []
		var centroid := Vector3.ZERO
		var edge_ok := true
		for k in cycle.size():
			var pa := canon_pos[cycle[k]]
			var pb := canon_pos[cycle[(k + 1) % cycle.size()]]
			if pa.distance_to(pb) > 0.35:
				edge_ok = false
				break
			loop_pts.append(pa)
			centroid += pa
		if not edge_ok:
			continue
		centroid /= float(loop_pts.size())
		var max_span := 0.0
		for p in loop_pts:
			max_span = maxf(max_span, p.distance_to(centroid))
		if max_span > 0.85:
			continue

		var poly_nrm := Vector3.ZERO
		for k in loop_pts.size():
			var pa := loop_pts[k] - centroid
			var pb := loop_pts[(k + 1) % loop_pts.size()] - centroid
			poly_nrm += pa.cross(pb)
		if poly_nrm.length_squared() < 1e-8:
			continue
		var hole_nrm := poly_nrm.normalized()

		var planar_ok := true
		for p in loop_pts:
			if absf((p - centroid).dot(hole_nrm)) > 0.03:
				planar_ok = false
				break
		if not planar_ok:
			continue

		var avg_adj_nrm := Vector3.ZERO
		var adj_tris: Array[int] = []
		for k in cycle.size():
			var ea := mini(cycle[k], cycle[(k + 1) % cycle.size()])
			var eb := maxi(cycle[k], cycle[(k + 1) % cycle.size()])
			var t_idx: int = edge_tri.get(Vector2i(ea, eb), -1)
			if t_idx >= 0:
				adj_tris.append(t_idx)
				var ti0 := indices[t_idx * 3]
				var ti1 := indices[t_idx * 3 + 1]
				var ti2 := indices[t_idx * 3 + 2]
				avg_adj_nrm += (normals[ti0] + normals[ti1] + normals[ti2]).normalized()
		if avg_adj_nrm.length_squared() < 0.01 or adj_tris.is_empty():
			continue
		if hole_nrm.dot(avg_adj_nrm) < 0.0:
			hole_nrm = -hole_nrm

		var coplanar_count := 0
		var adj_ok := true
		for t_idx in adj_tris:
			var ti0 := indices[t_idx * 3]
			var ti1 := indices[t_idx * 3 + 1]
			var ti2 := indices[t_idx * 3 + 2]
			var tn := ((normals[ti0] + normals[ti1] + normals[ti2]) / 3.0).normalized()
			var d := tn.dot(hole_nrm)
			if d < -0.15:
				adj_ok = false
				break
			if d >= 0.60:
				coplanar_count += 1
		if not adj_ok or coplanar_count * 2 < adj_tris.size():
			continue

		var sign_pos := 0
		var sign_neg := 0
		for k in loop_pts.size():
			var pa := loop_pts[k] - centroid
			var pb := loop_pts[(k + 1) % loop_pts.size()] - centroid
			var d := pa.cross(pb).dot(hole_nrm)
			if d > 1e-6:
				sign_pos += 1
			elif d < -1e-6:
				sign_neg += 1
		if (sign_pos > 0 and sign_neg > 0) or (sign_pos == 0 and sign_neg == 0):
			continue

		var best_dot := -2.0
		var sample_uv := Vector2.ZERO
		for t_idx in adj_tris:
			var ti0 := indices[t_idx * 3]
			var ti1 := indices[t_idx * 3 + 1]
			var ti2 := indices[t_idx * 3 + 2]
			var tn := ((normals[ti0] + normals[ti1] + normals[ti2]) / 3.0).normalized()
			var d := tn.dot(hole_nrm)
			if d > best_dot:
				best_dot = d
				sample_uv = (uvs[ti0] + uvs[ti1] + uvs[ti2]) / 3.0

		var center_idx := verts.size()
		verts.append(centroid)
		normals.append(hole_nrm)
		uvs.append(sample_uv)
		for k in loop_pts.size():
			var pa := loop_pts[k]
			var pb := loop_pts[(k + 1) % loop_pts.size()]
			var base := verts.size()
			verts.append(pa)
			verts.append(pb)
			normals.append(hole_nrm)
			normals.append(hole_nrm)
			uvs.append(sample_uv)
			uvs.append(sample_uv)
			var tri_n := (pa - centroid).cross(pb - centroid)
			if tri_n.dot(hole_nrm) * ref_sign >= 0.0:
				indices.append_array([center_idx, base, base + 1])
			else:
				indices.append_array([center_idx, base + 1, base])
		added = true

	if not added:
		return null
	var out_arrays := []
	out_arrays.resize(Mesh.ARRAY_MAX)
	out_arrays[Mesh.ARRAY_VERTEX] = verts
	out_arrays[Mesh.ARRAY_NORMAL] = normals
	out_arrays[Mesh.ARRAY_TEX_UV] = uvs
	out_arrays[Mesh.ARRAY_INDEX] = indices
	var out_mesh := ArrayMesh.new()
	out_mesh.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, out_arrays)
	out_mesh.surface_set_material(0, src_mesh.surface_get_material(0))
	out_mesh.surface_set_name(0, src_mesh.surface_get_name(0))
	return out_mesh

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
