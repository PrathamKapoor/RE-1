extends "res://progression_world.gd"

const Rooms = preload("res://reconstruction_progression_layout.gd")

func _ready() -> void:
	for id: String in Rooms.DOORS:
		var door: Dictionary = Rooms.DOORS[id]
		var panel := Art.block(self, door.at + Vector3.UP * door.size.y * 0.5, door.size, DARK)
		panel.name = "PartitionDoor"
		panels[id] = panel
		for height in [0.43, 0.87, 1.31, 1.75]:
			Art.mesh(panel, Vector3(-0.106, height - door.size.y * 0.5, 0),
				Vector3(0.016, 0.04, 0.89), WALL)
		indicators[id] = Art.mesh(self, door.at + Vector3(-0.18, 2.16, 0),
			Vector3(0.12, 0.06, 0.84), WARNING, true)
	for id: String in Rooms.PICKUPS:
		var pickup: Dictionary = Rooms.PICKUPS[id]
		var display := Node3D.new()
		add_child(display)
		display.position = pickup.at
		var color: Color = Rooms.ROOMS[pickup.room].accent
		Art.mesh(display, Vector3.UP * 0.16, Vector3(0.41, 0.32, 0.35), DARK)
		Art.mesh(display, Vector3.UP * 0.33, Vector3(0.33, 0.045, 0.27), color, true)
		marker(display, Vector3.UP * 0.55, Rooms.ITEMS[pickup.item].label, color)
		pickups[id] = display
	var socket := Rooms.RELAY + Vector3(0, 0, -0.49)
	Art.mesh(self, socket + Vector3.UP * 0.38, Vector3(0.46, 0.76, 0.32), DARK)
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
