extends Node3D

const Art = preload("res://placeholder.gd")
var repair := false
var used := false

func _ready() -> void:
	var tint := Art.TEAL if repair else Art.AMBER
	Art.mesh(self, Vector3.UP * 0.17, Vector3(0.40, 0.30, 0.35), Art.INK)
	Art.mesh(self, Vector3.UP * 0.32, Vector3(0.36, 0.06, 0.30), tint, true)
	Art.sign_label(self, Vector3(0, 0.18, 0.18), "+" if repair else "CHG", 17)

func interact(player: CharacterBody3D) -> String:
	if used:
		return ""
	if repair and player.health == 100:
		return "Health full"
	used = true
	hide()
	if repair:
		player.health = mini(100, player.health + 40)
		return "Repair kit used"
	player.ammo += 5
	return "Charge pack collected"
