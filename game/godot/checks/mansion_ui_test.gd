extends SceneTree

const Store = preload("res://progression_save.gd")
var mansion: Node3D
var checks := {}
var output := ""

func _initialize() -> void:
	call_deferred("run")

func expect(condition: bool, label: String) -> void:
	checks[label] = condition
	print("PASS: " if condition else "FAIL: ", label)

func run() -> void:
	var args := OS.get_cmdline_user_args()
	var index := args.find("--evidence")
	if index >= 0 and index + 1 < args.size():
		output = args[index + 1]
		DirAccess.make_dir_recursive_absolute(output)
	mansion = load("res://mansion.tscn").instantiate()
	root.add_child(mansion)
	await frames(8)
	expect(mansion.ui.mode == "none" and not mansion.paused, "scripted launch starts in gameplay")
	mansion.ui.show_main()
	await frames(2)
	expect(mansion.ui.mode == "main" and mansion.paused and mansion.ui.root.visible,
		"main menu pauses gameplay and displays its actual surface")
	await capture("01-main-menu.png")
	mansion.ui.start_new_game()
	await frames(2)
	expect(mansion.ui.mode == "none" and not mansion.paused, "New Game enters gameplay")
	await press_action("progression_pause")
	expect(mansion.ui.mode == "pause" and mansion.paused, "Escape opens pause through real input routing")
	await press_action("progression_pause")
	expect(mansion.ui.mode == "none" and not mansion.paused, "Escape resumes gameplay")
	await press_key(KEY_TAB)
	expect(mansion.ui.mode == "inventory" and mansion.paused, "Tab opens inventory through real input routing")
	await press_key(KEY_TAB)
	expect(mansion.ui.mode == "none" and not mansion.paused, "Tab closes inventory")

	mansion.state.room = "safe"
	mansion.state.inventory = {"medkit": 1, "ammo_pack": 1}
	mansion.ui.show_inventory("none")
	await frames(2)
	var inspect := find_button(mansion.ui.root, "Inspect")
	expect(inspect != null, "inventory exposes item inspection buttons")
	expect(mansion.ui.root.get_viewport().gui_get_focus_owner() == inspect,
		"inventory focuses the first action for physical keyboard navigation")
	inspect.grab_focus()
	await press_key(KEY_TAB)
	expect(mansion.ui.mode == "none" and not mansion.paused,
		"Tab closes inventory even when an item button has focus")
	mansion.ui.show_inventory("none")
	await frames(2)
	mansion.store_item("medkit")
	expect(mansion.state.storage.get("medkit") == 1 and not mansion.state.inventory.has("medkit"),
		"inventory Store moves a resource into safe-room storage")
	mansion.retrieve_item("medkit")
	expect(mansion.state.inventory.get("medkit") == 1 and mansion.state.storage.is_empty(),
		"Retrieve returns the resource to a compatible inventory slot")
	mansion.player.health = 100
	mansion.state.health = 100
	mansion.ui.use_item("medkit")
	expect(mansion.state.inventory.get("medkit") == 1 and "unavailable" in mansion.ui.feedback.text,
		"inventory explains why a full-health medkit cannot be used")
	mansion.player.health = 50
	mansion.state.health = 50
	mansion.use_inventory_item("medkit")
	expect(mansion.player.health == 80 and not mansion.state.inventory.has("medkit"),
		"Use consumes a medkit and restores actual health")
	await capture("02-inventory-storage.png")
	mansion.ui.show_settings("pause")
	mansion.set_mouse_sensitivity(0.004)
	mansion.set_field_of_view(75)
	expect(is_equal_approx(mansion.player.settings.x, 0.004) and mansion.player.settings.y == 75,
		"settings update live mouse sensitivity and FOV")
	mansion.ui.show_journal("pause")
	expect(mansion.ui.mode == "journal", "journal displays current objectives and clues")

	mansion.ui.start_new_game()
	mansion.save_checkpoint()
	expect(not Store.latest_path(mansion.state).is_empty() and mansion.notice == "Checkpoint saved.",
		"menu Save writes a real checkpoint")
	var saved_position: Vector3 = mansion.player.position
	mansion.player.position += Vector3(1.0, 0, 0)
	mansion.state.position = mansion.player.position
	mansion.player.shots = 3
	mansion.player.humanoid.death_played = true
	mansion.continue_game()
	expect(mansion.player.position.distance_to(saved_position) < 0.05 and mansion.player.shots == 0 \
		and not mansion.player.humanoid.death_played, "menu Load restores position and clean character state")
	mansion.player.health = 0
	mansion.state.health = 0
	await frames(2)
	expect(mansion.ui.mode == "death" and mansion.paused, "death opens retry interface and suspends play")
	await capture("03-death-retry.png")
	mansion.ui.continue_game()
	await frames(2)
	expect(mansion.player.health == 100 and mansion.ui.mode == "none" and not mansion.paused,
		"death retry loads checkpoint and resumes gameplay")
	var failures := checks.values().count(false)
	if not output.is_empty():
		var file := FileAccess.open(output.path_join("ui.json"), FileAccess.WRITE)
		file.store_string(JSON.stringify({"checks": checks, "failures": failures}, "  "))
		file.close()
	print("MANSION-UI failures: ", failures)
	mansion.audio.shutdown()
	OS.delay_msec(120)
	mansion.queue_free()
	await frames(2)
	quit(1 if failures else 0)

func press_action(action: String) -> void:
	for pressed in [true, false]:
		var event := InputEventAction.new()
		event.action = action
		event.pressed = pressed
		Input.parse_input_event(event)
		Input.flush_buffered_events()
		await frames(2)

func press_key(code: int) -> void:
	for pressed in [true, false]:
		var event := InputEventKey.new()
		event.physical_keycode = code
		event.pressed = pressed
		Input.parse_input_event(event)
		Input.flush_buffered_events()
		await frames(2)

func capture(filename: String) -> void:
	if output.is_empty() or DisplayServer.get_name() == "headless":
		return
	await RenderingServer.frame_post_draw
	var image := root.get_texture().get_image()
	expect(image.get_size() == Vector2i(1280, 720) and image.save_png(output.path_join(filename)) == OK,
		"capture " + filename)

func find_button(parent: Node, value: String) -> Button:
	for child in parent.get_children():
		if child is Button and child.text == value:
			return child
		var found := find_button(child, value)
		if found != null:
			return found
	return null

func frames(count: int) -> void:
	for index in count:
		await physics_frame
