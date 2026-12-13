extends SceneTree

const Player = preload("res://player.gd")
const Progression = preload("res://progression.gd")
var failures := 0

func _initialize() -> void:
	call_deferred("run")

func run() -> void:
	for action in ["forward", "back", "left", "right", "run", "aim", "fire"]:
		InputMap.add_action(action)
	var floor_body := StaticBody3D.new()
	add_box(floor_body, Vector3(40, 0.2, 40), Vector3(0, -0.1, 0))
	var player := Player.new()
	root.add_child(player)
	await physics_frames(6)
	var rig := player.visual.get_node_or_null("Humanoid")
	expect(rig != null, "player instantiates an articulated humanoid")
	expect(rig != null and rig.character != null, "licensed skeletal model loads instead of fallback")
	player.yaw = PI / 2.0
	Input.action_press("forward")
	await physics_frames(12)
	expect(player.position.x < -0.35 and absf(player.position.z) < 0.05, "forward input follows camera yaw")
	if rig != null:
		expect(rig.get("motion") == &"walk", "moving without sprint selects walk")
		if rig.character != null:
			await physics_frames(2)
			expect(rig.animation_player.current_animation == "Walking_A" and rig.animation_player.is_playing(),
				"walk plays the skeletal Walking animation")
		else:
			var boots: Array = rig.get("boots")
			var first_pose: Vector3 = boots[0].position
			await physics_frames(5)
			expect(boots[0].position.distance_to(first_pose) > 0.10, "walk animates the boot meshes")
	Input.action_press("run")
	await physics_frames(12)
	if rig != null:
		expect(rig.get("motion") == &"run", "sprint selects run")
	Input.action_release("run")
	Input.action_release("forward")
	await physics_frames(12)
	if rig != null:
		expect(rig.get("motion") == &"idle", "releasing controls settles into idle")
		expect(rig.animation_player.get_animation("Walking_A").loop_mode == Animation.LOOP_LINEAR
			and rig.animation_player.get_animation("Running_A").loop_mode == Animation.LOOP_LINEAR,
			"locomotion animations loop without end-of-clip stalls")

	var start_fov := player.camera.fov
	Input.action_press("aim")
	player.pitch = -0.22
	await physics_frames(2)
	expect(player.camera.fov < start_fov and player.camera.fov > 43.0, "aim interpolates rather than snapping")
	await physics_frames(40)
	expect(absf(player.camera.fov - 42.0) < 0.1, "aim settles at configured FOV")
	if rig != null:
		var muzzle := rig.muzzle as Marker3D
		expect(rig.get("motion") == &"aim", "aim uses a held pose")
		var camera_forward := -player.camera.global_basis.z
		var floor_hit := player.camera.global_position - camera_forward * (
			player.camera.global_position.y / camera_forward.y)
		expect((-muzzle.global_basis.z).dot(muzzle.global_position.direction_to(floor_hit)) > 0.9999,
			"held emitter converges on the camera sight line at the floor")
		var weapon := muzzle.get_parent() as Node3D
		expect(weapon.get_parent() is BoneAttachment3D and weapon.get_parent().name == "WeaponGrip",
			"held weapon is attached to the character's right hand slot")
		if rig.character != null:
			var held_offset: Vector3 = weapon.global_position - player.global_position
			expect(Vector2(held_offset.x, held_offset.z).length() < 0.65
				and rig.animation_player.current_animation == "1H_Ranged_Aiming",
				"held weapon stays near the body and uses the skeletal aim animation")
		else:
			var hands: Array = rig.get("hands")
			expect(weapon.to_local(hands[1].global_position).distance_to(Vector3(0, -0.055, 0.035)) < 0.005
				and weapon.to_local(hands[0].global_position).distance_to(Vector3(-0.025, -0.046, -0.157)) < 0.005,
				"both hands stay planted on their grips through pitched aim")
		for mesh in rig.character.find_children("*", "MeshInstance3D", true, false):
			expect(mesh.name not in ["Knife_Offhand", "1H_Crossbow", "2H_Crossbow", "Knife", "Throwable"] or not mesh.visible,
				"bundled accessory is hidden: " + mesh.name)
		var crossbow := weapon.get_child(weapon.get_child_count() - 1) as Node3D
		expect(absf(crossbow.rotation.y - PI) < 0.01, "crossbow front aligns with the muzzle sight direction")
	Input.action_release("aim")

	var wall := StaticBody3D.new()
	add_box(wall, Vector3(0.2, 3, 6), player.position + Vector3(0.65, 1, 0))
	await physics_frames(6)
	expect(player.camera_fraction < 0.3, "camera contracts before a wall behind player")
	expect(not player.visual.visible, "close contracted camera fades the character")
	var blocked_fraction := player.camera_fraction
	wall.queue_free()
	await physics_frames(3)
	expect(player.camera_fraction > blocked_fraction and player.camera_fraction < 0.8,
		"camera recovers gradually when the wall clears")
	await physics_frames(30)
	expect(player.camera_fraction > 0.99, "camera restores the full boom")
	player.yaw = 0.0
	player.pitch = 0.0
	var side_wall := StaticBody3D.new()
	add_box(side_wall, Vector3(0.2, 3, 8), player.position + Vector3(0.42, 1, 1))
	await physics_frames(35)
	expect(player.camera.global_position.z - player.position.z > 2.6,
		"camera preserves rear distance beside a narrow shoulder-side wall")
	Input.action_press("aim")
	await physics_frames(12)
	expect(player.camera.global_position.distance_to(player.global_position + Vector3.UP * 0.9) > 2.0
		and player.visual.visible, "side wall preserves clear rear distance and visible model")
	Input.action_release("aim")
	expect(player.health == 100 and player.ammo == 8 and player.shots == 0, "movement and aim preserve player resources")
	player.fire()
	await physics_frames(2)
	expect(rig.animation_player.current_animation == "1H_Ranged_Shoot", "fire plays a single-shot skeletal animation")
	await physics_frames(11)
	player.fire()
	await physics_frames(2)
	expect(rig.animation_player.current_animation == "1H_Ranged_Shoot"
		and rig.animation_player.current_animation_position < 0.08,
		"successive shots restart the firing animation")
	player.damage(15)
	await physics_frames(2)
	expect(rig.animation_player.current_animation == "Hit_A", "nonlethal damage plays a hit reaction")
	player.damage(85)
	await physics_frames(2)
	expect(rig.animation_player.current_animation == "Death_A", "lethal damage plays the skeletal Death animation")
	expect(ResourceLoader.exists("res://assets/robot-expressive/RobotExpressive.glb"),
		"CC0 robot remains available only as a regression fixture")
	player.free()
	side_wall.free()
	await check_camera_visibility()
	await check_restored_camera()
	print("CHAR-001 controller failures: ", failures)
	quit(1 if failures else 0)

