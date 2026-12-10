extends "res://progression_world.gd"

const MansionLayout = preload("res://mansion_layout.gd")
const MansionArt = preload("res://placeholder.gd")

func _ready() -> void:
	var world := WorldEnvironment.new()
	world.environment = Environment.new()
	world.environment.background_mode = Environment.BG_COLOR
	world.environment.background_color = Color("#0c1117")
	world.environment.ambient_light_source = Environment.AMBIENT_SOURCE_COLOR
	world.environment.ambient_light_color = Color("#8795a6")
	world.environment.ambient_light_energy = 0.20
	add_child(world)
	for id: String in MansionLayout.ROOMS:
		build_mansion_room(id)
	for id: String in MansionLayout.DOORS:
		build_mansion_door(id, MansionLayout.DOORS[id])
		build_connector(id, MansionLayout.DOORS[id])
	for id: String in MansionLayout.PICKUPS:
		build_pickup(id, MansionLayout.PICKUPS[id])
	relay_light = station(MansionLayout.RELAY, "ENTRANCE RELAY", MansionLayout.ROOMS.entrance.accent, false)
	beacon_light = station(MansionLayout.BEACON, "SAFE ROOM", MansionLayout.ROOMS.safe.accent, true)
	build_stairs()
	build_study_steps()
	build_dining_props()
	build_storage_props()
	build_library_props()
	build_safe_props()
	build_story_details()

func build_mansion_room(id: String) -> void:
	var room: Dictionary = MansionLayout.ROOMS[id]
	var rect: Rect2 = room.rect
	var center := rect.get_center()
	var floor_y: float = room.floor
	var tint: Color = room.accent
	var floor_color := tint.darkened(0.58)
	var wall_color := tint.darkened(0.48)
	var light_energy := 0.58
	match id:
		"entrance": light_energy = 0.82
		"dining": light_energy = 0.72
		"west_hall": light_energy = 0.46
		"storage": light_energy = 0.44
		"library": light_energy = 0.62
		"safe": light_energy = 0.76
	MansionArt.block(self, Vector3(center.x, floor_y - 0.15, center.y), Vector3(rect.size.x, 0.30, rect.size.y), floor_color)
	MansionArt.block(self, Vector3(center.x, floor_y + 3.25, center.y), Vector3(rect.size.x, 0.16, rect.size.y), wall_color.darkened(0.45))
	for side in [-1, 1]:
		build_wall(id, "x", rect.position.x if side < 0 else rect.end.x, rect.position.y, rect.end.y, wall_color)
		build_wall(id, "z", rect.position.y if side < 0 else rect.end.y, rect.position.x, rect.end.x, wall_color)
	for index in 2:
		var offset := Vector3(center.x + (index * 2 - 1) * 1.2, floor_y + 2.75, center.y)
		var lamp_tint := tint.lerp(Color.WHITE, 0.48)
		MansionArt.mesh(self, offset, Vector3(0.32, 0.07, 0.32), lamp_tint, true)
		MansionArt.lamp(self, offset, lamp_tint, 4.8, light_energy)

func build_wall(room_id: String, axis: String, fixed: float, start: float, end: float, tint: Color) -> void:
	var openings: Array = []
	for id: String in MansionLayout.DOORS:
		var door: Dictionary = MansionLayout.DOORS[id]
		var portal: Vector3 = door.get("portal_at", door.at)
		var plane: float = portal.x if door.axis == "x" else portal.z
		var lateral: float = portal.z if door.axis == "x" else portal.x
		if door.axis == axis and room_id in door.rooms and absf(fixed - plane) < 1.01:
			openings.append([lateral, door.get("lintel_y", portal.y)])
	openings.sort()
	var cursor := start
	for opening in openings:
		var lateral: float = opening[0]
		add_wall_segment(axis, fixed, cursor, lateral - 0.76, tint)
		add_lintel(axis, fixed, lateral, tint, opening[1])
		cursor = lateral + 0.76
	add_wall_segment(axis, fixed, cursor, end, tint)

func add_wall_segment(axis: String, fixed: float, start: float, end: float, tint: Color) -> void:
	if end - start < 0.05:
		return
	var size := Vector3(0.18, 3.2, end - start) if axis == "x" else Vector3(end - start, 3.2, 0.18)
	var at := Vector3(fixed, 1.6, (start + end) * 0.5) if axis == "x" else Vector3((start + end) * 0.5, 1.6, fixed)
	MansionArt.block(self, at, size, tint)
	MansionArt.mesh(self, at + Vector3.UP * 0.32, size * Vector3(1.03, 0.018, 1.003), tint.lightened(0.18))

