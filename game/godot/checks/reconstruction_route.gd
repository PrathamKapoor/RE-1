extends SceneTree

const Player = preload("res://player.gd")
const SCENE := "res://reconstruction_room.tscn"
const ADAPTER := "res://reconstruction_environment.gd"
const START := Vector3(2.0, 0.05, -2.42)
const WORLD := 1
const VISUAL_PROBE := 8

var player: Player
var report := {"checks": {}, "positions": {}, "alignment": {}}
var output := ""
var rendered := false
var first_draw := 0
var last_draw := 0
var frame_intervals: Array[float] = []
var camera_contacts := 0
var camera_visual_contacts := 0
var camera_samples := 0
var shortest_boom := 1.0
var lowest_feet := INF
var track := false

func _initialize() -> void:
	call_deferred("run")

func run() -> void:
	var args := OS.get_cmdline_user_args()
	var index := args.find("--evidence")
	if index >= 0 and index + 1 < args.size():
		output = args[index + 1]
	rendered = DisplayServer.get_name() != "headless"
	if rendered:
		RenderingServer.frame_post_draw.connect(record_draw)

	var room: Node3D
	var scene := load(SCENE) as PackedScene if ResourceLoader.exists(SCENE) else null
	if scene != null:
		room = scene.instantiate()
		root.add_child(room)
		player = room.get_node_or_null("Operator")
	if player == null:
		player = Player.new()
		for action in ["left", "right", "forward", "back", "run", "aim", "fire"]:
			if not InputMap.has_action(action):
				InputMap.add_action(action)
		player.position = START
		root.add_child(player)

	var adapter := load(ADAPTER) as Script if ResourceLoader.exists(ADAPTER) else null
	expect("coordinate conversion", adapter != null and adapter.call("z_up_to_y_up", Vector3(2, 3, 5)) == Vector3(2, 5, -3))
	var environment: Node3D = room.get_node_or_null("Environment") if room != null else null
	var solid: StaticBody3D = environment.get_node_or_null("Collision") if environment != null else null
	var meshes: Array = environment.find_children("*", "MeshInstance3D", true, false) if environment != null else []
	var mesh := meshes[0] as MeshInstance3D if not meshes.is_empty() else null
	var material := mesh.get_active_material(0) as StandardMaterial3D if mesh != null else null
	var atlas := material.albedo_texture if material != null else null
	var vertices: Array = mesh.mesh.surface_get_arrays(0)[Mesh.ARRAY_VERTEX] if mesh != null else []
	var uvs: Array = mesh.mesh.surface_get_arrays(0)[Mesh.ARRAY_TEX_UV] if mesh != null else []
	expect("textured GLB and UV import", atlas != null and atlas.get_size().x > 0 and atlas.get_size().y > 0
		and not vertices.is_empty() and uvs.size() == vertices.size())
	var fixture := args.find("--reconstruction")
	var atlas_path := args[fixture + 1].path_join("projected_atlas.png") if fixture >= 0 and fixture + 1 < args.size() else ""
	var expected_collision_count := 0
	var collision_payload = JSON.parse_string(FileAccess.get_file_as_string(atlas_path.get_base_dir().path_join("collision.json")))
	if collision_payload is Dictionary and collision_payload.get("boxes") is Array:
		expected_collision_count = collision_payload.boxes.size()
	expect("embedded atlas pixel-matches standalone projection", atlas != null and atlas_matches(atlas, atlas_path))
	if mesh != null:
		# The independent visual triangles are query-only. Player and camera see JSON layer 1.
		mesh.create_trimesh_collision()
		var probe := mesh.get_child(mesh.get_child_count() - 1) as StaticBody3D
		probe.collision_layer = VISUAL_PROBE
		probe.collision_mask = 0
	await ticks(12)
	if rendered:
		expect("1280x720 viewport", root.get_texture().get_size() == Vector2(1280, 720))
	var floor_hit := ray(Vector3(2.5, 0.3, -2.68), Vector3(2.5, -0.2, -2.68), WORLD)
	expect("all JSON colliders and real floor contact", solid != null and expected_collision_count > 0
		and solid.get_child_count() == expected_collision_count
		and floor_hit.get("collider") == solid and player.is_on_floor())
	compare_surface("doorway floor", Vector3(2.65, 0.25, -2.68), Vector3(2.65, -0.2, -2.68), 0.08)
	compare_surface("partition wall", Vector3(2.50, 1.25, -1.3), Vector3(3.02, 1.25, -1.3), 0.13)
	compare_surface("landing", Vector3(4.9, 1.4, -3.3), Vector3(4.9, 0.7, -3.3), 0.08)
	report.alignment["stair approach floor gap"] = probe_surfaces(Vector3(4.9, 0.12, -0.65), Vector3(4.9, -0.15, -0.65))
	report.alignment["early top tread"] = probe_surfaces(Vector3(4.9, 1.2, -2.52), Vector3(4.9, 0.5, -2.52))

	report.alignment["doorway voxel protrusion"] = probe_surfaces(Vector3(2.75, 0.6, -2.85), Vector3(3.25, 0.6, -2.85))
	report.alignment["landing side floor"] = probe_surfaces(Vector3(5.7, 0.15, -4.55), Vector3(5.7, -0.15, -4.55))
	track = true
	record_position("start")
	player.yaw = -PI / 2
	await ticks(3)
	await capture("01-doorway.png")
	await move("forward", 37)
	record_position("through doorway")
	expect("doorway traversal under movement input", player.position.x > 3.45
		and absf(player.position.z - START.z) < 0.12 and player.is_on_floor())
	# Follow the east room's supported floor strip around to the first tread.
	player.yaw = PI
	await move("forward", 32)
	record_position("approach turn")
	player.yaw = -PI / 2
	await move("forward", 30)
	record_position("stair toe")
	player.yaw = 0
	player.pitch = -0.29
	await ticks(2)
	await capture("02-stair-foot.png")
	var stair_heights: Array[float] = []
	await move("forward", 42, stair_heights)
	record_position("landing")
	await capture("03-landing.png")
	expect("stair traversal reaches supported landing", player.position.y > 0.95
		and player.position.z < -2.95 and player.position.z > -4.05 and player.is_on_floor())
	var treads: Array[float] = []
	for height in [0.2, 0.4, 0.6, 0.8, 1.0]:
		if stair_heights.any(func(sample: float) -> bool: return absf(sample - height) < 0.015):
			treads.append(height)
	report["grounded_tread_elevations_m"] = treads
	expect("stair traversal contacts all five collision levels", treads.size() == 5)
	expect("continuous route stays above the floor", lowest_feet > -0.035 and player.is_on_floor())

	report["lowest_route_feet_y_m"] = lowest_feet
	track = false
	player.position = Vector3(2.62, 0.05, -1.65)
	player.velocity = Vector3.ZERO
	player.yaw = -PI / 2
	player.pitch = 0
	await ticks(12)
	track = true
	await move("forward", 40)
	record_position("wall stop")
	expect("solid partition stops player outside doorway", player.position.x > 2.45
		and player.position.x < 2.71 and player.is_on_floor())
	# The camera's requested boom now crosses the same solid partition.
	player.yaw = PI / 2
	await ticks(8)
	var blocked := player.camera_fraction < 0.28
	report["wall_obstruction_boom_fraction"] = player.camera_fraction
	await capture("04-wall-camera.png")
	expect("camera boom retracts and camera sphere stays clear", blocked and camera_contacts == 0)
	expect("camera sphere clears the visible mesh", camera_visual_contacts == 0)
	report["camera"] = {"samples": camera_samples, "json_collider_overlaps": camera_contacts,
		"visual_mesh_overlaps": camera_visual_contacts, "minimum_boom_fraction": shortest_boom}
	finish()

