extends RefCounted

# Original procedural placeholder art. Collision and replacement meshes are separate nodes.
const INK := Color("#14272d")
const WALL := Color("#43565a")
const DECK := Color("#293b40")
const TEAL := Color("#36d0ba")
const AMBER := Color("#ffb650")
const PALE := Color("#c6fff3")
const RUST := Color("#a54c34")

static func material(tint: Color, glow: bool = false) -> StandardMaterial3D:
	var result := StandardMaterial3D.new()
	result.albedo_color = tint
	result.roughness = 0.82
	if glow:
		result.emission_enabled = true
		result.emission = tint
		result.emission_energy_multiplier = 0.65
	return result

static func mesh(parent: Node3D, at: Vector3, size: Vector3, tint: Color, glow: bool = false) -> MeshInstance3D:
	var model := MeshInstance3D.new()
	var primitive := BoxMesh.new()
	primitive.size = size
	model.mesh = primitive
	model.material_override = material(tint, glow)
	parent.add_child(model)
	model.position = at
	return model

static func box_shape(parent: CollisionObject3D, at: Vector3, size: Vector3) -> CollisionShape3D:
	var collider := CollisionShape3D.new()
	var shape := BoxShape3D.new()
	shape.size = size
	collider.shape = shape
	parent.add_child(collider)
	collider.position = at
	return collider

static func block(parent: Node3D, at: Vector3, size: Vector3, tint: Color) -> StaticBody3D:
	var body := StaticBody3D.new()
	parent.add_child(body)
	body.position = at
	box_shape(body, Vector3.ZERO, size)
	mesh(body, Vector3.ZERO, size, tint)
	return body

static func sign_label(parent: Node3D, at: Vector3, title: String, size: int, tint: Color = PALE) -> void:
	var sign := Label3D.new()
	sign.text = title
	sign.font_size = size
	sign.pixel_size = 0.004
	sign.outline_size = 0
	sign.modulate = tint
	sign.shaded = false
	parent.add_child(sign)
	sign.position = at

static func lamp(parent: Node3D, at: Vector3, tint: Color, reach: float, energy: float) -> void:
	var light := OmniLight3D.new()
	light.light_color = tint
	light.light_energy = energy
	light.omni_range = reach
	light.omni_attenuation = 0.85
	parent.add_child(light)
	light.position = at
