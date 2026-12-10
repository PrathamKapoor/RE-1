extends Node3D
## Original articulated operator for Relay Annex. Coordinates are metres, forward is -Z.

const GRIP := Vector3(0.0, -0.055, 0.035)
const FOREGRIP := Vector3(-0.025, -0.046, -0.157)

var motion: StringName = &"idle"
var muzzle := Marker3D.new()
var torso := Node3D.new()
var head := Node3D.new()
var weapon := Node3D.new()
var upper_arms: Array[MeshInstance3D] = []
var forearms: Array[MeshInstance3D] = []
var hands: Array[MeshInstance3D] = []
var thighs: Array[MeshInstance3D] = []
var shins: Array[MeshInstance3D] = []
var boots: Array[MeshInstance3D] = []
var stride := Vector3.ZERO
var phase := 0.0
var breath := 0.0
var character: Node3D
var animation_player: AnimationPlayer
var current_animation := ""
var character_load_failed := false
var fire_time := 0.0
var hit_time := 0.0
var death_played := false

func _ready() -> void:
	var cloth := material(Color("#536658"))
	var trim := material(Color("#263633"))
	var trousers := material(Color("#384147"))
	var leather := material(Color("#242b30"))
	var rubber := material(Color("#14191c"))
	var skin := material(Color("#ae785b"))
	var hair := material(Color("#30251f"))
	var hardware := material(Color("#728077"))
	var marking := material(Color("#dea85e"))
	var emitter := material(Color("#f7be72"))
	emitter.emission_enabled = true
	emitter.emission = Color("#ec9b51")
	emitter.emission_energy_multiplier = 0.65

	add_child(torso)
	add_child(head)
	add_child(weapon)
	weapon.name = "Weapon"
	muzzle.name = "Muzzle"
	weapon.add_child(muzzle)
	muzzle.position = Vector3(0, 0, -0.264)

	ellipsoid(torso, Vector3(0, 0.83, 0.01), Vector3(0.325, 0.235, 0.225), trousers)
	ellipsoid(torso, Vector3(0, 1.079, 0.007), Vector3(0.390, 0.53, 0.225), cloth)
	ellipsoid(torso, Vector3(0, 1.206, 0.013), Vector3(0.473, 0.29, 0.247), cloth)
	ellipsoid(torso, Vector3(0, 0.914, 0.005), Vector3(0.35, 0.071, 0.241), leather)
	block(torso, Vector3(0, 0.917, -0.117), Vector3(0.075, 0.042, 0.022), hardware)
	ellipsoid(torso, Vector3(0, 1.37, 0), Vector3(0.124, 0.159, 0.14), trim)
	ellipsoid(torso, Vector3(0, 1.19, 0.125), Vector3(0.299, 0.32, 0.136), trim)
	block(torso, Vector3(0, 1.193, 0.192), Vector3(0.168, 0.113, 0.025), leather)
	block(torso, Vector3(0.026, 1.212, 0.206), Vector3(0.09, 0.019, 0.003), marking)
	for side: float in [-1.0, 1.0]:
		block(torso, Vector3(0.113 * side, 1.218, -0.119), Vector3(0.047, 0.205, 0.027), trim)
		block(torso, Vector3(side * 0.144, 0.881, 0.036), Vector3(0.074, 0.098, 0.121), leather)
		ellipsoid(torso, Vector3(side * 0.208, 1.266, 0.006), Vector3(0.144, 0.155, 0.167), cloth)

	ellipsoid(head, Vector3(0, 0.078, 0), Vector3(0.192, 0.247, 0.194), skin)
	ellipsoid(head, Vector3(0, 0.029, -0.026), Vector3(0.158, 0.119, 0.157), skin)
	ellipsoid(head, Vector3(0, 0.161, 0.018), Vector3(0.206, 0.123, 0.207), hair)
	ellipsoid(head, Vector3(0, 0.104, 0.059), Vector3(0.195, 0.156, 0.128), hair)
	ellipsoid(head, Vector3(0, 0.069, -0.101), Vector3(0.034, 0.04, 0.040), skin)
	for side: float in [-1.0, 1.0]:
		ellipsoid(head, Vector3(side * 0.094, 0.070, 0.004), Vector3(0.033, 0.067, 0.044), skin)
		ellipsoid(head, Vector3(side * 0.039, 0.099, -0.09), Vector3(0.039, 0.014, 0.016), hair)
	ellipsoid(head, Vector3(0.096, 0.078, 0.017), Vector3(0.041, 0.066, 0.055), leather)

	block(weapon, Vector3(0, 0, -0.052), Vector3(0.076, 0.073, 0.262), leather)
	block(weapon, Vector3(0, 0.019, -0.073), Vector3(0.078, 0.035, 0.235), hardware)
	block(weapon, Vector3(0, -0.058, 0.028), Vector3(0.049, 0.094, 0.054), rubber)
	block(weapon, Vector3(0, -0.025, -0.147), Vector3(0.061, 0.052, 0.084), rubber)
	block(weapon, Vector3(0, 0, -0.223), Vector3(0.048, 0.048, 0.081), leather)
	block(weapon, Vector3(0, 0.034, -0.201), Vector3(0.02, 0.015, 0.024), emitter)

	for side in 2:
		upper_arms.append(limb(0.068, 0.049, cloth))
		forearms.append(limb(0.053, 0.035, trim))
		hands.append(ellipsoid(self, Vector3.ZERO, Vector3(0.074, 0.086, 0.096), leather))
		thighs.append(limb(0.086, 0.064, trousers))
		shins.append(limb(0.066, 0.043, trousers))
		boots.append(ellipsoid(self, Vector3.ZERO, Vector3(0.132, 0.147, 0.241), rubber))
	_load_character()
	animate(0.0, Vector3.ZERO, false, false, 0.0, Vector3.FORWARD)