func add_lintel(axis: String, fixed: float, lateral: float, tint: Color, floor_y := 0.0) -> void:
	var size := Vector3(0.20, 0.94, 1.52) if axis == "x" else Vector3(1.52, 0.94, 0.20)
	var at := Vector3(fixed, floor_y + 2.66, lateral) if axis == "x" else Vector3(lateral, floor_y + 2.66, fixed)
	MansionArt.block(self, at, size, tint.darkened(0.20))

func build_connector(id: String, door: Dictionary) -> void:
	if id in ["landing_stairs", "study_arch"]:
		return
	var first: Rect2 = MansionLayout.ROOMS[door.rooms[0]].rect
	var second: Rect2 = MansionLayout.ROOMS[door.rooms[1]].rect
	if door.axis == "x":
		var left := minf(maxf(first.position.x, second.position.x), minf(first.end.x, second.end.x))
		var right := maxf(maxf(first.position.x, second.position.x), minf(first.end.x, second.end.x))
		var span := right - left
		if span <= 0.0:
			return
		var center := (left + right) * 0.5
		MansionArt.block(self, Vector3(center, door.at.y - 0.15, door.at.z), Vector3(span, 0.30, 1.8), Color("#34383c"))
		for side in [-1, 1]:
			MansionArt.block(self, Vector3(center, door.at.y + 1.45, door.at.z + side * 0.92), Vector3(span, 2.9, 0.14), Color("#34383c"))
	else:
		var near := maxf(first.position.y, second.position.y)
		var far := minf(first.end.y, second.end.y)
		var span := near - far
		if span <= 0.0:
			return
		var center := (near + far) * 0.5
		MansionArt.block(self, Vector3(door.at.x, door.at.y - 0.15, center), Vector3(1.8, 0.30, span), Color("#34383c"))
		for side in [-1, 1]:
			MansionArt.block(self, Vector3(door.at.x + side * 0.92, door.at.y + 1.45, center), Vector3(0.14, 2.9, span), Color("#34383c"))

func build_mansion_door(id: String, door: Dictionary) -> void:
	var at: Vector3 = door.at
	var panel := StaticBody3D.new()
	panel.name = id
	panel.position = at + Vector3.UP * 1.05
	var shape := CollisionShape3D.new()
	var box := BoxShape3D.new()
	box.size = door.size
	shape.shape = box
	panel.add_child(shape)
	var visual := MeshInstance3D.new()
	var mesh := BoxMesh.new()
	mesh.size = door.size * Vector3(0.82, 0.97, 0.82)
	visual.mesh = mesh
	visual.material_override = MansionArt.material(Color("#302c29"))
	panel.add_child(visual)
	add_child(panel)
	panels[id] = panel
	indicators[id] = MansionArt.mesh(self, at + Vector3.UP * 2.30, Vector3(0.72, 0.055, 0.12), MansionArt.AMBER, true)
	MansionArt.sign_label(self, at + Vector3.UP * 2.05, door.label.to_upper(), 32)

func build_pickup(id: String, pickup: Dictionary) -> void:
	var display := Node3D.new()
	add_child(display)
	display.position = pickup.at
	var tint: Color = MansionLayout.ROOMS[pickup.room].accent
	MansionArt.mesh(display, Vector3.UP * 0.23, Vector3(0.66, 0.46, 0.6), Color("#20272c"))
	MansionArt.mesh(display, Vector3.UP * 0.50, Vector3(0.58, 0.08, 0.48), tint, true)
	MansionArt.sign_label(display, Vector3(0, 0.76, 0.1), MansionLayout.ITEMS[pickup.item].label.to_upper(), 30, tint)
	pickups[id] = display

func build_stairs() -> void:
	for index in 6:
		var height := (index + 1) * 0.18
		MansionArt.block(self, Vector3(0, height * 0.5, -3.5 - index), Vector3(1.8, height, 1.0), Color("#4c4a48"))
	for side in [-1, 1]:
		MansionArt.block(self, Vector3(side * 1.02, 1.25, -6.5), Vector3(0.12, 2.5, 7.0), Color("#292d33"))
		MansionArt.mesh(self, Vector3(side * 0.96, 1.68, -6.5), Vector3(0.08, 0.08, 6.6), MansionArt.AMBER, true)

