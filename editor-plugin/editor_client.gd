extends RefCounted
## Pure HTTP-client logic for the ContinuityLab editor dock (ADR 0007).
##
## Deliberately free of editor APIs, nodes and I/O: every function here is a
## deterministic pure function (URL building, response parsing, verdict
## formatting) so it can be tested headlessly without the Godot editor
## (tests/godot/test_editor_client.gd). The EditorPlugin (plugin.gd) and the
## dock control (editor_dock.gd) are thin wrappers that own the HTTPRequest
## nodes and widgets.
##
## Parsing convention: every `parse_*` function returns a Dictionary envelope
##
##     {"ok": true,  ...extracted fields}
##     {"ok": false, "error": "<human readable reason>"}
##
## so callers never need to trust server response shapes. The dock inherits
## the loopback trust model documented in SECURITY.md §4: this client only
## ever talks to a server the user started on loopback (`continuitylab serve`)
## and performs no privileged operations.

## Default base URL of `continuitylab serve` (see SECURITY.md §4.4).
const DEFAULT_BASE_URL := "http://127.0.0.1:8765"

## Verdicts the engine can report for a run (RunRecord.verdict).
const KNOWN_VERDICTS := ["pass", "regression", "waived", "inconclusive", "error"]

## Job statuses that end polling (Job.status).
const TERMINAL_JOB_STATUSES := ["succeeded", "failed", "cancelled"]


# ---------------------------------------------------------------------------
# URL building
# ---------------------------------------------------------------------------


## Trim whitespace and trailing slashes so `http://host:port/` and
## `http://host:port` behave identically.
static func normalize_base_url(url: String) -> String:
    var trimmed := url.strip_edges()
    while trimmed.ends_with("/"):
        trimmed = trimmed.substr(0, trimmed.length() - 1)
    return trimmed


## A usable base URL must be non-empty, carry an http(s) scheme and contain no
## whitespace. Loopback is the documented default; https is accepted for
## symmetry but the trust model assumes loopback (SECURITY.md §4).
static func is_valid_base_url(url: String) -> bool:
    var normalized := normalize_base_url(url)
    if normalized.is_empty():
        return false
    if not (normalized.begins_with("http://") or normalized.begins_with("https://")):
        return false
    return not (" " in normalized)


## Percent-encode one query component (RFC 3986 unreserved set kept).
## Implemented manually instead of String.uri_encode() so the client stays
## compatible with every Godot 4.x minor version.
static func encode_query_component(value: String) -> String:
    var out := ""
    for b in value.to_utf8_buffer():
        var c := char(b)
        if (c >= "a" and c <= "z") or (c >= "A" and c <= "Z") or (c >= "0" and c <= "9") \
                or c == "-" or c == "_" or c == "." or c == "~":
            out += c
        else:
            out += "%%%02X" % b
    return out


## Join base URL + path + optional query dict. Returns "" when the base URL is
## unusable, so callers can detect invalid configuration before requesting.
## Query keys are sorted for deterministic output.
static func build_url(base_url: String, path: String, query: Dictionary = {}) -> String:
    var base := normalize_base_url(base_url)
    if base.is_empty():
        return ""
    var p := path if path.begins_with("/") else "/" + path
    var url := base + p
    if not query.is_empty():
        var keys := query.keys()
        keys.sort()
        var parts: PackedStringArray = []
        for k in keys:
            parts.append(encode_query_component(str(k)) + "="
                    + encode_query_component(str(query[k])))
        url += "?" + "&".join(parts)
    return url


static func health_url(base_url: String) -> String:
    return build_url(base_url, "/api/health")


static func project_url(base_url: String) -> String:
    return build_url(base_url, "/api/project")


static func versions_url(base_url: String) -> String:
    return build_url(base_url, "/api/versions")


static func runs_url(base_url: String, limit: int = 100) -> String:
    return build_url(base_url, "/api/runs", {"limit": limit})


static func jobs_url(base_url: String, limit: int = 50) -> String:
    return build_url(base_url, "/api/jobs", {"limit": limit})


