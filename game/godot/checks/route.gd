extends Node

const Art = preload("res://placeholder.gd")

var failures: Array[String] = []
var annex
var rendered := false
var previous := 0
var frames: Array[float] = []
var output_dir := ""

func expect(condition: bool, description: String) -> void:
	if not condition:
		failures.append(description)
	print(("PASS " if condition else "FAIL ") + description)

func ticks(count: int) -> void:
	for tick in count:
		await get_tree().physics_frame

func key(code: Key, pressed: bool) -> void:
	var event := InputEventKey.new()
	event.physical_keycode = code
	event.keycode = code
	event.pressed = pressed
	Input.parse_input_event(event)
	Input.flush_buffered_events()

func button(index: MouseButton, pressed: bool) -> void:
	var event := InputEventMouseButton.new()
	event.button_index = index
	event.pressed = pressed
	Input.parse_input_event(event)
	Input.flush_buffered_events()

func mouse(relative: Vector2) -> void:
	var event := InputEventMouseMotion.new()
	event.relative = relative
	event.screen_relative = relative
	Input.parse_input_event(event)
	Input.flush_buffered_events()

func tap(code: Key) -> void:
	key(code, true)
	await ticks(2)
	key(code, false)

func place(where: Vector3) -> void:
	annex.player.global_position = where
	annex.player.velocity = Vector3.ZERO
	await ticks(5)

func _process(_delta: float) -> void:
	if not rendered:
		return
	var now := Time.get_ticks_usec()
	if previous > 0:
		frames.append((now - previous) / 1000.0)
	previous = now

func capture(name: String) -> void:
	if not rendered:
		return
	await RenderingServer.frame_post_draw
	var pixels := get_viewport().get_texture().get_image()
	expect(pixels.get_width() > 0 and pixels.save_png(output_dir.path_join(name)) == OK, "rendered PNG " + name)
	previous = 0

func check_interaction_visibility() -> void:
	var level = annex.level
	var p = annex.player
	var charge = level.pickups[0]
	var wall := Art.block(level, Vector3(-1.7, 1.5, -2.65), Vector3(0.15, 3, 1.2), Art.WALL)
	await place(Vector3(-1.23, 0, -2.65))
	expect(level.find_interaction(p).is_empty(), "solid wall makes the charge pack unreachable")

	level.add_pickup(Vector3(-1.23, 0, -1.37), true)
	var farther = level.pickups.pop_back()
	level.pickups.push_front(farther)
	await ticks(2)
	expect(level.find_interaction(p).get("node") == farther, "visible pickup behind the player wins over a closer occluded pickup")
	wall.queue_free()
	await ticks(3)
	expect(level.find_interaction(p).get("node") == charge, "nearest of two visible pickups wins regardless of order")
	level.pickups.erase(farther)
	farther.queue_free()

	wall = Art.block(level, Vector3(0, 1.5, -5.38), Vector3(1.8, 3, 0.15), Art.WALL)
	await place(Vector3(0, 0, -4.88))
	expect(level.find_interaction(p).is_empty(), "solid wall makes the shutter unreachable from the far side")
	wall.queue_free()
	await ticks(3)


