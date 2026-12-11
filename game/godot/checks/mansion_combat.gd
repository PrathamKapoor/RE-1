extends SceneTree

const Art = preload("res://placeholder.gd")

var mansion: Node3D
var enemy: CharacterBody3D
var player: CharacterBody3D
var output := ""
var checks := {}
var screenshot := ""
var fresh_pose: Array[Vector3]

func _initialize() -> void:
	call_deferred("run")

func run() -> void:
	var args := OS.get_cmdline_user_args()
	var index := args.find("--evidence")
	if index >= 0 and index + 1 < args.size():
		output = args[index + 1]
		DirAccess.make_dir_recursive_absolute(output)
	mansion = load("res://mansion.tscn").instantiate()
	root.add_child(mansion)
	player = mansion.player
	enemy = mansion.get_node_or_null("TheSteward")
	expect(enemy != null, "one Steward is present in the playable mansion")
	if enemy == null:
		finish()
		return
	fresh_pose = steward_pose()

	# The closed service panel separates this fixture from the corridor.
	place_player("dining", Vector3(-7.0, 0.02, -3.40))
	await ticks(8)
	var before_patrol := enemy.position
	await ticks(40)
	expect(enemy.is_on_floor() and absf(enemy.position.y) < 0.03, "gravity settles the Steward on the corridor floor")
	expect(enemy.position.distance_to(before_patrol) > 0.20, "Steward patrols while the player is behind the closed door")
	enemy.position = Vector3(-7.0, 0.02, -5.55)
	await ticks(2)
	var panel: StaticBody3D = mansion.world.panels.service_passage
	var eye := enemy.global_position + Vector3.UP * 1.56
	var target := player.global_position + Vector3.UP * 1.32
	var ray := PhysicsRayQueryParameters3D.create(eye, target, enemy.WORLD | enemy.PLAYER, [enemy.get_rid()])
	var space := enemy.get_world_3d().direct_space_state
	var closed_hit = space.intersect_ray(ray).get("collider")
	ray.exclude = [enemy.get_rid(), panel.get_rid()]
	var offset := player.position - enemy.position
	offset.y = 0.0
	expect(closed_hit == panel and space.intersect_ray(ray).get("collider") == player
		and not enemy.has_clear_view(offset) and enemy.state == "patrol" and player.health == 100,
		"the closed service panel blocks sight, awareness and damage along an otherwise clear sightline")
	enemy.reset()

	place_player("west_hall", Vector3(-7.35, 0.02, -6.30))
	var cover := Art.block(mansion, Vector3(-6.5, 1.2, -7.0), Vector3(0.2, 2.4, 3.7), Art.WALL)
	await ticks(35)
	expect(enemy.state == "patrol" and player.health == 100, "solid cover blocks sight within the same room")
	cover.queue_free()
	await ticks(2)
	Input.action_press("aim")
	var before_chase := enemy.position.distance_to(player.position)
	aim_at_enemy()
	expect(await wait_for_state("chase", 90), "visible player draws pursuit")
	expect(await wait_for_state("windup", 150), "pursuit reaches a visible attack windup")
	expect(enemy.position.distance_to(player.position) < before_chase - 0.35, "pursuit closes actual distance")
	expect(player.health == 100, "entering windup does not damage the player")
	await ticks(16, true)
	expect(enemy.state == "windup" and player.health == 100, "windup gives the player time to react")
	await capture()
	var windup_left: float = enemy.phase_left
	mansion.set_paused(true)
	await ticks(50)
	expect(enemy.phase_left == windup_left and player.health == 100, "pause freezes the encounter mid-windup")
	mansion.set_paused(false)
	expect(await wait_for_state("recover", 100), "strike transitions into recovery")
	await ticks(1, true)
	var hurt: int = player.health
	expect(hurt < 100 and hurt > 0 and mansion.state.health == hurt, "strike damages the actual player and progression vitals")
	await ticks(18, true)
	expect(player.health == hurt, "recovery prevents immediate repeated damage")

	expect(await wait_for_state("windup", 120), "Steward retries after recovering")
	var before_dodge := player.position
	Input.action_press("back")
	var recovered := await wait_for_state("recover", 100)
	Input.action_release("back")
	expect(recovered and before_dodge.distance_to(player.position) > 0.60 and player.health == hurt,
		"backing out of reach during windup makes the strike miss")
	place_player("west_hall", before_dodge)
	expect(await wait_for_state("windup", 120), "Steward winds up again while player stays in reach")
	var ammo: int = player.ammo
	var enemy_health: int = enemy.health
	await shoot()
	expect(player.shots == 1 and player.ammo == ammo - 1 and mansion.state.ammo == ammo - 1,
		"real aimed fire consumes one charge and updates progression")
	expect(enemy.health == enemy_health - 30 and enemy.state == "stagger", "hitscan staggers the Steward out of a windup")
	expect(player.health == hurt, "interrupted windup does not land a strike")
	await ticks(14, true)
	await shoot()
	await ticks(14, true)
	await shoot()
	expect(player.shots == 3 and player.ammo == ammo - 3 and enemy.health == 0 and enemy.state == "dead",
		"three aimed charges kill the Steward")
	var death_hp: int = player.health
	await ticks(135)
	expect(player.health == death_hp and enemy.collision_layer == 0,
		"corpse cannot attack and clears the physical path")
	Input.action_release("aim")
	await command("progression_reset", 8)
	expect(enemy.health == enemy_health and enemy.state == "patrol" and enemy.is_on_floor()
		and mansion.state.room == "entrance", "reset starts a fresh encounter and patrol")

	await check_checkpoint()
	await check_doorway()
	await check_point_blank()
	await check_leash()
	await check_storage_portal()
	await check_storage_pursuit_resumes()
	finish()

