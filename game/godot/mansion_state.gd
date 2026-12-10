extends "res://progression_state.gd"

const STORABLE := ["medkit", "ammo_pack"]
const STORAGE_LIMIT := 12
var storage: Dictionary = {}

func reset() -> void:
	super.reset()
	storage = {}

func store_item(item: String) -> bool:
	if item not in STORABLE or inventory.get(item, 0) <= 0 or storage.get(item, 0) >= STORAGE_LIMIT:
		return false
	_consume(item)
	storage[item] = storage.get(item, 0) + 1
	return true

func retrieve_item(item: String) -> bool:
	var count: int = inventory.get(item, 0)
	if storage.get(item, 0) <= 0 or count >= layout.ITEMS[item].stack \
			or (count == 0 and inventory.size() >= SLOTS):
		return false
	inventory[item] = count + 1
	storage[item] -= 1
	if storage[item] == 0:
		storage.erase(item)
	return true

func snapshot() -> Dictionary:
	var data := super.snapshot()
	data["storage"] = storage.duplicate()
	return data

func restore(data: Dictionary) -> bool:
	var candidate: Dictionary = {}
	var raw: Variant = data.get("storage", {})
	if not raw is Dictionary:
		return false
	var collected := {"medkit": 0, "ammo_pack": 0}
	for id: Variant in data.get("acquired", {}):
		if layout.PICKUPS.has(id) and layout.PICKUPS[id].item in STORABLE:
			var item: String = layout.PICKUPS[id].item
			collected[item] += 1
	for item: Variant in raw:
		if item not in STORABLE or not whole(raw[item], 0, STORAGE_LIMIT):
			return false
		if raw[item] > 0:
			var carried: int = data.get("inventory", {}).get(item, 0)
			if raw[item] + carried > collected[item]:
				return false
			candidate[item] = int(raw[item])
	if not super.restore(data):
		return false
	storage = candidate
	return true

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
