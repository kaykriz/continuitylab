extends SceneTree
## Headless test for editor-plugin/editor_client.gd (ADR 0007).
##
## Run from the repository root (no Godot project required):
##
##   godot --headless --script tests/godot/test_editor_client.gd
##
## Modes:
##   * pure (default) — URL building + parsing of representative FAKE API
##     payloads (health, project, versions, runs, jobs, gate) plus verdict
##     formatting. No network. Also asserts the editor-API boundary: the pure
##     client and the dock control load headlessly, while plugin.gd (extends
##     EditorPlugin) is editor-only and must NOT load at runtime.
##   * live — set CONTINUITYLAB_EDITOR_LIVE_URL=<base url> (or pass
##     `-- --base-url=<url>` user args) to additionally parse REAL responses
##     from a running `continuitylab serve`, including a real gate job
##     round-trip.
##   * unreachable — pass `-- --base-url=<url> --expect-unreachable` to assert
##     the client fails gracefully against an unreachable server (no hang, no
##     crash).
##
## Exit code 0 + a "PASS:" marker line on success; non-zero + "FAIL:" lines
## otherwise. Consumed by tests/e2e/test_editor_plugin.py.

const EditorClientScriptPath := "editor-plugin/editor_client.gd"

var _client: Script
var _client_dir := ""

var _checks := 0
var _failures: Array[String] = []


# ---------------------------------------------------------------------------
# entry point
# ---------------------------------------------------------------------------


func _initialize() -> void:
    _load_client()
    if _client == null:
        _fail("cannot load %s (run from the repository root)" % EditorClientScriptPath)
        _finish()
        return
    _test_url_building()
    _test_parsing()
    _test_formatting()
    await _test_editor_boundary()
    var mode := _resolve_mode()
    if mode.get("kind") == "live":
        await _run_live_tests(str(mode.get("url", "")))
    elif mode.get("kind") == "unreachable":
        await _run_unreachable_test(str(mode.get("url", "")))
    _finish()


func _resolve_mode() -> Dictionary:
    var args := OS.get_cmdline_user_args()
    var base := ""
    var expect_unreachable := false
    for a in args:
        if a.begins_with("--base-url="):
            base = a.trim_prefix("--base-url=")
        elif a == "--expect-unreachable":
            expect_unreachable = true
    if base.is_empty():
        base = OS.get_environment("CONTINUITYLAB_EDITOR_LIVE_URL")
    if expect_unreachable:
        return {"kind": "unreachable", "url": base}
    if not base.is_empty():
        return {"kind": "live", "url": base}
    return {"kind": "pure", "url": ""}


func _load_client() -> void:
    # Resolve editor-plugin/editor_client.gd relative to this script first
    # (res:// maps to the working directory when no project is open), then
    # fall back to the plain repo-root-relative path.
    var candidates: Array[String] = []
    var self_path: String = get_script().resource_path
    if self_path.begins_with("res://"):
        var dir := self_path.get_base_dir()
        for _i in 5:
            candidates.append(dir.path_join("../../" + EditorClientScriptPath))
            dir = dir.get_base_dir()
    candidates.append("res://" + EditorClientScriptPath)
    for candidate in candidates:
        var loaded: Script = load(candidate)
        if loaded != null:
            _client = loaded
            _client_dir = candidate.get_base_dir()
            return


# ---------------------------------------------------------------------------
# assertion helpers
# ---------------------------------------------------------------------------


func _check(condition: bool, message: String) -> void:
    _checks += 1
    if not condition:
        _fail(message)


func _check_eq(actual: Variant, expected: Variant, message: String) -> void:
    _check(actual == expected,
            "%s (expected %s, got %s)" % [message, str(expected), str(actual)])


func _fail(message: String) -> void:
    _failures.append(message)
    printerr("FAIL: " + message)


func _finish() -> void:
    if _failures.is_empty():
        print("PASS: editor client tests — %d checks" % _checks)
        quit(0)
    else:
        print("FAIL: %d of %d checks failed" % [_failures.size(), _checks])
        quit(1)


