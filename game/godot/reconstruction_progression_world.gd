extends "res://progression_world.gd"

const Rooms = preload("res://reconstruction_progression_layout.gd")
const EnvironmentAdapter = preload("res://reconstruction_environment.gd")

var door_indicators := {}

func _ready() -> void:
	EnvironmentAdapter.add_indoor_lighting(self)
	for id: String in Rooms.DOORS:
		var door: Dictionary = Rooms.DOORS[id]
		var panel := StaticBody3D.new()
		panel.name = "PartitionDoor"
		panel.position = door.at + Vector3.UP * door.size.y * 0.5
		add_child(panel)
		Art.box_shape(panel, Vector3.ZERO, door.size)
		# Keep the door leaf and top rail strictly below y=2.085 so the reconstructed lintel never z-fights.
		var leaf_size := Vector3(0.14, door.size.y - 0.05, door.size.z - 0.10)
		var leaf := Art.mesh(panel, Vector3(0, -0.025, 0), leaf_size, Color("#405a68"))
		(leaf.material_override as StandardMaterial3D).roughness = 0.62
		var frame_mat_color := Color("#536f7c")
		Art.mesh(panel, Vector3(0, 1.005, 0),
			Vector3(0.16, 0.03, leaf_size.z + 0.02), frame_mat_color)
		panels[id] = panel
		for height in [0.42, 0.84, 1.26, 1.68]:
			for side in [-1.0, 1.0]:
				var rib := Art.mesh(panel, Vector3(side * 0.076, height - door.size.y * 0.5, 0),
					Vector3(0.014, 0.04, leaf_size.z - 0.04), WALL)
				(rib.material_override as StandardMaterial3D).roughness = 0.45
				(rib.material_override as StandardMaterial3D).metallic = 0.25
		var pair: Array[MeshInstance3D] = []
		for side_info in [[-1.0, "West"], [1.0, "East"]]:
			var sgn: float = side_info[0]
			var tag: String = side_info[1]
			Art.mesh(self, door.at + Vector3(sgn * 0.145, 1.98, 0), Vector3(0.045, 0.085, 0.82), DARK)
			var ind := Art.mesh(self, door.at + Vector3(sgn * 0.172, 1.98, 0),
				Vector3(0.02, 0.045, 0.74), WARNING, true)
			ind.name = "PartitionIndicator" + tag
			pair.append(ind)
		indicators[id] = pair[0]
		door_indicators[id] = pair
	for id: String in Rooms.PICKUPS:
		var pickup: Dictionary = Rooms.PICKUPS[id]
		var display := Node3D.new()
		add_child(display)
		display.position = pickup.at
		var color: Color = Rooms.ROOMS[pickup.room].accent
		Art.mesh(display, Vector3.UP * 0.21, Vector3(0.42, 0.42, 0.36), Color("#2b404d"))
		Art.mesh(display, Vector3.UP * 0.44, Vector3(0.35, 0.05, 0.29), color, true)
		Art.mesh(display, Vector3.UP * 0.52, Vector3(0.18, 0.12, 0.16), color.lerp(Color.WHITE, 0.25), true)
		marker(display, Vector3.UP * 0.92, Rooms.ITEMS[pickup.item].label, color)
		pickups[id] = display
	var socket := Rooms.RELAY + Vector3(0, 0, -0.49)
	Art.mesh(self, socket + Vector3.UP * 0.56, Vector3(0.48, 1.12, 0.34), Color("#2a3f4a"))
	Art.mesh(self, socket + Vector3(0, 0.72, 0.178), Vector3(0.38, 0.56, 0.02), Color("#496675"))
	Art.mesh(self, socket + Vector3(0, 0.68, 0.192), Vector3(0.16, 0.20, 0.02), Color("#17242b"))
	relay_light = Art.mesh(self, socket + Vector3.UP * 1.15, Vector3(0.34, 0.07, 0.20), WARNING, true)
	marker(self, socket + Vector3.UP * 1.46, "Fuse socket", Art.PALE)

func marker(parent: Node3D, at: Vector3, title: String, color: Color) -> void:
	var label := Label3D.new()
	label.text = title
	label.font_size = 42
	label.pixel_size = 0.0034
	label.outline_size = 10
	label.outline_modulate = Color("#081217")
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
		var tint := Art.TEAL if state.powered else WARNING
		if door_indicators.has(id):
			for ind: MeshInstance3D in door_indicators[id]:
				set_indicator(ind, tint)
		else:
			set_indicator(indicators[id], tint)
	for id: String in pickups:
		pickups[id].visible = not state.acquired.has(id)
	set_indicator(relay_light, Art.TEAL if state.powered else WARNING)
