extends Node3D

const Art = preload("res://placeholder.gd")
const Layout = preload("res://progression_layout.gd")
const DARK := Color("#182831")
const WALL := Color("#4a616c")
const FLOOR := Color("#31424a")
const WARNING := Color("#ff7351")

var panels := {}
var indicators := {}
var pickups := {}
var relay_light: MeshInstance3D
var beacon_light: MeshInstance3D

func _ready() -> void:
	var world := WorldEnvironment.new()
	world.environment = Environment.new()
	world.environment.background_mode = Environment.BG_COLOR
	world.environment.background_color = DARK
	world.environment.ambient_light_source = Environment.AMBIENT_SOURCE_COLOR
	world.environment.ambient_light_color = Color("#d4e8f2")
	world.environment.ambient_light_energy = 0.85
	add_child(world)
	for id: String in Layout.ROOMS:
		build_room(Layout.ROOMS[id])
	for id: String in Layout.DOORS:
		build_door(id, Layout.DOORS[id])
	for z in [4.0, -20.0]:
		Art.block(self, Vector3(0, 1.6, z), Vector3(8, 3.2, 0.18), WALL)
	for id: String in Layout.PICKUPS:
		build_pickup(id, Layout.PICKUPS[id])
	relay_light = station(Layout.RELAY, "RELAY  /  FUSE SOCKET", Layout.ROOMS.intake.accent, false)
	beacon_light = station(Layout.BEACON, "SIGNAL BEACON", Layout.ROOMS.signal.accent, true)
	for index in 13:
		Art.mesh(self, Vector3((index - 6) * 0.56, 0.009, Layout.HAZARD_Z),
			Vector3(0.3, 0.018, 0.95), WARNING, true)
	Art.sign_label(self, Vector3(2.42, 1.42, Layout.HAZARD_Z + 0.65), "LIVE FLOOR", 42, WARNING)

func build_room(room: Dictionary) -> void:
	var z: float = (room.near + room.far) / 2.0
	var length: float = room.near - room.far
	var accent: Color = room.accent
	Art.block(self, Vector3(0, -0.15, z), Vector3(8, 0.3, length), FLOOR)
	Art.block(self, Vector3(0, 3.27, z), Vector3(8, 0.2, length), DARK)
	for side in [-1, 1]:
		Art.block(self, Vector3(side * 4, 1.6, z), Vector3(0.18, 3.2, length), WALL)
		Art.mesh(self, Vector3(side * 3.88, 0.38, z), Vector3(0.045, 0.055, length - 0.2), accent, true)
		Art.mesh(self, Vector3(side * 2.7, 3.09, z), Vector3(0.27, 0.14, length), DARK)
		for offset in [-2.75, 0.0, 2.75]:
			Art.mesh(self, Vector3(side * 3.83, 1.78, z + offset), Vector3(0.14, 2.64, 0.24), DARK)
			Art.mesh(self, Vector3(side * 3.73, 1.93, z + offset), Vector3(0.06, 0.68, 0.11), accent, true)
	for offset in [-2.0, 2.0]:
		Art.mesh(self, Vector3(0, 3.13, z + offset), Vector3(2.7, 0.10, 0.16), accent, true)
		Art.lamp(self, Vector3(0, 2.86, z + offset), accent.lerp(Color.WHITE, 0.6), 6.6, 1.5)
	for offset in [-3.0, -1.0, 1.0, 3.0]:
		for side in [-1, 1]:
			Art.mesh(self, Vector3(side * 2.95, 0.005, z + offset), Vector3(0.11, 0.01, 0.68), accent)

func build_door(id: String, door: Dictionary) -> void:
	var z: float = door.z
	for side in [-1, 1]:
		Art.block(self, Vector3(side * 2.60, 1.6, z), Vector3(2.80, 3.2, 0.22), WALL)
		Art.mesh(self, Vector3(side * 1.24, 1.14, z), Vector3(0.14, 2.28, 0.48), DARK)
	Art.block(self, Vector3(0, 2.77, z), Vector3(2.4, 0.86, 0.22), DARK)
	Art.sign_label(self, Vector3(0, 2.65, z + 0.15), door.label.to_upper(), 56)
	var panel := Art.block(self, Vector3(0, 1.16, z), Vector3(2.38, 2.32, 0.24), DARK)
	for height in [0.58, 0.92, 1.26, 1.60]:
		Art.mesh(panel, Vector3(0, height - 1.16, 0.13), Vector3(2.14, 0.035, 0.015), WALL)
	panels[id] = panel
	indicators[id] = Art.mesh(self, Vector3(0, 2.35, z + 0.22), Vector3(1.16, 0.07, 0.16), WARNING, true)

func build_pickup(id: String, pickup: Dictionary) -> void:
	var display := Node3D.new()
	add_child(display)
	display.position = pickup.at
	var tint: Color = Layout.ROOMS[pickup.room].accent
	Art.mesh(display, Vector3.UP * 0.23, Vector3(0.66, 0.46, 0.6), DARK)
	Art.mesh(display, Vector3.UP * 0.50, Vector3(0.58, 0.08, 0.48), tint, true)
	Art.sign_label(display, Vector3(0, 0.76, 0.1), Layout.ITEMS[pickup.item].label.to_upper(), 34, tint)
	pickups[id] = display

func station(at: Vector3, title: String, accent: Color, is_beacon: bool) -> MeshInstance3D:
	var model := Node3D.new()
	add_child(model)
	model.position = at
	var offset := -0.58
	Art.mesh(model, Vector3(0, 0.74, offset), Vector3(1.5, 1.48, 0.42), DARK)
	Art.mesh(model, Vector3(0, 1.20, offset + 0.23), Vector3(1.35, 0.32, 0.055), WALL)
	Art.sign_label(model, Vector3(0, 1.66, offset + 0.25), title, 40, accent)
	if is_beacon:
		Art.mesh(model, Vector3(0, 2.04, offset), Vector3(0.09, 1.2, 0.09), accent, true)
	return Art.mesh(model, Vector3(0, 1.20, offset + 0.27), Vector3(0.95, 0.10, 0.03), WARNING, true)

func sync(state) -> void:
	for id: String in panels:
		var panel: StaticBody3D = panels[id]
		var opened: bool = state.doors[id]
		panel.visible = not opened
		panel.collision_layer = 0 if opened else 1
		for child in panel.get_children():
			if child is CollisionShape3D:
				child.disabled = opened
		var ready: bool = opened or id == "signal_gate" and state.powered
		set_indicator(indicators[id], Art.TEAL if ready else WARNING)
	for id: String in pickups:
		pickups[id].visible = not state.acquired.has(id)
	set_indicator(relay_light, Art.TEAL if state.powered else WARNING)
	set_indicator(beacon_light, Art.TEAL if state.completed else Layout.ROOMS.signal.accent)

func set_indicator(mesh: MeshInstance3D, tint: Color) -> void:
	var material: StandardMaterial3D = mesh.material_override
	material.albedo_color = tint
	material.emission = tint
