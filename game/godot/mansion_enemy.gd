extends CharacterBody3D

const Art = preload("res://placeholder.gd")
const Layout = preload("res://mansion_layout.gd")
const ROOM := "west_hall"
const WORLD := 1
const PLAYER := 2
const HITSCAN := 4
const MAX_HEALTH := 90
const ATTACK_RANGE := 1.28
const WINDUP := 0.72
const RECOVERY := 0.95
const STAGGER := 0.37

@export var patrol_end: Vector3
@export var leash: Rect2

var player: CharacterBody3D
var health := MAX_HEALTH
var state := "patrol"
var phase_left := 0.0
var awareness := 0.0
var home: Vector3
var patrol_target: Vector3
var last_seen: Vector3
var strike_heading := Vector3.FORWARD
var portal_yielding := false

var visual := Node3D.new()
var torso: Node3D
var head: Node3D
var arms: Array[Node3D] = []
var elbows: Array[Node3D] = []
var legs: Array[Node3D] = []
var knees: Array[Node3D] = []
var gait := 0.0
var breath := 0.0

func _ready() -> void:
	home = position
	collision_mask = WORLD | PLAYER
	floor_snap_length = 0.23
	var body_shape := CollisionShape3D.new()
	var capsule := CapsuleShape3D.new()
	capsule.radius = 0.26
	capsule.height = 1.92
	body_shape.shape = capsule
	body_shape.position.y = 0.96
	add_child(body_shape)
	add_child(visual)
	build_steward()
	reset()

func reset() -> void:
	position = home
	velocity = Vector3.ZERO
	health = MAX_HEALTH
	awareness = 0.0
	collision_layer = HITSCAN
	patrol_target = patrol_end
	last_seen = home
	strike_heading = Vector3.FORWARD
	portal_yielding = false
	phase("patrol")
	visual.position = Vector3.ZERO
	visual.rotation = Vector3(0.0, heading(patrol_end - home), 0.0)
	gait = 0.0
	breath = 0.0
	animate(0.0, 0.0, true)

func phase(next: String, duration: float = 0.0) -> void:
	state = next
	phase_left = duration

func damage(amount: int) -> void:
	if health == 0 or amount <= 0:
		return
	health = maxi(0, health - amount)
	if health == 0:
		phase("dead")
		collision_layer = 0
		velocity = Vector3.ZERO
	else:
		last_seen = player.position
		awareness = 1.0
		phase("stagger", STAGGER)

func has_clear_view(offset: Vector3) -> bool:
	if player.health == 0:
		return false
	if offset.length_squared() > 36.0 or absf(player.position.y - position.y) > 0.65:
		return false
	var at := Vector2(player.position.x, player.position.z)
	var room: Rect2 = Layout.ROOMS[ROOM].rect
	if not room.has_point(at):
		# Let wall and door collision decide sight in the gaps between rooms.
		var nearest := at.clamp(room.position, room.end)
		if nearest.distance_to(at) > 2.0 or Layout.ROOMS.values().any(
			func(other: Dictionary) -> bool: return other.rect.has_point(at)
		):
			return false
	var eye := global_position + Vector3.UP * 1.56
	var target := player.global_position + Vector3.UP * 1.32
	var query := PhysicsRayQueryParameters3D.create(eye, target, WORLD | PLAYER, [get_rid()])
	return get_world_3d().direct_space_state.intersect_ray(query).get("collider") == player

func heading(direction: Vector3) -> float:
	return atan2(direction.x, direction.z)

func face(direction: Vector3, delta: float) -> void:
	if direction.length_squared() > 0.0001:
		visual.rotation.y = lerp_angle(visual.rotation.y, heading(direction), 1.0 - exp(-11.0 * delta))

func update_portal_yield() -> void:
	var nearby := player.position.z > leash.position.y - 0.8 and player.position.z < leash.end.y + 0.8
	if nearby and player.position.x < leash.position.x - 0.2:
		portal_yielding = true
	elif not nearby or player.position.x > leash.position.x + 1.2:
		portal_yielding = false

func current_leash() -> Rect2:
	var result := leash
	if portal_yielding:
		result.position.x += 1.0
		result.size.x -= 1.0
	return result

func steer(target: Vector3, speed: float, delta: float) -> void:
	# Keep the capsule in the corridor even when it can see through a portal.
	var bounds := current_leash()
	var bounded := Vector3(clampf(target.x, bounds.position.x, bounds.end.x), position.y,
		clampf(target.z, bounds.position.y, bounds.end.y))
	var offset := bounded - position
	var motion := (offset / delta).limit_length(speed)
	velocity.x = motion.x
	velocity.z = motion.z
	face(offset, delta)

