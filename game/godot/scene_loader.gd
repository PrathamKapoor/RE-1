extends SceneTree

func _initialize() -> void:
	var args := OS.get_cmdline_user_args()
	var index := args.find("--scene")
	if index < 0 or index + 1 >= args.size():
		push_error("Scene loader requires -- --scene res://path.tscn")
		quit(2)
		return
	var path := args[index + 1]
	var scene := load(path) as PackedScene
	if scene == null:
		push_error("Could not load scene: " + path)
		quit(1)
		return
	root.add_child(scene.instantiate())
	print("SCENE_LOADER_OK " + path)
