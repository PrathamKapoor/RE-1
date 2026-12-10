extends SceneTree

const MansionAudio = preload("res://mansion_audio.gd")
var checks := {}

func _initialize() -> void:
	call_deferred("run")

func expect(condition: bool, label: String) -> void:
	checks[label] = condition
	print("PASS: " if condition else "FAIL: ", label)

func run() -> void:
	var mansion: Node3D = load("res://mansion.tscn").instantiate()
	root.add_child(mansion)
	var audio := MansionAudio.new()
	audio.player = mansion.player
	audio.state = mansion.state
	mansion.add_child(audio)
	await frames(8)
	expect(audio.ambience.playing and audio.ambience.stream.loop_mode == AudioStreamWAV.LOOP_FORWARD,
		"ambient PCM loops during play")
	for kind in ["footstep", "door", "pickup", "relay", "beacon", "shot", "hurt"]:
		var stream: AudioStreamWAV = audio.stream_for(kind)
		expect(stream != null and stream.get_length() > 0.1 and stream.data.size() > 1000,
			kind + " generates valid PCM")
	Input.action_press("forward")
	await frames(40)
	Input.action_release("forward")
	expect(audio.footsteps_played > 0, "actual walking triggers footsteps")
	audio.play_at("door", mansion.player.position)
	expect(audio.get_child_count() >= 3, "spatial one-shot is attached to the soundscape")
	var failures := checks.values().count(false)
	print("MANSION-AUDIO failures: ", failures)
	mansion.queue_free()
	quit(1 if failures else 0)

func frames(count: int) -> void:
	for index in count:
		await physics_frame