func _load_character() -> void:
	var model_path := "res://assets/kaykit-adventurers/Rogue_Hooded.glb"
	var weapon_path := "res://assets/kaykit-adventurers/crossbow_1handed.gltf"
	if not ResourceLoader.exists(model_path) or not ResourceLoader.exists(weapon_path):
		_fail_character_load("Licensed character or weapon asset is missing")
		return
	var scene: PackedScene = load(model_path)
	if scene == null:
		_fail_character_load("Licensed character scene could not be loaded")
		return
	character = scene.instantiate()
	character.scale = Vector3.ONE * 0.80
	character.rotation.y = PI
	add_child(character)
	animation_player = character.find_child("AnimationPlayer", true, false)
	if animation_player == null:
		character.queue_free()
		character = null
		_fail_character_load("Licensed character has no AnimationPlayer")
		return
	for mesh in character.find_children("*", "MeshInstance3D", true, false):
		if mesh.name in ["Knife_Offhand", "1H_Crossbow", "2H_Crossbow", "Knife", "Throwable"]:
			mesh.hide()
	for animation_name in ["Idle", "Walking_A", "Walking_B", "Running_A", "Running_B", "1H_Ranged_Aiming"]:
		var animation: Animation = animation_player.get_animation(animation_name)
		if animation != null:
			animation.loop_mode = Animation.LOOP_LINEAR
	var skeletons := character.find_children("*", "Skeleton3D", true, false)
	if skeletons.is_empty():
		_fail_character_load("Licensed character has no skeleton")
		return
	var skeleton: Skeleton3D = skeletons[0]
	if skeleton.find_bone("handslot.r") < 0:
		_fail_character_load("Licensed character has no right-hand slot")
		return
	var attachment := BoneAttachment3D.new()
	attachment.name = "WeaponGrip"
	attachment.bone_name = "handslot.r"
	skeleton.add_child(attachment)
	for child in weapon.get_children():
		if child != muzzle:
			child.queue_free()
	var crossbow_scene: PackedScene = load(weapon_path)
	if crossbow_scene == null:
		_fail_character_load("Licensed weapon scene could not be loaded")
		return
	var crossbow: Node3D = crossbow_scene.instantiate()
	crossbow.rotation.y = PI
	weapon.add_child(crossbow)
	weapon.reparent(attachment, false)
	weapon.position = Vector3.ZERO
	weapon.rotation = Vector3.ZERO
	muzzle.position = Vector3(0, 0, -0.58)
	var grip_scale := attachment.global_basis.get_scale().x
	if grip_scale > 0.0001:
		weapon.scale = Vector3.ONE / grip_scale
	torso.hide()
	head.hide()
	for limb_mesh in upper_arms + forearms + hands + thighs + shins + boots:
		limb_mesh.hide()