func atlas_matches(texture: Texture2D, path: String) -> bool:
	if path.is_empty():
		return false
	var reference := Image.load_from_file(path)
	var imported := texture.get_image()
	if reference == null or reference.is_empty() or imported == null or reference.get_size() != imported.get_size():
		return false
	if imported.is_compressed() and imported.decompress() != OK:
		return false
	reference.convert(Image.FORMAT_RGBA8)
	imported.convert(Image.FORMAT_RGBA8)
	imported.clear_mipmaps()
	return reference.get_data() == imported.get_data()

func ray(from: Vector3, to: Vector3, layer: int) -> Dictionary:
	var query := PhysicsRayQueryParameters3D.create(from, to, layer)
	query.hit_back_faces = true
	return player.get_world_3d().direct_space_state.intersect_ray(query)

func probe_surfaces(from: Vector3, to: Vector3) -> Dictionary:
	var collision := ray(from, to, WORLD)
	var visible := ray(from, to, VISUAL_PROBE)
	var result := {"collision": coords(collision.position) if not collision.is_empty() else null,
		"visual": coords(visible.position) if not visible.is_empty() else null}
	if not collision.is_empty() and not visible.is_empty():
		result["distance_m"] = collision.position.distance_to(visible.position)
	return result

func compare_surface(label: String, from: Vector3, to: Vector3, tolerance: float) -> void:
	var sample := probe_surfaces(from, to)
	report.alignment[label] = sample
	expect(label + " mesh/collision alignment", sample.has("distance_m") and sample.distance_m <= tolerance)

