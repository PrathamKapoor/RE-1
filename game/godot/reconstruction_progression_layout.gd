extends RefCounted

const START := Vector3(2.0, 0.05, -2.42)
const START_ROOM := "west"
const RELAY_ROOM := "west"
const BEACON_ROOM := ""
const SAVE_DIRECTORY := "reconstruction-progression"
const SAVE_LAYOUT := "reconstruction-west-east-v1"
const PARTITION_X := 3.0
const HORIZONTAL_BOUNDS := Rect2(0.28, -4.72, 5.44, 4.44)
const Player = preload("res://player.gd")
const ROOMS := {
	"west": {"title": "West room", "x": Vector2(0, PARTITION_X), "accent": Color("#82e3dd")},
	"east": {"title": "East room", "x": Vector2(PARTITION_X, 6), "accent": Color("#ffcf80")},
}
# The aperture is bounded by the reconstructed jambs and the header at y=2.10.
const DOORS := {"partition": {"rooms": ["west", "east"], "needs_power": true,
	"label": "Partition door", "at": Vector3(PARTITION_X, 0, -2.399),
	"size": Vector3(0.20, 2.10, 1.00), "clear_z": Vector2(-2.898, -1.9)}}
const ITEMS := preload("res://progression_layout.gd").ITEMS
const PICKUPS := {
	"west_med": {"room": "west", "item": "medkit", "at": Vector3(0.65, 0, -1.25)},
	"west_charge": {"room": "west", "item": "ammo_pack", "at": Vector3(1.55, 0, -1.25)},
	"west_fuse": {"room": "west", "item": "fuse", "at": Vector3(0.65, 0, -4.18)},
	"east_charge": {"room": "east", "item": "ammo_pack", "at": Vector3(3.67, 0, -2.42)},
}
const RELAY := Vector3(1.91, 0, -2.42)

var world: World3D
var door_body: RID
var checkpoint_capsule := CapsuleShape3D.new()

func _init() -> void:
	checkpoint_capsule.radius = Player.CAPSULE_RADIUS - 0.01
	checkpoint_capsule.height = 1.64

func room_at_position(at: Vector3) -> String:
	for id: String in ROOMS:
		var interval: Vector2 = ROOMS[id].x
		if at.x >= interval.x and at.x < interval.y:
			return id
	return ""

func valid_position(at: Vector3, doors: Dictionary) -> bool:
	if at.y < -0.03 or at.y > 1.10 or not HORIZONTAL_BOUNDS.has_point(Vector2(at.x, at.z)):
		return false
	for id: String in DOORS:
		var door: Dictionary = DOORS[id]
		if absf(at.x - door.at.x) < door.size.x * 0.5 + Player.CAPSULE_RADIUS - 0.001:
			if not doors[id] or not in_aperture(door, at):
				return false
	return true

func in_aperture(door: Dictionary, at: Vector3) -> bool:
	return (at.z >= door.clear_z.x + Player.CAPSULE_RADIUS - 0.002
		and at.z <= door.clear_z.y - Player.CAPSULE_RADIUS + 0.002
		and at.y <= door.size.y - 1.66)

func crosses_portal(id: String, from: Vector3, to: Vector3) -> bool:
	var door: Dictionary = DOORS[id]
	var span := to.x - from.x
	if is_zero_approx(span):
		return false
	var fraction: float = (door.at.x - from.x) / span
	return fraction >= 0.0 and fraction <= 1.0 and in_aperture(door, from.lerp(to, fraction))

func valid_progress(data: Dictionary, doors: Dictionary) -> bool:
	if data.completed:
		return false
	for id: String in DOORS:
		if doors[id] and DOORS[id].needs_power and not data.powered:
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
		return false
	var space := world.direct_space_state
	var query := PhysicsShapeQueryParameters3D.new()
	query.shape = checkpoint_capsule
	query.transform.origin = at + Vector3.UP * 0.84
	query.collision_mask = Player.WORLD
	# The saved door can differ from the live panel. Check its saved state in valid_position.
	query.exclude = [door_body]
	if not space.intersect_shape(query, 1).is_empty():
		return false
	var floor_query := PhysicsRayQueryParameters3D.create(at + Vector3.UP * 0.08,
		at - Vector3.UP * 0.12, Player.WORLD, [door_body])
	var hit := space.intersect_ray(floor_query)
	return not hit.is_empty() and hit.normal.y > 0.70
