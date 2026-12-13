extends CanvasLayer

const Store = preload("res://progression_save.gd")
const ITEM_LABELS := {
	"medkit": "Medkit", "ammo_pack": "Charge pack", "fuse": "Ceramic fuse",
	"iron_key": "Iron key", "study_emblem": "Study emblem",
}
const DESCRIPTIONS := {
	"medkit": "A sealed field dressing. Restores up to 30 health.",
	"ammo_pack": "Four crossbow charges. Use only when ammunition is low.",
	"fuse": "A ceramic electrical fuse. The entrance relay has an empty socket.",
	"iron_key": "A worn iron key stamped WEST. It fits the library lock.",
	"study_emblem": "A heavy brass emblem from the library. The upper safe-room lock bears the same crest.",
}

var game: Node3D
var mode := "none"
var inventory_return := "pause"
var settings_return := "pause"
var root: Control
var feedback: Label
var first_button: Button

func _input(event: InputEvent) -> void:
	if event is InputEventKey and event.pressed and not event.echo and event.physical_keycode == KEY_TAB:
		get_viewport().set_input_as_handled()
		if mode == "none":
			show_inventory("none")
		elif mode == "inventory":
			return_from_inventory()

func _ready() -> void:
	layer = 8
	root = Control.new()
	root.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
	root.mouse_filter = Control.MOUSE_FILTER_IGNORE
	add_child(root)
	root.hide()

func start() -> void:
	var args := OS.get_cmdline_user_args()
	var scripted := args.has("--automated") or args.has("--physical-acceptance") or args.has("--evidence")
	if DisplayServer.get_name() != "headless" and not scripted:
		show_main()
	else:
		close()

func _process(_delta: float) -> void:
	if game == null or not is_instance_valid(game.state):
		return
	game.hud.visible = mode == "none"
	if mode == "none" and game.state.health == 0:
		show_death()

func clear_screen() -> VBoxContainer:
	first_button = null
	for child in root.get_children():
		root.remove_child(child)
		child.queue_free()
	root.show()
	var shade := ColorRect.new()
	shade.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
	shade.color = Color(0.018, 0.026, 0.034, 0.88)
	shade.mouse_filter = Control.MOUSE_FILTER_STOP
	root.add_child(shade)
	var panel := Panel.new()
	panel.position = Vector2(340, 80)
	panel.size = Vector2(600, 560)
	root.add_child(panel)
	var body := VBoxContainer.new()
	body.position = Vector2(28, 24)
	body.size = Vector2(544, 512)
	body.add_theme_constant_override("separation", 11)
	panel.add_child(body)
	return body

func text(parent: Control, value: String, size: int = 18, tint: Color = Color("#e6efeb")) -> Label:
	var label := Label.new()
	label.text = value
	label.add_theme_font_size_override("font_size", size)
	label.add_theme_color_override("font_color", tint)
	label.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	parent.add_child(label)
	return label

func button(parent: Control, value: String, action: Callable, disabled: bool = false) -> Button:
	var control := Button.new()
	control.text = value
	control.custom_minimum_size.y = 40
	control.disabled = disabled
	control.pressed.connect(action)
	parent.add_child(control)
	if first_button == null and not disabled:
		first_button = control
		control.grab_focus()
	return control

func heading(body: VBoxContainer, title: String, subtitle: String) -> void:
	text(body, title, 32, Color("#d3b786"))
	text(body, subtitle, 16, Color("#a7b8b4"))

func show_main() -> void:
	mode = "main"
	game.set_paused(true)
	var body := clear_screen()
	heading(body, "BLACKWOOD HOUSE", "Survival-horror exploration")
	text(body, "Search the west wing. Restore power. Reach the safe room.", 17)
	var new_game_button := button(body, "New Game", start_new_game)
	new_game_button.grab_focus()
	button(body, "Continue", continue_game, Store.latest_path(game.state).is_empty())
	button(body, "Settings", show_settings.bind("main"))
	button(body, "Quit", quit_game)

func show_pause() -> void:
	mode = "pause"
	game.set_paused(true)
	var body := clear_screen()
	heading(body, "PAUSED", game.state.layout.ROOMS[game.state.room].title)
	button(body, "Resume", close)
	button(body, "Inventory", show_inventory.bind("pause"))
	button(body, "Journal", show_journal.bind("pause"))
	button(body, "Settings", show_settings.bind("pause"))
	button(body, "Save Checkpoint", save_checkpoint)
	button(body, "Load Checkpoint", continue_game, Store.latest_path(game.state).is_empty())
	button(body, "Main Menu", show_main)

