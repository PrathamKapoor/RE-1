extends SceneTree

const SCENE := "res://reconstruction_progression.tscn"
const Store = preload("res://progression_save.gd")

var slice: Node3D
var output: String
var rendered := false
var report := {"checks": {}, "screenshots": [], "input": "Godot-injected movement and actions; physical OS input not exercised"}
var intervals: Array[float] = []
var first_draw := 0
var last_draw := 0

func _initialize() -> void:
	call_deferred("run")

func run() -> void:
	var args := OS.get_cmdline_user_args()
	var index := args.find("--evidence")
	if index < 0 or index + 1 >= args.size():
		quit(2)
		return
	output = args[index + 1]
	report["process_id"] = OS.get_process_id()
	var restart := args.has("--read-restart")
	var scene := load(SCENE) as PackedScene if ResourceLoader.exists(SCENE) else null
	for check in (["fresh process restores east checkpoint"] if restart else [
		"unpowered door physically blocks eastbound movement", "relay consumes the explored fuse",
		"doorway changes room without teleporting", "west and east checkpoints are immutable"]):
		if scene == null:
			expect(check, false)
	if scene == null:
		finish("restart" if restart else "route")
		return
	rendered = DisplayServer.get_name() != "headless"
	if rendered:
		RenderingServer.frame_post_draw.connect(record_draw)
	slice = scene.instantiate()
	root.add_child(slice)
	await ticks(10)
	if not slice.has_node("Environment/Collision") or not slice.has_node("Operator"):
		expect("reconstructed controller and fixture loaded", false)
		finish("restart" if restart else "route")
		return
	if restart:
		await verify_restart()
		finish("restart")
	else:
		await play_route()
		finish("route")