func build_study_steps() -> void:
	for index in 6:
		var height := (index + 1) * 0.18
		MansionArt.block(self, Vector3(-4.65 + index * 0.30, height * 0.5, -13.5), Vector3(0.30, height, 1.45), Color("#47413d"))

func build_dining_props() -> void:
	MansionArt.block(self, Vector3(-7, 0.72, 0.2), Vector3(3.4, 0.18, 1.25), Color("#3d2b21"))
	for x in [-8.3, -5.7]:
		for z in [-0.25, 0.65]:
			MansionArt.block(self, Vector3(x, 0.35, z), Vector3(0.16, 0.7, 0.16), Color("#2b211b"))
	for index in 4:
		for side in [-1, 1]:
			MansionArt.block(self, Vector3(-8.25 + index * 0.85, 0.43, side * 1.12), Vector3(0.52, 0.86, 0.52), Color("#314035"))
	MansionArt.mesh(self, Vector3(-7, 2.15, 0.2), Vector3(0.42, 0.20, 0.42), MansionArt.AMBER, true)

func build_storage_props() -> void:
	for index in 5:
		var at := Vector3(-16.0 + (index % 2) * 1.1, 0.38 + (index / 2) * 0.48, -8.0 + (index % 3) * 0.7)
		MansionArt.block(self, at, Vector3(0.85, 0.76, 0.72), Color("#514638"))
	for z in [-8.2, -6.0]:
		MansionArt.block(self, Vector3(-12.0, 1.05, z), Vector3(0.48, 2.1, 0.9), Color("#30383d"))

func build_library_props() -> void:
	for x in [-9.0, -7.0, -5.0]:
		MansionArt.block(self, Vector3(x, 1.25, -15.55), Vector3(1.55, 2.5, 0.42), Color("#322924"))
		for shelf in 4:
			for book in 5:
				var tint := Color("#536b78") if (book + shelf) % 2 == 0 else Color("#76544b")
				MansionArt.mesh(self, Vector3(x - 0.56 + book * 0.24, 0.38 + shelf * 0.48, -15.28), Vector3(0.16, 0.34, 0.18), tint)
	MansionArt.block(self, Vector3(-8.2, 0.55, -13.2), Vector3(2.2, 0.16, 0.95), Color("#3b2b24"))
	MansionArt.block(self, Vector3(-8.2, 0.27, -13.2), Vector3(0.24, 0.54, 0.24), Color("#2a211c"))

func build_safe_props() -> void:
	MansionArt.block(self, Vector3(8.2, 1.38, -14.8), Vector3(2.3, 0.58, 1.35), Color("#3c4b3f"))
	MansionArt.mesh(self, Vector3(8.2, 1.72, -14.8), Vector3(2.15, 0.14, 1.20), Color("#83917b"))
	MansionArt.block(self, Vector3(5.0, 1.52, -15.2), Vector3(0.8, 0.88, 0.65), Color("#38312a"))
	MansionArt.lamp(self, Vector3(5.0, 2.15, -15.2), Color("#e4bd7c"), 3.5, 0.62)

func build_story_details() -> void:
	MansionArt.mesh(self, Vector3(0, 0.010, 0.8), Vector3(2.45, 0.018, 3.25), Color("#8b7254"))
	MansionArt.mesh(self, Vector3(0, 0.021, 0.8), Vector3(2.30, 0.018, 3.10), Color("#4b2529"))
	for z in [-1.5, 1.5]:
		MansionArt.mesh(self, Vector3(-9.89, 1.62, z), Vector3(0.055, 0.92, 0.72), Color("#574538"))
		MansionArt.mesh(self, Vector3(-9.85, 1.62, z), Vector3(0.025, 0.72, 0.54), Color("#273a3b"))
	MansionArt.mesh(self, Vector3(-6.6, 0.015, -13.6), Vector3(1.65, 0.025, 2.2), Color("#3d2b31"))
	MansionArt.sign_label(self, Vector3(-8.2, 1.55, -12.98), "STAFF LOG  /  WEST WING SEALED", 28, Color("#b99a7b"))
	MansionArt.sign_label(self, Vector3(-8.2, 1.10, -12.98), "THE STUDY EMBLEM IS MISSING", 22, Color("#8e7c70"))
	for x in [-1.6, 0.0, 1.6]:
		MansionArt.mesh(self, Vector3(x, 1.65, 2.88), Vector3(0.78, 0.92, 0.06), Color("#59483a"))
