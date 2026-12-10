extends Node
## Deterministic original PCM soundscape; no runtime downloads or external codecs.

const RATE := 22050
const DURATIONS := {
	"footstep": 0.14, "door": 0.62, "pickup": 0.22, "relay": 0.85,
	"beacon": 0.70, "shot": 0.20, "hurt": 0.28, "ambient": 4.0,
}
const SEEDS := {
	"footstep": 101, "door": 102, "pickup": 103, "relay": 104,
	"beacon": 105, "shot": 106, "hurt": 107, "ambient": 108,
}

var player: CharacterBody3D
var state
var streams: Dictionary = {}
var footstep_clock := 0.0
var footsteps_played := 0
var ambience: AudioStreamPlayer
var footstep_output: AudioStreamPlayer3D

func _ready() -> void:
	ambience = AudioStreamPlayer.new()
	ambience.stream = stream_for("ambient")
	ambience.volume_db = -25.0
	add_child(ambience)
	ambience.play()
	footstep_output = AudioStreamPlayer3D.new()
	footstep_output.unit_size = 2.4
	footstep_output.max_distance = 10.0
	footstep_output.volume_db = -17.0
	add_child(footstep_output)

func stream_for(kind: String) -> AudioStreamWAV:
	if streams.has(kind):
		return streams[kind]
	var duration: float = DURATIONS[kind]
	var frames := int(RATE * duration)
	var bytes := PackedByteArray()
	bytes.resize(frames * 2)
	var rng := RandomNumberGenerator.new()
	rng.seed = SEEDS[kind]
	for index in frames:
		var t := float(index) / RATE
		var noise := rng.randf_range(-1.0, 1.0)
		var sample := 0.0
		match kind:
			"footstep":
				sample = (noise * 0.32 * exp(-t * 36.0)
					+ sin(TAU * 82.0 * t) * 0.42 * exp(-t * 29.0))
			"door":
				sample = (sin(TAU * (82.0 * t + 46.0 * t * t)) * 0.22 + noise * 0.09) \
					* sin(PI * t / duration)
			"pickup":
				sample = sin(TAU * 660.0 * t) * 0.18 * exp(-t * 18.0) \
					+ sin(TAU * 990.0 * t) * 0.09 * exp(-t * 23.0)
			"relay":
				sample = (sin(TAU * 110.0 * t) * 0.18 + sin(TAU * 220.0 * t) * 0.07) \
					* sin(PI * t / duration)
			"beacon":
				sample = (sin(TAU * 330.0 * t) * 0.10 + sin(TAU * 495.0 * t) * 0.08) \
					* sin(PI * t / duration)
			"shot":
				sample = noise * 0.64 * exp(-t * 42.0) + sin(TAU * 72.0 * t) * 0.38 * exp(-t * 28.0)
			"hurt":
				sample = noise * 0.24 * exp(-t * 20.0) + sin(TAU * 58.0 * t) * 0.32 * exp(-t * 16.0)
			"ambient":
				sample = sin(TAU * 43.0 * t) * 0.055 + sin(TAU * 57.0 * t) * 0.035
		bytes.encode_s16(index * 2, int(clampf(sample, -1.0, 1.0) * 32767.0))
	var stream := AudioStreamWAV.new()
	stream.format = AudioStreamWAV.FORMAT_16_BITS
	stream.mix_rate = RATE
	stream.data = bytes
	if kind == "ambient":
		stream.loop_mode = AudioStreamWAV.LOOP_FORWARD
		stream.loop_begin = 0
		stream.loop_end = frames
	streams[kind] = stream
	return stream

func play_at(kind: String, at: Vector3, volume_db: float = -14.0) -> void:
	var output := AudioStreamPlayer3D.new()
	output.stream = stream_for(kind)
	output.unit_size = 2.5
	output.max_distance = 13.0
	output.volume_db = volume_db
	add_child(output)
	output.global_position = at + Vector3.UP * 0.65
	output.finished.connect(output.queue_free)
	output.play()

func play_player(kind: String, volume_db: float = -15.0) -> void:
	if is_instance_valid(player):
		play_at(kind, player.global_position, volume_db)

func shutdown() -> void:
	set_physics_process(false)
	for output in get_children():
		if output is AudioStreamPlayer or output is AudioStreamPlayer3D:
			output.stop()

func _exit_tree() -> void:
	shutdown()

func _physics_process(delta: float) -> void:
	if not is_instance_valid(player) or not player.active or player.health <= 0:
		footstep_clock = 0.0
		return
	if state != null:
		ambience.volume_db = -28.0 if state.room == "safe" else -25.0
	var horizontal := Vector2(player.velocity.x, player.velocity.z).length()
	if not player.is_on_floor() or horizontal < 0.4:
		footstep_clock = minf(footstep_clock, 0.08)
		return
	footstep_clock -= delta
	if footstep_clock > 0.0:
		return
	footstep_clock = 0.34 if horizontal > 4.0 else 0.50
	footstep_output.global_position = player.global_position + Vector3.UP * 0.08
	footstep_output.stream = stream_for("footstep")
	footstep_output.pitch_scale = 0.96 if footsteps_played % 2 == 0 else 1.04
	footstep_output.play()
	footsteps_played += 1
