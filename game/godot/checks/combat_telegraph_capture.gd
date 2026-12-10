extends SceneTree

# Rendered evidence helper: holds the encounter in its windup frame so the
# attack telegraph and feedback overlay can be inspected in a real screenshot.

func _initialize() -> void:
	call_deferred("run")

func run() -> void:
	var args := OS.get_cmdline_user_args()
	var output := args[0] if args.size() > 0 else "telegraph.png"
	var scene := load("res://annex.tscn") as PackedScene
	var annex := scene.instantiate()
	root.add_child(annex)
	for tick in 6:
		await physics_frame
	annex.player.global_position = Vector3(0, 1.08, -17.6)
	annex.player.velocity = Vector3.ZERO
	var drone = annex.level.drone
	var guard := 0
	while drone.get("state") != "windup" and guard < 120:
		guard += 1
		await physics_frame
	await RenderingServer.frame_post_draw
	var pixels := root.get_texture().get_image()
	var saved := pixels.save_png(output)
	print("TELEGRAPH state=", drone.get("state"), " remaining=", drone.get("telegraph"),
		" saved=", saved, " path=", output)
	quit(0 if saved == OK and drone.get("state") == "windup" else 1)
