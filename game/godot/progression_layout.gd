extends RefCounted

const START := Vector3(0, 0.02, 1.8)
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
