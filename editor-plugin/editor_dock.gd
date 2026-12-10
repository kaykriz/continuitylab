@tool
extends VBoxContainer
## ContinuityLab dock panel (ADR 0007).
##
## Thin UI wrapper around editor_client.gd: this control owns the widgets and
## the HTTPRequest nodes; all URL building, response parsing and verdict
## formatting live in the pure client class so they stay headlessly testable.
##
## The dock is a pure HTTP client of the loopback FastAPI API started by the
## user (`continuitylab serve`). It never launches processes, never writes
## project files and performs no privileged operations (SECURITY.md §4.4).
## Every failure mode (server down, timeout, unexpected payload) degrades to
## a status message — no crashes, no hangs.

const EditorClient := preload("editor_client.gd")

const SETTINGS_PATH := "user://continuitylab_editor.cfg"
const REQUEST_TIMEOUT_SECONDS := 5.0
const JOB_POLL_SECONDS := 1.5

const COLOR_OK := Color(0.35, 0.85, 0.40)
const COLOR_WARN := Color(0.95, 0.75, 0.25)
const COLOR_ERROR := Color(1.00, 0.40, 0.30)
const COLOR_MUTED := Color(0.60, 0.60, 0.60)

var _base_url := EditorClient.DEFAULT_BASE_URL
var _connected := false
var _project_dir := ""

var _url_edit: LineEdit
var _connect_btn: Button
var _status_label: Label
var _refresh_btn: Button
var _gate_btn: Button
var _versions_list: ItemList
var _runs_list: ItemList
var _gate_label: Label
var _job_label: Label
var _report_btn: Button
var _copy_btn: Button
var _poll_timer: Timer

## Parallel array to _runs_list items: run_id per list index.
var _run_ids: Array[String] = []
var _selected_run_id := ""
var _active_job_id := ""
var _active_job_kind := ""


func _ready() -> void:
    custom_minimum_size = Vector2(340, 460)

    var header := HBoxContainer.new()
    add_child(header)
    _url_edit = LineEdit.new()
    _url_edit.text = _load_base_url()
    _url_edit.placeholder_text = EditorClient.DEFAULT_BASE_URL
    _url_edit.size_flags_horizontal = Control.SIZE_EXPAND_FILL
    _url_edit.tooltip_text = "Base URL of the local ContinuityLab API (continuitylab serve)"
    _url_edit.text_submitted.connect(func(_text: String) -> void: _on_connect_pressed())
    header.add_child(_url_edit)
    _connect_btn = Button.new()
    _connect_btn.text = "Connect"
    _connect_btn.pressed.connect(_on_connect_pressed)
    header.add_child(_connect_btn)

    _status_label = Label.new()
    _status_label.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
    add_child(_status_label)

    var actions := HBoxContainer.new()
    add_child(actions)
    _refresh_btn = Button.new()
    _refresh_btn.text = "Refresh"
    _refresh_btn.disabled = true
    _refresh_btn.pressed.connect(_on_refresh_pressed)
    actions.add_child(_refresh_btn)
    _gate_btn = Button.new()
    _gate_btn.text = "Run gate"
    _gate_btn.disabled = true
    _gate_btn.tooltip_text = "POST /api/gate — runs the configured release gate as a job"
    _gate_btn.pressed.connect(_on_gate_pressed)
    actions.add_child(_gate_btn)

    add_child(_section_label("Versions"))
    _versions_list = ItemList.new()
    _versions_list.size_flags_vertical = Control.SIZE_EXPAND_FILL
    add_child(_versions_list)

    add_child(_section_label("Runs"))
    _runs_list = ItemList.new()
    _runs_list.size_flags_vertical = Control.SIZE_EXPAND_FILL
    _runs_list.item_selected.connect(_on_run_selected)
    add_child(_runs_list)

    add_child(_section_label("Gate result"))
    _gate_label = Label.new()
    _gate_label.text = "—"
    _gate_label.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
    add_child(_gate_label)

    _job_label = Label.new()
    _job_label.text = "no job"
    _job_label.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
    add_child(_job_label)

    var bottom := HBoxContainer.new()
    add_child(bottom)
    _report_btn = Button.new()
    _report_btn.text = "Open report"
    _report_btn.disabled = true
    _report_btn.tooltip_text = "Opens the HTML report of the selected run in your browser"
    _report_btn.pressed.connect(_on_report_pressed)
    bottom.add_child(_report_btn)
    _copy_btn = Button.new()
    _copy_btn.text = "Copy gate command"
    _copy_btn.tooltip_text = "Copies the `continuitylab gate` CLI command to the clipboard"
    _copy_btn.pressed.connect(_on_copy_pressed)
    bottom.add_child(_copy_btn)

    _poll_timer = Timer.new()
    _poll_timer.wait_time = JOB_POLL_SECONDS
    _poll_timer.timeout.connect(_on_poll_tick)
    add_child(_poll_timer)

    _set_status("not connected — start `continuitylab serve`, then Connect", COLOR_MUTED)


