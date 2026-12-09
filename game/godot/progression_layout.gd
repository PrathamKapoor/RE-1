extends RefCounted

const START := Vector3(0, 0.02, 1.8)
const START_ROOM := "intake"
const RELAY_ROOM := "intake"
const BEACON_ROOM := "signal"
const SAVE_DIRECTORY := "progression"
const SAVE_LAYOUT := ""
const ROOMS := {
	"intake": {"title": "Intake", "near": 4.0, "far": -4.0, "accent": Color("#64cbd4")},
	"stores": {"title": "Stores", "near": -4.0, "far": -12.0, "accent": Color("#f5b265")},
	"signal": {"title": "Signal chamber", "near": -12.0, "far": -20.0, "accent": Color("#bbadff")},
}
const DOORS := {
	"stores_gate": {"rooms": ["intake", "stores"], "z": -4.0, "label": "Stores door", "needs_power": false},
	"signal_gate": {"rooms": ["stores", "signal"], "z": -12.0, "label": "Signal gate", "needs_power": true},
}
const ITEMS := {
	"fuse": {"label": "Ceramic fuse", "stack": 1},
	"ammo_pack": {"label": "Charge pack", "stack": 2},
	"medkit": {"label": "Medkit", "stack": 1},
}
const PICKUPS := {
	"intake_med": {"room": "intake", "item": "medkit", "at": Vector3(-2.3, 0, -1.15)},
	"fuse_crate": {"room": "stores", "item": "fuse", "at": Vector3(0.85, 0, -7.0)},
	"charge_a": {"room": "stores", "item": "ammo_pack", "at": Vector3(1.75, 0, -8.7)},
	"charge_b": {"room": "stores", "item": "ammo_pack", "at": Vector3(2.8, 0, -9.2)},
	"charge_c": {"room": "stores", "item": "ammo_pack", "at": Vector3(-2.3, 0, -9.2)},
}
const RELAY := Vector3(1.13, 0, -2.0)
const BEACON := Vector3(0, 0, -18.65)
const HAZARD_Z := -14.0

static func room_at(z: float) -> String:
	for id: String in ROOMS:
		var room: Dictionary = ROOMS[id]
		if z <= room.near and z > room.far:
			return id
	return ""

static func room_at_position(at: Vector3) -> String:
	return room_at(at.z)

static func valid_position(at: Vector3, doors: Dictionary) -> bool:
	if absf(at.x) > 3.63 or at.y < -0.03 or at.y > 0.15 or at.z < -19.63 or at.z > 3.63:
		return false
	for id: String in DOORS:
		if absf(at.z - DOORS[id].z) < 0.40 and (not doors[id] or absf(at.x) > 0.92):
			return false
	return true

static func valid_progress(data: Dictionary, doors: Dictionary) -> bool:
	if data.room != "intake" and not doors.stores_gate:
		return false
	return not (((data.room == "signal" or data.completed) and not doors.signal_gate)
		or (doors.signal_gate and not data.powered))

static func pickup_reachable(id: String, doors: Dictionary) -> bool:
	return PICKUPS[id].room == "intake" or doors.stores_gate

static func valid_checkpoint_pose(_at: Vector3) -> bool:
	return true
