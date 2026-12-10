extends SceneTree

var failures := 0

func _initialize() -> void:
	call_deferred("run")

func run() -> void:
	var scene := load("res://mansion.tscn") as PackedScene
	var mansion := scene.instantiate()
	root.add_child(mansion)
	await physics_frames(12)
	expect(mansion.player.is_on_floor(), "player is grounded in entrance hall")
	expect(mansion.world.panels.size() == 7, "seven functional doors are built")
	expect(mansion.world.pickups.size() == 7, "seven persistent pickups are built")
	expect(mansion.state.layout.room_at_position(Vector3(0, 0, 1.8)) == "entrance", "entrance has spatial identity")
	var lights: Array = mansion.world.find_children("*", "OmniLight3D", true, false)
	var max_energy := 0.0
	for light in lights:
		max_energy = maxf(max_energy, light.light_energy)
	expect(lights.size() >= 12 and max_energy <= 1.0, "room lighting is varied without glare")
	var labels: Array = mansion.world.find_children("*", "Label3D", true, false)
	expect(labels.size() >= 10, "doors and interactions have readable labels")
	print("MANSION-SCENE failures: ", failures)
	mansion.queue_free()
	quit(1 if failures else 0)

func physics_frames(count: int) -> void:
	for frame in count:
		await physics_frame

func expect(condition: bool, label: String) -> void:
	print("PASS: " if condition else "FAIL: ", label)
	if not condition:
		failures += 1
