extends CharacterBody3D

const Art = preload("res://placeholder.gd")
const Feedback = preload("res://combat_feedback.gd")

const WORLD := 1
const PLAYER := 2
const SIGHT_RANGE := 6.4
const ATTACK_RANGE := 2.15
const CHASE_SPEED := 1.55
const PATROL_SPEED := 0.62
const WINDUP := 0.30
const RECOVER := 0.16
const COOLDOWN := 0.40
const STAGGER := 0.20
const STRIKE_DAMAGE := 14
const SEARCH_TIME := 2.4

var player: CharacterBody3D
var max_health := 60
var health := 60
var dead := false
var state := "patrol"
var telegraph := 0.0
var cooldown := 0.0
var stagger := 0.0
var recover_time := 0.0
var search_time := 0.0
var hit_serial := 0
var last_hit_kill := false
var home := Vector3.ZERO
var bounds_min := Vector3(-4.6, 0, -21.2)
var bounds_max := Vector3(4.6, 0, -14.0)
var last_known := Vector3.ZERO
var patrol_target := Vector3.ZERO

var visual := Node3D.new()
var eye: MeshInstance3D
var alert_ring: MeshInstance3D
var arms: Array[MeshInstance3D] = []
var feedback
var anim_time := 0.0
var arm_lift := 0.0
var hit_flash := 0.0

func _ready() -> void:
	collision_layer = 4
	collision_mask = WORLD | PLAYER
	floor_snap_length = 0.25
	Art.box_shape(self, Vector3.UP * 0.88, Vector3(0.82, 1.10, 0.62))
	add_child(visual)
	Art.mesh(visual, Vector3.UP * 0.82, Vector3(0.78, 0.61, 0.61), Art.RUST)
	Art.mesh(visual, Vector3.UP * 1.23, Vector3(0.44, 0.23, 0.36), Art.INK)
	eye = Art.mesh(visual, Vector3(0, 1.01, 0.315), Vector3(0.54, 0.095, 0.045), Art.AMBER, true)
	for side in [-1, 1]:
		arms.append(Art.mesh(visual, Vector3(side * 0.46, 0.76, 0), Vector3(0.15, 0.21, 0.46), Art.WALL))
	alert_ring = Art.mesh(visual, Vector3(0, 0.30, 0), Vector3(1.34, 0.02, 1.10), Color("#ff4a33"), true)
	alert_ring.hide()
	home = global_position
	last_known = home
	patrol_target = home + Vector3(-2.4, 0, 0.5)
	feedback = Feedback.new()
	feedback.name = "CombatFeedback"
	feedback.drone = self
	add_child(feedback)

func set_state(next: String) -> void:
	state = next
	telegraph = WINDUP if next == "windup" else 0.0
	recover_time = RECOVER if next == "recover" else 0.0

func inside_bounds(point: Vector3) -> bool:
	return point.x >= bounds_min.x and point.x <= bounds_max.x \
		and point.z >= bounds_min.z and point.z <= bounds_max.z

func clamp_to_bounds(point: Vector3) -> Vector3:
	return Vector3(clampf(point.x, bounds_min.x, bounds_max.x), point.y,
		clampf(point.z, bounds_min.z, bounds_max.z))

func can_see(target: Node3D) -> bool:
	if target == null or not is_instance_valid(target) or target.health == 0:
		return false
	var offset := target.global_position - global_position
	if Vector3(offset.x, 0, offset.z).length() > SIGHT_RANGE or absf(offset.y) > 0.8:
		return false
	var query := PhysicsRayQueryParameters3D.create(global_position + Vector3.UP * 1.05,
		target.global_position + Vector3.UP * 1.05, WORLD | PLAYER, [get_rid()])
	return get_world_3d().direct_space_state.intersect_ray(query).get("collider") == target

func damage(amount: int) -> void:
	if dead:
		return
	health = maxi(0, health - amount)
	hit_serial += 1
	last_hit_kill = health == 0
	if feedback != null:
		feedback.register_hit(last_hit_kill)
	if health == 0:
		dead = true
		state = "dead"
		telegraph = 0.0
		velocity = Vector3.ZERO
		collision_layer = 0
		visual.position.y = -0.48
		visual.rotation.z = 0.50
		if eye != null:
			var eye_mat := eye.material_override as StandardMaterial3D
			eye_mat.emission_energy_multiplier = 0.0
			eye_mat.albedo_color = Art.WALL
		alert_ring.hide()
		return
	stagger = STAGGER
	if state == "windup" or state == "recover":
		set_state("chase")

func strike() -> void:
	var flat := Vector3(player.global_position.x - global_position.x, 0,
		player.global_position.z - global_position.z)
	var justified: bool = player.health > 0 and inside_bounds(player.global_position) \
		and flat.length() <= ATTACK_RANGE * 1.25 and can_see(player)
	if justified:
		player.damage(STRIKE_DAMAGE)
		if feedback != null:
			feedback.register_incoming()
	set_state("recover")
	cooldown = COOLDOWN

