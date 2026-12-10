extends CharacterBody3D

const Art = preload("res://placeholder.gd")
const Humanoid = preload("res://player_humanoid.gd")
const SHOT_INTERVAL := 0.21
const WORLD := 1
const DRONE := 4
const CAPSULE_RADIUS := 0.29

@export var step_height := 0.0
@export_flags_3d_physics var camera_collision_mask := WORLD

var health := 100
var ammo := 8
var shots := 0
var yaw := 0.0
var pitch := 0.0
var aim := 0.0
var camera_fraction := 1.0
var settings := Vector3(0.0025, 66, 42)
var active := true
var camera := Camera3D.new()
var visual := Node3D.new()
var humanoid := Humanoid.new()
var camera_shoulder := 0.53
var boom_shape := SphereShape3D.new()
var tracer: MeshInstance3D
var tracer_time := 0.0
var shot_cooldown := 0.0
var hit_flash := 0.0
var shot_message := ""

func _ready() -> void:
	collision_layer = 2
	collision_mask = WORLD | DRONE
	floor_snap_length = 0.35
	floor_constant_speed = true
	var capsule := CapsuleShape3D.new()
	capsule.radius = CAPSULE_RADIUS
	capsule.height = 1.66
	var shape := CollisionShape3D.new()
	shape.shape = capsule
	add_child(shape)
	shape.position.y = 0.83
	add_child(visual)
	humanoid.name = "Humanoid"
	visual.add_child(humanoid)
	add_child(camera)
	camera.current = true
	camera.near = 0.055
	camera.far = 55
	boom_shape.radius = 0.15
	tracer = Art.mesh(self, Vector3.ZERO, Vector3.ONE, Art.AMBER, true)
	tracer.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	(tracer.material_override as StandardMaterial3D).shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	tracer.top_level = true
	tracer.hide()
	update_camera_pose(1.0)

func set_camera_settings(sensitivity: float, hip_fov: float, aim_fov: float) -> void:
	settings = Vector3(clampf(sensitivity, 0.001, 0.008),
		clampf(hip_fov, 50, 95), clampf(aim_fov, 28, 65))

func look(relative: Vector2) -> void:
	var scale := settings.x * lerpf(1.0, 0.58, aim)
	yaw = wrapf(yaw - relative.x * scale, -PI, PI)
	pitch = clampf(pitch - relative.y * scale, -1.25, 1.25)

func update_camera_pose(delta: float) -> void:
	var yaw_basis := Basis(Vector3.UP, yaw)
	var view_basis := yaw_basis * Basis(Vector3.RIGHT, pitch)
	var anchor := global_position + Vector3.UP * 1.43
	var desired_shoulder := lerpf(0.65, 1.05, aim)
	var space := get_world_3d().direct_space_state
	var sweep := PhysicsShapeQueryParameters3D.new()
	sweep.shape = boom_shape
	sweep.transform = Transform3D(Basis.IDENTITY, anchor)
	sweep.collision_mask = camera_collision_mask
	var side_fraction := safe_camera_motion(space, sweep, yaw_basis.x * desired_shoulder)
	var shoulder_limit := desired_shoulder * side_fraction
	var recovery := 1.0 - exp(-14.0 * delta)
	camera_shoulder = minf(shoulder_limit, lerpf(camera_shoulder, shoulder_limit, recovery))
	var arm := yaw_basis.x * camera_shoulder + Vector3.UP * lerpf(0.31, 0.16, aim)
	arm += view_basis.z * lerpf(3.20, 2.20, aim)
	# Tuck the shoulder beside a side wall before sacrificing rear visibility.
	var safe := minf(safe_camera_motion(space, sweep, arm), lerpf(0.90, 1.0, side_fraction))
	camera_fraction = minf(safe, lerpf(camera_fraction, safe, recovery))
	camera.global_transform = Transform3D(view_basis, anchor + arm * camera_fraction)
	camera.fov = lerpf(settings.y, settings.z, aim)
	visual.visible = arm.length() * camera_fraction > 0.85 \
		and camera.global_position.distance_to(global_position + Vector3.UP * 0.9) > 2.0

func safe_camera_motion(space: PhysicsDirectSpaceState3D, sweep: PhysicsShapeQueryParameters3D,
		motion: Vector3) -> float:
	sweep.motion = motion
	var safe := space.cast_motion(sweep)[0]
	return maxf(0.0, safe - 0.015 / motion.length()) if safe < 1.0 else 1.0

func damage(amount: int) -> void:
	health = maxi(0, health - amount)
	hit_flash = 0.27
	if health == 0:
		visual.position.y = 0.34
		visual.rotation.z = 1.45
		humanoid.play_death()
	else:
		humanoid.play_hit()

