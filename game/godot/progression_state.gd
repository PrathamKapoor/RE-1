extends RefCounted

const Layout = preload("res://progression_layout.gd")
const VERSION := 1
const SLOTS := 2
const MAX_HEALTH := 100
const MAX_AMMO := 12

var room: String
var position: Vector3
var yaw: float
var pitch: float
var health: int
var ammo: int
var inventory: Dictionary
var acquired: Dictionary
var doors: Dictionary
var powered: bool
var completed: bool

func _init() -> void:
	reset()

func reset() -> void:
	room = "intake"
	position = Layout.START
	yaw = 0.0
	pitch = 0.0
	health = MAX_HEALTH
	ammo = 8
	inventory = {}
	acquired = {}
	doors = {}
	for id: String in Layout.DOORS:
		doors[id] = false
	powered = false
	completed = false

func open_door(id: String) -> bool:
	var door: Dictionary = Layout.DOORS.get(id, {})
	if health == 0 or door.is_empty() or room not in door.rooms or doors[id] or (door.needs_power and not powered):
		return false
	doors[id] = true
	return true

func enter(destination: String) -> bool:
	if health == 0 or room == destination:
		return false
	for id: String in Layout.DOORS:
		var ends: Array = Layout.DOORS[id].rooms
		if doors[id] and room in ends and destination in ends:
			room = destination
			var bounds: Dictionary = Layout.ROOMS[room]
			position = Vector3(0, position.y, (bounds.near + bounds.far) * 0.5)
			return true
	return false

func take(id: String) -> bool:
	var pickup: Dictionary = Layout.PICKUPS.get(id, {})
	if health == 0 or pickup.is_empty() or pickup.room != room or acquired.has(id):
		return false
	var item: String = pickup.item
	var count: int = inventory.get(item, 0)
	if count >= Layout.ITEMS[item].stack or (count == 0 and inventory.size() >= SLOTS):
		return false
	inventory[item] = count + 1
	acquired[id] = true
	return true

func _consume(item: String) -> void:
	if inventory[item] == 1:
		inventory.erase(item)
	else:
		inventory[item] -= 1

func use_item(item: String) -> bool:
	if health == 0 or not inventory.has(item):
		return false
	match item:
		"medkit":
			if health == MAX_HEALTH:
				return false
			health = mini(MAX_HEALTH, health + 30)
		"ammo_pack":
			if ammo == MAX_AMMO:
				return false
			ammo = mini(MAX_AMMO, ammo + 4)
		_:
			return false
	_consume(item)
	return true

func install_fuse() -> bool:
	if health == 0 or room != "intake" or powered or not inventory.has("fuse"):
		return false
	_consume("fuse")
	powered = true
	return true

func activate_beacon() -> bool:
	if health == 0 or room != "signal" or not powered or not doors.signal_gate or completed:
		return false
	completed = true
	return true

func set_vitals(hp: int, charges: int) -> bool:
	if hp < 0 or hp > MAX_HEALTH or charges < 0 or charges > MAX_AMMO or (health == 0 and hp > 0):
		return false
	health = hp
	ammo = charges
	return true

func set_pose(at: Vector3, heading: float, tilt: float) -> bool:
	if not at.is_finite() or not is_finite(heading) or not is_finite(tilt):
		return false
	if absf(at.x) > 3.63 or at.y < -0.03 or at.y > 0.15 or at.z < -19.63 or at.z > 3.63:
		return false
	if Layout.room_at(at.z) != room or absf(heading) > PI or absf(tilt) > 1.25:
		return false
	for id: String in Layout.DOORS:
		if absf(at.z - Layout.DOORS[id].z) < 0.40 and (not doors[id] or absf(at.x) > 0.92):
			return false
	position = at
	yaw = heading
	pitch = tilt
	return true

func snapshot() -> Dictionary:
	return {"version": VERSION, "room": room, "position": [position.x, position.y, position.z],
		"yaw": yaw, "pitch": pitch, "health": health, "ammo": ammo,
		"inventory": inventory.duplicate(), "acquired": acquired.duplicate(), "doors": doors.duplicate(),
		"powered": powered, "completed": completed}

static func number(value: Variant) -> bool:
	return (value is int or value is float) and is_finite(float(value))

static func whole(value: Variant, minimum: int, maximum: int) -> bool:
	return number(value) and value >= minimum and value <= maximum and floor(value) == value

func restore(data: Dictionary) -> bool:
	var candidate := new()
	if not candidate._read_snapshot(data):
		return false
	room = candidate.room
	position = candidate.position
	yaw = candidate.yaw
	pitch = candidate.pitch
	health = candidate.health
	ammo = candidate.ammo
	inventory = candidate.inventory
	acquired = candidate.acquired
	doors = candidate.doors
	powered = candidate.powered
	completed = candidate.completed
	return true

# Only called on a fresh candidate. The live state changes after all checks pass.
func _read_snapshot(data: Dictionary) -> bool:
	if not whole(data.get("version"), VERSION, VERSION) or not whole(data.get("health"), 1, MAX_HEALTH) or not whole(data.get("ammo"), 0, MAX_AMMO):
		return false
	if not data.get("room") is String or not Layout.ROOMS.has(data.room):
		return false
	if not data.get("powered") is bool or not data.get("completed") is bool:
		return false
	for key in ["doors", "inventory", "acquired"]:
		if not data.get(key) is Dictionary:
			return false
	room = data.room
	powered = data.powered
	completed = data.completed
	if data.doors.size() != doors.size() or data.inventory.size() > SLOTS:
		return false
	for id: String in doors:
		if not data.doors.get(id) is bool:
			return false
		doors[id] = data.doors[id]
	if room != "intake" and not doors.stores_gate:
		return false
	if ((room == "signal" or completed) and not doors.signal_gate) or (doors.signal_gate and not powered):
		return false
	var collected := {}
	for id: Variant in data.acquired:
		if not Layout.PICKUPS.has(id) or not data.acquired[id] is bool or not data.acquired[id]:
			return false
		if Layout.PICKUPS[id].room != "intake" and not doors.stores_gate:
			return false
		var item: String = Layout.PICKUPS[id].item
		collected[item] = collected.get(item, 0) + 1
		acquired[id] = true
	for item: Variant in data.inventory:
		if not Layout.ITEMS.has(item) or not whole(data.inventory[item], 1, Layout.ITEMS[item].stack):
			return false
		if data.inventory[item] > collected.get(item, 0):
			return false
		inventory[item] = int(data.inventory[item])
	if int(powered) + inventory.get("fuse", 0) != collected.get("fuse", 0):
		return false
	var point: Variant = data.get("position")
	if not point is Array or point.size() != 3 or not point.all(number) or not number(data.get("yaw")) or not number(data.get("pitch")):
		return false
	return set_pose(Vector3(point[0], point[1], point[2]), data.yaw, data.pitch) and set_vitals(int(data.health), int(data.ammo))
