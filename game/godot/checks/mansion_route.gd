extends SceneTree

const Store = preload("res://progression_save.gd")
const MansionLayout = preload("res://mansion_layout.gd")
var mansion: Node3D
var output := ""
var report := {"input": "Godot-injected movement/actions; no teleports or item grants", "checks": {}, "screenshots": [], "transitions": 0}
var rendered := false
var started_msec := 0
var first_capture_ms := -1
var frame_samples: Array[float] = []
var peak_static_memory := 0
var measuring := true

func _initialize() -> void:
	started_msec = Time.get_ticks_msec()
	call_deferred("run")

func _process(delta: float) -> bool:
	if rendered and measuring:
		frame_samples.append(delta * 1000.0)
		peak_static_memory = maxi(peak_static_memory,
			int(Performance.get_monitor(Performance.MEMORY_STATIC)))
	return false

func run() -> void:
	var args := OS.get_cmdline_user_args()
	var index := args.find("--evidence")
	if index < 0 or index + 1 >= args.size():
		quit(2)
		return
	output = args[index + 1]
	DirAccess.make_dir_recursive_absolute(output)
	rendered = DisplayServer.get_name() != "headless"
	mansion = load("res://mansion.tscn").instantiate()
	root.add_child(mansion)
	await ticks(10)
	expect(mansion.player.is_on_floor(), "fresh launch grounds player in entrance")
	await capture("01-entrance.png")
	await go(Vector3(-2.4, 0, 0))
	await open("dining_double", Vector3(-3.5, 0, 0))
	await go(Vector3(-4.5, 0, 0))
	await go(Vector3(-4.5, 0, 2.4))
	await take("dining_fuse", Vector3(-7.0, 0, 1.8))
	await go(Vector3(-4.5, 0, 1.8))
	await go(Vector3(-4.5, 0, -2.0))
	await go(Vector3(-7.0, 0, -2.0))
	await open("service_passage", Vector3(-7.0, 0, -4.0))
	await go(Vector3(-7.0, 0, -7.0))
	await open("storage_door", Vector3(-10.5, 0, -7.0))
	await take("storage_iron_key", Vector3(-14.0, 0, -7.0))
	await go(Vector3(-10.5, 0, -7.0))
	await go(Vector3(-7.0, 0, -7.0))
	await open("library_lock", Vector3(-7.0, 0, -10.0))
	expect(not mansion.state.inventory.has("iron_key"), "library key is consumed on unlock")
	await go(Vector3(-7.0, 0, -11.8))
	await go(Vector3(-5.5, 0, -11.8))
	await go(Vector3(-5.5, 0, -13.5))
	await take("study_emblem", Vector3(-7.0, 0, -13.5))
	await go(Vector3(-5.0, 0, -13.5))
	await press("progression_interact")
	expect(not mansion.state.acquired.has("library_charge") and "full" in mansion.notice.to_lower(),
		"limited inventory rejects extra resource while full")
	await go(Vector3(-3.9, 0, -13.5))
	await open("study_arch", Vector3(-3.5, 0, -13.5))
	await go(Vector3(-3.8, 0, -13.5))
	await go(Vector3(0.0, 1.08, -13.5), 420)
	expect(mansion.state.room == "landing" and mansion.player.position.y > 0.95,
		"study steps lead continuously to upper landing")
	await go(Vector3(2.6, 1.08, -13.5))
	await press("progression_interact")
	expect(not mansion.state.doors.signal_gate and "power" in mansion.notice.to_lower(),
		"safe door rejects missing relay power")
	await capture("02-upper-locked.png")
	await go(Vector3(-3.5, 0, -13.5), 420)
	await go(Vector3(-5.5, 0, -13.5))
	await go(Vector3(-5.5, 0, -11.8))
	await go(Vector3(-7.0, 0, -11.8))
	await go(Vector3(-7.0, 0, -7.0))
	await go(Vector3(-7.0, 0, -4.0))
	await go(Vector3(-7.0, 0, -2.0))
	await go(Vector3(-4.5, 0, -2.0))
	await go(Vector3(-4.5, 0, 0.0))
	await go(Vector3(-3.5, 0, 0.0))
	await go(Vector3(1.9, 0, 0.5))
	await press("progression_interact")
	expect(mansion.state.powered and not mansion.state.inventory.has("fuse"),
		"entrance relay consumes fuse and powers safe door")
	await capture("03-relay-powered.png")
	await open("landing_stairs", Vector3(0, 0, -4.0))
	await go(Vector3(0.0, 1.08, -10.0), 520)
	expect(mansion.state.room == "landing" and mansion.player.position.y > 0.95,
		"main staircase is physically traversable")
	await open("signal_gate", Vector3(3.5, 1.08, -13.5))
	await go(Vector3(7.0, 1.08, -14.8))
	await press("progression_interact")
	expect(mansion.state.completed, "safe-room exploration objective completes")
	await capture("04-safe-room.png")
	await press("progression_save")
	var latest := Store.latest_path(mansion.state)
	var saved: Variant = JSON.parse_string(FileAccess.get_file_as_string(latest))
	expect(saved is Dictionary and saved.room == "safe" and saved.powered and saved.completed,
		"saved checkpoint records powered safe-room completion")
	var checkpoint := Vector3(saved.position[0], saved.position[1], saved.position[2])
	await go(Vector3(5.0, 1.08, -12.0))
	await press("progression_load")
	expect(mansion.state.room == "safe" and mansion.state.completed
		and mansion.player.position.distance_to(checkpoint) < 0.05,
		"load restores actual safe-room checkpoint")
	await press("progression_pause")
	expect(mansion.paused, "pause stops gameplay")
	await press("progression_pause")
	expect(not mansion.paused, "resume restores gameplay")
	await capture("05-checkpoint-restored.png")
	finish()

