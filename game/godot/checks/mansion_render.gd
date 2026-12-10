extends SceneTree

var output := ""
var report := {"capture_mode": "Debug environment review; not progression acceptance", "checks": {}, "screenshots": []}

func _initialize() -> void:
	call_deferred("run")

func run() -> void:
	var args := OS.get_cmdline_user_args()
	var index := args.find("--evidence")
	if index < 0 or index + 1 >= args.size():
		quit(2)
		return
	output = args[index + 1]
	DirAccess.make_dir_recursive_absolute(output)
	var mansion: Node3D = load("res://mansion.tscn").instantiate()
	root.add_child(mansion)
	await physics_frames(10)
	mansion.set_physics_process(false)
	for door in mansion.state.doors:
		mansion.state.doors[door] = true
	mansion.world.sync(mansion.state)
	for door in mansion.world.panels.values():
		door.collision_layer = 0
		door.hide()
	await capture(mansion, "entrance", Vector3(0, 0.02, 1.8), 0.0, "01-entrance.png")
	await capture(mansion, "dining", Vector3(-5.0, 0.02, 1.8), PI / 2.0, "02-dining.png")
	await capture(mansion, "west_hall", Vector3(-7.0, 0.02, -6.0), 0.0, "03-west-hall.png")
	await capture(mansion, "library", Vector3(-7.0, 0.02, -11.8), 0.0, "04-library.png")
	await capture(mansion, "landing", Vector3(0.0, 1.10, -10.0), 0.0, "05-landing.png")
	await capture(mansion, "safe", Vector3(4.8, 1.10, -13.0), -PI / 2.0, "06-safe.png")
	var file := FileAccess.open(output.path_join("mansion-render.json"), FileAccess.WRITE)
	file.store_string(JSON.stringify(report, "  "))
	file.close()
	print("MANSION-RENDER failures: ", report.checks.values().count(false))
	mansion.queue_free()
	quit(1 if report.checks.values().count(false) else 0)

func capture(mansion: Node3D, room: String, at: Vector3, heading: float, filename: String) -> void:
	mansion.state.room = room
	mansion.state.position = at
	mansion.player.position = at
	mansion.player.velocity = Vector3.ZERO
	mansion.player.yaw = heading
	mansion.player.pitch = 0.0
	mansion.player.camera_fraction = 1.0
	await physics_frames(8)
	await RenderingServer.frame_post_draw
	var image := root.get_texture().get_image()
	var ok := image.get_size() == Vector2i(1280, 720) and image.save_png(output.path_join(filename)) == OK
	report.checks[room] = ok
	if ok:
		report.screenshots.append(filename)
	print("PASS: " if ok else "FAIL: ", filename)

func physics_frames(count: int) -> void:
	for frame in count:
		await physics_frame
