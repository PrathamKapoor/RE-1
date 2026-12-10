extends Node3D

const EnvironmentAdapter = preload("res://reconstruction_environment.gd")
const Player = preload("res://player.gd")
const CAMERA_MESH_LAYER := 16
const START := Vector3(2.0, 0.05, -2.42)

var player: Player

func _ready() -> void:
	var args := OS.get_cmdline_user_args()
	var source_index := args.find("--reconstruction")
	if source_index < 0 or source_index + 1 >= args.size():
		push_error("Provide the authorised fixture directory using -- --reconstruction <directory>.")
		get_tree().quit(2)
		return
	var directory := args[source_index + 1]
	var environment := EnvironmentAdapter.new()
	environment.name = "Environment"
	environment.display_baked_color = false
	environment.camera_mesh_layer = CAMERA_MESH_LAYER
	var status := environment.load_room(directory.path_join("reconstructed_scene.glb"),
		directory.path_join("collision.json"))
	if status != OK:
		environment.free()
		push_error("Could not load reconstruction: " + error_string(status))
		get_tree().quit(2)
		return
	add_child(environment)
	EnvironmentAdapter.add_indoor_lighting(self)
	for entry in [["forward", KEY_W], ["back", KEY_S], ["left", KEY_A],
			["right", KEY_D], ["run", KEY_SHIFT]]:
		var key := InputEventKey.new()
		key.physical_keycode = entry[1]
		if not InputMap.has_action(entry[0]):
			InputMap.add_action(entry[0])
		InputMap.action_add_event(entry[0], key)
	for entry in [["aim", MOUSE_BUTTON_RIGHT], ["fire", MOUSE_BUTTON_LEFT]]:
		var button := InputEventMouseButton.new()
		button.button_index = entry[1]
		if not InputMap.has_action(entry[0]):
			InputMap.add_action(entry[0])
		InputMap.action_add_event(entry[0], button)
	player = Player.new()
	player.name = "Operator"
	player.position = START
	player.yaw = -PI / 2
	player.step_height = 0.24
	player.camera_collision_mask = environment.world_layer | CAMERA_MESH_LAYER
	add_child(player)
	if not args.has("--evidence") and DisplayServer.get_name() != "headless":
		Input.mouse_mode = Input.MOUSE_MODE_CAPTURED

func _unhandled_input(event: InputEvent) -> void:
	if event is InputEventKey and event.pressed and event.physical_keycode == KEY_ESCAPE:
		get_tree().quit()
	if player != null and event is InputEventMouseMotion and Input.mouse_mode == Input.MOUSE_MODE_CAPTURED:
		player.look(event.screen_relative)