func _physics_process(delta: float) -> void:
	if not is_instance_valid(player) or not player.active:
		return
	phase_left = maxf(0.0, phase_left - delta)
	velocity.x = 0.0
	velocity.z = 0.0
	var before := position
	if state != "dead":
		update_portal_yield()
		update_behavior(delta)
		var bounds := current_leash()
		if portal_yielding and state not in ["stagger", "windup"] and player.position.x < position.x + 0.8:
			if position.x < bounds.position.x:
				velocity.x = maxf(velocity.x, 3.0)
			var refuge_z := bounds.position.y + 0.35 if player.position.z >= bounds.get_center().y \
				else bounds.end.y - 0.35
			velocity.z = clampf((refuge_z - position.z) / delta, -2.0, 2.0)
		velocity.y -= 18.0 * delta
		move_and_slide()
	animate(delta, Vector2(position.x - before.x, position.z - before.z).length() / delta)

func update_behavior(delta: float) -> void:
	var offset := player.position - position
	offset.y = 0.0
	var distance := offset.length()
	var clear := has_clear_view(offset)
	var facing := visual.basis.z
	var notices := clear and (distance < 2.65 or facing.dot(offset.normalized()) > 0.28)
	match state:
		"patrol":
			awareness = clampf(awareness + delta * (3.8 if notices else -2.0), 0.0, 1.0)
			if awareness >= 1.0:
				phase("chase")
			elif phase_left == 0.0:
				if position.distance_to(patrol_target) < 0.13:
					patrol_target = patrol_end if patrol_target == home else home
					phase_left = 0.65
				else:
					steer(patrol_target, 0.67, delta)
		"chase":
			if not clear:
				phase("search", 1.7)
			else:
				last_seen = player.position
				if distance <= ATTACK_RANGE:
					strike_heading = offset.normalized()
					phase("windup", WINDUP)
				else:
					steer(last_seen, 1.55, delta)
					if Vector2(velocity.x, velocity.z).length_squared() < 0.03:
						face(offset, delta)
		"search":
			if clear:
				phase("chase")
			elif phase_left == 0.0:
				awareness = 0.0
				phase("patrol")
			else:
				steer(last_seen, 0.82, delta)
		"windup":
			face(strike_heading, delta)
			if phase_left == 0.0:
				if clear and distance <= 1.48 and strike_heading.dot(offset.normalized()) > 0.52:
					player.damage(21)
				phase("recover", RECOVERY)
		"recover", "stagger":
			if phase_left == 0.0:
				if clear:
					phase("chase")
				else:
					phase("search", 1.7)

func animate(delta: float, speed: float, snap: bool = false) -> void:
	breath += delta
	gait += speed * delta * 7.0
	var stride := minf(speed / 1.55, 1.0)
	var lean := 0.16
	var roll := sin(gait) * stride * 0.08
	var crouch := sin(breath * 2.8) * 0.013 - absf(sin(gait)) * stride * 0.046
	var reach := 0.20 + awareness * 0.25
	var right_arm := -reach + sin(gait) * stride * 0.44
	var left_arm := -reach - sin(gait) * stride * 0.32
	var elbow := -0.23
	match state:
		"windup":
			var raise_arm := smoothstep(0.0, 0.70, 1.0 - phase_left / WINDUP)
			right_arm = lerpf(-0.50, -2.66, raise_arm)
			left_arm = lerpf(-0.48, -1.24, raise_arm)
			lean = lerpf(0.13, -0.30, raise_arm)
			roll = -raise_arm * 0.19
			elbow = -0.72
		"recover":
			var follow_through := smoothstep(0.0, RECOVERY, phase_left)
			right_arm = lerpf(-0.36, -1.30, follow_through)
			left_arm = lerpf(-0.42, -1.02, follow_through)
			lean = lerpf(0.16, 0.57, follow_through)
			crouch -= follow_through * 0.12
		"stagger":
			var recoil := phase_left / STAGGER
			lean = -0.34 * recoil
			roll = sin(recoil * PI) * 0.37
			right_arm = recoil * 0.62
			left_arm = -recoil * 0.76
		"dead":
			visual.position.y = lerpf(visual.position.y, 0.19, 1.0 - exp(-8.0 * delta))
			visual.rotation.z = lerpf(visual.rotation.z, 1.54, 1.0 - exp(-8.0 * delta))
			lean = 0.08
			right_arm = 0.37
			left_arm = -0.62
	if state != "dead":
		visual.position.y = crouch
		visual.rotation.z = roll
	var torso_blend := 1.0 if snap else 1.0 - exp(-16.0 * delta)
	var arm_blend := 1.0 if snap else 1.0 - exp(-21.0 * delta)
	torso.rotation.x = lerpf(torso.rotation.x, lean, torso_blend)
	head.rotation.z = -0.18 + sin(breath * 2.1) * 0.055
	for side in 2:
		var step := sin(gait + side * PI) * stride
		legs[side].rotation.x = step * 0.51
		knees[side].rotation.x = maxf(0.0, -step) * 0.56
		var arm_angle := right_arm if side == 0 else left_arm
		arms[side].rotation.x = lerpf(arms[side].rotation.x, arm_angle, arm_blend)
		elbows[side].rotation.x = elbow

