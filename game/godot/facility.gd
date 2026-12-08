extends Node3D

const Art = preload("res://placeholder.gd")
const Shutter = preload("res://shutter.gd")
const Drone = preload("res://drone.gd")
const Pickup = preload("res://pickup.gd")
const WORLD := 1

var shutter: Shutter
var drone: Drone
var pickups: Array[Pickup] = []
var interaction_ray := PhysicsRayQueryParameters3D.new()

func bounds(low: Vector3, high: Vector3, tint: Color) -> void:
	Art.block(self, (low + high) / 2.0, high - low, tint)

func _ready() -> void:
	interaction_ray.collision_mask = WORLD
	interaction_ray.hit_from_inside = true
	bounds(Vector3(-5.4, -0.35, -10.1), Vector3(5.4, 0, 3.9), Art.DECK)
	bounds(Vector3(-5.5, 0, 3.7), Vector3(5.5, 3.7, 4), Art.WALL)
	for x in [-5.35, 5.35]:
		Art.block(self, Vector3(x, 1.7, -1), Vector3(0.3, 3.4, 10), Art.WALL)
	Art.block(self, Vector3(0, 3.5, -1), Vector3(11, 0.3, 10), Art.INK)
	for side in [-1, 1]:
		Art.block(self, Vector3(side * 3.06, 1.68, -5.94), Vector3(4.3, 3.36, 0.26), Art.WALL)
		Art.block(self, Vector3(side * 0.985, 2.07, -9.68), Vector3(0.33, 4.14, 7.46), Art.WALL)
		Art.block(self, Vector3(side * 3.235, 2.79, -13.42), Vector3(4.83, 3.42, 0.24), Art.WALL)
		Art.block(self, Vector3(side * 5.52, 2.79, -17.7), Vector3(0.25, 3.42, 8.6), Art.WALL)
		Art.mesh(self, Vector3(side * 0.97, 1.16, -5.77), Vector3(0.13, 2.32, 0.13), Art.TEAL)
		Art.mesh(self, Vector3(side * 3.17, 0.43, -5.795), Vector3(3.76, 0.045, 0.035), Art.TEAL, true)
		for z in [6.5, 7.55, 8.6, 9.65]:
			Art.mesh(self, Vector3(side * 0.813, 0.34, -z), Vector3(0.026, 0.08, 0.55), Art.TEAL, true)
		for z in [0, -2.0, -4.0]:
			Art.mesh(self, Vector3(side * 2.55, 0.012, z), Vector3(0.052, 0.012, 0.72), Art.AMBER)
	Art.block(self, Vector3(0, 2.79, -5.94), Vector3(1.82, 1.16, 0.26), Art.INK)
	Art.block(self, Vector3(0, 3.19, -8.02), Vector3(2.3, 0.26, 4.08), Art.INK)
	Art.block(self, Vector3(0, 4.17, -11.81), Vector3(2.3, 0.24, 3.42), Art.INK)
	Art.block(self, Vector3(0, 0.865, -17.76), Vector3(11.3, 0.43, 8.48), Art.DECK)
	Art.block(self, Vector3(0, 2.79, -21.88), Vector3(11.3, 3.42, 0.25), Art.WALL)
	Art.block(self, Vector3(0, 4.48, -17.76), Vector3(11.3, 0.26, 8.48), Art.INK)
	build_stairs()
	build_details()
	shutter = Shutter.new()
	shutter.name = "HallShutter"
	shutter.position.z = -5.94
	add_child(shutter)
	add_pickup(Vector3(-2.25, 0, -2.65), false)
	add_pickup(Vector3(2.05, 1.08, -16.1), true)
	drone = Drone.new()
	drone.name = "MaintenanceDrone"
	drone.position = Vector3(0, 1.08, -18.86)
	add_child(drone)

func build_stairs() -> void:
	# An incline under six visible treads gives the capsule stable support in both directions.
	const RUN := 3.42
	const RISE := 1.08
	var ramp := StaticBody3D.new()
	ramp.rotation.x = atan2(RISE, RUN)
	var normal := Vector3.UP.rotated(Vector3.RIGHT, ramp.rotation.x)
	ramp.position = Vector3(0, RISE / 2.0, -11.81) - normal * 0.12
	add_child(ramp)
	Art.box_shape(ramp, Vector3.ZERO, Vector3(1.64, 0.24, Vector2(RUN, RISE).length()))
	for i in 6:
		var top := (i + 1) * 0.18
		var z := -10.1 - i * 0.57
		Art.mesh(self, Vector3(0, top - 0.09, z - 0.285), Vector3(1.63, 0.18, 0.57), Art.DECK)
		Art.mesh(self, Vector3(0, top + 0.003, z - 0.043), Vector3(1.53, 0.012, 0.038), Art.AMBER)