func go(at: Vector3, limit: int = 260) -> bool:
	var target := Vector2(at.x, at.z)
	var offset := target - Vector2(mansion.player.position.x, mansion.player.position.z)
	var direction := offset.normalized()
	var heading := atan2(-direction.x, -direction.y)
	mansion.player.yaw = heading
	Input.action_press("forward")
	var reached := false
	for tick in limit:
		await physics_frame
		var now := Vector2(mansion.player.position.x, mansion.player.position.z)
		if direction.dot(target - now) <= 0.08:
			reached = true
			break
	Input.action_release("forward")
	await ticks(3)
	expect(reached, "walk to " + str(at) + " from " + str(mansion.player.position))
	return reached

func approach(at: Vector3, clearance: float = 1.0) -> void:
	var offset: Vector3 = mansion.player.position - at
	if offset.length() > clearance:
		await go(at + offset.normalized() * clearance)

func open(id: String, at: Vector3) -> void:
	await approach(at)
	await press("progression_interact")
	print("OPEN_ATTEMPT ", id, " room=", mansion.state.room, " notice=", mansion.notice,
		" target=", mansion.interaction_target(), " position=", mansion.player.position)
	expect(mansion.state.doors[id], "open " + id)

func take(id: String, at: Vector3) -> void:
	await approach(at, 0.60)
	await press("progression_interact")
	expect(mansion.state.acquired.has(id), "collect " + id)
	await capture(id + ".png")

func press(action: String) -> void:
	while not mansion.pending.is_empty():
		await ticks(1)
	for pressed in [true, false]:
		var event := InputEventAction.new()
		event.action = action
		event.pressed = pressed
		Input.parse_input_event(event)
		Input.flush_buffered_events()
		await ticks(2)
	while not mansion.pending.is_empty():
		await ticks(1)

func ticks(count: int) -> void:
	for tick in count:
		await physics_frame

func capture(filename: String) -> void:
	if not rendered:
		return
	if first_capture_ms < 0:
		first_capture_ms = Time.get_ticks_msec() - started_msec
	await RenderingServer.frame_post_draw
	var image := root.get_texture().get_image()
	var ok := image.get_size() == Vector2i(1280, 720) and image.save_png(output.path_join(filename)) == OK
	expect(ok, "capture " + filename)
	if ok:
		report.screenshots.append(filename)

func expect(condition: bool, label: String) -> void:
	report.checks[label] = condition
	print("PASS: " if condition else "FAIL: ", label)

func performance_report() -> Dictionary:
	measuring = false
	if not rendered or frame_samples.is_empty():
		return {"mode": "headless_not_measured"}
	var samples := frame_samples.duplicate()
	samples.sort()
	var total := 0.0
	var spikes := 0
	for sample in samples:
		total += sample
		if sample > 50.0:
			spikes += 1
	var average := total / samples.size()
	return {
		"mode": "native_real_time", "sample_count": samples.size(),
		"average_frame_ms": average, "average_fps": 1000.0 / average,
		"p95_frame_ms": samples[int((samples.size() - 1) * 0.95)],
		"p99_frame_ms": samples[int((samples.size() - 1) * 0.99)],
		"maximum_frame_ms": samples[-1], "spikes_over_50ms": spikes,
		"peak_static_memory_bytes": peak_static_memory,
		"first_capture_ms": first_capture_ms,
		"fixed_fps_argument": OS.get_cmdline_args().has("--fixed-fps"),
	}

func finish() -> void:
	report["failures"] = report.checks.values().count(false)
	report["final"] = mansion.state.snapshot()
	report["performance"] = performance_report()
	var file := FileAccess.open(output.path_join("route.json"), FileAccess.WRITE)
	file.store_string(JSON.stringify(report, "  ", true, true))
	file.close()
	print("MANSION-ROUTE failures: ", report.failures)
	mansion.audio.shutdown()
	OS.delay_msec(120)
	mansion.queue_free()
	quit(1 if report.failures else 0)
