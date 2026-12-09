extends CanvasLayer

const Layout = preload("res://progression_layout.gd")
const State = preload("res://progression_state.gd")
const LIGHT := Color("#eff9fa")
const MUTED := Color("#b0c9d1")
const ACCENT := Color("#82e3dd")
var room_label: Label
var resources: Label
var objective: Label
var prompt: Label
var title := "SIGNAL STATION"

func _ready() -> void:
	var top := panel(Vector2(24, 22), Vector2(336, 114))
	line(top, title, Vector2(15, 10), 16, ACCENT)
	room_label = line(top, "", Vector2(15, 31), 30, LIGHT)
	resources = line(top, "", Vector2(16, 70), 16, LIGHT)
	var bottom := panel(Vector2(24, 591), Vector2(1232, 105))
	objective = line(bottom, "", Vector2(15, 9), 19, LIGHT)
	prompt = line(bottom, "", Vector2(15, 39), 17, ACCENT)
	line(bottom, "WASD  Move    Shift  Run    Mouse  Look    RMB  Aim    LMB  Fire    E  Interact    1  Medkit    2  Charges    F5  Save    F9  Load    R  Reset    Esc  Pause",
		Vector2(15, 73), 15, MUTED)
	var reticle := ColorRect.new()
	reticle.position = Vector2(638, 358)
	reticle.size = Vector2(4, 4)
	reticle.color = Color(0.8, 0.98, 1.0, 0.72)
	reticle.mouse_filter = Control.MOUSE_FILTER_IGNORE
	add_child(reticle)

func panel(at: Vector2, dimensions: Vector2) -> Panel:
	var result := Panel.new()
	result.position = at
	result.size = dimensions
	result.mouse_filter = Control.MOUSE_FILTER_IGNORE
	var style := StyleBoxFlat.new()
	style.bg_color = Color("#101c24ed")
	style.border_color = Color("#54808a")
	style.border_width_left = 2
	style.border_width_bottom = 1
	result.add_theme_stylebox_override("panel", style)
	add_child(result)
	return result

func line(parent: Control, value: String, at: Vector2, font_size: int, tint: Color) -> Label:
	var label := Label.new()
	label.position = at
	label.text = value
	label.add_theme_font_size_override("font_size", font_size)
	label.add_theme_color_override("font_color", tint)
	label.mouse_filter = Control.MOUSE_FILTER_IGNORE
	parent.add_child(label)
	return label

func refresh(state: State, notice: String, target: String) -> void:
	room_label.text = state.layout.ROOMS[state.room].title
	resources.text = "HP %d   ·   Charges %d/%d\nPack %d/%d   ·   Fuse %d   Med %d   Packs %d" % [
		state.health, state.ammo, State.MAX_AMMO, state.inventory.size(), State.SLOTS,
		state.inventory.get("fuse", 0), state.inventory.get("medkit", 0), state.inventory.get("ammo_pack", 0)]
	objective.text = objective_for(state)
	var interaction := "E  " + target if not target.is_empty() else ""
	prompt.text = interaction if notice.is_empty() else notice
	if not interaction.is_empty() and not notice.is_empty():
		prompt.text += "    /    " + interaction

func objective_for(state: State) -> String:
	if state.health == 0:
		return "Operator down  /  F9 load checkpoint or R reset run"
	elif state.completed:
		return "Beacon transmitting  /  Route complete"
	elif state.powered:
		return "Open the signal gate in Stores and activate the beacon."
	elif state.inventory.has("fuse"):
		return "Return to Intake and install the fuse in the relay."
	return "Find a ceramic fuse in Stores."