func check_checkpoint() -> void:
	enemy.set_physics_process(false)
	enemy.damage(30)
	await command("progression_load")
	expect(mansion.notice == "No checkpoint found." and enemy.health == 60 and enemy.state == "stagger",
		"an unsuccessful load leaves the current encounter intact")
	expect(mansion.state.open_door("dining_double"), "dining checkpoint fixture is reachable")
	mansion.world.sync(mansion.state)
	var saved := Vector3(-7.0, 0.02, -2.0)
	place_player("dining", saved)
	await ticks(4)
	await command("progression_save")
	expect(mansion.notice == "Checkpoint saved.", "dining checkpoint writes successfully")
	place_player("west_hall", Vector3(-8.0, 0.02, -7.0))
	enemy.position = Vector3(-8.0, 0.02, -7.8)
	enemy.velocity = Vector3.LEFT
	enemy.strike_heading = Vector3.LEFT
	enemy.animate(0.15, 1.0)
	player.damage(21)
	player.ammo -= 1
	await command("progression_load")
	expect(mansion.notice == "Checkpoint loaded." and mansion.state.room == "dining"
		and player.position.distance_to(saved) < 0.03 and player.health == 100 and player.ammo == 8,
		"checkpoint load restores player position, health, and ammo")
	expect(steward_is_fresh(), "checkpoint load clears live combat and restores the fresh patrol pose")
	enemy.damage(90)
	enemy.animate(0.5, 0.0)
	await command("progression_load")
	expect(steward_is_fresh(), "checkpoint load revives the corpse and restores collision and pose")
	enemy.damage(90)
	enemy.animate(0.5, 0.0)
	await command("progression_reset")
	expect(steward_is_fresh(), "run reset restores the same fresh Steward state as checkpoint load")
	enemy.set_physics_process(true)