func play_route() -> void:
	var solid := slice.get_node("Environment/Collision")
	var expected_collision_count := 203
	var args := OS.get_cmdline_user_args()
	var recon_idx := args.find("--reconstruction")
	if recon_idx >= 0 and recon_idx + 1 < args.size():
		var coll_path := args[recon_idx + 1].path_join("collision.json")
		var coll_data: Variant = JSON.parse_string(FileAccess.get_file_as_string(coll_path))
		if coll_data is Dictionary and coll_data.get("boxes") is Array:
			expected_collision_count = coll_data.boxes.size()
	expect("grounded on corrected fixture with expected colliders and opt-in camera mesh",
		expected_collision_count > 0 and solid.get_child_count() == expected_collision_count and slice.player.is_on_floor()
		and slice.player.step_height > 0 and slice.player.camera_collision_mask == 17
		and not slice.get_node("Environment/Visual").find_children("CameraSurface", "StaticBody3D", true, false).is_empty())
	await walk(Vector2(2.50, -2.42))
	await press("progression_interact")
	expect("unpowered door reports relay prerequisite", "relay" in slice.notice.to_lower())
	await walk(Vector2(3.6, -2.42), 35)
	expect("unpowered door physically blocks eastbound movement",
		slice.state.room == "west" and slice.player.position.x < 2.66 and not slice.state.doors.partition)
	await capture("01-locked-door.png")
	await walk(Vector2(2.15, -2.42))
	await walk(Vector2(2.15, -1.25))
	await walk(Vector2(1.55, -1.25))
	await press("progression_interact")
	await walk(Vector2(0.65, -1.25))
	await press("progression_interact")
	await walk(Vector2(0.65, -4.18))
	await press("progression_interact")
	expect("two occupied slots prevent taking the fuse",
		slice.state.inventory == {"medkit": 1, "ammo_pack": 1} and not slice.state.acquired.has("west_fuse")
		and "full" in slice.notice.to_lower())
	await press("progression_ammo")
	await press("progression_interact")
	expect("collecting the fuse alone leaves the gate locked", slice.state.inventory.has("fuse")
		and not slice.state.powered and not slice.state.doors.partition)
	await capture("02-fuse.png")
	await walk(Vector2(0.65, -2.42))
	await walk(Vector2(1.91, -2.42))
	await press("progression_interact")
	expect("relay consumes the explored fuse", slice.state.powered and not slice.state.inventory.has("fuse")
		and slice.state.acquired.has("west_fuse") and not slice.state.doors.partition)
	await capture("03-powered-relay.png")
	await press("progression_save")
	var west_path := Store.latest_path(slice.state)
	var west_bytes := FileAccess.get_file_as_string(west_path)
	var west: Variant = JSON.parse_string(west_bytes)
	expect("west checkpoint records the powered relay and closed door", west is Dictionary
		and west.room == "west" and west.powered and not west.doors.partition)
	await walk(Vector2(2.53, -2.42))
	await press("progression_interact")
	var crossing := await walk(Vector2(3.67, -2.42))
	report["crossing"] = crossing
	expect("doorway changes room without teleporting", crossing.changes == 1 and crossing.max_step < 0.10
		and slice.state.room == "east" and slice.player.position.x > 3.58 and slice.player.is_on_floor())
	await press("progression_interact")
	expect("east pickup is available after crossing", slice.state.acquired.has("east_charge")
		and slice.state.inventory == {"medkit": 1, "ammo_pack": 1})
	slice.player.damage(25)
	await press("fire")
	slice.player.yaw = -1.32
	slice.player.pitch = -0.15
	await ticks(3)
	await press("progression_save")
	var east_path := Store.latest_path(slice.state)
	var east: Variant = JSON.parse_string(FileAccess.get_file_as_string(east_path))
	report["checkpoints"] = {"west": west, "east": east, "west_path": west_path, "east_path": east_path}
	expect("west and east checkpoints are immutable", east_path != west_path and not west_bytes.is_empty()
		and FileAccess.get_file_as_string(west_path) == west_bytes and east is Dictionary
		and east.room == "east" and east.health == 75 and east.ammo == 11 and east.doors.partition)
	await capture("04-east-checkpoint.png")
	var return_crossing := await walk(Vector2(2.55, -2.42))
	expect("open doorway also permits continuous westbound movement", return_crossing.changes == 1
		and return_crossing.max_step < 0.10 and slice.state.room == "west")
	await press("progression_load")
	expect("load action restores room and physical panel", slice.state.room == "east"
		and slice.get_node("World/PartitionDoor").collision_layer == 0)

func verify_restart() -> void:
	var latest := Store.latest_path(slice.state)
	var bytes := FileAccess.get_file_as_string(latest)
	var committed: Variant = JSON.parse_string(bytes)
	expect("fresh process starts west with a closed door", slice.state.room == "west"
		and slice.state.acquired.is_empty() and slice.get_node("World/PartitionDoor").collision_layer == 1)
	await press("progression_load")
	var live: Dictionary = slice.state.snapshot()
	report["restored"] = live
	expect("fresh process restores east checkpoint", committed is Dictionary
		and live.room == "east" and live.powered and live.doors.partition
		and live.acquired == {"west_fuse": true, "west_med": true, "west_charge": true, "east_charge": true}
		and live.inventory == {"medkit": 1, "ammo_pack": 1} and slice.player.health == 75
		and slice.player.ammo == 11 and is_equal_approx(slice.player.yaw, -1.32)
		and is_equal_approx(slice.player.pitch, -0.15) and slice.player.position.is_equal_approx(Vector3(
			committed.position[0], committed.position[1], committed.position[2]))
		and slice.get_node("World/PartitionDoor").collision_layer == 0)
	expect("snapshot private to reconstructed layout", not preload("res://progression_state.gd").new().restore(live))
	var forged := live.duplicate(true)
	forged.doors.partition = false
	expect("east snapshot with a closed prerequisite door is rejected", not slice.state.restore(forged))
	forged = live.duplicate(true)
	forged.powered = false
	expect("open unpowered door is rejected", not slice.state.restore(forged))
	forged = live.duplicate(true)
	forged.position[0] = 2.5
	expect("room and pose disagreement is rejected", not slice.state.restore(forged))
	forged = live.duplicate(true)
	forged.position = [4.9, 0.0, -3.4]
	expect("pose embedded under the reconstructed landing is rejected", not slice.state.restore(forged))
	var next_name := "%020d-%s.json" % [latest.get_file().left(20).to_int() + 1, "0".repeat(32)]
	var bad_path := latest.get_base_dir().path_join(next_name)
	write_text(bad_path, "{broken json")
	expect("corrupt checkpoint leaves live state unchanged",
		Store.load_into(slice.state) == ERR_FILE_CORRUPT and slice.state.snapshot() == live)
	forged = live.duplicate(true)
	forged.version = 99
	write_text(bad_path, JSON.stringify(forged))
	expect("incompatible checkpoint leaves live state unchanged",
		Store.load_into(slice.state) == ERR_FILE_UNRECOGNIZED and slice.state.snapshot() == live)
	DirAccess.remove_absolute(bad_path)
	expect("last valid checkpoint survives rejected revisions", FileAccess.get_file_as_string(latest) == bytes
		and Store.load_into(slice.state) == OK)