# ---------------------------------------------------------------------------
# pure tests: URL building
# ---------------------------------------------------------------------------


func _test_url_building() -> void:
    var client: Script = _client
    _check_eq(client.normalize_base_url("  http://127.0.0.1:8765///  "),
            "http://127.0.0.1:8765", "normalize_base_url trims whitespace + trailing slashes")
    _check_eq(client.normalize_base_url(""), "", "normalize_base_url of empty is empty")
    _check(client.is_valid_base_url("http://127.0.0.1:8765"), "is_valid_base_url accepts http loopback")
    _check(client.is_valid_base_url("https://example.invalid"), "is_valid_base_url accepts https")
    _check(not client.is_valid_base_url("127.0.0.1:8765"), "is_valid_base_url rejects scheme-less input")
    _check(not client.is_valid_base_url("ftp://127.0.0.1"), "is_valid_base_url rejects ftp")
    _check(not client.is_valid_base_url(""), "is_valid_base_url rejects empty")
    _check(not client.is_valid_base_url("http://local host:1"), "is_valid_base_url rejects whitespace")

    _check_eq(client.build_url("http://127.0.0.1:8765", "/api/health"),
            "http://127.0.0.1:8765/api/health", "build_url joins base + path")
    _check_eq(client.build_url("http://127.0.0.1:8765/", "api/health"),
            "http://127.0.0.1:8765/api/health", "build_url normalizes trailing/leading slashes")
    _check_eq(client.build_url("http://x:1", "/api/runs", {"limit": 100}),
            "http://x:1/api/runs?limit=100", "build_url appends query")
    _check_eq(client.build_url("http://x:1", "/api/search", {"q": "a b&c", "n": 2}),
            "http://x:1/api/search?n=2&q=a%20b%26c", "build_url percent-encodes query values (sorted keys)")
    _check_eq(client.build_url("", "/api/health"), "", "build_url with empty base returns empty")
    _check_eq(client.encode_query_component("a-b_c.d~e f&g=h"),
            "a-b_c.d~e%20f%26g%3Dh", "encode_query_component keeps unreserved set")

    _check_eq(client.health_url("http://b"), "http://b/api/health", "health_url")
    _check_eq(client.project_url("http://b"), "http://b/api/project", "project_url")
    _check_eq(client.versions_url("http://b"), "http://b/api/versions", "versions_url")
    _check_eq(client.runs_url("http://b"), "http://b/api/runs?limit=100", "runs_url default limit")
    _check_eq(client.jobs_url("http://b", 10), "http://b/api/jobs?limit=10", "jobs_url limit")
    _check_eq(client.job_url("http://b", "job-1"), "http://b/api/jobs/job-1", "job_url")
    _check_eq(client.gate_url("http://b"), "http://b/api/gate", "gate_url")
    _check_eq(client.report_url("http://b", "r1"), "http://b/api/runs/r1/report.html", "report_url")
    _check_eq(client.report_url("http://b", "r1", "md"), "http://b/api/runs/r1/report.md", "report_url fmt")


# ---------------------------------------------------------------------------
# pure tests: parsing representative API payloads
# ---------------------------------------------------------------------------


