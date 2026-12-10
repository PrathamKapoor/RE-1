extends "res://progression_world.gd"

const Rooms = preload("res://reconstruction_progression_layout.gd")
const EnvironmentAdapter = preload("res://reconstruction_environment.gd")

func _ready() -> void:
	EnvironmentAdapter.add_indoor_lighting(self)
	for id: String in Rooms.DOORS:
		var door: Dictionary = Rooms.DOORS[id]
		var panel := StaticBody3D.new()
		panel.name = "PartitionDoor"
		panel.position = door.at + Vector3.UP * door.size.y * 0.5
		add_child(panel)
		Art.box_shape(panel, Vector3.ZERO, door.size)
		# Inset the visual door leaf inside the reconstructed jambs/lintel to avoid z-fighting.
		var leaf_size := Vector3(0.14, door.size.y - 0.02, door.size.z - 0.08)
		var leaf := Art.mesh(panel, Vector3(0, 0.0, 0), leaf_size, Color("#405a68"))
		(leaf.material_override as StandardMaterial3D).roughness = 0.62
		var frame_mat_color := Color("#536f7c")
		Art.mesh(panel, Vector3(0, leaf_size.y * 0.5, 0),
			Vector3(0.16, 0.04, leaf_size.z + 0.02), frame_mat_color)
		panels[id] = panel
		for height in [0.43, 0.87, 1.31, 1.75]:
			for side in [-1.0, 1.0]:
				var rib := Art.mesh(panel, Vector3(side * 0.076, height - door.size.y * 0.5, 0),
					Vector3(0.014, 0.04, leaf_size.z - 0.04), WALL)
				(rib.material_override as StandardMaterial3D).roughness = 0.45
				(rib.material_override as StandardMaterial3D).metallic = 0.25
		Art.mesh(self, door.at + Vector3(-0.145, 2.20, 0), Vector3(0.045, 0.09, 0.84), DARK)
		indicators[id] = Art.mesh(self, door.at + Vector3(-0.172, 2.20, 0),
			Vector3(0.02, 0.045, 0.76), WARNING, true)
	for id: String in Rooms.PICKUPS:
		var pickup: Dictionary = Rooms.PICKUPS[id]
		var display := Node3D.new()
		add_child(display)
		display.position = pickup.at
		var color: Color = Rooms.ROOMS[pickup.room].accent
		Art.mesh(display, Vector3.UP * 0.16, Vector3(0.41, 0.32, 0.35), Color("#21323c"))
		Art.mesh(display, Vector3.UP * 0.33, Vector3(0.33, 0.045, 0.27), color, true)
		marker(display, Vector3.UP * 0.55, Rooms.ITEMS[pickup.item].label, color)
		pickups[id] = display
	var socket := Rooms.RELAY + Vector3(0, 0, -0.49)
	Art.mesh(self, socket + Vector3.UP * 0.38, Vector3(0.46, 0.76, 0.32), Color("#22343e"))
	Art.mesh(self, socket + Vector3(0, 0.44, 0.168), Vector3(0.36, 0.46, 0.02), Color("#3c5562"))
	relay_light = Art.mesh(self, socket + Vector3.UP * 0.77, Vector3(0.31, 0.06, 0.18), WARNING, true)
	marker(self, socket + Vector3.UP * 1.0, "Fuse socket", Art.PALE)

func marker(parent: Node3D, at: Vector3, title: String, color: Color) -> void:
	var label := Label3D.new()
	label.text = title
	label.font_size = 36
	label.pixel_size = 0.003
	label.outline_size = 8
	label.modulate = color
	label.billboard = BaseMaterial3D.BILLBOARD_ENABLED
	parent.add_child(label)
	label.position = at

func sync(state) -> void:
	for id: String in panels:
		var panel: StaticBody3D = panels[id]
		var opened: bool = state.doors[id]
		panel.visible = not opened
		panel.collision_layer = 0 if opened else 1
		set_indicator(indicators[id], Art.TEAL if state.powered else WARNING)
	for id: String in pickups:
		pickups[id].visible = not state.acquired.has(id)
	set_indicator(relay_light, Art.TEAL if state.powered else WARNING)