func coords(point: Vector3) -> Array:
	return [point.x, point.y, point.z]

func record_position(label: String) -> void:
	report.positions[label] = coords(player.position)

func expect(label: String, passed: bool) -> void:
	report.checks[label] = passed
	print(("PASS " if passed else "FAIL ") + label)

func ticks(count: int) -> void:
	for tick in count:
		await physics_frame
		if track:
			var query := PhysicsShapeQueryParameters3D.new()
			query.shape = player.boom_shape
			query.transform.origin = player.camera.global_position
			query.collision_mask = WORLD
			if not player.get_world_3d().direct_space_state.intersect_shape(query, 1).is_empty():
				camera_contacts += 1
			query.collision_mask = VISUAL_PROBE
			if not player.get_world_3d().direct_space_state.intersect_shape(query, 1).is_empty():
				camera_visual_contacts += 1
			camera_samples += 1
			shortest_boom = minf(shortest_boom, player.camera_fraction)
			lowest_feet = minf(lowest_feet, player.position.y)

func move(action: String, count: int, heights: Array[float] = []) -> void:
	Input.action_press(action)
	for tick in count:
		await ticks(1)
		if player.is_on_floor():
			heights.append(player.position.y)
	Input.action_release(action)

func record_draw() -> void:
	var now := Time.get_ticks_usec()
	if first_draw == 0:
		first_draw = now
	if last_draw > 0:
		frame_intervals.append((now - last_draw) / 1000.0)
	last_draw = now

func capture(filename: String) -> void:
	if not rendered or output.is_empty():
		return
	await RenderingServer.frame_post_draw
	var image := root.get_texture().get_image()
	expect("capture " + filename, image.get_size() == Vector2i(1280, 720)
		and image.save_png(output.path_join(filename)) == OK)
	last_draw = 0 # Exclude synchronous PNG encoding stalls from rendering intervals.

func finish() -> void:
	report["input"] = "Godot Input.action_press/release, no physical OS input"
	if rendered:
		var samples := frame_intervals.slice(10)
		samples.sort()
		var sum := 0.0
		for interval in samples:
			sum += interval
		var count := samples.size()
		expect("rendered timing samples recorded", first_draw > 0 and count > 0)
		report["performance"] = {"renderer": RenderingServer.get_current_rendering_driver_name(),
			"first_post_draw_since_engine_start_ms": first_draw / 1000.0, "samples": count,
			"warmup_intervals_excluded": 10,
			"mean_ms": sum / count if count > 0 else null,
			"p50_ms": samples[ceili(count * 0.50) - 1] if count > 0 else null,
			"p95_ms": samples[ceili(count * 0.95) - 1] if count > 0 else null,
			"max_ms": samples.back() if count > 0 else null}
	var failures: int = report.checks.values().count(false)
	report["failures"] = failures
	if not output.is_empty():
		var file := FileAccess.open(output.path_join("route.json"), FileAccess.WRITE)
		if file == null:
			push_error("Cannot write route evidence")
			quit(2)
			return
		file.store_string(JSON.stringify(report, "  "))
		file.close()
	print("ENV-001 failures: ", failures)
	quit(0 if failures == 0 else 1)


