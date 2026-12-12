extends RefCounted

const START := Vector3(0, 0.02, 1.8)
const START_ROOM := "entrance"
const RELAY_ROOM := "entrance"
const BEACON_ROOM := "safe"
const SAVE_DIRECTORY := "mansion-progression"
const SAVE_LAYOUT := "mansion-v1"
const Player = preload("res://player.gd")
const ROOMS := {
	"entrance": {"title": "Entrance hall", "rect": Rect2(-3, -9, 6, 12), "floor": 0.0, "accent": Color("#c9a56b")},
	"dining": {"title": "Dining room", "rect": Rect2(-10, -3, 6, 6), "floor": 0.0, "accent": Color("#8ca578")},
	"west_hall": {"title": "West corridor", "rect": Rect2(-10, -9, 6, 4), "floor": 0.0, "accent": Color("#6f91a8")},
	"storage": {"title": "Storage", "rect": Rect2(-17, -9, 6, 4), "floor": 0.0, "accent": Color("#a38b68")},
	"library": {"title": "Library", "rect": Rect2(-10, -16, 6, 5), "floor": 0.0, "accent": Color("#a17768")},
	"landing": {"title": "Upper landing", "rect": Rect2(-3, -16, 6, 7), "floor": 1.08, "accent": Color("#7f91b5")},
	"safe": {"title": "Safe room", "rect": Rect2(4, -16, 6, 5), "floor": 1.08, "accent": Color("#89a77e")},
}
const DOORS := {
	"dining_double": {"rooms": ["entrance", "dining"], "at": Vector3(-3.5, 0, 0), "axis": "x", "size": Vector3(0.20, 2.10, 1.50), "needs_power": false, "label": "Dining room doors"},
	"landing_stairs": {"rooms": ["entrance", "landing"], "at": Vector3(0, 0, -4.0), "portal_at": Vector3(0, 1.08, -9.0), "axis": "z", "size": Vector3(1.50, 2.10, 0.20), "needs_power": false, "label": "Upper landing"},
	"service_passage": {"rooms": ["dining", "west_hall"], "at": Vector3(-7, 0, -4.0), "axis": "z", "size": Vector3(1.50, 2.10, 0.20), "needs_power": false, "label": "Service passage"},
	"storage_door": {"rooms": ["west_hall", "storage"], "at": Vector3(-10.5, 0, -7), "axis": "x", "size": Vector3(0.20, 2.10, 1.50), "needs_power": false, "label": "Storage door"},
	"library_lock": {"rooms": ["west_hall", "library"], "at": Vector3(-7, 0, -10.0), "axis": "z", "size": Vector3(1.50, 2.10, 0.20), "needs_power": false, "label": "Locked library", "requires_item": "iron_key", "consume_item": true},
	"study_arch": {"rooms": ["library", "landing"], "at": Vector3(-3.5, 0, -13.5), "axis": "x", "size": Vector3(0.20, 3.00, 1.50), "lintel_y": 0.90, "needs_power": false, "label": "Study arch"},
	"signal_gate": {"rooms": ["landing", "safe"], "at": Vector3(3.5, 1.08, -13.5), "axis": "x", "size": Vector3(0.20, 2.10, 1.50), "needs_power": true, "label": "Safe-room door", "requires_item": "study_emblem"},
}
const ITEMS := {
	"fuse": {"label": "Ceramic fuse", "stack": 1},
	"ammo_pack": {"label": "Charge pack", "stack": 2},
	"medkit": {"label": "Medkit", "stack": 1},
	"iron_key": {"label": "Iron key", "stack": 1},
	"study_emblem": {"label": "Study emblem", "stack": 1},
}
const PICKUPS := {
	"entrance_med": {"room": "entrance", "item": "medkit", "at": Vector3(2.0, 0, 1.8)},
	"dining_fuse": {"room": "dining", "item": "fuse", "at": Vector3(-7.0, 0, 1.8)},
	"west_charge": {"room": "west_hall", "item": "ammo_pack", "at": Vector3(-5.0, 0, -7.0)},
	"storage_iron_key": {"room": "storage", "item": "iron_key", "at": Vector3(-14.0, 0, -7.0)},
	"study_emblem": {"room": "library", "item": "study_emblem", "at": Vector3(-7.0, 0, -13.5)},
	"library_charge": {"room": "library", "item": "ammo_pack", "at": Vector3(-5.0, 0, -13.5)},
	"safe_charge": {"room": "safe", "item": "ammo_pack", "at": Vector3(7.0, 1.08, -12.0)},
}
const RELAY := Vector3(1.9, 0, 0.5)
const BEACON := Vector3(7.0, 1.08, -14.8)

var world: World3D
var checkpoint_capsule := CapsuleShape3D.new()

func _init() -> void:
	checkpoint_capsule.radius = Player.CAPSULE_RADIUS - 0.01
	checkpoint_capsule.height = 1.64

