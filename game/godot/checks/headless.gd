extends SceneTree

func _initialize() -> void:
	call_deferred("run")

func run() -> void:
	var scene := load("res://annex.tscn") as PackedScene
	var annex := scene.instantiate()
	root.add_child(annex)
	if not annex.has_method("reset_level"):
		for behavior in ["camera-relative movement and sensitivity", "walk/run and shoulder FOV",
				"world and camera collision", "shutter and stairs", "aim, cadence and ammo",
				"drone pursuit, health and death", "charge and repair interactions"]:
			print("FAIL: missing playable native scene for " + behavior)
		quit(1)
		return
	var combat = load("res://checks/combat_feedback_test.gd").new()
	annex.add_child(combat)
	await combat.run()
	if not combat.failures.is_empty():
		return
	var checks = load("res://checks/route.gd").new()
	annex.add_child(checks)
	checks.run(false)