func _physics_process(delta: float) -> void:
	hit_flash = maxf(0.0, hit_flash - delta)
	tracer_time = maxf(0.0, tracer_time - delta)
	tracer.visible = tracer_time > 0
	if not active:
		return
	if health == 0:
		update_camera_pose(delta)
		return
	shot_cooldown = maxf(shot_cooldown - delta, 0)
	var aiming := Input.is_action_pressed("aim")
	aim = lerpf(aim, 1.0 if aiming else 0.0, 1.0 - exp(-11.0 * delta))
	var controls := Input.get_vector("left", "right", "forward", "back")
	var direction := Basis(Vector3.UP, yaw) * Vector3(controls.x, 0, controls.y)
	var running := Input.is_action_pressed("run") and not aiming
	var speed := 4.55 if running else 2.65
	speed = lerpf(speed, 1.58, aim)
	velocity.x = direction.x * speed
	velocity.z = direction.z * speed
	velocity.y -= 18.0 * delta
	var before_move := global_position
	if step_height > 0.0 and is_on_floor() and direction.length_squared() > 0.001:
		try_step(direction * speed * delta)
	move_and_slide()
	var travel := (global_position - before_move) / delta
	travel.y = 0.0
	if aiming or direction.length_squared() > 0.001:
		var heading := yaw if aiming else atan2(-direction.x, -direction.z)
		visual.rotation.y = lerp_angle(visual.rotation.y, heading, 1.0 - exp(-26.0 * delta))
	update_camera_pose(delta)
	var view := visual.global_basis.inverse() * -camera.global_basis.z
	var target := Vector3.INF
	if aim > 0.04:
		target = visual.to_local(sight_target(get_world_3d().direct_space_state))
	humanoid.animate(delta, visual.global_basis.inverse() * travel, running, aiming, aim, view, target)
	if Input.is_action_pressed("fire") and shot_cooldown <= 0.0001:
		fire()

func try_step(motion: Vector3) -> void:
	var start := global_transform
	if not test_move(start, motion):
		return
	var lift := Vector3.UP * step_height
	# Move the rounded foot far enough over the edge to find a walkable normal.
	# Every segment is swept, including the extra horizontal step reach.
	var advance := motion + motion.normalized() * (CAPSULE_RADIUS * 0.5)
	if test_move(start, lift) or test_move(start.translated(lift), advance):
		return
	var raised := start.translated(lift + advance)
	var down := KinematicCollision3D.new()
	if not test_move(raised, -lift, down):
		return
	if down.get_normal().dot(Vector3.UP) < cos(floor_max_angle) or lift.y + down.get_travel().y < 0.02:
		return
	global_position = raised.origin + down.get_travel()
	# The horizontal motion has already been swept and applied for this tick.
	velocity.x = 0.0
	velocity.z = 0.0

func fire() -> void:
	shot_cooldown = SHOT_INTERVAL
	if ammo == 0:
		shot_message = "No charges"
		return
	ammo -= 1
	shots += 1
	humanoid.fire_animation()
	var space := get_world_3d().direct_space_state
	var target := sight_target(space)
	var muzzle := humanoid.muzzle.global_position
	var ray := PhysicsRayQueryParameters3D.create(muzzle, target + (target - muzzle).normalized() * 0.02, WORLD | DRONE)
	ray.hit_from_inside = true
	var impact := space.intersect_ray(ray)
	var collider = impact.get("collider")
	if collider != null and collider.has_method("damage"):
		collider.damage(30)
		shot_message = "Drone disabled" if collider.health == 0 else "Drone hit"
	else:
		shot_message = "Charge fired"
	var end: Vector3 = impact.get("position", target)
	# Keep the established hit ray, while drawing from the held emitter when it is clear.
	var display_muzzle := muzzle
	var held_muzzle := humanoid.muzzle.global_position
	if visual.visible and (end - held_muzzle).dot(end - muzzle) > 0.0:
		var obstruction := PhysicsRayQueryParameters3D.create(muzzle, held_muzzle, WORLD)
		obstruction.hit_from_inside = true
		if space.intersect_ray(obstruction).is_empty():
			display_muzzle = held_muzzle
	var length := display_muzzle.distance_to(end)
	if length > 0.04:
		tracer.global_position = (display_muzzle + end) / 2.0
		tracer.look_at(end)
		tracer.scale = Vector3(0.021, 0.021, length)
		tracer_time = 0.075

func sight_target(space: PhysicsDirectSpaceState3D) -> Vector3:
	var origin := camera.global_position
	var far_point := origin - camera.global_basis.z * 40.0
	var sight := space.intersect_ray(PhysicsRayQueryParameters3D.create(origin, far_point, WORLD | DRONE))
	return sight.get("position", far_point)