func room_at_position(at: Vector3) -> String:
	var point := Vector2(at.x, at.z)
	for id: String in ROOMS:
		if ROOMS[id].rect.has_point(point):
			return id
	var nearest := ""
	var nearest_distance := 3.1
	for id: String in ROOMS:
		var rect: Rect2 = ROOMS[id].rect
		var closest := Vector2(clampf(point.x, rect.position.x, rect.end.x),
			clampf(point.y, rect.position.y, rect.end.y))
		var distance := closest.distance_to(point)
		if distance <= nearest_distance:
			nearest = id
			nearest_distance = distance
	return nearest

func valid_position(at: Vector3, doors: Dictionary) -> bool:
	if at.y < -0.03 or at.y > 1.25 or room_at_position(at).is_empty():
		return false
	for id: String in DOORS:
		var door: Dictionary = DOORS[id]
		var distance := absf(at.x - door.at.x) if door.axis == "x" else absf(at.z - door.at.z)
		var lateral := absf(at.z - door.at.z) if door.axis == "x" else absf(at.x - door.at.x)
		if distance < 0.48 and lateral < 0.76 and (not doors[id] or not in_aperture(door, at)):
			return false
	return true

func in_aperture(door: Dictionary, at: Vector3) -> bool:
	var lateral := absf(at.z - door.at.z) if door.axis == "x" else absf(at.x - door.at.x)
	var portal_y: float = door.get("portal_at", door.at).y
	return lateral < 0.70 and at.y >= portal_y - 0.03 and at.y <= portal_y + door.size.y - 1.66

func door_interaction_point(room: String, id: String, at: Vector3) -> Vector3:
	var door: Dictionary = DOORS.get(id, {})
	if door.is_empty() or not ROOMS.has(room):
		return door.get("at", at)
	var point: Vector3 = door.at
	var rect: Rect2 = ROOMS[room].rect
	if door.axis == "x":
		var half_span: float = maxf(0.0, door.size.z * 0.5 - 0.15)
		point.z = clampf(at.z, point.z - half_span, point.z + half_span)
		if point.x < rect.position.x:
			point.x = clampf(at.x, point.x, rect.position.x)
		elif point.x > rect.end.x:
			point.x = clampf(at.x, rect.end.x, point.x)
	else:
		var half_span: float = maxf(0.0, door.size.x * 0.5 - 0.15)
		point.x = clampf(at.x, point.x - half_span, point.x + half_span)
		if point.z < rect.position.y:
			point.z = clampf(at.z, point.z, rect.position.y)
		elif point.z > rect.end.y:
			point.z = clampf(at.z, rect.end.y, point.z)
	return point

func crosses_portal(id: String, from: Vector3, to: Vector3) -> bool:
	var door: Dictionary = DOORS[id]
	var span := (to.x - from.x) if door.axis == "x" else (to.z - from.z)
	if is_zero_approx(span):
		return false
	var origin := from.x if door.axis == "x" else from.z
	var portal: Vector3 = door.get("portal_at", door.at)
	var plane: float = portal.x if door.axis == "x" else portal.z
	var fraction: float = (plane - origin) / span
	return fraction >= 0.0 and fraction <= 1.0 and in_aperture(door, from.lerp(to, fraction))

func valid_progress(data: Dictionary, doors: Dictionary) -> bool:
	if data.completed and (data.room != "safe" or not data.powered or not doors.signal_gate):
		return false
	for id: String in DOORS:
		var door: Dictionary = DOORS[id]
		if doors[id] and door.get("needs_power", false) and not data.powered:
			return false
		if doors[id] and door.get("requires_item", "") == "study_emblem" and not data.inventory.has("study_emblem"):
			return false
	return reachable(data.room, doors)

func pickup_reachable(id: String, doors: Dictionary) -> bool:
	return reachable(PICKUPS[id].room, doors)

func reachable(room: String, doors: Dictionary) -> bool:
	var visited := {START_ROOM: true}
	var frontier: Array[String] = [START_ROOM]
	while not frontier.is_empty():
		var current: String = frontier.pop_front()
		if current == room:
			return true
		for id: String in DOORS:
			var ends: Array = DOORS[id].rooms
			if doors[id] and current in ends:
				var next: String = ends[1] if current == ends[0] else ends[0]
				if not visited.has(next):
					visited[next] = true
					frontier.append(next)
	return false

func valid_checkpoint_pose(at: Vector3) -> bool:
	if world == null:
		return true
	var space := world.direct_space_state
	var query := PhysicsShapeQueryParameters3D.new()
	query.shape = checkpoint_capsule
	query.transform.origin = at + Vector3.UP * 0.84
	query.collision_mask = Player.WORLD
	if not space.intersect_shape(query, 1).is_empty():
		return false
	var floor_query := PhysicsRayQueryParameters3D.create(at + Vector3.UP * 0.08, at - Vector3.UP * 0.16, Player.WORLD)
	var hit := space.intersect_ray(floor_query)
	return not hit.is_empty() and hit.normal.y > 0.70