func build_details() -> void:
	var environment := Environment.new()
	environment.background_mode = Environment.BG_COLOR
	environment.background_color = Art.INK
	environment.ambient_light_source = Environment.AMBIENT_SOURCE_COLOR
	environment.ambient_light_color = Color("#afc4cf")
	environment.ambient_light_energy = 0.78
	var world := WorldEnvironment.new()
	world.environment = environment
	add_child(world)

	for z in [1.5, -2.0, -4.9]:
		Art.mesh(self, Vector3(0, 3.27, z), Vector3(1.36, 0.12, 0.18), Art.PALE, true)
		Art.lamp(self, Vector3(0, 2.88, z), Art.PALE, 5.2, 1.05)
	for z in [-7.4, -9.25, -11.65]:
		Art.mesh(self, Vector3(0, 2.97 if z > -10 else 3.93, z), Vector3(0.76, 0.10, 0.16), Art.PALE, true)
		Art.lamp(self, Vector3(0, 2.55, z), Art.PALE, 3.3, 0.9)
	for z in [-15.45, -19.85]:
		Art.mesh(self, Vector3(0, 4.25, z), Vector3(2.72, 0.12, 0.13), Art.AMBER, true)
		Art.lamp(self, Vector3(0, 3.77, z), Art.AMBER, 5.8, 1.0)

	Art.mesh(self, Vector3(-3.07, 2.0, -5.78), Vector3(2.94, 1.06, 0.12), Art.INK)
	Art.sign_label(self, Vector3(-3.07, 2.15, -5.705), "RELAY ANNEX", 68)
	Art.sign_label(self, Vector3(-3.07, 1.82, -5.705), "SERVICE LEVEL", 33, Art.TEAL)
	Art.sign_label(self, Vector3(0, 2.54, -5.788), "HALL SHUTTER", 40)
	Art.sign_label(self, Vector3(3.08, 2.08, -5.78), "01", 123, Art.AMBER)
	Art.sign_label(self, Vector3(0, 3.19, -21.73), "02  /  RELAY CONTROL", 72, Art.AMBER)
	for x in [-4.92, -2.5, 2.5, 4.92]:
		Art.mesh(self, Vector3(x, 2.25, -21.71), Vector3(0.05, 1.36, 0.05), Art.TEAL, true)
	for at in [Vector3(-3.82, 0.46, -2.7), Vector3(3.56, 0.51, -2.7),
			Vector3(-3.55, 1.58, -17.4), Vector3(3.56, 1.52, -19.55)]:
		Art.block(self, at, Vector3(1.44, 0.91, 1.4), Art.INK)
		Art.mesh(self, at + Vector3(0, 0.24, 0.711), Vector3(1.22, 0.07, 0.02), Art.AMBER)

func add_pickup(at: Vector3, repair: bool) -> void:
	var pickup := Pickup.new()
	pickup.repair = repair
	pickup.position = at
	add_child(pickup)
	pickups.append(pickup)

func find_interaction(player: CharacterBody3D) -> Dictionary:
	var best: Node3D
	var nearest := 1.46
	var origin := player.global_position
	interaction_ray.from = origin + Vector3.UP * 0.83
	var space := get_world_3d().direct_space_state
	for index in range(-1, pickups.size()):
		var target: Node3D = shutter if index == -1 else pickups[index]
		if target != shutter and target.used:
			continue
		var at := target.global_position
		if target == shutter:
			at.y = 0
		var distance := origin.distance_to(at)
		if distance >= nearest:
			continue
		# Keep the shutter endpoint in the doorway while the panel lifts.
		interaction_ray.to = at + Vector3.UP * (1.1 if target == shutter else 0.17)
		var collider = space.intersect_ray(interaction_ray).get("collider")
		if collider != null and collider != target:
			continue
		nearest = distance
		best = target
	if best == null:
		return {}
	var label: String
	if best == shutter:
		label = "Close shutter" if shutter.is_open else "Open shutter"
	else:
		label = "Repair kit" if best.repair else "Charge pack"
	return {"node": best, "label": label}