static func job_url(base_url: String, job_id: String) -> String:
    return build_url(base_url, "/api/jobs/" + job_id)


static func gate_url(base_url: String) -> String:
    return build_url(base_url, "/api/gate")


## HTML report URL for `OS.shell_open` (GET /api/runs/{id}/report.html).
static func report_url(base_url: String, run_id: String, fmt: String = "html") -> String:
    return build_url(base_url, "/api/runs/" + run_id + "/report." + fmt)


# ---------------------------------------------------------------------------
# response parsing (all return the {"ok": ...} envelope)
# ---------------------------------------------------------------------------


static func _parse_json(text: String) -> Dictionary:
    var data: Variant = JSON.parse_string(text)
    if data == null:
        return {"ok": false, "error": "response is not valid JSON"}
    return {"ok": true, "data": data}


## JSON null must not become the string "<null>" or "true" (GDScript `or`
## returns a bool, not an operand, unlike Python).
static func _string_or_empty(value: Variant) -> String:
    return "" if value == null else str(value)


## GET /api/health -> {"status": "ok", "tool_version": ..., "project_id": ...}
static func parse_health(text: String) -> Dictionary:
    var parsed := _parse_json(text)
    if not parsed.get("ok", false):
        return parsed
    var data: Variant = parsed.get("data")
    if not (data is Dictionary):
        return {"ok": false, "error": "health response is not an object"}
    if data.get("status") != "ok":
        return {"ok": false, "error": "health status is not 'ok': %s" % str(data.get("status"))}
    return {
        "ok": true,
        "tool_version": str(data.get("tool_version", "")),
        "project_id": str(data.get("project_id", "")),
    }


## GET /api/project -> project metadata incl. project_dir (used for the
## "copy gate command" action) and the registered versions.
static func parse_project(text: String) -> Dictionary:
    var parsed := _parse_json(text)
    if not parsed.get("ok", false):
        return parsed
    var data: Variant = parsed.get("data")
    if not (data is Dictionary):
        return {"ok": false, "error": "project response is not an object"}
    var versions: Array = []
    var raw_versions: Variant = data.get("versions", [])
    if raw_versions is Array:
        for entry in raw_versions:
            if entry is Dictionary and str(entry.get("version_id", "")) != "":
                versions.append(str(entry.get("version_id")))
    return {
        "ok": true,
        "project_id": str(data.get("project_id", "")),
        "name": str(data.get("name", "")),
        "project_dir": str(data.get("project_dir", "")),
        "versions": versions,
    }


## GET /api/versions -> array of VersionRef dumps.
static func parse_versions(text: String) -> Dictionary:
    var parsed := _parse_json(text)
    if not parsed.get("ok", false):
        return parsed
    var data: Variant = parsed.get("data")
    if not (data is Array):
        return {"ok": false, "error": "versions response is not an array"}
    var versions: Array = []
    for entry in data:
        if not (entry is Dictionary):
            return {"ok": false, "error": "version entry is not an object"}
        var version_id := str(entry.get("version_id", ""))
        if version_id.is_empty():
            return {"ok": false, "error": "version entry missing version_id"}
        versions.append({
            "version_id": version_id,
            "label": str(entry.get("label", "")),
            "adapter": str(entry.get("adapter", "")),
            "game_id": str(entry.get("game_id", "")),
        })
    return {"ok": true, "versions": versions}


## GET /api/runs -> array of run list rows (the heavy `record` is stripped by
## the API for list views).
static func parse_runs(text: String) -> Dictionary:
    var parsed := _parse_json(text)
    if not parsed.get("ok", false):
        return parsed
    var data: Variant = parsed.get("data")
    if not (data is Array):
        return {"ok": false, "error": "runs response is not an array"}
    var runs: Array = []
    for entry in data:
        if not (entry is Dictionary):
            return {"ok": false, "error": "run entry is not an object"}
        var run_id := str(entry.get("run_id", ""))
        if run_id.is_empty():
            return {"ok": false, "error": "run entry missing run_id"}
        runs.append({
            "run_id": run_id,
            "scenario_id": str(entry.get("scenario_id", "")),
            "created_at": str(entry.get("created_at", "")),
            "baseline_version_id": str(entry.get("baseline_version_id", "")),
            "candidate_version_id": str(entry.get("candidate_version_id", "")),
            "verdict": str(entry.get("verdict", "")),
            "summary": str(entry.get("summary", "")),
        })
    return {"ok": true, "runs": runs}