func _section_label(text: String) -> Label:
    var label := Label.new()
    label.text = text
    label.add_theme_font_size_override("font_size", 13)
    label.modulate = Color(0.75, 0.75, 0.75)
    return label


# ---------------------------------------------------------------------------
# connection + refresh
# ---------------------------------------------------------------------------


func _on_connect_pressed() -> void:
    var base := EditorClient.normalize_base_url(_url_edit.text)
    if not EditorClient.is_valid_base_url(base):
        _set_connected(false)
        _set_status("invalid base URL — expected e.g. http://127.0.0.1:8765", COLOR_ERROR)
        return
    _base_url = base
    _save_base_url(base)
    _set_status("connecting to %s ..." % base, COLOR_WARN)
    _fetch(EditorClient.health_url(base), HTTPClient.METHOD_GET, _on_health_done)


func _on_health_done(result: int, code: int, body: String) -> void:
    if result != HTTPRequest.RESULT_SUCCESS:
        _set_connected(false)
        _set_status("server unreachable: %s" % EditorClient.http_error_text(result), COLOR_ERROR)
        return
    if code != 200:
        _set_connected(false)
        _set_status("server returned HTTP %d for /api/health" % code, COLOR_ERROR)
        return
    var parsed := EditorClient.parse_health(body)
    if not parsed.get("ok", false):
        _set_connected(false)
        _set_status("unexpected /api/health response: %s" % str(parsed.get("error", "")), COLOR_ERROR)
        return
    _set_connected(true)
    _set_status("connected — ContinuityLab %s (project %s)" % [
        str(parsed.get("tool_version", "?")), str(parsed.get("project_id", "?"))], COLOR_OK)
    _refresh_all()


func _on_refresh_pressed() -> void:
    if _connected:
        _refresh_all()


func _refresh_all() -> void:
    if not _connected:
        return
    _fetch(EditorClient.project_url(_base_url), HTTPClient.METHOD_GET, _on_project_done)
    _fetch(EditorClient.versions_url(_base_url), HTTPClient.METHOD_GET, _on_versions_done)
    _fetch(EditorClient.runs_url(_base_url), HTTPClient.METHOD_GET, _on_runs_done)
    _fetch(EditorClient.jobs_url(_base_url), HTTPClient.METHOD_GET, _on_jobs_done)


func _on_project_done(result: int, code: int, body: String) -> void:
    if result != HTTPRequest.RESULT_SUCCESS or code != 200:
        return
    var parsed := EditorClient.parse_project(body)
    if parsed.get("ok", false):
        _project_dir = str(parsed.get("project_dir", ""))


func _on_versions_done(result: int, code: int, body: String) -> void:
    _versions_list.clear()
    if result != HTTPRequest.RESULT_SUCCESS or code != 200:
        return
    var parsed := EditorClient.parse_versions(body)
    if not parsed.get("ok", false):
        _versions_list.add_item("(invalid versions response: %s)" % str(parsed.get("error", "")))
        return
    for version in parsed.get("versions", []):
        _versions_list.add_item(EditorClient.format_version_line(version))