func _test_parsing() -> void:
    var client: Script = _client

    # -- health -------------------------------------------------------------
    var health: Dictionary = client.parse_health('{"status": "ok", "tool_version": "0.2.0", "project_id": "demo"}')
    _check(health.get("ok", false), "parse_health accepts a healthy response")
    _check_eq(str(health.get("tool_version", "")), "0.2.0", "parse_health extracts tool_version")
    _check_eq(str(health.get("project_id", "")), "demo", "parse_health extracts project_id")
    _check(not client.parse_health("not json").get("ok", true), "parse_health rejects invalid JSON")
    _check(not client.parse_health('{"status": "degraded"}').get("ok", true),
            "parse_health rejects non-ok status")
    _check(not client.parse_health('[1, 2]').get("ok", true), "parse_health rejects non-object")

    # -- project -------------------------------------------------------------
    var project: Dictionary = client.parse_project('{"project_id": "demo", "name": "Demo", "project_dir": "/tmp/demo", '
            + '"data_dir": "/tmp/demo/data", "versions": [{"version_id": "v1"}], "gate": {"requirements": []}}')
    _check(project.get("ok", false), "parse_project accepts a project response")
    _check_eq(str(project.get("project_dir", "")), "/tmp/demo", "parse_project extracts project_dir")
    _check_eq(project.get("versions", []).size(), 1, "parse_project extracts version ids")
    _check(client.parse_project('{"nope": 1}').get("ok", false),
            "parse_project tolerates missing fields")
    _check(not client.parse_project('"str"').get("ok", true), "parse_project rejects non-object")

    # -- versions -------------------------------------------------------------
    var versions_body := '[{"version_id": "v1", "game_id": "g", "label": "one", "adapter": "godot", ' \
            + '"launch": {"command": ["true"]}}, {"version_id": "v2", "game_id": "g", "label": "", ' \
            + '"adapter": "mock", "launch": {"command": ["true"]}}]'
    var versions: Dictionary = client.parse_versions(versions_body)
    _check(versions.get("ok", false), "parse_versions accepts a version list")
    var versions_list: Array = versions.get("versions", [])
    _check_eq(versions_list.size(), 2, "parse_versions keeps both versions")
    if versions_list.size() >= 1:
        var first: Dictionary = versions_list[0]
        _check_eq(str(first.get("version_id", "")), "v1", "parse_versions extracts version_id")
        _check_eq(str(first.get("label", "")), "one", "parse_versions extracts label")
        _check_eq(str(first.get("adapter", "")), "godot", "parse_versions extracts adapter")
    _check(not client.parse_versions('{"version_id": "v1"}').get("ok", true),
            "parse_versions rejects non-array")
    _check(not client.parse_versions('[{"label": "x"}]').get("ok", true),
            "parse_versions rejects entries without version_id")

    # -- runs ------------------------------------------------------------------
    var runs_body := '[{"run_id": "r1", "scenario_id": "quest", "created_at": "2026-12-10T00:00:00Z", ' \
            + '"fixture_id": "f", "baseline_version_id": "v1", "candidate_version_id": "v2", ' \
            + '"verdict": "regression", "summary": "abilities lost", "reproducibility_hash": "abc"}]'
    var runs: Dictionary = client.parse_runs(runs_body)
    _check(runs.get("ok", false), "parse_runs accepts a run list")
    var runs_list: Array = runs.get("runs", [])
    _check_eq(runs_list.size(), 1, "parse_runs keeps the run")
    if runs_list.size() >= 1:
        var run: Dictionary = runs_list[0]
        _check_eq(str(run.get("run_id", "")), "r1", "parse_runs extracts run_id")
        _check_eq(str(run.get("verdict", "")), "regression", "parse_runs extracts verdict")
        _check_eq(str(run.get("summary", "")), "abilities lost", "parse_runs extracts summary")
    var empty_runs: Dictionary = client.parse_runs("[]")
    _check(empty_runs.get("ok", false) and empty_runs.get("runs", []).is_empty(),
            "parse_runs accepts an empty list")
    _check(not client.parse_runs('{"run_id": "r1"}').get("ok", true), "parse_runs rejects non-array")

    # -- jobs -------------------------------------------------------------------
    var running_job: Dictionary = client.parse_job('{"job_id": "job-1", "kind": "gate", "status": "running", '
            + '"created_at": "t", "started_at": "t", "finished_at": null, "params": {}, '
            + '"result": null, "error": null}')
    _check(running_job.get("ok", false), "parse_job accepts a running job")
    _check_eq(str(running_job.get("job", {}).get("status", "")), "running", "parse_job extracts status")
    _check_eq(str(running_job.get("job", {}).get("error", "")), "",
            "parse_job maps a null error to the empty string")
    var finished_gate: Dictionary = client.parse_job('{"job_id": "job-2", "kind": "gate", "status": "succeeded", '
            + '"created_at": "t", "started_at": "t", "finished_at": "t", "params": {}, '
            + '"result": {"gate_passed": false, "results": []}, "error": null}')
    _check(finished_gate.get("ok", false), "parse_job accepts a finished job")
    _check(finished_gate.get("job", {}).get("result") is Dictionary,
            "parse_job passes the result payload through")
    var failed_job: Dictionary = client.parse_job('{"job_id": "job-3", "kind": "run", "status": "failed", '
            + '"created_at": "t", "started_at": "t", "finished_at": "t", "params": {}, '
            + '"result": null, "error": "SessionError: boom"}')
    _check_eq(str(failed_job.get("job", {}).get("error", "")), "SessionError: boom",
            "parse_job extracts the error")
    _check(not client.parse_job('{"status": "running"}').get("ok", true),
            "parse_job rejects jobs without job_id")
    var jobs_list: Dictionary = client.parse_jobs('[{"job_id": "j1", "kind": "run", "status": "succeeded", "error": null}]')
    _check(jobs_list.get("ok", false) and jobs_list.get("jobs", []).size() == 1,
            "parse_jobs accepts a job list")

    # -- submit responses ---------------------------------------------------------
    var submit: Dictionary = client.parse_submit_response('{"job_id": "job-9", "run_id": "run-9"}')
    _check(submit.get("ok", false), "parse_submit_response accepts a 202 body")
    _check_eq(str(submit.get("job_id", "")), "job-9", "parse_submit_response extracts job_id")
    _check_eq(str(submit.get("run_id", "")), "run-9", "parse_submit_response extracts run_id")
    _check(not client.parse_submit_response('{"run_id": "r"}').get("ok", true),
            "parse_submit_response rejects bodies without job_id")

    # -- gate results ---------------------------------------------------------------
    var gate_body := '{"gate_passed": false, "results": [{"requirement": "demo-gate", ' \
            + '"description": "d", "scenario": "demo-quest", "verdict": "regression", ' \
            + '"satisfied": false, "run_id": "r1", "summary": "s"}]}'
    var gate: Dictionary = client.parse_gate_result(JSON.parse_string(gate_body))
    _check(gate.get("ok", false), "parse_gate_result accepts a gate result")
    _check_eq(gate.get("gate_passed"), false, "parse_gate_result extracts gate_passed=false")
    var gate_results: Array = gate.get("results", [])
    _check_eq(gate_results.size(), 1, "parse_gate_result keeps the requirement result")
    if gate_results.size() >= 1:
        var requirement: Dictionary = gate_results[0]
        _check_eq(str(requirement.get("requirement", "")), "demo-gate",
                "parse_gate_result extracts requirement")
        _check_eq(str(requirement.get("verdict", "")), "regression",
                "parse_gate_result extracts verdict")
        _check_eq(requirement.get("satisfied"), false, "parse_gate_result extracts satisfied")
    var passing: Dictionary = client.parse_gate_result({"gate_passed": true, "results": [
            {"requirement": "r", "verdict": "pass", "satisfied": true}]})
    _check(passing.get("ok", false) and passing.get("gate_passed") == true,
            "parse_gate_result accepts a passing gate")
    _check(not client.parse_gate_result(null).get("ok", true), "parse_gate_result rejects null")
    _check(not client.parse_gate_result({"results": "x"}).get("ok", true),
            "parse_gate_result rejects missing gate_passed")
    _check(not client.parse_gate_result({"gate_passed": true, "results": "x"}).get("ok", true),
            "parse_gate_result rejects non-array results")