## GET /api/jobs/{id} -> one job. `result` is passed through untouched (it is
## job-kind specific; gate results go through parse_gate_result).
static func parse_job(text: String) -> Dictionary:
    var parsed := _parse_json(text)
    if not parsed.get("ok", false):
        return parsed
    var data: Variant = parsed.get("data")
    if not (data is Dictionary):
        return {"ok": false, "error": "job response is not an object"}
    var job_id := str(data.get("job_id", ""))
    if job_id.is_empty():
        return {"ok": false, "error": "job response missing job_id"}
    return {
        "ok": true,
        "job": {
            "job_id": job_id,
            "kind": str(data.get("kind", "")),
            "status": str(data.get("status", "")),
            "created_at": str(data.get("created_at", "")),
            "finished_at": str(data.get("finished_at", "")),
            "result": data.get("result"),
            "error": _string_or_empty(data.get("error")),
        },
    }


## GET /api/jobs -> array of jobs (same row shape as parse_job entries).
static func parse_jobs(text: String) -> Dictionary:
    var parsed := _parse_json(text)
    if not parsed.get("ok", false):
        return parsed
    var data: Variant = parsed.get("data")
    if not (data is Array):
        return {"ok": false, "error": "jobs response is not an array"}
    var jobs: Array = []
    for entry in data:
        if not (entry is Dictionary):
            return {"ok": false, "error": "job entry is not an object"}
        var job_id := str(entry.get("job_id", ""))
        if job_id.is_empty():
            return {"ok": false, "error": "job entry missing job_id"}
        jobs.append({
            "job_id": job_id,
            "kind": str(entry.get("kind", "")),
            "status": str(entry.get("status", "")),
            "error": _string_or_empty(entry.get("error")),
        })
    return {"ok": true, "jobs": jobs}


## 202 responses of POST /api/gate (and POST /api/runs): {"job_id": ...}.
static func parse_submit_response(text: String) -> Dictionary:
    var parsed := _parse_json(text)
    if not parsed.get("ok", false):
        return parsed
    var data: Variant = parsed.get("data")
    if not (data is Dictionary):
        return {"ok": false, "error": "submit response is not an object"}
    var job_id := str(data.get("job_id", ""))
    if job_id.is_empty():
        return {"ok": false, "error": "submit response missing job_id"}
    return {"ok": true, "job_id": job_id, "run_id": str(data.get("run_id", ""))}


## The `result` payload of a succeeded gate job:
## {"gate_passed": bool, "results": [{requirement, description, scenario,
##  verdict, satisfied, run_id, summary} | {requirement, verdict, error}]}.
static func parse_gate_result(result: Variant) -> Dictionary:
    if not (result is Dictionary):
        return {"ok": false, "error": "gate result is not an object"}
    if not result.has("gate_passed"):
        return {"ok": false, "error": "gate result missing gate_passed"}
    var raw_results: Variant = result.get("results", [])
    if not (raw_results is Array):
        return {"ok": false, "error": "gate result 'results' is not an array"}
    var results: Array = []
    for entry in raw_results:
        if not (entry is Dictionary):
            return {"ok": false, "error": "gate requirement result is not an object"}
        results.append({
            "requirement": str(entry.get("requirement", "")),
            "description": str(entry.get("description", "")),
            "scenario": str(entry.get("scenario", "")),
            "verdict": str(entry.get("verdict", "")),
            "satisfied": bool(entry.get("satisfied", false)),
            "run_id": str(entry.get("run_id", "")),
            "summary": str(entry.get("summary", "")),
            "error": _string_or_empty(entry.get("error")),
        })
    return {
        "ok": true,
        "gate_passed": bool(result.get("gate_passed")),
        "results": results,
    }


