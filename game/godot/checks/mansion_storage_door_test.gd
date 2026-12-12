extends SceneTree

var mansion: Node3D
var checks := {}

func _initialize() -> void:
	call_deferred("run")

func run() -> void:
	mansion = load("res://mansion.tscn").instantiate()
	root.add_child(mansion)
	await ticks(10)

	# 1. Exact reproduction of physical acceptance sequence from service-open into storage.
	await check_physical_approach_reproduction()
	# 2. Simultaneous interact + westward move when inside doorway approach.
	await check_immediate_westward_traversal()
	# 3. Contact-range open against closed storage panel followed by westward traversal.
	await check_contact_open_and_traverse()
	# 4. Solid wall still blocks interaction from behind the west_hall wall.
	await check_wall_occlusion_blocks_interaction()

	var failures := checks.values().count(false)
	print("MANSION-STORAGE-DOOR failures: ", failures)
	mansion.audio.shutdown()
	OS.delay_msec(120)
	mansion.queue_free()
	quit(1 if failures else 0)

func setup_post_service_state(room: String, pos: Vector3) -> void:
	mansion.new_game()
	mansion.state.doors.dining_double = true
	mansion.state.doors.service_passage = true
	mansion.state.room = room
	mansion.state.position = pos
	mansion.state.yaw = 0.0
	mansion.apply_state()
	await ticks(3)

func check_physical_approach_reproduction() -> void:
	# Reproduces B-PROD-PHYSICAL-001 steps a-0071..a-0078 from service-open pose.
	await setup_post_service_state("dining", Vector3(-6.532423, 0.000834, -3.404545))
	await hold_action("forward", 76)
	expect(mansion.state.room == "west_hall" and absf(mansion.player.position.z - (-6.761221)) < 0.05,
		"north walk enters west corridor aligned with storage approach")
	await hold_action("left", 57)
	var before_open: Vector3 = mansion.player.position
	await tap_action("progression_interact")
	expect(mansion.state.doors.storage_door,
		"storage_door opens when E is pressed from the west corridor doorway approach (pos=" + str(before_open) + ")")
	var panel: StaticBody3D = mansion.world.panels.storage_door
	expect(panel.collision_layer == 0 and panel_shapes_disabled(panel),
		"opened storage_door panel disables physics collision")
	await hold_action("left", 81)
	print("REPRO_AFTER_WEST pos=", mansion.player.position, " room=", mansion.state.room,
		" storage_door=", mansion.state.doors.storage_door)
	expect(mansion.player.position.x < -11.5 and mansion.state.room == "storage",
		"player physically traverses open storage doorway into storage")
	await hold_action("left", 30)
	await tap_action("progression_interact")
	expect(mansion.state.acquired.has("storage_iron_key") and mansion.state.inventory.has("iron_key"),
		"iron key is acquired inside storage after traversing storage_door")

func check_immediate_westward_traversal() -> void:
	await setup_post_service_state("west_hall", Vector3(-9.05, 0.02, -6.761221))
	var press := InputEventAction.new()
	press.action = "progression_interact"
	press.pressed = true
	Input.parse_input_event(press)
	Input.flush_buffered_events()
	Input.action_press("left")
	await ticks(81)
	Input.action_release("left")
	var release := InputEventAction.new()
	release.action = "progression_interact"
	release.pressed = false
	Input.parse_input_event(release)
	Input.flush_buffered_events()
	await ticks(3)
	expect(mansion.state.doors.storage_door and mansion.player.position.x < -11.5 and mansion.state.room == "storage",
		"pressing E and immediately moving west traverses storage_door without stopping at -10.11")

func check_contact_open_and_traverse() -> void:
	await setup_post_service_state("west_hall", Vector3(-10.109064, 0.000006, -6.761221))
	await tap_action("progression_interact")
	expect(mansion.state.doors.storage_door, "storage_door opens when contacting the closed panel")
	await hold_action("left", 81)
	expect(mansion.player.position.x < -11.5 and mansion.state.room == "storage",
		"player traverses storage_door from prior closed-panel contact pose")

func check_wall_occlusion_blocks_interaction() -> void:
	await setup_post_service_state("west_hall", Vector3(-9.5, 0.02, -5.2))
	expect(mansion.interaction_target().get("id", "") != "storage_door",
		"solid corridor wall blocks storage_door interaction off-aperture")

func panel_shapes_disabled(panel: StaticBody3D) -> bool:
	var found := false
	for child in panel.get_children():
		if child is CollisionShape3D:
			found = true
			if not child.disabled:
				return false
	return found

func hold_action(action: String, frames: int) -> void:
	Input.action_press(action)
	await ticks(frames)
	Input.action_release(action)
	await ticks(2)

func tap_action(action: String) -> void:
	for pressed in [true, false]:
		var event := InputEventAction.new()
		event.action = action
		event.pressed = pressed
		Input.parse_input_event(event)
		Input.flush_buffered_events()
		await ticks(2)

func ticks(count: int) -> void:
	for index in count:
		await physics_frame

func expect(condition: bool, label: String) -> void:
	checks[label] = condition
	print("PASS: " if condition else "FAIL: ", label)