func _on_runs_done(result: int, code: int, body: String) -> void:
    _runs_list.clear()
    _run_ids.clear()
    _report_btn.disabled = true
    if result != HTTPRequest.RESULT_SUCCESS or code != 200:
        return
    var parsed := EditorClient.parse_runs(body)
    if not parsed.get("ok", false):
        _runs_list.add_item("(invalid runs response: %s)" % str(parsed.get("error", "")))
        return
    var runs: Array = parsed.get("runs", [])
    for run in runs:
        _runs_list.add_item(EditorClient.format_run_line(run))
        _run_ids.append(str(run.get("run_id", "")))
        var index := _runs_list.item_count - 1
        _runs_list.set_item_custom_fg_color(index, _verdict_color(str(run.get("verdict", ""))))


func _on_jobs_done(result: int, code: int, body: String) -> void:
    if result != HTTPRequest.RESULT_SUCCESS or code != 200:
        return
    var parsed := EditorClient.parse_jobs(body)
    if not parsed.get("ok", false):
        return
    var jobs: Array = parsed.get("jobs", [])
    # Resume tracking if a job is still in flight (e.g. started from the CLI
    # or the dashboard); otherwise show the most recent job's status.
    for job in jobs:
        if not EditorClient.is_terminal_job_status(str(job.get("status", ""))):
            _track_job(str(job.get("job_id", "")), str(job.get("kind", "")))
            return
    if not jobs.is_empty():
        _job_label.text = EditorClient.format_job_line(jobs[jobs.size() - 1])


# ---------------------------------------------------------------------------
# gate + job polling
# ---------------------------------------------------------------------------


func _on_gate_pressed() -> void:
    if not _connected:
        return
    _set_status("starting gate job ...", COLOR_WARN)
    _fetch(EditorClient.gate_url(_base_url), HTTPClient.METHOD_POST, _on_gate_started)


func _on_gate_started(result: int, code: int, body: String) -> void:
    if result != HTTPRequest.RESULT_SUCCESS:
        _set_status("gate request failed: %s" % EditorClient.http_error_text(result), COLOR_ERROR)
        return
    if code == 400:
        _set_status("gate not configured: the project has no gate requirements", COLOR_WARN)
        return
    if code != 202:
        _set_status("unexpected HTTP %d starting the gate" % code, COLOR_ERROR)
        return
    var parsed := EditorClient.parse_submit_response(body)
    if not parsed.get("ok", false):
        _set_status("unexpected gate response: %s" % str(parsed.get("error", "")), COLOR_ERROR)
        return
    _track_job(str(parsed.get("job_id", "")), "gate")


func _track_job(job_id: String, kind: String) -> void:
    if job_id.is_empty():
        return
    _active_job_id = job_id
    _active_job_kind = kind
    _job_label.text = "%s job %s: queued" % [kind, job_id]
    _poll_timer.start()
    _poll_job_once()


func _on_poll_tick() -> void:
    _poll_job_once()


func _poll_job_once() -> void:
    if _active_job_id.is_empty() or not _connected:
        _poll_timer.stop()
        return
    _fetch(EditorClient.job_url(_base_url, _active_job_id), HTTPClient.METHOD_GET, _on_job_done)


func _on_job_done(result: int, code: int, body: String) -> void:
    if result != HTTPRequest.RESULT_SUCCESS:
        # Transient poll failures must not kill tracking; the timer retries.
        _job_label.text = "job poll failed: %s" % EditorClient.http_error_text(result)
        return
    if code != 200:
        _job_label.text = "job poll failed: HTTP %d" % code
        return
    var parsed := EditorClient.parse_job(body)
    if not parsed.get("ok", false):
        _job_label.text = "job poll: %s" % str(parsed.get("error", ""))
        return
    var job: Dictionary = parsed.get("job")
    _job_label.text = EditorClient.format_job_line(job)
    if EditorClient.is_terminal_job_status(str(job.get("status", ""))):
        _poll_timer.stop()
        var kind := _active_job_kind
        _active_job_id = ""
        _active_job_kind = ""
        if kind == "gate":
            _show_gate_result(job)
        elif kind == "run":
            _fetch(EditorClient.runs_url(_base_url), HTTPClient.METHOD_GET, _on_runs_done)


