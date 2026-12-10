extends "res://progression_state.gd"

func open_door(id: String) -> bool:
	var door: Dictionary = layout.DOORS.get(id, {})
	if door.is_empty():
		return false
	var required: String = door.get("requires_item", "")
	if not required.is_empty() and not inventory.has(required):
		return false
	if not super.open_door(id):
		return false
	if door.get("consume_item", false):
		_consume(required)
	return true
