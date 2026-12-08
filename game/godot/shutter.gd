extends AnimatableBody3D

const Art = preload("res://placeholder.gd")
const TRAVEL := 2.27
var is_open := false
var actors: Array[CharacterBody3D] = []

func _ready() -> void:
	sync_to_physics = false
	Art.box_shape(self, Vector3.UP * 1.1, Vector3(1.8, 2.2, 0.24))
	Art.mesh(self, Vector3.UP * 1.1, Vector3(1.8, 2.2, 0.24), Art.DECK)
	for y in [0.26, 0.68, 1.10, 1.52, 1.94]:
		Art.mesh(self, Vector3(0, y, 0.127), Vector3(1.66, 0.045, 0.018), Art.WALL)
	Art.mesh(self, Vector3(0, 1.12, 0.15), Vector3(0.38, 0.028, 0.024), Art.AMBER, true)

func occupied() -> bool:
	for actor in actors:
		if actor.health > 0 and absf(actor.position.x) < 1.21 and absf(actor.position.z - position.z) < 0.58:
			return true
	return false

func interact(_player: CharacterBody3D) -> String:
	if is_open and occupied():
		return "Threshold occupied"
	is_open = not is_open
	return "Shutter opening" if is_open else "Shutter closing"

func _physics_process(delta: float) -> void:
	if not is_open and occupied() and position.y > 0.01:
		is_open = true
	position.y = move_toward(position.y, TRAVEL if is_open else 0.0, delta * 4.6)
