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
var layout

func _init(room_layout = Layout) -> void:
	layout = room_layout
	reset()

func reset() -> void:
	room = layout.START_ROOM
	position = layout.START
	yaw = 0.0
	pitch = 0.0
	health = MAX_HEALTH
	ammo = 8
	inventory = {}
	acquired = {}
	doors = {}
	for id: String in layout.DOORS:
		doors[id] = false
	powered = false
	completed = false

func open_door(id: String) -> bool:
	var door: Dictionary = layout.DOORS.get(id, {})
	if health == 0 or door.is_empty() or room not in door.rooms or doors[id] or (door.needs_power and not powered):
		return false
	doors[id] = true
	return true

func enter(destination: String) -> bool:
	# Signal Station's state-only entry API retains its room-center placement.
	if health == 0 or room == destination:
		return false
	for id: String in layout.DOORS:
		var door: Dictionary = layout.DOORS[id]
		var ends: Array = door.rooms
		if doors[id] and room in ends and destination in ends:
			if not door.has("z"):
				return false
			room = destination
			var bounds: Dictionary = layout.ROOMS[room]
			position = Vector3(0, position.y, (bounds.near + bounds.far) * 0.5)
			return true
	return false

func cross_doorway(at: Vector3, heading: float, tilt: float) -> bool:
	var destination: String = layout.room_at_position(at)
	if health == 0 or destination == room or not valid_pose(at, heading, tilt):
		return false
	for id: String in layout.DOORS:
		var door: Dictionary = layout.DOORS[id]
		var ends: Array = door.rooms
		if door.has("at") and doors[id] and room in ends and destination in ends and layout.crosses_portal(id, position, at):
			room = destination
			return set_pose(at, heading, tilt)
	return false

func take(id: String) -> bool:
	var pickup: Dictionary = layout.PICKUPS.get(id, {})
	if health == 0 or pickup.is_empty() or pickup.room != room or acquired.has(id):
		return false
	var item: String = pickup.item
	var count: int = inventory.get(item, 0)
	if count >= layout.ITEMS[item].stack or (count == 0 and inventory.size() >= SLOTS):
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
	if health == 0 or room != layout.RELAY_ROOM or powered or not inventory.has("fuse"):
		return false
	_consume("fuse")
	powered = true
	return true

func activate_beacon() -> bool:
	if health == 0 or room != layout.BEACON_ROOM or not powered or not doors.get("signal_gate", false) or completed:
		return false
	completed = true
	return true

func set_vitals(hp: int, charges: int) -> bool:
	if hp < 0 or hp > MAX_HEALTH or charges < 0 or charges > MAX_AMMO or (health == 0 and hp > 0):
		return false
	health = hp
	ammo = charges
	return true

func valid_pose(at: Vector3, heading: float, tilt: float) -> bool:
	if not at.is_finite() or not is_finite(heading) or not is_finite(tilt):
		return false
	return absf(heading) <= PI and absf(tilt) <= 1.25 and layout.valid_position(at, doors)

func set_pose(at: Vector3, heading: float, tilt: float) -> bool:
	if not valid_pose(at, heading, tilt) or layout.room_at_position(at) != room:
		return false
	position = at
	yaw = heading
	pitch = tilt
	return true

func snapshot() -> Dictionary:
	var data := {"version": VERSION, "room": room, "position": [position.x, position.y, position.z],
		"yaw": yaw, "pitch": pitch, "health": health, "ammo": ammo,
		"inventory": inventory.duplicate(), "acquired": acquired.duplicate(), "doors": doors.duplicate(),
		"powered": powered, "completed": completed}
	if not layout.SAVE_LAYOUT.is_empty():
		data["layout"] = layout.SAVE_LAYOUT
	return data

static func number(value: Variant) -> bool:
	return (value is int or value is float) and is_finite(float(value))

static func whole(value: Variant, minimum: int, maximum: int) -> bool:
	return number(value) and value >= minimum and value <= maximum and floor(value) == value

func restore(data: Dictionary) -> bool:
	var candidate := new(layout)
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
	if data.get("layout", "") != layout.SAVE_LAYOUT or not data.get("room") is String or not layout.ROOMS.has(data.room):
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
	if not layout.valid_progress(data, doors):
		return false
	var collected := {}
	for id: Variant in data.acquired:
		if not layout.PICKUPS.has(id) or not data.acquired[id] is bool or not data.acquired[id]:
			return false
		if not layout.pickup_reachable(id, doors):
			return false
		var item: String = layout.PICKUPS[id].item
		collected[item] = collected.get(item, 0) + 1
		acquired[id] = true
	for item: Variant in data.inventory:
		if not layout.ITEMS.has(item) or not whole(data.inventory[item], 1, layout.ITEMS[item].stack):
			return false
		if data.inventory[item] > collected.get(item, 0):
			return false
		inventory[item] = int(data.inventory[item])
	if int(powered) + inventory.get("fuse", 0) != collected.get("fuse", 0):
		return false
	var point: Variant = data.get("position")
	if not point is Array or point.size() != 3 or not point.all(number) or not number(data.get("yaw")) or not number(data.get("pitch")):
		return false
	var at := Vector3(point[0], point[1], point[2])
	return set_pose(at, data.yaw, data.pitch) and layout.valid_checkpoint_pose(at) and set_vitals(int(data.health), int(data.ammo))