func run(use_renderer: bool, directory: String = "") -> void:
	annex = get_parent()
	rendered = use_renderer
	output_dir = directory
	var first_draw_ms := 0.0
	if rendered:
		await RenderingServer.frame_post_draw
		first_draw_ms = Time.get_ticks_usec() / 1000.0
		var marker := FileAccess.open(output_dir.path_join("first-draw.txt"), FileAccess.WRITE)
		marker.store_string(str(first_draw_ms))
		marker.close()
	await ticks(8)
	await capture("01-entry.png")
	var p = annex.player
	var settings_defaults: Vector3 = p.settings
	p.set_camera_settings(0.005, 70, 36)
	mouse(Vector2(314.159, 28))
	await ticks(2)
	expect(absf(p.yaw + PI / 2.0) < 0.02 and absf(p.pitch + 0.14) < 0.01, "mouse yaw and pitch honor sensitivity")
	var origin: Vector3 = p.position
	key(KEY_W, true)
	await ticks(24)
	key(KEY_W, false)
	expect(p.position.x > origin.x + 0.8 and absf(p.position.z - origin.z) < 0.05, "W follows camera yaw")
	mouse(Vector2(-314.159, -28))
	origin = p.position
	key(KEY_W, true)
	await ticks(24)
	key(KEY_W, false)
	var walk: float = origin.z - p.position.z
	origin = p.position
	key(KEY_SHIFT, true)
	key(KEY_W, true)
	await ticks(24)
	key(KEY_W, false)
	key(KEY_SHIFT, false)
	expect(walk > 0.8 and origin.z - p.position.z > walk * 1.5, "Shift runs faster than walking")
	button(MOUSE_BUTTON_RIGHT, true)
	await ticks(5)
	expect(p.camera.fov < 69 and p.camera.fov > 37 and p.aim > 0 and p.aim < 1, "aim eases into the configured FOV")
	await ticks(40)
	expect(absf(p.camera.fov - 36) < 0.1, "aim reaches configured FOV")
	button(MOUSE_BUTTON_RIGHT, false)
	await ticks(40)
	expect(absf(p.camera.fov - 70) < 0.1, "hip zoom returns to configured FOV")
	p.set_camera_settings(settings_defaults.x, settings_defaults.y, settings_defaults.z)

	await check_interaction_visibility()
	await place(Vector3(-2.25, 0, -2.65))
	var charges: int = p.ammo
	await tap(KEY_E)
	expect(p.ammo == charges + 5, "charge pack adds ammo")
	await tap(KEY_E)
	expect(p.ammo == charges + 5, "charge pack is consumed once")
	await place(Vector3(0, 0, -5.1))
	key(KEY_W, true)
	await ticks(40)
	key(KEY_W, false)
	expect(p.position.z > -5.65, "closed shutter stops CharacterBody3D")
	await tap(KEY_E)
	await ticks(42)
	expect(annex.level.shutter.is_open, "E opens shutter")
	key(KEY_W, true)
	await ticks(10)
	key(KEY_W, false)
	await tap(KEY_E)
	expect(annex.level.shutter.is_open, "occupied threshold refuses closure")
	key(KEY_W, true)
	await ticks(56)
	key(KEY_D, true)
	await ticks(15)
	key(KEY_D, false)
	expect(absf(p.position.x) < 0.58 and p.position.z < -7.5, "narrow corridor constrains lateral travel")
	expect(p.camera_fraction < 0.98, "camera sweeps against corridor wall")
	await capture("02-corridor.png")
	key(KEY_A, true)
	await ticks(11)
	key(KEY_A, false)
	var enemy = annex.level.drone
	var old_enemy_position: Vector3 = enemy.position
	await ticks(120)
	key(KEY_W, false)
	expect(p.position.y > 1.05 and p.position.z < -13.6 and p.is_on_floor(), "physical stairs lead into upper room")

	await place(Vector3(0, 1.08, -15.3))
	await ticks(36)
	expect(enemy.position.distance_to(old_enemy_position) > 0.2, "drone pursues within line of sight")
	await ticks(75)
	expect(p.health < 100 and p.health > 0, "drone damages player")
	await place(Vector3(2.05, 1.08, -16.1))
	var injured: int = p.health
	await tap(KEY_E)
	expect(p.health > injured and p.health <= 100, "repair kit restores damaged health")
	await place(Vector3(0, 1.08, -14.8))
	button(MOUSE_BUTTON_RIGHT, true)
	await ticks(38)
	var target: Vector3 = enemy.global_position + Vector3.UP * 0.95
	var local: Vector3 = p.camera.global_basis.inverse() * (target - p.camera.global_position).normalized()
	mouse(Vector2(-atan2(-local.x, -local.z), -asin(local.y)) / (p.settings.x * lerpf(1.0, 0.58, p.aim)))
	await ticks(2)
	await capture("03-shoulder.png")
	var shots: int = p.shots
	var fired_ammo: int = p.ammo
	button(MOUSE_BUTTON_LEFT, true)
	await ticks(7)
	expect(p.shots == shots + 1 and p.ammo == fired_ammo - 1, "one shot consumes one charge before cadence elapses")
	await ticks(18)
	button(MOUSE_BUTTON_LEFT, false)
	expect(p.shots >= shots + 2 and enemy.health == 0, "aim rays disable drone with two hits")
	button(MOUSE_BUTTON_RIGHT, false)
	await capture("04-drone-disabled.png")

	key(KEY_R, true)
	await ticks(3)
	key(KEY_R, false)
	p = annex.player
	expect(p.health == 100 and p.ammo == 8 and not annex.level.shutter.is_open, "reset restores player, shutter and ammo")
	await place(Vector3(0, 1.08, -17.2))
	await ticks(560 if not rendered else 530)
	expect(p.health == 0, "sustained drone attacks cause death")
	origin = p.position
	key(KEY_W, true)
	button(MOUSE_BUTTON_LEFT, true)
	await ticks(8)
	key(KEY_W, false)
	button(MOUSE_BUTTON_LEFT, false)
	expect(p.position.distance_to(origin) < 0.02 and p.shots == 0, "death blocks movement and fire")
	if rendered:
		await capture("05-death.png")
		var samples := frames.slice(31)
		samples.sort()
		var total := 0.0
		for duration in samples:
			total += duration
		var report := {
			"engine_to_first_draw_ms": first_draw_ms, "warmup_frames": 31, "samples": samples.size(),
			"mean_frame_interval_ms": total / max(1, samples.size()),
			"p95_frame_interval_ms": samples[clampi(ceili(samples.size() * 0.95) - 1, 0, samples.size() - 1)],
			"viewport": str(get_viewport().size), "renderer": RenderingServer.get_current_rendering_driver_name(),
			"failures": failures
		}
		var file := FileAccess.open(output_dir.path_join("route.json"), FileAccess.WRITE)
		file.store_string(JSON.stringify(report, "  "))
		file.close()
	print("Native route failures: ", failures.size())
	get_tree().quit(0 if failures.is_empty() else 1)


