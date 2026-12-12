extends Node3D

const Layout = preload("res://progression_layout.gd")
const State = preload("res://progression_state.gd")
const Store = preload("res://progression_save.gd")
const World = preload("res://progression_world.gd")
const Player = preload("res://player.gd")
const HUD = preload("res://progression_hud.gd")

const KEYS := {
	"forward": KEY_W, "back": KEY_S, "left": KEY_A, "right": KEY_D, "run": KEY_SHIFT,
	"progression_interact": KEY_E, "progression_medkit": KEY_1, "progression_ammo": KEY_2,
	"progression_save": KEY_F5, "progression_load": KEY_F9, "progression_reset": KEY_R,
	"progression_pause": KEY_ESCAPE,
}
const COMMANDS := ["progression_interact", "progression_medkit", "progression_ammo",
	"progression_save", "progression_load", "progression_reset"]

var state := State.new()
var player := Player.new()
var world := World.new()
var hud := HUD.new()
var notice := ""
var notice_left := 0.0
var hazard_cooldown := 0.0
var pending: Array[String] = []
var paused := false
var automated := false

func _ready() -> void:
	for action: String in KEYS:
		var key := InputEventKey.new()
		key.physical_keycode = KEYS[action]
		bind(action, key)
	var mouse_buttons := {"aim": MOUSE_BUTTON_RIGHT, "fire": MOUSE_BUTTON_LEFT}
	for action: String in mouse_buttons:
		var mouse := InputEventMouseButton.new()
		mouse.button_index = mouse_buttons[action]
		bind(action, mouse)
	automated = OS.get_cmdline_user_args().has("--automated")
	add_child(world)
	player.name = "Operator"
	player.position = state.position
	player.process_physics_priority = -1
	add_child(player)
	add_child(hud)
	apply_state()
	set_paused(false)

func bind(action: String, event: InputEvent) -> void:
	if not InputMap.has_action(action):
		InputMap.add_action(action)
	if not InputMap.action_has_event(action, event):
		InputMap.action_add_event(action, event)

func set_paused(value: bool) -> void:
	paused = value
	player.active = not paused
	if not automated and DisplayServer.get_name() != "headless":
		Input.mouse_mode = Input.MOUSE_MODE_VISIBLE if paused else Input.MOUSE_MODE_CAPTURED

func _unhandled_input(event: InputEvent) -> void:
	if event.is_action_pressed("progression_pause"):
		set_paused(not paused)
		return
	if paused:
		return
	if event is InputEventMouseMotion and player.health > 0:
		player.look(event.screen_relative)
		return
	for action: String in COMMANDS:
		if event.is_action_pressed(action) and action not in pending:
			pending.append(action)
			return

func _physics_process(delta: float) -> void:
	if paused:
		hud.refresh(state, "Paused  /  Esc to resume", "")
		return
	notice_left = maxf(0, notice_left - delta)
	var valid_pose := sync_pose()
	tick_hazard(delta)
	state.set_vitals(player.health, player.ammo)
	var target := interaction_target()
	if not pending.is_empty():
		run_command(pending.pop_front(), target, valid_pose)
		target = interaction_target()
	hud.refresh(state, notice if notice_left > 0 else "", target.get("label", ""))

func sync_pose() -> bool:
	var destination := Layout.room_at(player.position.z)
	if destination != state.room and not state.enter(destination):
		player.position = state.position
		player.velocity = Vector3.ZERO
	return state.set_pose(player.position, player.yaw, player.pitch)

func tick_hazard(delta: float) -> void:
	if state.room != "signal" or absf(player.position.z - Layout.HAZARD_Z) >= 0.48:
		hazard_cooldown = 0.0
		return
	if player.health > 0:
		hazard_cooldown -= delta
		if hazard_cooldown <= 0:
			player.damage(25)
			hazard_cooldown = 0.75
			message("Live floor  /  Keep moving.")