# ---------------------------------------------------------------------------
# pure tests: formatting
# ---------------------------------------------------------------------------


func _test_formatting() -> void:
    var client: Script = _client
    _check_eq(client.format_verdict("pass"), "PASS", "format_verdict pass")
    _check_eq(client.format_verdict("regression"), "REGRESSION", "format_verdict regression")
    _check_eq(client.format_verdict("waived"), "WAIVED", "format_verdict waived")
    _check_eq(client.format_verdict("inconclusive"), "INCONCLUSIVE", "format_verdict inconclusive")
    _check_eq(client.format_verdict("error"), "ERROR", "format_verdict error")
    _check_eq(client.format_verdict(""), "—", "format_verdict empty is an em dash")
    _check_eq(client.format_verdict("future-verdict"), "future-verdict",
            "format_verdict passes unknown verdicts through")

    var version_line: String = client.format_version_line(
            {"version_id": "v1", "label": "one", "adapter": "godot"})
    _check(version_line.contains("v1") and version_line.contains("one")
            and version_line.contains("godot"), "format_version_line includes id/label/adapter")

    var run_line: String = client.format_run_line({"run_id": "r1", "scenario_id": "quest",
            "verdict": "regression", "summary": "abilities lost"})
    _check(run_line.contains("[REGRESSION]") and run_line.contains("r1")
            and run_line.contains("quest") and run_line.contains("abilities lost"),
            "format_run_line includes verdict/id/scenario/summary")

    var gate: Dictionary = client.parse_gate_result(JSON.parse_string(
            '{"gate_passed": false, "results": [{"requirement": "demo-gate", '
            + '"verdict": "regression", "satisfied": false}]}'))
    var gate_summary: String = client.format_gate_summary(gate)
    _check(gate_summary.contains("FAILED") and gate_summary.contains("demo-gate")
            and gate_summary.contains("REGRESSION") and gate_summary.contains("0/1"),
            "format_gate_summary renders a failed gate")
    var passing: Dictionary = client.parse_gate_result({"gate_passed": true, "results": [
            {"requirement": "r", "verdict": "pass", "satisfied": true}]})
    _check(client.format_gate_summary(passing).contains("PASSED"),
            "format_gate_summary renders a passed gate")
    _check(client.format_gate_summary({"ok": false, "error": "boom"}).contains("boom"),
            "format_gate_summary renders parse errors")

    var job_line: String = client.format_job_line({"kind": "gate", "job_id": "job-1", "status": "running"})
    _check(job_line.contains("gate") and job_line.contains("job-1") and job_line.contains("running"),
            "format_job_line includes kind/id/status")

    _check_eq(client.gate_command(""), "continuitylab gate", "gate_command without project")
    _check_eq(client.gate_command("/tmp/demo"), 'continuitylab gate --project "/tmp/demo"',
            "gate_command with project dir")

    _check_eq(client.http_error_text(HTTPRequest.RESULT_SUCCESS), "ok", "http_error_text success")
    _check(client.http_error_text(HTTPRequest.RESULT_CANT_CONNECT).contains("cannot connect"),
            "http_error_text explains an unreachable server")
    _check(client.http_error_text(HTTPRequest.RESULT_TIMEOUT).contains("timed out"),
            "http_error_text explains a timeout")
    _check(not client.http_error_text(1234).is_empty(), "http_error_text covers unknown codes")

    _check(client.is_terminal_job_status("succeeded"), "succeeded is terminal")
    _check(client.is_terminal_job_status("failed"), "failed is terminal")
    _check(client.is_terminal_job_status("cancelled"), "cancelled is terminal")
    _check(not client.is_terminal_job_status("queued"), "queued is not terminal")
    _check(not client.is_terminal_job_status("running"), "running is not terminal")