func check_camera_visibility() -> void:
	var player := Player.new()
	root.add_child(player)
	await physics_frames(30)
	expect(player.camera.global_position.distance_to(Vector3(0.65, 1.74, 3.20)) < 0.02,
		"open space retains the right-shoulder composition")
	expect(player.camera_base.distance_to(Vector3(0.65, 1.74, 0.0)) < 0.02,
		"camera base resolves the shoulder anchor rather than the boom tip")

	var corner := StaticBody3D.new()
	add_box(corner, Vector3(0.65, 3.2, 0.30), Vector3(0.075, 1.6, 1.60))
	await physics_frames(2)
	var space := player.get_world_3d().direct_space_state
	var anchor := player.global_position + Vector3.UP * 1.43
	var ray := PhysicsRayQueryParameters3D.create(player.camera.global_position, anchor, 1)
	expect(space.intersect_ray(ray).is_empty(),
		"camera sees the player anchor even when the preferred boom clears an occluding corner")
	expect(player.camera.global_position.z - player.global_position.z > 2.6,
		"an unobstructed alternate shoulder retains rear distance (%s)" % player.camera.global_position)
	corner.free()

	var wide_corner := StaticBody3D.new()
	add_box(wide_corner, Vector3(0.90, 3.2, 0.30), Vector3(0.0, 1.6, 1.60))
	await physics_frames(2)
	ray.from = player.camera.global_position
	expect(space.intersect_ray(ray).is_empty() and player.camera.global_position.z < 1.45,
		"camera contracts in front of a corner when both full-length shoulders lose sight of the anchor")
	wide_corner.free()

	var shelf := StaticBody3D.new()
	add_box(shelf, Vector3(4.0, 0.06, 0.6), Vector3(0.0, 1.51, 1.0))
	await physics_frames(12)
	ray.from = player.camera.global_position
	var lens := PhysicsShapeQueryParameters3D.new()
	var lens_shape := SphereShape3D.new()
	lens_shape.radius = 0.15
	lens.shape = lens_shape
	lens.transform.origin = ray.from
	lens.collision_mask = 1
	expect(ray.from.z < 0.7 and space.intersect_ray(ray).is_empty() and space.intersect_shape(lens).is_empty(),
		"an elevated occluder triggers the direct fallback with clear sight and lens clearance")
	shelf.free()

	var rear_wall := StaticBody3D.new()
	add_box(rear_wall, Vector3(6.0, 3.2, 0.2), Vector3(0.0, 1.6, 1.150))
	var side_wall := StaticBody3D.new()
	side_wall.collision_layer = 8
	add_box(side_wall, Vector3(0.2, 3.2, 4.0), Vector3(0.30, 1.6, 0.0))
	var left_wall := StaticBody3D.new()
	left_wall.collision_layer = 8
	add_box(left_wall, Vector3(0.2, 3.2, 4.0), Vector3(-0.30, 1.6, 0.0))
	player.camera_collision_mask = 1 | 8
	await physics_frames(30)
	var rear := player.camera.global_position.z - player.global_position.z
	expect(absf(player.camera.global_position.x - player.global_position.x) < 0.10
		and absf(rear - 0.87) < 0.03, "close-camera fixture centers the boom at about 0.87 m rear clearance (%s)"
		% (player.camera.global_position - player.global_position))
	expect(not player.visual.visible, "centered close camera hides the avatar")
	rear_wall.free()
	side_wall.free()
	left_wall.free()
	player.free()

func check_restored_camera() -> void:
	var scene := Progression.new()
	root.add_child(scene)
	await physics_frames(3)
	scene.set_paused(true)
	await process_frame
	var previous_basis := scene.player.camera.global_basis
	scene.state.yaw = PI / 2.0
	scene.state.pitch = 0.18
	scene.apply_state()
	expect(scene.player.camera.global_basis.is_equal_approx(previous_basis),
		"restoring from an idle callback leaves the camera solve for physics")
	await physics_frames(2)
	var restored_basis := Basis(Vector3.UP, PI / 2.0) * Basis(Vector3.RIGHT, 0.18)
	expect(scene.player.camera.global_basis.is_equal_approx(restored_basis),
		"the first physics tick refreshes restored yaw and pitch while paused")
	scene.free()

func add_box(body: StaticBody3D, size: Vector3, location: Vector3) -> void:
	var box := BoxShape3D.new()
	box.size = size
	var collider := CollisionShape3D.new()
	collider.shape = box
	body.add_child(collider)
	body.position = location
	root.add_child(body)

func physics_frames(count: int) -> void:
	for frame in count:
		await physics_frame

func expect(condition: bool, description: String) -> void:
	print("PASS: " if condition else "FAIL: ", description)
	if not condition:
		failures += 1