# ---------------------------------------------------------------------------
# formatting (presentation strings for the dock)
# ---------------------------------------------------------------------------


## Uppercase label for a run verdict; unknown verdicts pass through unchanged
## so a future engine verdict is still visible instead of silently dropped.
static func format_verdict(verdict: String) -> String:
    var v := verdict.strip_edges().to_lower()
    if v.is_empty():
        return "—"
    if v in KNOWN_VERDICTS:
        return v.to_upper()
    return verdict


static func format_version_line(version: Dictionary) -> String:
    var version_id := str(version.get("version_id", ""))
    var label := str(version.get("label", ""))
    var adapter := str(version.get("adapter", ""))
    var text := version_id
    if not label.is_empty() and label != version_id:
        text += " — " + label
    if not adapter.is_empty():
        text += " [%s]" % adapter
    return text


static func format_run_line(run: Dictionary) -> String:
    var text := "[%s] %s" % [format_verdict(str(run.get("verdict", ""))),
            str(run.get("run_id", ""))]
    var scenario := str(run.get("scenario_id", ""))
    if not scenario.is_empty():
        text += " · " + scenario
    var summary := str(run.get("summary", ""))
    if not summary.is_empty():
        text += " · " + summary
    return text


## Multi-line summary of a parsed gate result (parse_gate_result envelope).
static func format_gate_summary(gate: Dictionary) -> String:
    if not gate.get("ok", false):
        return "gate result unavailable: %s" % str(gate.get("error", "unknown error"))
    var results: Array = gate.get("results", [])
    var satisfied := 0
    for r in results:
        if bool(r.get("satisfied", false)):
            satisfied += 1
    var verdict_word := "PASSED" if bool(gate.get("gate_passed", false)) else "FAILED"
    var lines: PackedStringArray = []
    lines.append("gate %s (%d/%d requirements satisfied)" % [verdict_word, satisfied, results.size()])
    for r in results:
        var mark := "✓" if bool(r.get("satisfied", false)) else "✗"
        var line := "%s %s: %s" % [mark, str(r.get("requirement", "?")),
                format_verdict(str(r.get("verdict", "")))]
        var err := str(r.get("error", ""))
        if not err.is_empty():
            line += " — " + err
        lines.append(line)
    return "\n".join(lines)


static func format_job_line(job: Dictionary) -> String:
    var text := "%s job %s: %s" % [str(job.get("kind", "?")),
            str(job.get("job_id", "?")), str(job.get("status", "?"))]
    var err := str(job.get("error", ""))
    if not err.is_empty():
        text += " — " + err
    return text


## CLI equivalent of the dock's gate action, for the clipboard. Includes
## --project when the connected server reported its project directory.
static func gate_command(project_dir: String = "") -> String:
    var dir := project_dir.strip_edges()
    if dir.is_empty():
        return "continuitylab gate"
    return 'continuitylab gate --project "%s"' % dir


## Human-readable text for an HTTPRequest.Result code (graceful failure
## states; the dock surfaces these when the server is unreachable).
static func http_error_text(result_code: int) -> String:
    match result_code:
        HTTPRequest.RESULT_SUCCESS:
            return "ok"
        HTTPRequest.RESULT_CANT_CONNECT:
            return "cannot connect — is `continuitylab serve` running?"
        HTTPRequest.RESULT_CANT_RESOLVE:
            return "cannot resolve host"
        HTTPRequest.RESULT_CONNECTION_ERROR:
            return "connection error"
        HTTPRequest.RESULT_TLS_HANDSHAKE_ERROR:
            return "TLS handshake failed"
        HTTPRequest.RESULT_NO_RESPONSE:
            return "server gave no response"
        HTTPRequest.RESULT_BODY_DECOMPRESS_FAILED:
            return "could not decompress response body"
        HTTPRequest.RESULT_REQUEST_FAILED:
            return "request failed"
        HTTPRequest.RESULT_TIMEOUT:
            return "request timed out"
        _:
            return "HTTP error (result code %d)" % result_code


static func is_terminal_job_status(status: String) -> bool:
    return status in TERMINAL_JOB_STATUSES