func _fail_character_load(reason: String) -> void:
	character_load_failed = true
	if is_instance_valid(character):
		character.queue_free()
	character = null
	animation_player = null
	current_animation = ""
	push_error("Character load failed: " + reason)

func fire_animation() -> void:
	if animation_player != null and not death_played:
		var clip := animation_player.get_animation("1H_Ranged_Shoot")
		fire_time = clip.length if clip != null else 0.35
		animation_player.stop()
		current_animation = ""

func play_hit() -> void:
	if animation_player != null and not death_played:
		var clip := animation_player.get_animation("Hit_A")
		hit_time = clip.length if clip != null else 0.35
		animation_player.stop()
		current_animation = ""

func play_death() -> void:
	if animation_player != null and not death_played:
		death_played = true
		animation_player.play("Death_A", 0.08)

func animate(delta: float, travel: Vector3, running: bool, aiming: bool, aim: float, view: Vector3, target := Vector3.INF) -> void:
	var speed := travel.length()
	motion = &"idle"
	if aiming:
		motion = &"aim"
	elif speed > 0.12:
		motion = &"run" if running else &"walk"
	breath += delta
	stride = stride.lerp(travel, 1.0 - exp(-13.0 * delta))
	var stride_speed := stride.length()
	var cadence := lerpf(1.5, 2.7, clampf((stride_speed - 1.58) / 2.97, 0.0, 1.0))
	phase = fposmod(phase + TAU * cadence * delta * clampf(stride_speed / 0.45, 0.0, 1.0), TAU)
	var sway := sin(phase) * minf(stride_speed / 4.55, 1.0)
	var bob := 0.007 * sin(breath * 3.0) + 0.029 * absf(sway)
	torso.position.y = bob - aim * 0.03
	torso.rotation.y = sway * 0.11 * (1.0 - aim) - aim * 0.10
	torso.rotation.x = -stride_speed * 0.022
	head.position = torso.transform * Vector3(0, 1.43, 0.004)
	head.rotation.x = view.y * aim * 0.42
	head.rotation.y = torso.rotation.y * 0.4

	if character == null:
		weapon.position = torso.transform * Vector3(lerpf(0.085, 0.145, aim), lerpf(1.12, 1.305, aim),
			lerpf(-0.239, -0.283, aim))
	var sight := view
	if target.is_finite():
		var weapon_origin := to_local(weapon.global_position)
		var toward_target := (target - weapon_origin).normalized()
		if toward_target.dot(view) > 0.65 and absf(toward_target.y) < 0.97:
			sight = toward_target
	if character == null:
		weapon.basis = Basis.looking_at(Vector3(-0.17, -0.37, -1.0).normalized().slerp(sight, aim))
	else:
		var grip_scale := weapon.global_basis.get_scale()
		weapon.global_basis = Basis.looking_at(global_basis * sight).scaled(grip_scale)
	if character != null:
		if death_played:
			return
		fire_time = maxf(0.0, fire_time - delta)
		hit_time = maxf(0.0, hit_time - delta)
		character.position.y = bob * 0.25
		character.rotation.y = PI + torso.rotation.y
		var desired := "Hit_A" if hit_time > 0.0 else "1H_Ranged_Shoot" if fire_time > 0.0 else "1H_Ranged_Aiming" if aiming else "Running_A" if running and speed > 0.12 else "Walking_A" if speed > 0.12 else "Idle"
		if current_animation != desired or not animation_player.is_playing():
			current_animation = desired
			animation_player.play(desired, 0.12)
		return

	for index in 2:
		var side := float(index * 2 - 1)
		var cycle := phase + index * PI
		var foot := Vector3(side * 0.117, 0.076, side * aim * 0.085)
		foot -= stride * (cos(cycle) / (2.0 * cadence))
		foot.y += maxf(0.0, sin(cycle)) * minf(stride_speed * 0.049, 0.19)
		var hip := Vector3(side * 0.091, 0.814 + torso.position.y, 0.014)
		var knee := bend(hip, foot, 0.382, 0.383, Vector3.FORWARD)
		place_limb(thighs[index], hip, knee)
		place_limb(shins[index], knee, foot)
		boots[index].position = foot + Vector3(0, 0, -0.047)
		boots[index].rotation.x = maxf(0.0, sin(cycle)) * sway * side * 0.45

		var shoulder := torso.transform * Vector3(side * 0.201, 1.274, 0.008)
		var hand := weapon.transform * (GRIP if index == 1 else FOREGRIP)
		var elbow := bend(shoulder, hand, 0.269, 0.244, Vector3(side * 0.40, -1.0, 0.1))
		place_limb(upper_arms[index], shoulder, elbow)
		place_limb(forearms[index], elbow, hand)
		hands[index].position = hand
		hands[index].basis = weapon.basis

