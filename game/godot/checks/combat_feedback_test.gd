extends Node

# Focused deterministic regressions for COMBAT-001. Runs before the native
# acceptance route so combat state is verified in isolation.

const Art = preload("res://placeholder.gd")

var failures: Array[String] = []
var annex

func expect(condition: bool, description: String) -> void:
	if not condition:
		failures.append(description)
	print(("PASS " if condition else "FAIL ") + description)

func ticks(count: int) -> void:
	for tick in count:
		await get_tree().physics_frame

func probe(node, property: String, fallback):
	var value = node.get(property)
	return fallback if value == null else value

func place(where: Vector3) -> void:
	annex.player.global_position = where
	annex.player.velocity = Vector3.ZERO
	await ticks(3)

func fresh() -> void:
	annex.reset_level()
	await ticks(3)

func run() -> void:
	annex = get_parent()

	# Pursuit stays within the encounter's bounded area.
	await fresh()
	var p = annex.player
	var drone = annex.level.drone
	var start: Vector3 = drone.global_position
	await place(Vector3(0, 1.08, -15.6))
	await ticks(24)
	expect(drone.global_position.distance_to(start) > 0.15, "drone pursues a visible target")
	expect(absf(drone.global_position.x) < 5.0 and drone.global_position.z < -13.5,
		"pursuit remains inside the bounded encounter area")
	await place(Vector3(0, 0, -2.0))
	var parked: Vector3 = drone.global_position
	await ticks(60)
	expect(drone.global_position.distance_to(parked) < 1.2, "drone does not chase an out-of-bounds target")
	expect(drone.global_position.z < -13.5, "drone never leaves the upper room")

	# An acquired target that steps just outside the boundary disengages immediately.
	await fresh()
	p = annex.player
	drone = annex.level.drone
	await place(Vector3(0, 1.08, -15.6))
	await ticks(24)
	await place(Vector3(0, 1.08, -13.75))
	await ticks(150)
	expect(p.health == 100, "drone never strikes a target outside encounter bounds")
	expect(probe(drone, "state", "") == "patrol", "leaving bounds cancels chase, windup and search")

	# Search expires even if the last visible waypoint is physically unreachable.
	await fresh()
	p = annex.player
	drone = annex.level.drone
	drone.global_position = Vector3(-3.55, 0.75, -19.4)
	await place(Vector3(-3.55, 1.08, -20.95))
	await ticks(4)
	await place(Vector3(-3.55, 1.08, -15.6))
	await ticks(15)
	await ticks(360)
	expect(probe(drone, "state", "") == "patrol", "unreachable search waypoint returns to patrol after timeout")
	expect(float(probe(drone, "search_time", 0.0)) >= 0.0, "search timer never becomes negative")

	# A lethal strike and stagger do not leave stale feedback or movement active.
	await fresh()
	p = annex.player
	drone = annex.level.drone
	await place(Vector3(0, 1.08, -17.6))
	await ticks(5)
	p.health = 14
	await ticks(180)
	expect(p.health == 0 and not drone.alert_ring.visible, "dead operator clears the drone attack warning")
	await fresh()
	p = annex.player
	drone = annex.level.drone
	await place(Vector3(0, 1.08, -15.6))
	await ticks(12)
	drone.damage(30)
	var stagger_position: Vector3 = drone.global_position
	await ticks(3)
	expect(float(probe(drone, "stagger", 0.0)) > 0.0
		and Vector2(drone.global_position.x - stagger_position.x,
			drone.global_position.z - stagger_position.z).length() < 0.05,
		"stagger interrupts horizontal pursuit")

	# Damage direction is yaw-relative, not corrupted by camera pitch.
	await fresh()
	p = annex.player
	drone = annex.level.drone
	await place(Vector3(0, 1.08, -17.6))
	await ticks(5)
	drone.global_position = p.global_position + Vector3(-0.061, -0.330, -1.247)
	p.pitch = 0.0
	var front: String = drone.feedback.direction()
	p.pitch = 1.25
	await ticks(2)
	expect(front == "FRONT" and drone.feedback.direction() == front,
		"front strike remains FRONT while looking up")

	# Solid walls block damage and movement; clearing them restores the attack.
	await fresh()
	p = annex.player
	drone = annex.level.drone
	var wall := Art.block(annex.level, Vector3(0, 2.2, -17.2), Vector3(11.0, 3.0, 0.24), Art.WALL)
	await place(Vector3(0, 1.08, -15.6))
	await ticks(120)
	expect(p.health == 100, "solid occlusion prevents damage through a wall")
	expect(drone.global_position.z < -17.3, "occluded drone is stopped by the wall")
	wall.queue_free()
	await ticks(3)
	await ticks(110)
	expect(p.health < 100, "clearing occlusion restores justified damage")

	# Telegraph precedes damage and cadence prevents an immediate second hit.
	await fresh()
	p = annex.player
	drone = annex.level.drone
	await place(Vector3(0, 1.08, -17.6))
	await ticks(2)
	expect(probe(drone, "state", "") == "windup" or float(probe(drone, "telegraph", 0.0)) > 0.0,
		"attack begins with a telegraph")
	var wound: int = p.health
	await ticks(10)
	expect(p.health == wound, "telegraph delays damage until the strike")
	await ticks(18)
	expect(p.health < wound, "damage lands after the windup completes")
	var struck: int = p.health
	await ticks(4)
	expect(p.health == struck, "cooldown prevents an immediate repeated hit")

	# Enemy damage, kill feedback, and a disabled drone that no longer acts.
	await fresh()
	p = annex.player
	drone = annex.level.drone
	expect(int(probe(drone, "health", 0)) == 60 and not bool(probe(drone, "dead", false)),
		"drone starts healthy")
	var feedback = drone.get_node_or_null("CombatFeedback")
	expect(feedback != null, "combat feedback HUD is attached to the encounter")
	drone.damage(30)
	expect(int(probe(drone, "health", 0)) == 30 and not bool(probe(drone, "dead", false)),
		"first hit wounds without disabling")
	if feedback != null:
		expect(float(probe(feedback, "marker_time", 0.0)) > 0.0 and not bool(probe(feedback, "marker_kill", false)),
			"hit produces a normal confirmation marker")
	drone.damage(30)
	expect(int(probe(drone, "health", 0)) == 0 and bool(probe(drone, "dead", false)),
		"second hit disables the drone")
	if feedback != null:
		expect(bool(probe(feedback, "marker_kill", false)), "kill produces a distinct confirmation marker")
	var frozen: Vector3 = drone.global_position
	await ticks(30)
	expect(drone.global_position.distance_to(frozen) < 0.01, "disabled drone stops moving")
	drone.damage(30)
	expect(int(probe(drone, "health", 0)) == 0, "disabled drone ignores further damage")

	# Reset restores both the encounter and its feedback.
	await fresh()
	p = annex.player
	drone = annex.level.drone
	expect(p.health == 100 and p.ammo == 8, "reset restores player vitals")
	expect(int(probe(drone, "health", 0)) == 60 and not bool(probe(drone, "dead", false)),
		"reset restores a healthy drone")
	feedback = drone.get_node_or_null("CombatFeedback")
	expect(feedback != null and float(probe(feedback, "marker_time", 0.0)) == 0.0,
		"reset clears feedback state")

	print("Combat feedback failures: ", failures.size())
	if not failures.is_empty():
		get_tree().quit(1)
