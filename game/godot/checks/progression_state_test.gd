extends SceneTree

const MODEL := "res://progression_state.gd"
const SAVE := "res://progression_save.gd"
var failures := 0

func _initialize() -> void:
	call_deferred("run")

func expect(passed: bool, label: String) -> void:
	print(("PASS " if passed else "FAIL ") + label)
	failures += int(not passed)

func run() -> void:
	if not ResourceLoader.exists(MODEL) or not ResourceLoader.exists(SAVE):
		for label in ["room graph", "inventory limits", "puzzle prerequisites",
				"save round-trip and restart", "bad save handling", "death and reset"]:
			expect(false, label + " requires the progression model and save store")
		finish()
		return
	var model: Script = load(MODEL)
	var store: Script = load(SAVE)
	var mode := OS.get_cmdline_user_args()
	var state = model.new()
	print("PROG-001 state PID: ", OS.get_process_id())
	if mode.has("--read-restart"):
		expect(store.load_into(state) == OK, "fresh process loads committed save")
		expect_snapshot(state)
		finish()
		return

	expect(not state.enter("signal") and state.room == "intake", "non-neighbor transition rejected")
	expect(not state.enter("stores"), "closed door prevents entry")
	expect(state.open_door("stores_gate") and state.enter("stores"), "unlocked door opens and permits entry")
	expect(not state.open_door("signal_gate") and not state.enter("signal"), "unpowered signal gate stays locked")
	expect(not state.install_fuse(), "relay is unavailable in stores")
	expect(not state.take("unknown") and not state.take("intake_med"), "unknown and out-of-room pickup rejected")
	expect(state.take("charge_a") and state.take("charge_b") and state.inventory.ammo_pack == 2, "charge packs stack in one slot")
	expect(not state.take("charge_a") and not state.take("charge_c") and not state.acquired.has("charge_c"),
		"duplicate pickup and stack overflow leave state intact")
	expect(state.take("fuse_crate") and state.enter("intake") and state.doors.stores_gate,
		"return traversal retains door state and fuse")
	expect(not state.take("intake_med") and not state.acquired.has("intake_med"), "full inventory leaves pickup available")
	expect(not state.use_item("fuse") and not state.use_item("unknown"), "ordinary use cannot consume fuse or unknown item")
	expect(state.install_fuse() and not state.install_fuse() and not state.inventory.has("fuse"),
		"relay consumes fuse exactly once")
	expect(state.take("intake_med") and not state.use_item("medkit"), "medkit occupies freed slot and is retained at full health")
	expect(state.set_vitals(52, 3) and state.use_item("medkit") and state.health == 82, "medkit heals a damaged player")
	expect(state.use_item("ammo_pack") and state.ammo == 7 and state.inventory.ammo_pack == 1, "charge pack replenishes ammo")
	expect(not state.set_vitals(-1, 7) and not state.set_pose(Vector3(INF, 0, 0), NAN, 0),
		"invalid vitals and non-finite pose rejected")
	expect(state.enter("stores") and state.open_door("signal_gate") and state.enter("signal"),
		"powered gate permits signal room traversal")
	expect(state.activate_beacon() and not state.activate_beacon(), "beacon completes once in the signal room")
	expect(state.set_pose(Vector3(0.5, 0.01, -16), 0.25, -0.1), "signal room pose accepted")

	expect(store.load_into(model.new()) == ERR_FILE_NOT_FOUND, "missing save reported")
	expect(state.set_vitals(82, 6) and store.write(state) == OK, "initial save published")
	expect(state.set_vitals(82, 7) and store.write(state) == OK, "new checkpoint published")
	var directory := DirAccess.open("user://progression")
	expect(directory.get_files().size() == 2, "both commits remain visible as immutable revisions")
	write_fixture("user://progression/interrupted.tmp", "uncommitted")
	var fresh = model.new()
	expect(store.load_into(fresh) == OK, "fresh object loads save")
	expect_snapshot(fresh)
	var current: String = store.latest_path()
	var original: String = FileAccess.get_file_as_string(current)
	var stable: Dictionary = fresh.snapshot()
	write_fixture(current, "{invalid")
	expect(store.load_into(fresh) == ERR_FILE_CORRUPT and fresh.snapshot() == stable, "corrupt JSON leaves live state intact")
	var payload: Dictionary = JSON.parse_string(original)
	payload.version = 99
	write_fixture(current, JSON.stringify(payload))
	expect(store.load_into(fresh) == ERR_FILE_UNRECOGNIZED and fresh.snapshot() == stable, "incompatible version leaves live state intact")
	payload.version = 1
	payload.position[0] = 1.0e300
	write_fixture(current, JSON.stringify(payload))
	expect(store.load_into(fresh) == ERR_FILE_CORRUPT and fresh.snapshot() == stable, "extreme position rejected")
	payload = JSON.parse_string(original)
	payload.powered = false
	write_fixture(current, JSON.stringify(payload))
	expect(store.load_into(fresh) == ERR_FILE_CORRUPT and fresh.snapshot() == stable, "inconsistent puzzle and doors rejected")
	expect(store.write(state) == OK, "valid save restored for next process")

	expect(state.set_vitals(0, 7) and not state.enter("stores") and not state.use_item("ammo_pack")
		and store.write(state) == ERR_INVALID_DATA, "death blocks progression and preserves last live save")
	state.reset()
	expect(state.room == "intake" and state.health == 100 and state.ammo == 8 and state.inventory.is_empty()
		and state.acquired.is_empty() and not state.powered and not state.completed
		and not state.doors.stores_gate and not state.doors.signal_gate, "reset restores initial progression")
	finish()

func finish() -> void:
	print("PROG-001 state failures: ", failures)
	quit(int(failures > 0))

func write_fixture(path: String, contents: String) -> void:
	var file := FileAccess.open(path, FileAccess.WRITE)
	file.store_string(contents)
	file.close()

func expect_snapshot(state) -> void:
	expect(state.room == "signal" and state.position.is_equal_approx(Vector3(0.5, 0.01, -16))
		and is_equal_approx(state.yaw, 0.25) and is_equal_approx(state.pitch, -0.1), "room and full pose persist")
	expect(state.health == 82 and state.ammo == 7 and state.inventory == {"ammo_pack": 1}, "vitals and inventory persist")
	expect(state.doors.stores_gate and state.doors.signal_gate and state.powered and state.completed,
		"door and puzzle state persist")
	expect(state.acquired.size() == 4 and state.acquired.has("fuse_crate") and state.acquired.has("intake_med")
		and state.acquired.has("charge_a") and state.acquired.has("charge_b"), "acquisition ledger persists")