func bend(start: Vector3, end: Vector3, upper: float, lower: float, pole: Vector3) -> Vector3:
	var distance := maxf(start.distance_to(end), 0.001)
	var axis := (end - start) / distance
	var reach := minf(distance, upper + lower - 0.001)
	var along := (upper * upper - lower * lower + reach * reach) / (2.0 * reach)
	var outward := (pole - axis * pole.dot(axis)).normalized()
	return start + axis * along + outward * sqrt(maxf(0.0, upper * upper - along * along))

func place_limb(mesh: MeshInstance3D, start: Vector3, end: Vector3) -> void:
	var segment := start - end
	var axis := segment.normalized()
	mesh.transform = Transform3D(Basis(Quaternion(Vector3.UP, axis)).scaled_local(
		Vector3(1.0, segment.length() + 0.045, 1.0)), (start + end) * 0.5)

func limb(top: float, bottom: float, surface: Material) -> MeshInstance3D:
	var cylinder := CylinderMesh.new()
	cylinder.top_radius = top
	cylinder.bottom_radius = bottom
	cylinder.height = 1.0
	cylinder.radial_segments = 12
	cylinder.rings = 1
	return add_mesh(self, cylinder, Vector3.ZERO, surface)

func ellipsoid(parent: Node3D, offset: Vector3, size: Vector3, surface: Material) -> MeshInstance3D:
	var sphere := SphereMesh.new()
	sphere.radial_segments = 16
	sphere.rings = 8
	var instance := add_mesh(parent, sphere, offset, surface)
	instance.scale = size
	return instance

func block(parent: Node3D, offset: Vector3, size: Vector3, surface: Material) -> void:
	var box := BoxMesh.new()
	box.size = size
	add_mesh(parent, box, offset, surface)

func add_mesh(parent: Node3D, geometry: Mesh, offset: Vector3, surface: Material) -> MeshInstance3D:
	var instance := MeshInstance3D.new()
	instance.mesh = geometry
	instance.material_override = surface
	parent.add_child(instance)
	instance.position = offset
	return instance

func material(color: Color) -> StandardMaterial3D:
	var surface := StandardMaterial3D.new()
	surface.albedo_color = color
	surface.roughness = 0.88
	return surface
