extends "res://progression.gd"

const MansionLayout = preload("res://mansion_layout.gd")
const MansionState = preload("res://mansion_state.gd")
const MansionWorld = preload("res://mansion_world.gd")
const MansionHUD = preload("res://mansion_hud.gd")
const MansionAudio = preload("res://mansion_audio.gd")
const MansionUI = preload("res://mansion_ui.gd")

var audio: Node
var ui: CanvasLayer
var previous_health := 100
var previous_shots := 0

@onready var steward := $TheSteward

func _init() -> void:
	state = MansionState.new(MansionLayout.new())
	world.free()
	world = MansionWorld.new()
	world.name = "World"
	hud.free()
	hud = MansionHUD.new()
	hud.title = "BLACKWOOD HOUSE"

func _ready() -> void:
	player.step_height = 0.24
	super._ready()
	state.layout.world = get_world_3d()
	steward.player = player
	audio = MansionAudio.new()
	audio.player = player
	audio.state = state
	add_child(audio)
	ui = MansionUI.new()
	ui.game = self
	add_child(ui)
	ui.start()

func apply_state() -> void:
	super.apply_state()
	player.shots = 0
	player.humanoid.death_played = false
	player.humanoid.fire_time = 0.0
	player.humanoid.hit_time = 0.0
	player.humanoid.current_animation = ""
	if player.humanoid.animation_player != null:
		player.humanoid.animation_player.stop()
	previous_shots = 0
	previous_health = player.health
	steward.reset()

func _physics_process(delta: float) -> void:
	super._physics_process(delta)
	if audio == null:
		return
	if player.shots > previous_shots:
		audio.play_player("shot")
	if player.health < previous_health:
		audio.play_player("hurt", -12.0)
	previous_shots = player.shots
	previous_health = player.health

func new_game() -> void:
	state.reset()
	apply_state()
	message("Search the dining room for a ceramic fuse.")

func continue_game() -> void:
	run_command("progression_load", interaction_target(), true)

func save_checkpoint() -> void:
	run_command("progression_save", interaction_target(), state.valid_pose(player.position, player.yaw, player.pitch))

func use_inventory_item(item: String) -> void:
	if item == "medkit":
		run_command("progression_medkit", interaction_target(), true)
	elif item == "ammo_pack":
		run_command("progression_ammo", interaction_target(), true)

func store_item(item: String) -> void:
	if state.room == "safe" and state.store_item(item):
		message("Item stored.")
	else:
		message("That item cannot be stored here.")

func retrieve_item(item: String) -> void:
	if state.room == "safe" and state.retrieve_item(item):
		message("Item retrieved.")
	else:
		message("Inventory has no compatible free slot.")

func set_mouse_sensitivity(value: float) -> void:
	player.settings = Vector3(value, player.settings.y, player.settings.z)

func set_field_of_view(value: float) -> void:
	player.settings = Vector3(player.settings.x, value, player.settings.z)

func sync_pose() -> bool:
	var destination: String = state.layout.room_at_position(player.position)
	if destination != state.room:
		if state.cross_doorway(player.position, player.yaw, player.pitch):
			return true
		player.position = state.position
		player.velocity = Vector3.ZERO
	return state.set_pose(player.position, player.yaw, player.pitch)

func tick_hazard(_delta: float) -> void:
	pass

func interaction_target() -> Dictionary:
	var best := {}
	if state.health == 0:
		return best
	for id: String in MansionLayout.DOORS:
		var door: Dictionary = MansionLayout.DOORS[id]
		if state.room in door.rooms and not state.doors[id]:
			best = consider(best, door.at, "door", id, door.label)
	for id: String in MansionLayout.PICKUPS:
		var pickup: Dictionary = MansionLayout.PICKUPS[id]
		if pickup.room == state.room and not state.acquired.has(id):
			best = consider(best, pickup.at, "pickup", id, "Take " + MansionLayout.ITEMS[pickup.item].label)
	if state.room == MansionLayout.RELAY_ROOM:
		best = consider(best, MansionLayout.RELAY, "relay", "", "Inspect relay" if state.powered else "Use fuse in entrance relay")
	if state.room == MansionLayout.BEACON_ROOM:
		best = consider(best, MansionLayout.BEACON, "beacon", "", "Rest and record route" if not state.completed else "Safe room secured")
	return best

func interact(target: Dictionary) -> void:
	match target.get("kind"):
		"door":
			var id: String = target.id
			if state.open_door(id):
				message("Door opened.")
				audio.play_at("door", MansionLayout.DOORS[id].at)
			else:
				var door: Dictionary = MansionLayout.DOORS[id]
				if door.get("needs_power", false) and not state.powered:
					message("No power. Install the fuse in the entrance relay.")
				elif door.has("requires_item"):
					message("Locked. Requires " + MansionLayout.ITEMS[door.requires_item].label.to_lower() + ".")
				else:
					message("Door cannot be opened here.")
		"pickup":
			if state.take(target.id):
				message(MansionLayout.ITEMS[MansionLayout.PICKUPS[target.id].item].label + " added to inventory.")
				audio.play_at("pickup", MansionLayout.PICKUPS[target.id].at)
			else:
				message("Inventory full or stack at limit.")
		"relay":
			if state.powered:
				message("Entrance relay online.")
			elif state.install_fuse():
				message("Fuse installed. Power restored to the upper door.")
				audio.play_at("relay", MansionLayout.RELAY)
			else:
				message("A ceramic fuse is required. Search the dining room.")
		"beacon":
			if state.activate_beacon():
				message("Route secured. The safe room is yours.")
				audio.play_at("beacon", MansionLayout.BEACON)
			else:
				message("Safe room already secured.")
		_:
			return
	world.sync(state)
