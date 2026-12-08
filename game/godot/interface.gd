extends CanvasLayer

const Art = preload("res://placeholder.gd")
var annex
var vitals: Label
var notice: Label
var status: Label
var reticle: Label
var pause_panel: PanelContainer
var flash: ColorRect

func make_label(parent: Node, at: Vector2, text: String, font_size: int, tint: Color) -> Label:
	var label := Label.new()
	label.position = at
	label.text = text
	label.add_theme_font_size_override("font_size", font_size)
	label.add_theme_color_override("font_color", tint)
	label.add_theme_color_override("font_shadow_color", Color("#10191d"))
	label.add_theme_constant_override("shadow_offset_x", 1)
	label.add_theme_constant_override("shadow_offset_y", 2)
	label.mouse_filter = Control.MOUSE_FILTER_IGNORE
	parent.add_child(label)
	return label

func _ready() -> void:
	var ui := Control.new()
	add_child(ui)
	ui.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
	ui.mouse_filter = Control.MOUSE_FILTER_IGNORE
	flash = ColorRect.new()
	ui.add_child(flash)
	flash.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
	flash.mouse_filter = Control.MOUSE_FILTER_IGNORE

	var header := ColorRect.new()
	header.position = Vector2(24, 23)
	header.size = Vector2(324, 112)
	header.color = Color("#102027ee")
	header.mouse_filter = Control.MOUSE_FILTER_IGNORE
	ui.add_child(header)
	make_label(header, Vector2(15, 9), "Relay Annex", 27, Art.PALE)
	make_label(header, Vector2(16, 43), "Procedural placeholder facility", 15, Art.TEAL)
	vitals = make_label(header, Vector2(16, 72), "", 20, Color.WHITE)
	reticle = make_label(ui, Vector2(-8, -17), "+", 23, Art.PALE)
	reticle.set_anchors_preset(Control.PRESET_CENTER, true)
	reticle.position = Vector2(632, 343)
	var footer := ColorRect.new()
	footer.position = Vector2(24, 613)
	footer.size = Vector2(675, 83)
	footer.color = header.color
	footer.mouse_filter = Control.MOUSE_FILTER_IGNORE
	ui.add_child(footer)
	notice = make_label(footer, Vector2(16, 6), "", 20, Art.PALE)
	make_label(footer, Vector2(16, 35), "WASD Move   Shift Run   RMB Aim   LMB Fire   E Use   R Reset   Esc Settings", 16, Art.TEAL)
	status = make_label(ui, Vector2(474, 373), "", 28, Art.AMBER)

	pause_panel = PanelContainer.new()
	ui.add_child(pause_panel)
	pause_panel.position = Vector2(440, 190)
	pause_panel.custom_minimum_size = Vector2(400, 0)
	var style := StyleBoxFlat.new()
	style.bg_color = Color("#14272df7")
	style.content_margin_left = 20
	style.content_margin_right = 20
	style.content_margin_top = 16
	style.content_margin_bottom = 16
	pause_panel.add_theme_stylebox_override("panel", style)
	var rows := VBoxContainer.new()
	rows.add_theme_constant_override("separation", 8)
	pause_panel.add_child(rows)
	make_label(rows, Vector2.ZERO, "Camera settings", 25, Art.PALE)
	for option in [["Mouse sensitivity", 0.001, 0.008, 0.0001],
			["Walk field of view", 50.0, 95.0, 1.0], ["Aim field of view", 28.0, 65.0, 1.0]]:
		var axis := rows.get_child_count() >> 1
		var title := make_label(rows, Vector2.ZERO, option[0], 16, Color.WHITE)
		var slider := HSlider.new()
		slider.min_value = option[1]
		slider.max_value = option[2]
		slider.step = option[3]
		slider.value = annex.player.settings[axis]
		title.text = "%s  %.4f" % [option[0], slider.value]
		slider.value_changed.connect(update_setting.bind(axis, title, option[0]))
		rows.add_child(slider)
	var resume := Button.new()
	resume.text = "Resume"
	resume.pressed.connect(annex.set_active.bind(true))
	rows.add_child(resume)
	pause_panel.hide()

func update_setting(value: float, axis: int, title: Label, caption: String) -> void:
	var settings: Vector3 = annex.player.settings
	settings[axis] = value
	annex.player.set_camera_settings(settings.x, settings.y, settings.z)
	title.text = "%s  %.4f" % [caption, value]

func refresh(interaction: Dictionary, message: String) -> void:
	var p = annex.player
	vitals.text = "Health  %03d       Charges  %02d" % [p.health, p.ammo]
	notice.text = ("E   " + interaction.label) if not interaction.is_empty() else message
	reticle.visible = p.health > 0 and p.active
	reticle.modulate.a = lerpf(0.50, 1.0, p.aim)
	flash.color = Color(0.75, 0.08, 0.02, p.hit_flash)
	status.text = "Operator down  /  R to reset" if p.health == 0 else ""