func walk(target: Vector2, limit: int = 110) -> Dictionary:
	var previous: Vector3 = slice.player.position
	var room: String = slice.state.room
	var offset := target - Vector2(previous.x, previous.z)
	var direction := offset.normalized()
	slice.player.yaw = atan2(-direction.x, -direction.y)
	var result := {"changes": 0, "max_step": 0.0}
	Input.action_press("forward")
	for tick in limit:
		await physics_frame
		var now: Vector3 = slice.player.position
		result.max_step = maxf(result.max_step, previous.distance_to(now))
		if room != slice.state.room:
			result.changes += 1
			room = slice.state.room
		previous = now
		if direction.dot(target - Vector2(now.x, now.z)) <= 0.035:
			break
	Input.action_release("forward")
	await ticks(3)
	return result

func press(action: String) -> void:
	for pressed in [true, false]:
		var event := InputEventAction.new()
		event.action = action
		event.pressed = pressed
		Input.parse_input_event(event)
		Input.flush_buffered_events()
		await ticks(2)

func ticks(count: int) -> void:
	for tick in count:
		await physics_frame

func expect(label: String, passed: bool) -> void:
	report.checks[label] = passed
	print(("PASS " if passed else "FAIL ") + label)

func record_draw() -> void:
	var now := Time.get_ticks_usec()
	if first_draw == 0:
		first_draw = now
	if last_draw > 0:
		intervals.append((now - last_draw) / 1000.0)
	last_draw = now

func capture(filename: String) -> void:
	if not rendered:
		return
	await RenderingServer.frame_post_draw
	var image := root.get_texture().get_image()
	var saved := image.get_size() == Vector2i(1280, 720) and image.save_png(output.path_join(filename)) == OK
	expect("1280x720 capture " + filename, saved)
	if saved:
		report.screenshots.append(filename)
	last_draw = 0

func write_text(path: String, content: String) -> void:
	var file := FileAccess.open(path, FileAccess.WRITE)
	if file != null:
		file.store_string(content)
		file.close()

func finish(phase: String) -> void:
	if rendered:
		var samples := intervals.slice(10)
		samples.sort()
		expect("real render frame timing recorded", samples.size() > 20)
		if not samples.is_empty():
			report["performance"] = {"driver": RenderingServer.get_current_rendering_driver_name(),
				"first_post_draw_ms": first_draw / 1000.0, "samples": samples.size(),
				"warmup_intervals_excluded": 10, "p50_ms": samples[ceili(samples.size() * 0.50) - 1],
				"p95_ms": samples[ceili(samples.size() * 0.95) - 1], "max_ms": samples.back()}
	report["failures"] = report.checks.values().count(false)
	write_text(output.path_join(phase + ".json"), JSON.stringify(report, "  ", true, true))
	print("UNIFY-001 ", phase, " failures: ", report.failures)
	quit(0 if report.failures == 0 else 1)