func check_doorway() -> void:
	mansion.state.open_door("dining_double")
	place_player("dining", Vector3(-7.0, 0.02, -4.6))
	expect(mansion.state.open_door("service_passage"), "service passage fixture opens")
	mansion.world.sync(mansion.state)
	enemy.position = Vector3(-7.0, 0.02, -5.60)
	enemy.visual.rotation.y = 0.0
	place_player("west_hall", Vector3(-7.0, 0.02, -4.65))
	expect(await wait_for_state("chase", 50), "Steward acquires a visible player in the open connector")
	Input.action_press("aim")
	await ticks(25, true)
	var ammo: int = player.ammo
	var enemy_health: int = enemy.health
	await shoot()
	expect(player.ammo == ammo - 1 and enemy.health == enemy_health - 30,
		"aimed fire through the open doorway damages the Steward")
	Input.action_release("aim")
	enemy.reset()
	enemy.position = Vector3(-6.25, 0.02, -5.60)
	place_player("west_hall", Vector3(-7.0, 0.02, -5.22))
	expect(await wait_for_state("windup", 75), "Steward winds up on the corridor side of the doorway")
	var health: int = player.health
	place_player("west_hall", Vector3(-7.0, 0.02, -4.92))
	var recovered := await wait_for_state("recover", 65)
	expect(recovered and player.health == health - 21, "a strike connects after crossing the open threshold within reach")
	await command("progression_reset")

func check_point_blank() -> void:
	enemy.set_physics_process(false)
	enemy.position = Vector3(-5.25, 0.02, -6.39)
	mansion.state.open_door("dining_double")
	mansion.state.room = "dining"
	mansion.state.open_door("service_passage")
	mansion.world.sync(mansion.state)
	place_player("west_hall", Vector3(-5.90, 0.02, -6.10))
	Input.action_press("aim")
	await ticks(55, true)
	# Pin the marker so this ray-origin case is independent of the weapon animation.
	var muzzle: Marker3D = player.humanoid.muzzle
	var original_marker := muzzle.position
	muzzle.global_position = enemy.global_position + Vector3.UP * 1.24
	var ammo: int = player.ammo
	var shots: int = player.shots
	player.fire()
	muzzle.position = original_marker
	await ticks(1)
	expect(player.shots == shots + 1 and player.ammo == ammo - 1 and enemy.health == 60 and enemy.state == "stagger",
		"point-blank fire spends one charge and registers the hit")
	Input.action_release("aim")
	await command("progression_reset")
	enemy.set_physics_process(true)

func check_leash() -> void:
	place_player("west_hall", Vector3(-8.0, 0.02, -7.0))
	var health: int = player.health
	enemy.damage(30)
	await ticks(235)
	expect(enemy.position.x < -6.72 and player.health < health,
		"pursuit reaches melee range past the old mid-room leash")
	await command("progression_reset")
	mansion.state.open_door("dining_double")
	mansion.state.room = "dining"
	mansion.state.open_door("service_passage")
	mansion.world.sync(mansion.state)
	enemy.position = Vector3(-7.0, 0.02, -6.1)
	place_player("dining", Vector3(-7.0, 0.02, -3.3))
	enemy.damage(30)
	await ticks(135)
	expect(enemy.position.z > -5.9 and enemy.position.z <= -5.25 and player.health == 100,
		"pursuit stays inside the corridor while the service passage is open")

func check_storage_portal() -> void:
	mansion.state.room = "west_hall"
	mansion.state.open_door("storage_door")
	mansion.world.sync(mansion.state)
	enemy.position = Vector3(-9.64, 0.02, -7.0)
	enemy.velocity = Vector3.ZERO
	place_player("storage", Vector3(-10.7, 0.02, -7.0))
	enemy.damage(30)
	enemy.update_portal_yield()
	expect(enemy.current_leash().position.x > enemy.leash.position.x,
		"Steward yields the storage approach while the player is outside the portal")
	var stunned_position := enemy.position
	await ticks(5)
	expect(enemy.state == "stagger" and enemy.position.distance_to(stunned_position) < 0.03,
		"portal yielding does not override hit stagger")
	player.yaw = -PI / 2.0
	Input.action_press("forward")
	await ticks(180)
	Input.action_release("forward")
	print("STORAGE_PORTAL player=", player.position, " enemy=", enemy.position, " room=", mansion.state.room)
	expect(player.position.x > -7.5 and mansion.state.room == "west_hall",
		"player can return from storage through the previously blocked portal")