func _show_gate_result(job: Dictionary) -> void:
    if str(job.get("status", "")) == "succeeded":
        var gate := EditorClient.parse_gate_result(job.get("result"))
        _gate_label.text = EditorClient.format_gate_summary(gate)
        if gate.get("ok", false):
            _gate_label.add_theme_color_override("font_color",
                    COLOR_OK if bool(gate.get("gate_passed", false)) else COLOR_ERROR)
        else:
            _gate_label.add_theme_color_override("font_color", COLOR_WARN)
    else:
        _gate_label.text = "gate job %s: %s" % [
            str(job.get("status", "?")), str(job.get("error", "no error reported"))]
        _gate_label.add_theme_color_override("font_color", COLOR_ERROR)


# ---------------------------------------------------------------------------
# actions
# ---------------------------------------------------------------------------


func _on_run_selected(index: int) -> void:
    if index >= 0 and index < _run_ids.size():
        _selected_run_id = _run_ids[index]
        _report_btn.disabled = false


func _on_report_pressed() -> void:
    if _selected_run_id.is_empty():
        _set_status("select a run in the runs list first", COLOR_WARN)
        return
    var url := EditorClient.report_url(_base_url, _selected_run_id)
    var err := OS.shell_open(url)
    if err != OK:
        _set_status("could not open browser: %s" % error_string(err), COLOR_ERROR)
    else:
        _set_status("opened report for %s" % _selected_run_id, COLOR_OK)


func _on_copy_pressed() -> void:
    var command := EditorClient.gate_command(_project_dir)
    DisplayServer.clipboard_set(command)
    _set_status("copied: %s" % command, COLOR_OK)


# ---------------------------------------------------------------------------
# plumbing
# ---------------------------------------------------------------------------


## Fire one HTTP request. Each request gets its own HTTPRequest node (freed on
## completion); callbacks are guarded against the dock leaving the tree.
func _fetch(url: String, method: int, on_done: Callable) -> void:
    if not is_inside_tree() or is_queued_for_deletion():
        return
    var http := HTTPRequest.new()
    http.timeout = REQUEST_TIMEOUT_SECONDS
    http.set_meta("on_done", on_done)
    http.request_completed.connect(_on_http_done.bind(http))
    add_child(http)
    var err := http.request(url, [], method)
    if err != OK:
        http.call_deferred("free")
        _set_status("request could not be started: %s" % error_string(err), COLOR_ERROR)


func _on_http_done(http: HTTPRequest, result: int, code: int,
        _headers: PackedStringArray, body: PackedByteArray) -> void:
    var on_done: Callable = http.get_meta("on_done") if http.has_meta("on_done") else Callable()
    http.call_deferred("free")
    if not is_inside_tree() or is_queued_for_deletion():
        return
    if on_done.is_valid():
        on_done.call(result, code, body.get_string_from_utf8())


func _set_connected(connected: bool) -> void:
    _connected = connected
    _refresh_btn.disabled = not connected
    _gate_btn.disabled = not connected
    if not connected:
        _poll_timer.stop()
        _active_job_id = ""
        _active_job_kind = ""


func _set_status(text: String, color: Color) -> void:
    _status_label.text = text
    _status_label.add_theme_color_override("font_color", color)


static func _verdict_color(verdict: String) -> Color:
    match verdict:
        "pass":
            return COLOR_OK
        "regression":
            return COLOR_ERROR
        "waived":
            return COLOR_WARN
        "inconclusive":
            return COLOR_MUTED
        "error":
            return Color(0.90, 0.40, 0.90)
        _:
            return Color(0.85, 0.85, 0.85)


func _load_base_url() -> String:
    var config := ConfigFile.new()
    if config.load(SETTINGS_PATH) == OK:
        return str(config.get_value("connection", "base_url", EditorClient.DEFAULT_BASE_URL))
    return EditorClient.DEFAULT_BASE_URL


func _save_base_url(url: String) -> void:
    var config := ConfigFile.new()
    config.set_value("connection", "base_url", url)
    config.save(SETTINGS_PATH)