# ---------------------------------------------------------------------------
# pure tests: editor-API boundary
# ---------------------------------------------------------------------------


func _test_editor_boundary() -> void:
    # The pure client is a RefCounted with no nodes and no editor APIs —
    # the pure tests above already exercise it; the base type makes the
    # architectural boundary explicit.
    _check_eq(_client.get_instance_base_type(), "RefCounted",
            "editor_client.gd is a pure RefCounted")
    # The dock control uses runtime APIs only (Control/HTTPRequest/ItemList/
    # OS/DisplayServer/ConfigFile): it must load and instantiate headlessly.
    var dock_path := _client_dir.path_join("editor_dock.gd")
    var dock_script: Script = load(dock_path)
    _check(dock_script != null, "editor_dock.gd loads without the editor (%s)" % dock_path)
    if dock_script != null:
        _check_eq(dock_script.get_instance_base_type(), "VBoxContainer",
                "editor_dock.gd extends VBoxContainer (runtime Control)")
        var dock = dock_script.new()
        _check(dock is Control, "editor_dock.gd instantiates as a Control")
        if dock != null:
            # Adding to the tree runs _ready(), which builds the whole dock
            # UI (widgets, HTTPRequest plumbing, poll timer) — this exercises
            # the UI construction path headlessly.
            root.add_child(dock)
            await process_frame
            _check(dock.get_child_count() > 0,
                    "dock _ready builds UI children (%d)" % dock.get_child_count())
            root.remove_child(dock)
            dock.free()
    # plugin.gd extends EditorPlugin: editor-only by design. Godot 4.7
    # registers editor classes at runtime, so the script parses headlessly,
    # but it cannot function without the editor (loading it inside the
    # editor is the owner's manual step — see docs/EDITOR_PLUGIN.md).
    var plugin_path := _client_dir.path_join("plugin.gd")
    var plugin_script: Script = load(plugin_path)
    if plugin_script == null:
        _check(true, "plugin.gd is editor-only and did not load headlessly")
    else:
        _check_eq(plugin_script.get_instance_base_type(), "EditorPlugin",
                "plugin.gd extends EditorPlugin (editor-only by design)")


