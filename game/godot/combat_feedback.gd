extends CanvasLayer

# Procedural combat feedback. Created by the drone so reset/pause follow the
# encounter lifecycle without changing the player or progression modules.

const Art = preload("res://placeholder.gd")

var drone
var marker_time := 0.0
var marker_kill := false
var incoming_time := 0.0
var incoming_text := ""
var last_health := -1

var marker: Label
var target_info: Label
var alert: Label
var critical: ColorRect

func make_label(parent: Node, at: Vector2, text: String, size: int, tint: Color) -> Label:
	var label := Label.new()
	label.position = at
	label.text = text
	label.add_theme_font_size_override("font_size", size)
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
	critical = ColorRect.new()
	critical.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
	critical.mouse_filter = Control.MOUSE_FILTER_IGNORE
	ui.add_child(critical)
	marker = make_label(ui, Vector2(614, 328), "x", 30, Art.PALE)
	target_info = make_label(ui, Vector2(548, 378), "", 18, Art.TEAL)
	alert = make_label(ui, Vector2(486, 282), "", 24, Art.AMBER)
	marker.hide()
	target_info.hide()
	alert.hide()

func register_hit(killed: bool) -> void:
	marker_kill = killed
	marker_time = 0.26 if killed else 0.18

func direction() -> String:
	var p = drone.player
	if p == null or not is_instance_valid(p):
		return ""
	var to: Vector3 = drone.global_position - p.global_position
	if to.length_squared() < 0.001:
		return ""
	var flat := Vector3(to.x, 0, to.z).normalized()
	var local: Vector3 = Basis(Vector3.UP, p.yaw).inverse() * flat
	if local.z < -0.35:
		return "FRONT"
	if local.z > 0.35:
		return "BEHIND"
	return "LEFT" if local.x < 0.0 else "RIGHT"

func register_incoming() -> void:
	incoming_time = 0.9
	incoming_text = direction()

func _process(delta: float) -> void:
	marker_time = maxf(0.0, marker_time - delta)
	incoming_time = maxf(0.0, incoming_time - delta)
	var p = drone.player if drone != null else null
	if p == null or not is_instance_valid(p):
		return
	if last_health < 0:
		last_health = p.health
	if p.health < last_health:
		register_incoming()
	last_health = p.health
	marker.visible = marker_time > 0.0 and p.active
	if marker.visible:
		marker.text = "X" if marker_kill else "x"
		marker.add_theme_color_override("font_color", Art.AMBER if marker_kill else Art.PALE)
	var alive := not bool(drone.get("dead"))
	var show_target: bool = p.active and alive and p.aim > 0.35 \
		and p.global_position.distance_to(drone.global_position) < 9.0
	target_info.visible = show_target
	if show_target:
		target_info.text = "DRONE %d / %d" % [int(drone.health), int(drone.max_health)]
	var warning := ""
	if p.active and alive and float(drone.get("telegraph")) > 0.0:
		warning = "!  DRONE ATTACK"
	elif incoming_time > 0.0:
		warning = "HIT  " + incoming_text
	alert.visible = warning != ""
	if alert.visible:
		alert.text = warning
		alert.add_theme_color_override("font_color", Color("#ff5b46"))
	critical.visible = p.active and p.health > 0 and p.health <= 30
	if critical.visible:
		var pulse := 0.04 + 0.05 * (0.5 + 0.5 * sin(Time.get_ticks_msec() * 0.01))
		critical.color = Color(0.7, 0.05, 0.03, pulse)
