extends Node3D

const Facility = preload("res://facility.gd")
const Player = preload("res://player.gd")
const Interface = preload("res://interface.gd")
const Route = preload("res://checks/route.gd")

var player: Player
var level: Facility
var hud: Interface
var active := true
var smoke := false
var use_pending := false
var reset_pending := false
var notice := ""
var notice_time := 0.0

func _ready() -> void:
	for entry in [["forward", KEY_W], ["back", KEY_S], ["left", KEY_A],
			["right", KEY_D], ["run", KEY_SHIFT], ["use", KEY_E], ["reset", KEY_R],
			["settings", KEY_ESCAPE]]:
		var keyboard := InputEventKey.new()
		keyboard.physical_keycode = entry[1]
		InputMap.add_action(entry[0])
		InputMap.action_add_event(entry[0], keyboard)
	for entry in [["aim", MOUSE_BUTTON_RIGHT], ["fire", MOUSE_BUTTON_LEFT]]:
		var mouse := InputEventMouseButton.new()
		mouse.button_index = entry[1]
		InputMap.add_action(entry[0])
		InputMap.action_add_event(entry[0], mouse)
	reset_level()
	hud = Interface.new()
	hud.annex = self
	add_child(hud)
	var args := OS.get_cmdline_user_args()
	var smoke_index := args.find("--smoke")
	smoke = smoke_index >= 0
	set_active(true)
	if smoke:
		if smoke_index + 1 >= args.size() or DisplayServer.get_name() == "headless":
			push_error("Rendered smoke requires a display and an output directory.")
			get_tree().quit(2)
			return
		var route := Route.new()
		add_child(route)
		route.run.call_deferred(true, args[smoke_index + 1])

func reset_level() -> void:
	var camera_settings := Vector3(0.0025, 66, 42)
	if is_instance_valid(level):
		camera_settings = player.settings
		remove_child(level)
		level.queue_free()
		remove_child(player)
		player.queue_free()
	level = Facility.new()
	level.name = "Facility"
	add_child(level)
	player = Player.new()
	player.name = "Operator"
	player.settings = camera_settings
	add_child(player)
	level.drone.player = player
	level.shutter.actors.assign([player, level.drone])
	notice = "Approach the hall shutter"
	notice_time = 4.0

func set_active(value: bool) -> void:
	active = value
	player.active = value
	level.drone.set_physics_process(value)
	hud.pause_panel.visible = not value
	if not smoke and DisplayServer.get_name() != "headless":
		Input.mouse_mode = Input.MOUSE_MODE_CAPTURED if value else Input.MOUSE_MODE_VISIBLE

func _unhandled_input(event: InputEvent) -> void:
	if event.is_action_pressed("settings"):
		set_active(not active)
	if event.is_action_pressed("reset"):
		reset_pending = true
	if not active or player.health == 0:
		return
	if event is InputEventMouseMotion:
		player.look(event.screen_relative)
	if event.is_action_pressed("use"):
		use_pending = true

func _physics_process(delta: float) -> void:
	if reset_pending:
		reset_pending = false
		reset_level()
		set_active(true)
	if not active:
		return
	var interaction := level.find_interaction(player) if player.health > 0 else {}
	if use_pending:
		use_pending = false
		if not interaction.is_empty():
			notice = interaction.node.interact(player)
			notice_time = 2.6
	if not player.shot_message.is_empty():
		notice = player.shot_message
		notice_time = 1.35
		player.shot_message = ""
	notice_time = maxf(0.0, notice_time - delta)
	hud.refresh(interaction, notice if notice_time > 0 else "")