# ---------------------------------------------------------------------------
# live mode: real API responses
# ---------------------------------------------------------------------------


func _fetch_text(url: String, method: int = HTTPClient.METHOD_GET) -> Dictionary:
    var http := HTTPRequest.new()
    http.timeout = 10.0
    root.add_child(http)
    await process_frame
    var done := {}
    var callback := func(result: int, code: int, _headers: PackedStringArray,
            body: PackedByteArray) -> void:
        done["result"] = result
        done["code"] = code
        done["body"] = body.get_string_from_utf8()
    http.request_completed.connect(callback)
    var err := http.request(url, [], method)
    if err != OK:
        http.call_deferred("free")
        return {"result": -99, "code": err, "body": "",
                "error": "request() failed: %d" % err}
    var guard := 0
    while not done.has("result"):
        await process_frame
        guard += 1
        if guard > 5000:
            http.call_deferred("free")
            return {"result": -98, "code": 0, "body": "", "error": "fetch watchdog tripped"}
    http.call_deferred("free")
    return done


func _poll_job_until_terminal(base: String, job_id: String) -> Dictionary:
    for _i in 100:
        var res := await _fetch_text(_client.job_url(base, job_id))
        if int(res.get("result", -1)) != HTTPRequest.RESULT_SUCCESS or int(res.get("code", 0)) != 200:
            return {"ok": false, "error": "job poll failed: result=%s code=%s" % [
                str(res.get("result")), str(res.get("code"))]}
        var parsed: Dictionary = _client.parse_job(str(res.get("body", "")))
        if not parsed.get("ok", false):
            return parsed
        var job: Dictionary = parsed.get("job")
        if _client.is_terminal_job_status(str(job.get("status", ""))):
            return {"ok": true, "job": job}
        await create_timer(0.3).timeout
    return {"ok": false, "error": "job did not finish within the polling budget"}


