extends "res://progression.gd"

const Rooms = preload("res://reconstruction_progression_layout.gd")
const ReconstructedWorld = preload("res://reconstruction_progression_world.gd")
const EnvironmentAdapter = preload("res://reconstruction_environment.gd")
const CAMERA_MESH_LAYER := 16
const INTERACTION_RANGE := 0.76

class ReconstructionHUD extends "res://progression_hud.gd":
	func objective_for(state: State) -> String:
		if state.health == 0:
			return super.objective_for(state)
		if state.room == "east":
			return "East room reached. F5 saves your route."
		if state.doors.partition:
			return "Walk through the open partition door."
		if state.powered:
			return "The relay is online. Open the partition door."
		if state.inventory.has("fuse"):
			return "Install the ceramic fuse in the west relay."
		return "Find the ceramic fuse at the far end of the west room."

func _init() -> void:
	state = State.new(Rooms.new())
	world.free()
	world = ReconstructedWorld.new()
	world.name = "World"
	hud.free()
	hud = ReconstructionHUD.new()
	hud.title = "RECONSTRUCTED ROOMS"

func _ready() -> void:
	var args := OS.get_cmdline_user_args()
	var source_index := args.find("--reconstruction")
	if source_index < 0 or source_index + 1 >= args.size():
		fail_fixture("Provide the authorised fixture directory using -- --reconstruction <directory>.")
		return
	var directory := args[source_index + 1]
	var environment := EnvironmentAdapter.new()
	environment.name = "Environment"
	environment.display_baked_color = false
	environment.repair_unseen_atlas = true
	environment.camera_mesh_layer = CAMERA_MESH_LAYER
	var status := environment.load_room(directory.path_join("reconstructed_scene.glb"),
		directory.path_join("collision.json"))
	if status != OK:
		environment.free()
		fail_fixture("Could not load reconstruction: " + error_string(status))
		return
	add_child(environment)
	player.step_height = 0.24
	player.camera_collision_mask = environment.world_layer | CAMERA_MESH_LAYER
	super._ready()
	state.layout.world = get_world_3d()
	state.layout.door_body = world.panels.partition.get_rid()

func fail_fixture(reason: String) -> void:
	set_physics_process(false)
	set_process_unhandled_input(false)
	world.free()
	hud.free()
	player.free()
	push_error(reason)
	get_tree().quit(2)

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

func consider(best: Dictionary, at: Vector3, kind: String, id: String, label: String) -> Dictionary:
	var distance := player.position.distance_to(at)
	if distance >= best.get("distance", INTERACTION_RANGE):
		return best
	return {"distance": distance, "kind": kind, "id": id, "label": label}

func interaction_target() -> Dictionary:
	var best := {}
	if state.health == 0:
		return best
	for id: String in Rooms.DOORS:
		var door: Dictionary = Rooms.DOORS[id]
		if state.room in door.rooms and not state.doors[id]:
			best = consider(best, door.at, "door", id, "Open " + door.label.to_lower())
	for id: String in Rooms.PICKUPS:
		var pickup: Dictionary = Rooms.PICKUPS[id]
		if pickup.room == state.room and not state.acquired.has(id):
			best = consider(best, pickup.at, "pickup", id, "Take " + Rooms.ITEMS[pickup.item].label)
	if state.room == Rooms.RELAY_ROOM:
		best = consider(best, Rooms.RELAY, "relay", "", "Inspect fuse socket" if state.powered else "Use fuse socket")
	return best

func interact(target: Dictionary) -> void:
	match target.get("kind"):
		"door":
			message("Partition door opened." if state.open_door(target.id)
				else "Partition door locked. Power the west relay.")
		"relay":
			if state.powered:
				message("West relay online.")
			elif state.install_fuse():
				message("Ceramic fuse installed. The partition door has power.")
			else:
				message("The socket needs a ceramic fuse. Search the west room.")
		"pickup":
			if state.take(target.id):
				message(Rooms.ITEMS[Rooms.PICKUPS[target.id].item].label + " added to inventory.")
			else:
				message("Inventory full or stack at limit. Use a resource to free a slot.")
		_:
			return
	world.sync(state)
