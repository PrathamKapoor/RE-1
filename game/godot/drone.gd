extends CharacterBody3D

const Art = preload("res://placeholder.gd")
var player: CharacterBody3D
var health := 60
var cooldown := 0.0
var visual := Node3D.new()

func _ready() -> void:
	collision_layer = 4
	collision_mask = 3
	floor_snap_length = 0.25
	Art.box_shape(self, Vector3.UP * 0.88, Vector3(0.82, 1.10, 0.62))
	add_child(visual)
	Art.mesh(visual, Vector3.UP * 0.82, Vector3(0.78, 0.61, 0.61), Art.RUST)
	Art.mesh(visual, Vector3.UP * 1.23, Vector3(0.44, 0.23, 0.36), Art.INK)
	Art.mesh(visual, Vector3(0, 1.01, 0.315), Vector3(0.54, 0.095, 0.045), Art.AMBER, true)
	for side in [-1, 1]:
		Art.mesh(visual, Vector3(side * 0.46, 0.76, 0), Vector3(0.15, 0.21, 0.46), Art.WALL)

func damage(amount: int) -> void:
	health = maxi(0, health - amount)
	if health == 0:
		collision_layer = 0
		visual.position.y = -0.48
		visual.rotation.z = 0.50

func _physics_process(delta: float) -> void:
	if health == 0 or not is_instance_valid(player) or player.health == 0:
		return
	cooldown = maxf(0.0, cooldown - delta)
	var offset := player.position - position
	var flat := Vector3(offset.x, 0, offset.z)
	var distance := flat.length()
	var horizontal := Vector3.ZERO
	if distance < 6.4 and absf(offset.y) < 0.6:
		var query := PhysicsRayQueryParameters3D.create(global_position + Vector3.UP * 1.05,
			player.global_position + Vector3.UP * 1.05, 3, [get_rid()])
		var hit := get_world_3d().direct_space_state.intersect_ray(query)
		if hit.get("collider") == player:
			visual.rotation.y = atan2(flat.x, flat.z)
			if distance > 2.25:
				horizontal = flat.normalized() * 1.50
			elif cooldown <= 0.0:
				player.damage(14)
				cooldown = 0.68
	velocity.x = horizontal.x
	velocity.z = horizontal.z
	velocity.y -= 18.0 * delta
	move_and_slide()
