extends SceneTree

const SCENE := "res://progression.tscn"
var slice: Node3D
var checks := {}
var output := ""
var screenshots: Array[String] = []
var intervals: Array[float] = []
var first_draw := 0
var last_draw := 0
var committed := {}

func _initialize() -> void:
	call_deferred("run")

func run() -> void:
	var args := OS.get_cmdline_user_args()
	var evidence := args.find("--evidence")
	if evidence >= 0 and evidence + 1 < args.size():
		output = args[evidence + 1]
	if not ResourceLoader.exists(SCENE):
		expect(false, "controller route requires a separate progression scene")
		finish()
		return
	if DisplayServer.get_name() != "headless":
		RenderingServer.frame_post_draw.connect(record_draw)
	slice = (load(SCENE) as PackedScene).instantiate()
	root.add_child(slice)
	await ticks(6)
	expect(slice.player.is_on_floor(), "native controller grounded at intake")
	await capture("01-intake.png")
	await walk_to(-1.15)
	await strafe_to(-2.25)
	await press("progression_interact")
	expect(slice.state.inventory.get("medkit", 0) == 1, "medkit is collected and stored")
	await strafe_to(0.0)
	await walk_to(-3.0)
	await press("progression_interact")
	await walk_to(-7.0)
	expect(slice.state.room == "stores" and slice.state.doors.stores_gate, "open door traversed under native movement")
	await press("progression_interact")
	expect(slice.state.inventory.has("fuse"), "fuse picked up through interaction input")
	await capture("02-stores-fuse.png")
	await walk_to(-11.1)
	await press("progression_interact")
	await walk_to(-12.5, 42)
	expect(slice.state.room == "stores" and slice.player.position.z > -11.75
		and not slice.state.doors.signal_gate, "locked door physically blocks controller")
	await capture("03-locked-gate.png")
	await walk_to(-2.0)
	await press("progression_interact")
	expect(slice.state.powered and not slice.state.inventory.has("fuse"), "return trip powers relay and consumes fuse")
	await capture("04-powered-relay.png")
	await walk_to(-8.7)
	await strafe_to(1.65)
	await press("progression_interact")
	await press("progression_ammo")
	expect(slice.player.ammo == 12 and not slice.state.inventory.has("ammo_pack"), "charge pack input replenishes controller ammo")
	await strafe_to(0.0)
	await walk_to(-11.1)
	await press("progression_interact")
	await walk_to(-16.6)
	expect(slice.state.room == "signal" and slice.state.doors.signal_gate
		and slice.player.health > 0 and slice.player.health < 100, "powered door traversed and hazard damages player")
	await press("fire")
	expect(slice.player.ammo == 11, "controller fire expends one charge")
	await walk_to(-18.2)
	await press("progression_interact")
	expect(slice.state.completed, "signal beacon activated through input")
	await press("progression_save")
	committed = slice.state.snapshot()
	expect(slice.notice == "Checkpoint saved.", "save key writes checkpoint")
	await capture("05-beacon.png")
	await walk_to(-14.0)
	await ticks(230)
	expect(slice.player.health == 0, "hazard causes controller death")
	await capture("06-death.png")
	await press("progression_reset")
	expect(slice.player.health == 100 and slice.state.room == "intake" and not slice.state.powered
		and not slice.state.doors.signal_gate and slice.state.acquired.is_empty(), "reset key restores the run")
	await press("progression_load")
	expect(slice.state.snapshot() == committed and slice.player.health == committed.health
		and slice.player.ammo == committed.ammo and slice.player.position.is_equal_approx(Vector3(
		committed.position[0], committed.position[1], committed.position[2])), "load key restores the saved run and controller")
	await capture("07-loaded.png")
	await press("progression_medkit")
	expect(slice.player.health == 100 and not slice.state.inventory.has("medkit"), "loaded medkit heals the controller and is consumed")
	if DisplayServer.get_name() != "headless":
		expect(intervals.size() > 20, "real frame draw intervals recorded")
	finish()

func ticks(count: int) -> void:
	for tick in count:
		await physics_frame

func walk_to(z: float, limit: int = 230) -> void:
	await move_axis(z, Vector3.AXIS_Z, "forward", "back", limit)

func strafe_to(x: float) -> void:
	await move_axis(x, Vector3.AXIS_X, "left", "right", 65)

func move_axis(target: float, axis: int, negative_action: String, positive_action: String, limit: int) -> void:
	var moving_negative: bool = slice.player.position[axis] > target
	var action := negative_action if moving_negative else positive_action
	Input.action_press("run")
	Input.action_press(action)
	for tick in limit:
		await physics_frame
		if (slice.player.position[axis] <= target if moving_negative else slice.player.position[axis] >= target):
			break
	Input.action_release(action)
	Input.action_release("run")
	await ticks(3)

func press(action: String) -> void:
	var event := InputEventAction.new()
	event.action = action
	event.pressed = true
	Input.parse_input_event(event)
	Input.flush_buffered_events()
	await ticks(2)
	event = event.duplicate()
	event.pressed = false
	Input.parse_input_event(event)
	Input.flush_buffered_events()
	await ticks(2)

func expect(passed: bool, label: String) -> void:
	checks[label] = passed
	print(("PASS " if passed else "FAIL ") + label)

func record_draw() -> void:
	var now := Time.get_ticks_usec()
	if first_draw == 0:
		first_draw = now
	if last_draw > 0:
		intervals.append((now - last_draw) / 1000.0)
	last_draw = now

func capture(filename: String) -> void:
	if output.is_empty() or DisplayServer.get_name() == "headless":
		return
	await RenderingServer.frame_post_draw
	var image := root.get_texture().get_image()
	var saved := image.get_size() == Vector2i(1280, 720) and image.save_png(output.path_join(filename)) == OK
	expect(saved, "1280x720 capture " + filename)
	if saved:
		screenshots.append(filename)
	last_draw = 0

func finish() -> void:
	var failures := checks.values().count(false)
	var report := {"input": "Godot-injected InputEventAction and Input.action_press/release",
		"physical_os_input": false, "checks": checks, "failures": failures, "screenshots": screenshots}
	if not committed.is_empty():
		report["saved_state"] = committed
	var samples := intervals.slice(10)
	if not samples.is_empty():
		samples.sort()
		var total := 0.0
		for value in samples:
			total += value
		report.performance = {"renderer": RenderingServer.get_current_rendering_driver_name(),
			"adapter": RenderingServer.get_video_adapter_name(), "samples": samples.size(),
			"first_draw_ms": first_draw / 1000.0, "mean_ms": total / samples.size(),
			"p50_ms": samples[ceili(samples.size() * 0.5) - 1],
			"p95_ms": samples[ceili(samples.size() * 0.95) - 1], "max_ms": samples.back(),
			"method": "Wall-clock between frame_post_draw signals, excluding first ten intervals and capture stalls."}
	if not output.is_empty():
		var file := FileAccess.open(output.path_join("route.json"), FileAccess.WRITE)
		if file == null:
			quit(2)
			return
		file.store_string(JSON.stringify(report, "  "))
		file.close()
	print("PROG-001 route failures: ", failures)
	quit(int(failures > 0))
