extends SceneTree

var checks := {}

func _initialize() -> void:
	call_deferred("run")

func expect(condition: bool, label: String) -> void:
	checks[label] = condition
	print("PASS: " if condition else "FAIL: ", label)

func run() -> void:
	var args := OS.get_cmdline_user_args()
	var output := ""
	var index := args.find("--evidence")
	if index >= 0 and index + 1 < args.size():
		output = args[index + 1]
		DirAccess.make_dir_recursive_absolute(output)
	var mansion: Node3D = load("res://mansion.tscn").instantiate()
	root.add_child(mansion)
	mansion.acceptance_telemetry_path = output
	await frames(8)
	var first: Dictionary = read_live(output)
	expect(first.get("room") == "entrance" and first.get("paused") == false
		and first.get("ui_mode") == "none", "telemetry reads live entrance state")
	expect(first.get("enemy_position", []).size() == 3
		and first.get("camera_position", []).size() == 3
		and first.get("camera_base", []).size() == 3,
		"telemetry exposes steward, camera, and shoulder-anchor positions without changing them")
	var before: Vector3 = mansion.player.position
	Input.action_press("forward")
	await frames(20)
	Input.action_release("forward")
	await frames(8)
	var moved: Dictionary = read_live(output)
	expect(moved.get("position") != first.get("position")
		and mansion.player.position.distance_to(before) > 0.5, "telemetry observes real movement without a checkpoint")
	mansion.ui.show_pause()
	await frames(8)
	var paused: Dictionary = read_live(output)
	expect(paused.get("paused") == true and paused.get("ui_mode") == "pause",
		"telemetry observes pause and interface state")
	mansion.write_acceptance_performance()
	var performance_path := output.path_join("performance.json")
	var performance: Dictionary = JSON.parse_string(FileAccess.get_file_as_string(performance_path))
	expect(performance.get("sample_count", 0) > 0
		and performance.get("average_fps", 0.0) > 0.0
		and performance.get("frame_time_p99_ms", 0.0) >= performance.get("frame_time_p95_ms", 0.0)
		and performance.get("startup_to_first_frame_ms", 0.0) > 0.0
		and performance.get("memory_static_peak_bytes", 0) > 0,
		"telemetry writes wall-clock frame and memory measurements")
	mansion.audio.shutdown()
	OS.delay_msec(120)
	mansion.queue_free()
	var failures := checks.values().count(false)
	print("MANSION-TELEMETRY failures: ", failures)
	quit(1 if failures else 0)

func read_live(output: String) -> Dictionary:
	var latest := ""
	for filename in DirAccess.get_files_at(output):
		if filename.length() == 58 and filename.ends_with(".json") and filename > latest:
			latest = filename
	if latest.is_empty():
		return {}
	var parsed: Variant = JSON.parse_string(FileAccess.get_file_as_string(output.path_join(latest)))
	return parsed if parsed is Dictionary else {}

func frames(count: int) -> void:
	for index in count:
		await physics_frame