func steer(flat: Vector3, speed: float, delta: float) -> void:
	if flat.length_squared() > 0.001:
		velocity.x = flat.normalized().x * speed
		velocity.z = flat.normalized().z * speed
		visual.rotation.y = lerp_angle(visual.rotation.y, atan2(flat.x, flat.z),
			1.0 - exp(-12.0 * delta))
	else:
		velocity.x = 0.0
		velocity.z = 0.0

func patrol(delta: float) -> void:
	var to := patrol_target - global_position
	var flat := Vector3(to.x, 0, to.z)
	if flat.length() < 0.35:
		patrol_target = home + Vector3(2.4, 0, -0.5) if patrol_target.x < home.x \
			else home + Vector3(-2.4, 0, 0.5)
		flat = Vector3(patrol_target.x - global_position.x, 0, patrol_target.z - global_position.z)
	steer(flat, PATROL_SPEED, delta)

func animate(delta: float) -> void:
	anim_time += delta
	var rate := 8.0 if state == "chase" else 3.4
	var bob := sin(anim_time * rate) * (0.026 if state == "chase" else 0.014)
	var glow := 0.65
	var lean := 0.0
	var lift := 0.0
	match state:
		"windup":
			glow = 2.4 + 0.9 * sin(anim_time * 30.0)
			lean = 0.20
			lift = 0.16
		"recover":
			glow = 1.7
			lean = -0.17
			lift = -0.06
		"search":
			glow = 1.1
	if hit_flash > 0.0:
		glow = 3.0
	visual.position.y = bob
	visual.position.x = sin(anim_time * 72.0) * 0.045 if stagger > 0.0 else 0.0
	visual.rotation.x = lerpf(visual.rotation.x, lean, 1.0 - exp(-18.0 * delta))
	arm_lift = lerpf(arm_lift, lift, 1.0 - exp(-16.0 * delta))
	for arm in arms:
		arm.position.y = 0.76 + arm_lift
	if eye != null:
		var eye_mat := eye.material_override as StandardMaterial3D
		eye_mat.emission_energy_multiplier = maxf(0.0, glow)
		eye_mat.albedo_color = Color("#ff4a33") if glow > 1.5 else Art.AMBER
	if alert_ring != null:
		alert_ring.visible = state == "windup" or state == "recover"
		if alert_ring.visible:
			var beat := 0.85 + 0.25 * sin(anim_time * 30.0)
			alert_ring.scale = Vector3(beat, 1.0, beat)

func _physics_process(delta: float) -> void:
	if dead:
		return
	hit_flash = maxf(0.0, hit_flash - delta)
	cooldown = maxf(0.0, cooldown - delta)
	stagger = maxf(0.0, stagger - delta)
	telegraph = maxf(0.0, telegraph - delta)
	recover_time = maxf(0.0, recover_time - delta)
	if is_instance_valid(player) and player.health == 0 and state != "patrol":
		set_state("patrol")
		alert_ring.hide()
	animate(delta)
	if not is_instance_valid(player) or player.health == 0:
		steer(Vector3.ZERO, 0.0, delta)
		velocity.y -= 18.0 * delta
		move_and_slide()
		return
	var flat := Vector3(player.global_position.x - global_position.x, 0,
		player.global_position.z - global_position.z)
	var distance := flat.length()
	var sees := can_see(player)
	var reachable := sees and inside_bounds(player.global_position)
	if not inside_bounds(player.global_position):
		if state != "patrol":
			set_state("patrol")
		patrol(delta)
		velocity.y -= 18.0 * delta
		move_and_slide()
		return
	if sees:
		last_known = player.global_position
	match state:
		"patrol":
			if reachable:
				set_state("chase")
			else:
				patrol(delta)
		"chase":
			if not sees:
				search_time = SEARCH_TIME
				set_state("search")
			elif distance <= ATTACK_RANGE and cooldown <= 0.0 and stagger <= 0.0:
				set_state("windup")
			else:
				steer(Vector3.ZERO if stagger > 0.0 else flat, CHASE_SPEED, delta)
		"windup":
			if not sees or distance > ATTACK_RANGE * 1.35:
				set_state("chase")
			elif telegraph <= 0.0:
				strike()
			else:
				steer(Vector3.ZERO, 0.0, delta)
		"recover":
			if recover_time <= 0.0:
				set_state("chase" if sees else "search")
			else:
				steer(Vector3.ZERO, 0.0, delta)
		"search":
			search_time = maxf(0.0, search_time - delta)
			if reachable:
				set_state("chase")
			elif search_time <= 0.0:
				set_state("patrol")
			else:
				var to_last := Vector3(last_known.x - global_position.x, 0,
					last_known.z - global_position.z)
				if to_last.length() > 0.35:
					steer(to_last, CHASE_SPEED * 0.5, delta)
	velocity.y -= 18.0 * delta
	move_and_slide()
	var bounded := clamp_to_bounds(global_position)
	if bounded != global_position:
		global_position = bounded
		velocity.x = 0.0
		velocity.z = 0.0
