extends SceneTree

const Player = preload("res://player.gd")
const Art = preload("res://placeholder.gd")
var output := ""
var report := {"capture_mode": "Godot rendered debug state sequence; not physical-input acceptance", "checks": {}, "screenshots": []}
var player: CharacterBody3D
var review_camera: Camera3D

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
	var environment := WorldEnvironment.new()
	var settings := Environment.new()
	settings.background_mode = Environment.BG_COLOR
	settings.background_color = Color("#111820")
	settings.ambient_light_source = Environment.AMBIENT_SOURCE_COLOR
	settings.ambient_light_color = Color("#8292a0")
	settings.ambient_light_energy = 0.32
	environment.environment = settings
	root.add_child(environment)
	var light := DirectionalLight3D.new()
	light.rotation_degrees = Vector3(-52, -28, 0)
	light.light_color = Color("#ffe0b5")
	light.light_energy = 1.15
	light.shadow_enabled = true
	root.add_child(light)
	var fill := OmniLight3D.new()
	fill.position = Vector3(1.5, 2.1, 2.5)
	fill.light_color = Color("#9dbed8")
	fill.light_energy = 1.0
	fill.omni_range = 7.0
	root.add_child(fill)
	var floor_mesh := BoxMesh.new()
	floor_mesh.size = Vector3(12, 0.2, 12)
	var floor_visual := MeshInstance3D.new()
	floor_visual.mesh = floor_mesh
	floor_visual.material_override = Art.material(Color("#343b40"))
	root.add_child(floor_visual)
	var floor_body := StaticBody3D.new()
	var floor_shape := BoxShape3D.new()
	floor_shape.size = Vector3(12, 0.2, 12)
	var floor_collider := CollisionShape3D.new()
	floor_collider.shape = floor_shape
	floor_body.add_child(floor_collider)
	root.add_child(floor_body)
	floor_body.position.y = -0.1
	player = Player.new()
	root.add_child(player)
	review_camera = Camera3D.new()
	review_camera.fov = 43
	root.add_child(review_camera)
	player.camera.current = false
	review_camera.current = true
	for action in ["forward", "back", "left", "right", "run", "aim", "fire"]:
		InputMap.add_action(action)
	await frames(8)
	expect(not player.humanoid.character_load_failed and player.humanoid.character != null,
		"licensed humanoid loads in rendered scene")
	await capture("01-idle.png")
	Input.action_press("forward")
	await frames(12)
	await capture("02-walk.png")
	Input.action_press("run")
	await frames(12)
	await capture("03-run.png")
	Input.action_release("run")
	Input.action_release("forward")
	Input.action_press("aim")
	await frames(30)
	await capture("04-aim.png")
	Input.action_press("fire")
	await frames(2)
	await capture("05-fire.png")
	Input.action_release("fire")
	Input.action_release("aim")
	player.damage(15)
	await frames(2)
	await capture("06-hit.png")
	player.damage(85)
	await frames(16)
	await capture("07-death.png")
	var file := FileAccess.open(output.path_join("character-render.json"), FileAccess.WRITE)
	file.store_string(JSON.stringify(report, "  "))
	file.close()
	print("CHAR-001 rendered failures: ", report.checks.values().count(false))
	quit(1 if report.checks.values().count(false) else 0)

func frames(count: int) -> void:
	for frame in count:
		await physics_frame
	review_camera.global_position = player.global_position + Vector3(3.0, 1.7, 4.2)
	review_camera.look_at(player.global_position + Vector3.UP * 0.9)

func capture(filename: String) -> void:
	await RenderingServer.frame_post_draw
	expect(review_camera.global_position.distance_to(player.global_position) > 3.0,
		"review camera frames full body for " + filename)
	review_camera.look_at(player.global_position + Vector3.UP * 0.9)
	var image := root.get_texture().get_image()
	var ok := image.get_size() == Vector2i(1280, 720) and image.save_png(output.path_join(filename)) == OK
	expect(ok, "rendered " + filename)
	if ok:
		report.screenshots.append(filename)

func expect(condition: bool, label: String) -> void:
	report.checks[label] = condition
	print("PASS: " if condition else "FAIL: ", label)