func check_storage_pursuit_resumes() -> void:
	await command("progression_reset", 8)
	mansion.state.room = "west_hall"
	mansion.state.open_door("storage_door")
	mansion.world.sync(mansion.state)
	enemy.position = Vector3(-9.64, 0.02, -7.0)
	enemy.velocity = Vector3.ZERO
	place_player("storage", Vector3(-10.7, 0.02, -7.0))
	enemy.damage(30)
	player.yaw = -PI / 2.0
	Input.action_press("forward")
	for tick in 240:
		await physics_frame
		if player.position.x >= -8.3:
			break
	Input.action_release("forward")
	expect(not enemy.portal_yielding, "portal yield releases after the player reaches the corridor interior")
	var health: int = player.health
	await ticks(240)
	expect(player.health < health, "Steward resumes pursuit and attacks after the player stops")

func command(action: String, frames: int = 2) -> void:
	var event := InputEventAction.new()
	event.action = action
	event.pressed = true
	Input.parse_input_event(event)
	Input.flush_buffered_events()
	await ticks(frames)

func steward_pose() -> Array[Vector3]:
	return [enemy.visual.position, enemy.visual.rotation, enemy.torso.rotation, enemy.head.rotation,
		enemy.arms[0].rotation, enemy.arms[1].rotation, enemy.elbows[0].rotation, enemy.elbows[1].rotation,
		enemy.legs[0].rotation, enemy.legs[1].rotation, enemy.knees[0].rotation, enemy.knees[1].rotation]

func steward_is_fresh() -> bool:
	return enemy.health == 90 and enemy.state == "patrol" and enemy.collision_layer == enemy.HITSCAN \
		and enemy.position == enemy.home and enemy.velocity == Vector3.ZERO and enemy.phase_left == 0.0 \
		and enemy.awareness == 0.0 and enemy.patrol_target == enemy.patrol_end and enemy.last_seen == enemy.home \
		and enemy.strike_heading == Vector3.FORWARD and steward_pose() == fresh_pose

func place_player(room: String, at: Vector3) -> void:
	mansion.state.room = room
	mansion.state.position = at
	player.position = at
	player.velocity = Vector3.ZERO

func aim_at_enemy() -> void:
	var offset: Vector3 = enemy.global_position + Vector3.UP * 1.24 - player.camera.global_position
	player.yaw = atan2(-offset.x, -offset.z)
	player.pitch = atan2(offset.y, Vector2(offset.x, offset.z).length())

func ticks(count: int, track: bool = false) -> void:
	for tick in count:
		if track:
			aim_at_enemy()
		await physics_frame

func wait_for_state(target: String, limit: int) -> bool:
	for tick in limit:
		if enemy.state == target:
			return true
		await ticks(1, true)
	return false

func shoot() -> void:
	await ticks(4, true)
	Input.action_press("fire")
	await ticks(2, true)
	Input.action_release("fire")

func capture() -> void:
	if output.is_empty() or DisplayServer.get_name() == "headless":
		return
	await RenderingServer.frame_post_draw
	var image := root.get_texture().get_image()
	var ok := image.get_size() == Vector2i(1280, 720) and image.save_png(output.path_join("steward-windup.png")) == OK
	expect(ok, "native viewport captures the Steward windup")
	if ok:
		screenshot = "steward-windup.png"

func expect(condition: bool, label: String) -> void:
	checks[label] = condition
	print("PASS: " if condition else "FAIL: ", label)

func finish() -> void:
	var failures := checks.values().count(false)
	print("MANSION-COMBAT failures: ", failures)
	if not output.is_empty():
		var report := FileAccess.open(output.path_join("combat.json"), FileAccess.WRITE)
		report.store_string(JSON.stringify({"checks": checks, "failures": failures, "screenshot": screenshot,
			"input": "Player pose fixtures and Godot-injected aim/fire; real physics and hitscan."}, "  "))
		report.close()
	mansion.audio.shutdown()
	OS.delay_msec(120)
	mansion.queue_free()
	quit(1 if failures else 0)
