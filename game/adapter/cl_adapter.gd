extends RefCounted

const VersionInfo := preload("res://version.gd")
const CanonicalHash := preload("res://adapter/canonical_hash.gd")

# ClAdapter — cl_protocol:1 request handling (pure protocol logic; the only
# I/O is the opt-in cl-session/1 semantic action log, see below).
# Referenced via preload() from main.gd (NOT class_name: global class names
# need a prebuilt class cache, which fresh headless projects don't have).
#
# main.gd owns the stdio loop: it reads lines from stdin (M1-verified pattern),
# calls handle_line(), prints the returned response line to stdout, and exits
# when should_exit is set. All logging goes to stderr (printerr), never stdout.
#
# Session logging (ADR 0008): when CL_SESSION_LOG names a file in the
# environment, every execute_action invocation is appended to it as one NDJSON
# record (action id, params, observation hash, step index, timestamp). The
# engine writes the meta/catalog records and reads the file back; protocol
# semantics are unchanged and logging failures never break the wire protocol.
#
# Envelope rules (docs/ADAPTER_PROTOCOL.md §2):
#   - responses carry exactly cl_protocol/type/id/ok/result|error
#   - protocol-level failures -> ok:false + error {code, message, details}
#   - game-level action failures -> ok:true envelope, result.ok:false + result.error

const PROTOCOL_VERSION := 1

# Session logging (cl-session/1, ADR 0008). When the environment variable
# CL_SESSION_LOG names a file, every execute_action invocation is appended as
# one NDJSON record. The engine (`continuitylab record`) writes the meta and
# catalog records and reads the file back; this adapter only appends action
# records. Logging failures go to stderr and never break the protocol.
const SESSION_LOG_ENV_VAR := "CL_SESSION_LOG"
const MAX_SESSION_RECORD_BYTES := 1048576  # 1 MiB, mirrors the engine's cap

var should_exit := false
var _loaded := false
var _session_log_path := ""
var _session_step := 0


func _init() -> void:
	_session_log_path = OS.get_environment(SESSION_LOG_ENV_VAR)


func handle_line(line: String) -> String:
	var request = JSON.parse_string(line)
	if typeof(request) != TYPE_DICTIONARY:
		return _error_response(null, "E_CL_ADAPTER_PROTOCOL", "malformed JSON request")
	if int(request.get("cl_protocol", 0)) != PROTOCOL_VERSION or String(request.get("type", "")) != "request":
		return _error_response(request.get("id"), "E_CL_ADAPTER_PROTOCOL", "invalid envelope: expected a cl_protocol:1 request")
	var request_id = request.get("id")
	var method := String(request.get("method", ""))
	var params = request.get("params")
	if typeof(params) != TYPE_DICTIONARY:
		params = {}
	match method:
		"hello":
			return _ok_response(request_id, _hello_result())
		"health":
			return _ok_response(request_id, {"status": "ok", "loaded": _loaded})
		"load_save":
			return _handle_load_save(request_id, params)
		"migrate_save":
			return _handle_migrate_save(request_id, params)
		"enumerate_actions":
			return _ok_response(request_id, {"actions": _action_catalog()})
		"observe_state":
			return _ok_response(request_id, {"schema": "cl-observation/1", "observations": GameState.observe()})
		"execute_action":
			return _handle_execute_action(request_id, params)
		"terminate":
			should_exit = true
			return _ok_response(request_id, {"ok": true})
		_:
			return _error_response(request_id, "E_CL_ADAPTER_PROTOCOL", "unknown method: %s" % method)


func _hello_result() -> Dictionary:
	var version_info: Dictionary = Engine.get_version_info()
	var engine_version := "%d.%d.%d" % [
		int(version_info.get("major", 0)),
		int(version_info.get("minor", 0)),
		int(version_info.get("patch", 0)),
	]
	return {
		"engine": {"name": "godot", "version": engine_version},
		"game": {"id": VersionInfo.GAME_ID, "version": VersionInfo.GAME_VERSION},
		"save_schema_version": str(VersionInfo.SAVE_SCHEMA_VERSION),
		"capabilities": {
			"checkpoint_restore": false,
			"migration": true,
			"action_enumeration": true,
			"state_hash": true,
		},
		"profile": _profile(),
		"protocol_version": PROTOCOL_VERSION,
	}


