extends RefCounted

const State = preload("res://progression_state.gd")
const DIRECTORY := "user://progression"
const MAX_BYTES := 16384
const REVISION_LENGTH := 58

static func write(state: State) -> Error:
	var data := state.snapshot()
	if not State.new(state.layout).restore(data):
		return ERR_INVALID_DATA
	var directory := ProjectSettings.globalize_path(save_directory(state))
	if DirAccess.open("user://").is_link(state.layout.SAVE_DIRECTORY):
		return ERR_UNAUTHORIZED
	var error := DirAccess.make_dir_recursive_absolute(directory)
	if error != OK:
		return error
	var latest := latest_path(state).get_file()
	var previous := latest.substr(0, 20).to_int()
	var generation := maxi(int(Time.get_unix_time_from_system() * 1000000), previous + 1)
	var filename := "%020d-%s" % [generation, Crypto.new().generate_random_bytes(16).hex_encode()]
	var temporary := directory.path_join(filename + ".tmp")
	var file := FileAccess.open(temporary, FileAccess.WRITE)
	if file == null:
		return FileAccess.get_open_error()
	var stored := file.store_string(JSON.stringify(data, "", true, true))
	file.flush()
	error = file.get_error()
	file.close()
	if not stored:
		error = ERR_FILE_CANT_WRITE
	# Windows DirAccess removes an existing destination before renaming.
	# Publish to a new name so the previous checkpoint stays readable throughout.
	if error == OK:
		error = DirAccess.rename_absolute(temporary, directory.path_join(filename + ".json"))
	if error != OK:
		DirAccess.remove_absolute(temporary)
	return error

static func load_into(state: State) -> Error:
	if DirAccess.open("user://").is_link(state.layout.SAVE_DIRECTORY):
		return ERR_UNAUTHORIZED
	var path := latest_path(state)
	if path.is_empty():
		return ERR_FILE_NOT_FOUND
	if DirAccess.open(save_directory(state)).is_link(path.get_file()):
		return ERR_UNAUTHORIZED
	var file := FileAccess.open(path, FileAccess.READ)
	if file == null:
		return FileAccess.get_open_error()
	if file.get_length() > MAX_BYTES:
		return ERR_FILE_CORRUPT
	var parser := JSON.new()
	if parser.parse(file.get_as_text()) != OK or not parser.data is Dictionary:
		return ERR_FILE_CORRUPT
	var version: Variant = parser.data.get("version")
	if State.whole(version, 1, 2147483647) and version != State.VERSION:
		return ERR_FILE_UNRECOGNIZED
	return OK if state.restore(parser.data) else ERR_FILE_CORRUPT

static func save_directory(state: State) -> String:
	return "user://".path_join(state.layout.SAVE_DIRECTORY)

static func latest_path(state: State = null) -> String:
	var path := DIRECTORY if state == null else save_directory(state)
	var directory := DirAccess.open(path)
	if directory == null:
		return ""
	var files := directory.get_files()
	for index in range(files.size() - 1, -1, -1):
		var filename := files[index]
		if filename.length() == REVISION_LENGTH and filename.ends_with(".json") and filename[20] == "-" \
				and filename.substr(0, 20).is_valid_int() and filename.substr(21, 32).is_valid_hex_number():
			return path.path_join(filename)
	return ""