func consider(best: Dictionary, at: Vector3, kind: String, id: String, label: String) -> Dictionary:
	var distance := Vector2(player.position.x - at.x, player.position.z - at.z).length()
	if distance >= best.get("distance", 1.36):
		return best
	return {"distance": distance, "kind": kind, "id": id, "label": label}

func interaction_target() -> Dictionary:
	var best := {}
	if state.health == 0:
		return best
	for id: String in Layout.DOORS:
		var door: Dictionary = Layout.DOORS[id]
		if state.room in door.rooms and not state.doors[id]:
			best = consider(best, Vector3(0, 0, door.z), "door", id, door.label)
	for id: String in Layout.PICKUPS:
		var pickup: Dictionary = Layout.PICKUPS[id]
		if pickup.room == state.room and not state.acquired.has(id):
			best = consider(best, pickup.at, "pickup", id, "Take " + Layout.ITEMS[pickup.item].label)
	if state.room == "intake":
		best = consider(best, Layout.RELAY, "relay", "", "Inspect fuse socket" if state.powered else "Use fuse socket")
	if state.room == "signal":
		best = consider(best, Layout.BEACON, "beacon", "", "Inspect beacon" if state.completed else "Activate beacon")
	return best

func interact(target: Dictionary) -> void:
	match target.get("kind"):
		"door":
			message("Door opened." if state.open_door(target.id) else "Signal gate locked. Power the relay in Intake.")
		"pickup":
			if state.take(target.id):
				message(Layout.ITEMS[Layout.PICKUPS[target.id].item].label + " added to inventory.")
			else:
				message("Inventory full or stack at limit.")
		"relay":
			if state.powered:
				message("Relay online. The signal gate has power.")
			elif state.install_fuse():
				message("Fuse installed. The signal gate has power.")
			else:
				message("The relay needs a ceramic fuse. Search Stores.")
		"beacon":
			if state.activate_beacon():
				message("Beacon transmitting. Route complete.")
			else:
				message("Beacon is already transmitting.")
		_:
			return
	world.sync(state)

func run_command(action: String, target: Dictionary, valid_pose: bool) -> void:
	match action:
		"progression_interact":
			interact(target)
		"progression_medkit", "progression_ammo":
			var item := "medkit" if action == "progression_medkit" else "ammo_pack"
			if state.use_item(item):
				player.health = state.health
				player.ammo = state.ammo
				message(Layout.ITEMS[item].label + " used.")
			else:
				message("Resource unavailable or already full.")
		"progression_save":
			if state.health == 0:
				message("Load a checkpoint or reset first.")
			elif not valid_pose:
				message("Move clear of the doorway before saving.")
			else:
				var error := Store.write(state)
				message("Checkpoint saved." if error == OK else "Save failed. " + error_string(error))
		"progression_load":
			var error := Store.load_into(state)
			match error:
				OK:
					apply_state()
					message("Checkpoint loaded.")
				ERR_FILE_NOT_FOUND:
					message("No checkpoint found.")
				ERR_FILE_CORRUPT:
					message("Checkpoint is corrupt.")
				ERR_FILE_UNRECOGNIZED:
					message("Checkpoint version is incompatible.")
				_:
					message("Load failed. " + error_string(error))
		"progression_reset":
			state.reset()
			apply_state()
			message("Run reset.")

func message(value: String) -> void:
	notice = value
	notice_left = 4.0

func apply_state() -> void:
	world.sync(state)
	player.position = state.position
	player.velocity = Vector3.ZERO
	player.yaw = state.yaw
	player.pitch = state.pitch
	player.aim = 0.0
	player.request_camera_reset()
	player.visual.position = Vector3.ZERO
	player.visual.rotation = Vector3(0, state.yaw, 0)
	player.health = state.health
	player.ammo = state.ammo
	player.shot_cooldown = 0.0
	player.tracer_time = 0.0
	player.hit_flash = 0.0
	hazard_cooldown = 0.0
