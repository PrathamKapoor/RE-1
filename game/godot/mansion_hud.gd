extends "res://progression_hud.gd"

func refresh(state: State, notice: String, target: String) -> void:
	super.refresh(state, notice, target)
	resources.text = "HP %d   ·   Charges %d/%d\nPack %d/%d   ·   Fuse %d   Key %d   Emblem %d" % [
		state.health, state.ammo, State.MAX_AMMO, state.inventory.size(), State.SLOTS,
		state.inventory.get("fuse", 0), state.inventory.get("iron_key", 0), state.inventory.get("study_emblem", 0)]

func objective_for(state: State) -> String:
	if state.health == 0:
		return super.objective_for(state)
	if state.completed:
		return "Safe room secured  /  Exploration loop complete"
	if not state.acquired.has("dining_fuse"):
		return "Search the dining room for a ceramic fuse."
	if not state.acquired.has("storage_iron_key"):
		return "Find the iron key in storage."
	if not state.doors.library_lock:
		return "Use the iron key to unlock the library."
	if not state.acquired.has("study_emblem"):
		return "Search the library for the study emblem."
	if not state.powered:
		return "Return to the entrance hall and power the relay."
	if not state.doors.signal_gate:
		return "Reach the upper landing and unlock the safe-room door."
	return "Enter the safe room and record your route."
