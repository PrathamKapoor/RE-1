extends SceneTree

const Layout = preload("res://mansion_layout.gd")
const State = preload("res://mansion_state.gd")
var failures := 0

func _initialize() -> void:
	call_deferred("run")

func run() -> void:
	var layout = Layout.new()
	var state = State.new(layout)
	expect(state.room == "entrance" and state.inventory.is_empty(), "run starts empty in entrance hall")
	state.room = "west_hall"
	expect(not state.open_door("library_lock"), "library remains locked without its key")
	state.room = "storage"
	expect(state.take("storage_iron_key"), "storage key can be collected")
	state.room = "west_hall"
	expect(state.open_door("library_lock"), "storage key unlocks library")
	state.room = "library"
	expect(state.take("study_emblem"), "study emblem is collected in unlocked library")
	state.room = "dining"
	expect(state.take("dining_fuse"), "dining fuse can be collected")
	state.room = "entrance"
	expect(state.install_fuse(), "entrance relay consumes fuse and powers gates")
	state.room = "landing"
	expect(state.open_door("signal_gate"), "power and study emblem unlock upper safe room")
	state.room = "safe"
	expect(state.activate_beacon(), "safe-room objective completes exploration loop")
	state.room = "entrance"
	expect(state.take("entrance_med"), "medkit can be collected for storage")
	state.room = "safe"
	expect(state.store_item("medkit"), "medkit moves into safe-room storage")
	state.room = "west_hall"
	expect(state.take("west_charge"), "charge pack can be collected for storage")
	state.room = "safe"
	expect(state.store_item("ammo_pack"), "charge pack moves into safe-room storage")
	expect(not state.store_item("study_emblem"), "puzzle items cannot be stored or duplicated")
	for id in ["dining_double", "landing_stairs", "service_passage", "storage_door", "study_arch"]:
		state.doors[id] = true
	state.position = layout.BEACON
	var checkpoint := state.snapshot()
	var restored = State.new(layout)
	expect(restored.restore(checkpoint), "valid safe-room checkpoint restores")
	expect(restored.room == "safe" and restored.completed and restored.powered,
		"restore preserves room, power and completion")
	expect(restored.doors.library_lock and restored.doors.signal_gate,
		"restore preserves unlocked progression doors")
	expect(not restored.inventory.has("iron_key") and restored.inventory.has("study_emblem"),
		"restore preserves consumed key and persistent emblem states")
	expect(restored.storage.get("medkit") == 1 and restored.storage.get("ammo_pack") == 1,
		"checkpoint restores stored resources")
	expect(restored.retrieve_item("ammo_pack") and restored.inventory.get("ammo_pack") == 1 \
		and not restored.storage.has("ammo_pack"), "retrieval respects inventory and empties storage slot")
	var invalid := checkpoint.duplicate(true)
	invalid.room = "library"
	expect(not restored.restore(invalid), "checkpoint with contradictory room is rejected")
	var missing_power := checkpoint.duplicate(true)
	missing_power.powered = false
	expect(not restored.restore(missing_power), "powered safe checkpoint cannot lose its prerequisite")
	expect(layout.room_at_position(Vector3(0, 0, 1.8)) == "entrance", "entrance spatial layout resolves")
	expect(layout.room_at_position(Vector3(-7.0, 0, 1.8)) == "dining", "dining spatial layout resolves")
	expect(layout.room_at_position(Vector3(0, 1.08, -10.0)) == "landing", "upper landing spatial layout resolves")
	var duplicated := checkpoint.duplicate(true)
	duplicated.storage.medkit = 2
	expect(not restored.restore(duplicated), "checkpoint cannot duplicate resources through storage")
	var invalid_key := checkpoint.duplicate(true)
	invalid_key.storage.iron_key = 1
	expect(not restored.restore(invalid_key), "checkpoint rejects stored puzzle keys")
	print("MANSION-STATE failures: ", failures)
	quit(1 if failures else 0)

func expect(condition: bool, label: String) -> void:
	print("PASS: " if condition else "FAIL: ", label)
	if not condition:
		failures += 1