func _profile() -> Dictionary:
	return {
		"schema": "cl-game-profile/1",
		"game_id": VersionInfo.GAME_ID,
		"observation_schema": "outpost-observations/1",
		"queries": [
			{
				"name": "quest_status",
				"kind": "path",
				"path": "quests.{quest_id}.status",
				"description": "Status of a quest (locked/active/completed/failed)",
			},
			{
				"name": "has_ability",
				"kind": "membership",
				"path": "abilities.unlocked",
				"description": "Whether an ability is unlocked",
			},
			{
				"name": "region_accessible",
				"kind": "path",
				"path": "world.regions.{region_id}.accessible",
				"description": "Whether a world region is accessible",
			},
		],
		"set_paths": [
			{"pattern": "abilities.unlocked", "description": "unordered set of unlocked abilities"},
			{"pattern": "inventory.items.*.tags", "description": "unordered set of tags per inventory item"},
		],
		"actions": _action_catalog(),
	}


func _action_catalog() -> Array:
	return [
		{
			"action_id": "explore",
			"description": "Travel to a region (costs 5 energy) and discover it",
			"params": [{"name": "region", "type": "string", "required": true}],
			"category": "movement",
		},
		{
			"action_id": "collect_scrap",
			"description": "Scavenge scrap at the current location (costs 1 energy); lab and comms array yield 2x amount",
			"params": [{"name": "amount", "type": "integer", "required": false}],
			"category": "resource",
		},
		{
			"action_id": "craft_coil",
			"description": "Craft a coil from 2 scrap (costs 2 energy); crafting the first coil unlocks the override ability",
			"params": [{"name": "amount", "type": "integer", "required": false}],
			"category": "craft",
		},
		{
			"action_id": "craft_medkit",
			"description": "Craft a medkit from 1 scrap + 1 coil (costs 2 energy); completes q_medbay",
			"params": [],
			"category": "craft",
		},
		{
			"action_id": "talk_ren",
			"description": "Talk to Engineer Ren; advances dialogue stage and may unlock quests and regions",
			"params": [{"name": "topic", "type": "string", "required": false}],
			"category": "dialogue",
		},
		{
			"action_id": "restore_power",
			"description": "Restore reactor power at the reactor core (requires a coil); completes q_reactor and unlocks the scan ability",
			"params": [],
			"category": "quest",
		},
		{
			"action_id": "restore_comms",
			"description": "Restore communications at the comms array (requires an active q_comms and a fuel cell); unlocks the repair ability",
			"params": [],
			"category": "quest",
		},
		{
			"action_id": "scan_area",
			"description": "Scan the current area (requires the scan ability; costs 3 energy); discovers all regions in it",
			"params": [],
			"category": "ability",
		},
		{
			"action_id": "rest",
			"description": "Rest to restore energy to max (costs one action turn)",
			"params": [],
			"category": "survival",
		},
		{
			"action_id": "save_game",
			"description": "Write a save file and return its path in save_path",
			"params": [],
			"category": "persistence",
		},
	]


func _handle_load_save(request_id, params: Dictionary) -> String:
	var path := String(params.get("path", ""))
	if path.is_empty():
		return _error_response(request_id, "E_CL_ADAPTER_PROTOCOL", "load_save requires a path")
	# params.seed is accepted but ignored: the game has no randomness, so state
	# is seed-independent (documented in the handoff record).
	var result: Dictionary = SaveSystem.load_save_file(path)
	if not bool(result.get("ok", false)):
		return _error_response(request_id, "E_CL_ADAPTER_LOAD_FAILED", String(result.get("error", "load failed")))
	_loaded = true
	return _ok_response(request_id, {
		"state_hash": CanonicalHash.hash_observation(GameState.observe()),
		"migrated": bool(result.get("migrated", false)),
		"migration": result.get("migration"),
	})