func joint(parent: Node3D, at: Vector3) -> Node3D:
	var pivot := Node3D.new()
	parent.add_child(pivot)
	pivot.position = at
	return pivot

func oval(parent: Node3D, at: Vector3, size: Vector3, tint: Color) -> MeshInstance3D:
	var piece := MeshInstance3D.new()
	var mesh := SphereMesh.new()
	mesh.radius = 0.5
	mesh.height = 1.0
	mesh.radial_segments = 10
	mesh.rings = 5
	piece.mesh = mesh
	piece.material_override = Art.material(tint)
	parent.add_child(piece)
	piece.position = at
	piece.scale = size
	return piece

func build_steward() -> void:
	# Original procedural costume and joint hierarchy. Forward is local +Z.
	var cloth := Color("#454744")
	var leather := Color("#292623")
	var linen := Color("#afa08a")
	var skin := Color("#90786a")
	var stain := Color("#67483c")
	torso = joint(visual, Vector3(0, 0.89, 0))
	oval(torso, Vector3(0, 0.37, 0), Vector3(0.53, 0.73, 0.34), cloth)
	oval(torso, Vector3(0, 0.02, -0.01), Vector3(0.44, 0.28, 0.31), leather)
	Art.mesh(torso, Vector3(0, 0.31, 0.16), Vector3(0.24, 0.51, 0.035), linen).rotation.z = -0.10
	Art.mesh(torso, Vector3(0.06, 0.09, 0.18), Vector3(0.19, 0.29, 0.038), stain).rotation.z = -0.15
	Art.mesh(torso, Vector3(0.07, 0.52, 0.177), Vector3(0.12, 0.05, 0.025), Color("#ae8760"))
	oval(torso, Vector3(0, 0.70, 0.01), Vector3(0.16, 0.22, 0.16), skin)
	head = joint(torso, Vector3(0, 0.76, 0.035))
	oval(head, Vector3(0, 0.13, 0), Vector3(0.32, 0.43, 0.30), linen)
	oval(head, Vector3(0.03, 0.014, 0.058), Vector3(0.22, 0.25, 0.22), skin)
	oval(head, Vector3(0.058, 0.025, 0.155), Vector3(0.138, 0.085, 0.034), leather)
	Art.mesh(head, Vector3(-0.008, 0.17, 0.127), Vector3(0.27, 0.075, 0.057), leather).rotation.z = -0.20
	oval(head, Vector3(-0.066, 0.179, 0.151), Vector3(0.047, 0.033, 0.024), Color("#dad2b3"))
	for side in [1.0, -1.0]:
		var arm := joint(torso, Vector3(side * 0.255, 0.56, 0))
		arm.rotation.z = side * 0.18
		var forearm := joint(arm, Vector3(0, -0.36, 0))
		oval(arm, Vector3(0, -0.155, 0), Vector3(0.18, 0.46, 0.19), cloth)
		oval(forearm, Vector3(0, -0.14, 0), Vector3(0.12, 0.36, 0.14), skin if side > 0 else cloth)
		oval(forearm, Vector3(0, -0.33, 0.035), Vector3(0.15, 0.20, 0.13), skin)
		for finger in 3:
			oval(forearm, Vector3((finger - 1) * 0.048, -0.425, 0.060),
				Vector3(0.035, 0.145 - finger * 0.011, 0.045), linen)
		arms.append(arm)
		elbows.append(forearm)
		var leg := joint(visual, Vector3(side * 0.114, 0.88, 0))
		var shin := joint(leg, Vector3(0, -0.42, 0))
		oval(leg, Vector3(0, -0.22, 0), Vector3(0.21, 0.52, 0.24), leather)
		oval(shin, Vector3(0, -0.18, 0), Vector3(0.16, 0.44, 0.18), cloth)
		Art.mesh(shin, Vector3(0, -0.395, 0.052), Vector3(0.18, 0.12, 0.31), leather)
		legs.append(leg)
		knees.append(shin)