func show_inventory(return_to: String = "pause") -> void:
	inventory_return = return_to
	mode = "inventory"
	game.set_paused(true)
	var body := clear_screen()
	heading(body, "INVENTORY", "%d / %d slots  ·  1H Crossbow equipped" % [game.state.inventory.size(), game.state.SLOTS])
	if game.state.inventory.is_empty():
		text(body, "No carried items.", 17, Color("#a7b8b4"))
	for item: String in game.state.inventory:
		var row := HBoxContainer.new()
		row.add_theme_constant_override("separation", 8)
		body.add_child(row)
		var label := text(row, "%s  ×%d" % [ITEM_LABELS[item], game.state.inventory[item]], 17)
		label.custom_minimum_size.x = 235
		button(row, "Inspect", show_item.bind(item))
		if item in ["medkit", "ammo_pack"]:
			button(row, "Use", use_item.bind(item))
			if game.state.room == "safe":
				button(row, "Store", store_item.bind(item))
	if game.state.room == "safe":
		text(body, "SAFE-ROOM STORAGE", 16, Color("#d3b786"))
		if game.state.storage.is_empty():
			text(body, "Storage is empty.", 15, Color("#a7b8b4"))
		for item: String in game.state.storage:
			var row := HBoxContainer.new()
			body.add_child(row)
			var label := text(row, "%s  ×%d" % [ITEM_LABELS[item], game.state.storage[item]], 16)
			label.custom_minimum_size.x = 350
			button(row, "Retrieve", retrieve_item.bind(item))
	feedback = text(body, game.notice if game.notice_left > 0.0 else " ", 15, Color("#d3b786"))
	button(body, "Back", return_from_inventory)

func show_item(item: String) -> void:
	mode = "item"
	var body := clear_screen()
	heading(body, ITEM_LABELS.get(item, item).to_upper(), "Item inspection")
	text(body, DESCRIPTIONS.get(item, "No additional notes."), 20)
	text(body, "Carried: %d" % game.state.inventory.get(item, 0), 16, Color("#a7b8b4"))
	button(body, "Back to Inventory", show_inventory.bind(inventory_return))

func show_journal(return_to: String = "pause") -> void:
	inventory_return = return_to
	mode = "journal"
	game.set_paused(true)
	var body := clear_screen()
	heading(body, "JOURNAL", game.hud.objective_for(game.state))
	text(body, "• The dining room may contain a replacement fuse.", 16)
	if game.state.acquired.has("storage_iron_key") or game.state.doors.library_lock:
		text(body, "• The iron key opens the library in the west corridor.", 16)
	if game.state.acquired.has("study_emblem"):
		text(body, "• The study emblem matches the upper safe-room lock.", 16)
	if game.state.powered:
		text(body, "• The entrance relay has restored power to the upper door.", 16)
	if game.state.completed:
		text(body, "• The safe room is secure. Stored resources persist with checkpoints.", 16)
	button(body, "Back", return_from_inventory)

func show_settings(return_to: String = "pause") -> void:
	settings_return = return_to
	mode = "settings"
	game.set_paused(true)
	var body := clear_screen()
	heading(body, "SETTINGS", "Changes apply immediately")
	text(body, "Mouse sensitivity", 17)
	var sensitivity := HSlider.new()
	sensitivity.min_value = 0.001
	sensitivity.max_value = 0.006
	sensitivity.step = 0.0001
	sensitivity.value = game.player.settings.x
	sensitivity.custom_minimum_size.y = 34
	sensitivity.value_changed.connect(game.set_mouse_sensitivity)
	body.add_child(sensitivity)
	text(body, "Field of view", 17)
	var fov := HSlider.new()
	fov.min_value = 55
	fov.max_value = 85
	fov.step = 1
	fov.value = game.player.settings.y
	fov.custom_minimum_size.y = 34
	fov.value_changed.connect(game.set_field_of_view)
	body.add_child(fov)
	text(body, "WASD move · Shift run · Mouse look\nRMB aim · LMB fire · E interact · Tab inventory\nF5 save · F9 load · Esc pause", 16, Color("#a7b8b4"))
	button(body, "Back", return_from_settings)

func show_death() -> void:
	mode = "death"
	game.set_paused(true)
	var body := clear_screen()
	heading(body, "YOU ARE DEAD", "The house keeps what it takes.")
	button(body, "Load Checkpoint", continue_game, Store.latest_path(game.state).is_empty())
	button(body, "Restart", start_new_game)
	button(body, "Main Menu", show_main)

func close() -> void:
	if game.state.health == 0:
		show_death()
		return
	mode = "none"
	root.hide()
	game.hud.visible = true
	game.set_paused(false)

func return_from_inventory() -> void:
	if inventory_return == "none":
		close()
	elif inventory_return == "main":
		show_main()
	else:
		show_pause()

func return_from_settings() -> void:
	if settings_return == "main":
		show_main()
	else:
		show_pause()

func start_new_game() -> void:
	game.new_game()
	close()

func continue_game() -> void:
	game.continue_game()
	if game.state.health > 0 and game.notice == "Checkpoint loaded.":
		close()

func save_checkpoint() -> void:
	game.save_checkpoint()
	close()

func use_item(item: String) -> void:
	game.use_inventory_item(item)
	show_inventory(inventory_return)

func store_item(item: String) -> void:
	game.store_item(item)
	show_inventory(inventory_return)

func retrieve_item(item: String) -> void:
	game.retrieve_item(item)
	show_inventory(inventory_return)

func quit_game() -> void:
	game.audio.shutdown()
	await game.get_tree().create_timer(0.08).timeout
	game.get_tree().quit()

func _unhandled_input(event: InputEvent) -> void:
	if event.is_action_pressed("progression_pause"):
		get_viewport().set_input_as_handled()
		if mode == "none":
			show_pause()
		elif mode == "pause":
			close()
		elif mode not in ["main", "death"]:
			if mode == "settings":
				return_from_settings()
			else:
				return_from_inventory()