func _handle_migrate_save(request_id, params: Dictionary) -> String:
	var path := String(params.get("path", ""))
	var from_schema := String(params.get("from_schema_version", ""))
	var to_schema := String(params.get("to_schema_version", ""))
	var output_path := String(params.get("output_path", ""))
	if path.is_empty() or from_schema.is_empty() or to_schema.is_empty():
		return _error_response(request_id, "E_CL_ADAPTER_PROTOCOL", "migrate_save requires path, from_schema_version and to_schema_version")
	var result: Dictionary = SaveSystem.migrate_save_file(path, from_schema, to_schema, output_path)
	if not bool(result.get("ok", false)):
		return _error_response(request_id, "E_CL_ADAPTER_MIGRATE_FAILED", String(result.get("error", "migration failed")))
	return _ok_response(request_id, {
		"output_path": result.get("output_path"),
		"migration_report": result.get("migration_report"),
		"to_schema_version": result.get("to_schema_version"),
	})


func _handle_execute_action(request_id, params: Dictionary) -> String:
	var action_id := String(params.get("action_id", ""))
	if action_id.is_empty():
		return _error_response(request_id, "E_CL_ADAPTER_PROTOCOL", "execute_action requires an action_id")
	var action_params = params.get("params")
	if typeof(action_params) != TYPE_DICTIONARY:
		action_params = {}
	var result: Dictionary = GameState.execute_action(action_id, action_params)
	if _session_log_path != "":
		_log_session_action(action_id, action_params, result)
	if bool(result.get("ok", false)):
		var payload := {"ok": true, "error": null, "observation": result.get("observation")}
		if result.has("save_path"):
			payload.save_path = result.get("save_path")
		return _ok_response(request_id, payload)
	# Game-level failure: the protocol call succeeded; the action did not.
	return _ok_response(request_id, {"ok": false, "error": String(result.get("error", "action failed")), "observation": null})


# -- Session logging (cl-session/1, ADR 0008) ----------------------------------
#
# One NDJSON record per execute_action invocation:
#   {"type":"action","step_index":N,"action_id":...,"params":{...},
#    "observation_hash":...,"ok":...,"error":...,"timestamp":...}
# Session logs carry no save content beyond hashes and params. Appending uses
# READ_WRITE + seek_end (Godot 4.7: FileAccess.WRITE truncates an existing
# file, which would destroy the engine-written meta/catalog records).

func _log_session_action(action_id: String, params: Dictionary, result: Dictionary) -> void:
	var ok := bool(result.get("ok", false))
	var observation = result.get("observation")
	var observation_hash = null
	if ok and observation != null and typeof(observation) == TYPE_DICTIONARY:
		observation_hash = CanonicalHash.hash_observation(observation)
	var record := {
		"type": "action",
		"step_index": _session_step,
		"action_id": action_id,
		"params": params,
		"observation_hash": observation_hash,
		"ok": ok,
		"error": result.get("error") if not ok else null,
		"timestamp": _session_timestamp(),
	}
	_session_step += 1
	var line := JSON.stringify(record)
	if line.to_utf8_buffer().size() > MAX_SESSION_RECORD_BYTES:
		printerr("[cl] session record for '%s' exceeds the size limit; not logged" % action_id)
		return
	var fh := FileAccess.open(_session_log_path, FileAccess.ModeFlags.READ_WRITE)
	if fh == null:
		printerr("[cl] cannot open session log '%s': error %d" % [
			_session_log_path, FileAccess.get_open_error()])
		return
	fh.seek_end()
	fh.store_line(line)
	fh.close()


func _session_timestamp() -> String:
	var d := Time.get_datetime_dict_from_system()
	return "%04d-%02d-%02dT%02d:%02d:%02d" % [
		int(d.get("year", 0)), int(d.get("month", 0)), int(d.get("day", 0)),
		int(d.get("hour", 0)), int(d.get("minute", 0)), int(d.get("second", 0)),
	]


func _ok_response(request_id, result) -> String:
	return JSON.stringify({
		"cl_protocol": PROTOCOL_VERSION,
		"type": "response",
		"id": request_id,
		"ok": true,
		"result": result,
	})


func _error_response(request_id, code: String, message: String) -> String:
	return JSON.stringify({
		"cl_protocol": PROTOCOL_VERSION,
		"type": "response",
		"id": request_id,
		"ok": false,
		"error": {"code": code, "message": message, "details": {}},
	})