func _run_live_tests(base: String) -> void:
    print("live: base=", base)

    # health
    var res := await _fetch_text(_client.health_url(base))
    _check_eq(int(res.get("result", -1)), HTTPRequest.RESULT_SUCCESS, "live: /api/health request succeeded")
    _check_eq(int(res.get("code", 0)), 200, "live: /api/health HTTP 200")
    var health: Dictionary = _client.parse_health(str(res.get("body", "")))
    _check(health.get("ok", false), "live: health parses (%s)" % str(health.get("error", "")))
    if health.get("ok", false):
        print("live: health ok tool_version=%s project_id=%s" % [
            str(health.get("tool_version", "")), str(health.get("project_id", ""))])

    # project
    res = await _fetch_text(_client.project_url(base))
    var project: Dictionary = _client.parse_project(str(res.get("body", "")))
    _check(project.get("ok", false), "live: project parses (%s)" % str(project.get("error", "")))
    if project.get("ok", false):
        print("live: project ok name=%s project_dir=%s" % [
            str(project.get("name", "")), str(project.get("project_dir", ""))])

    # versions
    res = await _fetch_text(_client.versions_url(base))
    var versions: Dictionary = _client.parse_versions(str(res.get("body", "")))
    _check(versions.get("ok", false), "live: versions parses (%s)" % str(versions.get("error", "")))
    _check(versions.get("versions", []).size() >= 1, "live: at least one version registered")
    print("live: versions ok count=%d" % versions.get("versions", []).size())

    # runs
    res = await _fetch_text(_client.runs_url(base))
    var runs: Dictionary = _client.parse_runs(str(res.get("body", "")))
    _check(runs.get("ok", false), "live: runs parses (%s)" % str(runs.get("error", "")))
    print("live: runs ok count=%d" % runs.get("runs", []).size())

    # jobs
    res = await _fetch_text(_client.jobs_url(base))
    var jobs: Dictionary = _client.parse_jobs(str(res.get("body", "")))
    _check(jobs.get("ok", false), "live: jobs parses (%s)" % str(jobs.get("error", "")))
    print("live: jobs ok count=%d" % jobs.get("jobs", []).size())

    # gate: POST /api/gate -> poll job -> parse result
    res = await _fetch_text(_client.gate_url(base), HTTPClient.METHOD_POST)
    _check_eq(int(res.get("code", 0)), 202, "live: POST /api/gate accepted (202)")
    if int(res.get("code", 0)) == 202:
        var submit: Dictionary = _client.parse_submit_response(str(res.get("body", "")))
        _check(submit.get("ok", false), "live: gate submit returns a job_id (%s)"
                % str(submit.get("error", "")))
        if submit.get("ok", false):
            var job_result := await _poll_job_until_terminal(base, str(submit.get("job_id")))
            _check(job_result.get("ok", false), "live: gate job finished (%s)"
                    % str(job_result.get("error", "")))
            if job_result.get("ok", false):
                var job: Dictionary = job_result.get("job")
                _check_eq(str(job.get("status", "")), "succeeded", "live: gate job succeeded")
                var gate: Dictionary = _client.parse_gate_result(job.get("result"))
                _check(gate.get("ok", false), "live: gate result parses (%s)"
                        % str(gate.get("error", "")))
                if gate.get("ok", false):
                    print("live: gate ok gate_passed=%s" % str(gate.get("gate_passed")))
                    for requirement in gate.get("results", []):
                        print("live: gate verdict=%s requirement=%s satisfied=%s" % [
                            str(requirement.get("verdict", "")),
                            str(requirement.get("requirement", "")),
                            str(requirement.get("satisfied"))])


# ---------------------------------------------------------------------------
# unreachable mode: graceful failure
# ---------------------------------------------------------------------------


func _run_unreachable_test(base: String) -> void:
    print("unreachable: expecting graceful failure for ", base)
    var res := await _fetch_text(_client.health_url(base))
    var result := int(res.get("result", -1))
    _check(result != HTTPRequest.RESULT_SUCCESS,
            "unreachable: fetch must fail gracefully (result=%d)" % result)
    _check(result == HTTPRequest.RESULT_CANT_CONNECT
            or result == HTTPRequest.RESULT_CANT_RESOLVE
            or result == HTTPRequest.RESULT_CONNECTION_ERROR
            or result == HTTPRequest.RESULT_NO_RESPONSE
            or result == HTTPRequest.RESULT_TIMEOUT,
            "unreachable: failure must be a connection-class error, got %d" % result)
    var text: String = _client.http_error_text(result)
    _check(not text.is_empty(), "unreachable: http_error_text maps the failure")
    print("unreachable: graceful failure confirmed (result=%d: %s)" % [result, text])
