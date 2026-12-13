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
var acceptance_telemetry_path := ""
var acceptance_telemetry_clock := 0.0
var acceptance_telemetry_generation := 0
var acceptance_frame_times_usec: Array[int] = []
var acceptance_last_frame_usec := 0
var acceptance_started_usec := 0
var acceptance_movie_mode := false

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
	var args := OS.get_cmdline_user_args()
	var telemetry_index := args.find("--acceptance-telemetry")
	if telemetry_index >= 0 and telemetry_index + 1 < args.size():
		acceptance_telemetry_path = args[telemetry_index + 1]
		acceptance_started_usec = Time.get_ticks_usec()
		acceptance_movie_mode = OS.get_cmdline_args().has("--write-movie")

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

func _process(_delta: float) -> void:
	if acceptance_telemetry_path.is_empty():
		return
	var now := Time.get_ticks_usec()
	var previous := acceptance_started_usec if acceptance_last_frame_usec == 0 else acceptance_last_frame_usec
	acceptance_frame_times_usec.append(maxi(1, now - previous))
	acceptance_last_frame_usec = now

func write_acceptance_performance() -> void:
	if acceptance_telemetry_path.is_empty() or acceptance_frame_times_usec.is_empty():
		return
	var sorted := acceptance_frame_times_usec.duplicate()
	sorted.sort()
	var total := 0
	for frame_time in acceptance_frame_times_usec:
		total += frame_time
	var mean := float(total) / acceptance_frame_times_usec.size()
	var report := {
		"timing": "wall_clock_process_frames",
		"movie_fixed_simulation": acceptance_movie_mode,
		"sample_count": acceptance_frame_times_usec.size(),
		"average_fps": 1000000.0 / mean,
		"frame_time_mean_ms": mean / 1000.0,
		"frame_time_p95_ms": acceptance_percentile(sorted, 0.95),
		"frame_time_p99_ms": acceptance_percentile(sorted, 0.99),
		"frame_time_max_ms": sorted[-1] / 1000.0,
		"startup_to_first_frame_ms": acceptance_frame_times_usec[0] / 1000.0,
		"memory_static_bytes": int(Performance.get_monitor(Performance.MEMORY_STATIC)),
		"memory_static_peak_bytes": int(Performance.get_monitor(Performance.MEMORY_STATIC_MAX)),
	}
	var temporary := acceptance_telemetry_path.path_join("performance.json.tmp")
	var file := FileAccess.open(temporary, FileAccess.WRITE)
	if file == null:
		return
	file.store_string(JSON.stringify(report, "  "))
	file.close()
	DirAccess.rename_absolute(temporary, acceptance_telemetry_path.path_join("performance.json"))

func acceptance_percentile(sorted: Array[int], fraction: float) -> float:
	var index := clampi(int(ceil(sorted.size() * fraction)) - 1, 0, sorted.size() - 1)
	return sorted[index] / 1000.0

func _exit_tree() -> void:
	write_acceptance_performance()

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
	write_acceptance_telemetry(delta)

func write_acceptance_telemetry(delta: float) -> void:
	if acceptance_telemetry_path.is_empty():
		return
	acceptance_telemetry_clock -= delta
	if acceptance_telemetry_clock > 0.0:
		return
	acceptance_telemetry_clock = 0.10
	var data := state.snapshot()
	data["paused"] = paused
	data["ui_mode"] = ui.mode if ui != null else "boot"
	data["shots"] = player.shots
	data["aim"] = player.aim
	data["run_pressed"] = Input.is_action_pressed("run")
	data["horizontal_speed"] = Vector2(player.velocity.x, player.velocity.z).length()
	data["enemy_health"] = steward.health
	data["enemy_state"] = steward.state
	data["enemy_position"] = [steward.global_position.x, steward.global_position.y, steward.global_position.z]
	data["camera_position"] = [player.camera.global_position.x, player.camera.global_position.y, player.camera.global_position.z]
	data["camera_base"] = [player.camera_base.x, player.camera_base.y, player.camera_base.z]
	var target := interaction_target()
	data["interaction_id"] = target.get("id", "")
	data["interaction_kind"] = target.get("kind", "")
	data["interaction_label"] = target.get("label", "")
	data["notice"] = notice
	var checkpoint := Store.latest_path(state)
	data["checkpoint_file"] = checkpoint.get_file()
	data["checkpoint_sha256"] = "" if checkpoint.is_empty() else FileAccess.get_file_as_string(checkpoint).sha256_text()
	DirAccess.make_dir_recursive_absolute(acceptance_telemetry_path)
	acceptance_telemetry_generation = maxi(int(Time.get_unix_time_from_system() * 1000000),
		acceptance_telemetry_generation + 1)
	var filename := "%020d-%s.json" % [acceptance_telemetry_generation,
		Crypto.new().generate_random_bytes(16).hex_encode()]
	var temporary := acceptance_telemetry_path.path_join(filename + ".tmp")
	var file := FileAccess.open(temporary, FileAccess.WRITE)
	if file == null:
		return
	file.store_string(JSON.stringify(data))
	file.close()
	DirAccess.rename_absolute(temporary, acceptance_telemetry_path.path_join(filename))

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
			var target_at: Vector3 = state.layout.door_interaction_point(state.room, id, player.position)
			if has_door_line_of_sight(id, door, target_at):
				best = consider(best, target_at, "door", id, door.label)
	for id: String in MansionLayout.PICKUPS:
		var pickup: Dictionary = MansionLayout.PICKUPS[id]
		if pickup.room == state.room and not state.acquired.has(id):
			best = consider(best, pickup.at, "pickup", id, "Take " + MansionLayout.ITEMS[pickup.item].label)
	if state.room == MansionLayout.RELAY_ROOM:
		best = consider(best, MansionLayout.RELAY, "relay", "", "Inspect relay" if state.powered else "Use fuse in entrance relay")
	if state.room == MansionLayout.BEACON_ROOM:
		best = consider(best, MansionLayout.BEACON, "beacon", "", "Rest and record route" if not state.completed else "Safe room secured")
	return best

func has_door_line_of_sight(id: String, door: Dictionary, portal_point: Vector3) -> bool:
	if not is_inside_tree() or get_world_3d() == null:
		return true
	var space := get_world_3d().direct_space_state
	var origin := player.global_position + Vector3.UP * 1.05
	var target := Vector3(door.at.x, door.at.y + 1.05, portal_point.z) if door.axis == "x" \
		else Vector3(portal_point.x, door.at.y + 1.05, door.at.z)
	var exclude: Array[RID] = [player.get_rid()]
	var panel: StaticBody3D = world.panels.get(id)
	if panel != null:
		exclude.append(panel.get_rid())
	var ray := PhysicsRayQueryParameters3D.create(origin, target, Player.WORLD, exclude)
	return space.intersect_ray(ray).is_empty()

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
