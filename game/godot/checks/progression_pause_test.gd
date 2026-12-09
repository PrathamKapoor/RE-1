extends SceneTree

var failures := 0

func _initialize() -> void:
	call_deferred("run")

func run() -> void:
	for scene_path in ["res://progression.tscn", "res://reconstruction_progression.tscn"]:
		var scene := (load(scene_path) as PackedScene).instantiate()
		root.add_child(scene)
		await tick()
		var initial_state: Dictionary = scene.state.snapshot()

		send_escape(true)
		await tick()
		expect(scene.paused and not scene.player.active, "%s pauses on physical Escape" % scene.name)
		expect(scene.hud.prompt.is_visible_in_tree() and scene.hud.prompt.text == "Paused  /  Esc to resume",
			"%s shows the pause prompt" % scene.name)

		send_escape(true, true)
		send_escape(false)
		await tick()
		expect(scene.paused and scene.state.snapshot() == initial_state,
			"%s stays paused through key repeat and release" % scene.name)

		send_escape(true)
		send_escape(false)
		await tick()
		expect(not scene.paused and scene.player.active and "Esc to resume" not in scene.hud.prompt.text,
			"%s resumes and clears the pause prompt on the next press" % scene.name)
		scene.free()
	print("Progression pause failures: ", failures)
	quit(int(failures > 0))

func tick() -> void:
	await physics_frame
	await physics_frame

func send_escape(pressed: bool, echo := false) -> void:
	var event := InputEventKey.new()
	event.keycode = KEY_ESCAPE
	event.physical_keycode = KEY_ESCAPE
	event.pressed = pressed
	event.echo = echo
	Input.parse_input_event(event)
	Input.flush_buffered_events()

func expect(passed: bool, label: String) -> void:
	print(("PASS " if passed else "FAIL ") + label)
	failures += int(not passed)
