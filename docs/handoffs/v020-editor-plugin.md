# Handoff record: v0.2.0-alpha capability 1 — Godot editor plugin (track-editor)

**Owner:** track-editor
**Updated:** 2026-12-11T01:30:00+05:30 (2026-12-10T20:00:00Z)
**Status:** complete (code + tests + docs; editor-GUI load is an owner manual step — see below)

## Current objective

Implement capability 1 of ContinuityLab v0.2.0-alpha per ADR 0007: a native
Godot 4 editor integration as a thin `EditorPlugin` addon under
`editor-plugin/` whose dock panel is a pure HTTP client of the existing
loopback FastAPI API (`continuitylab serve`). Zero product-code changes, zero
API changes for the MVP.

## Completed work

- [x] Addon `editor-plugin/` — `plugin.cfg` (name/description, **author
      kaykriz**, **version 0.2.0**), `plugin.gd` (EditorPlugin registering the
      dock in `DOCK_SLOT_LEFT_UL`), `editor_dock.gd` (dock UI + HTTPRequest
      plumbing), `editor_client.gd` (pure RefCounted URL-building/parsing/
      formatting, no editor APIs). GDScript only. — evidence: headless test +
      e2e below; committed by lead in `fdb0645`.
- [x] Dock features per brief: base-URL setting (default
      `http://127.0.0.1:8765`, persisted via ConfigFile in `user://`),
      connection status indicator, version list, run list with colour-coded
      verdicts, gate result display, job progress polling (`GET
      /api/jobs/{id}` every 1.5 s, resumes tracking in-flight jobs on
      connect), **Open report** (`OS.shell_open` on
      `/api/runs/{id}/report.html`), **Copy gate command**
      (`DisplayServer.clipboard_set`). Graceful failure: every HTTP result
      code maps to a status message via `EditorClient.http_error_text`;
      5 s request timeout; no crashes/hangs. — evidence: unreachable-mode
      e2e test.
- [x] Headless test `tests/godot/test_editor_client.gd` — SceneTree script
      (`godot --headless --script`), 100 checks: URL building, parsing of
      representative fake payloads (health/project/versions/runs/jobs/gate),
      verdict formatting, editor-API boundary (client/dock load headlessly,
      dock `_ready()` UI construction runs headlessly, plugin.gd is
      editor-only). PASS marker + non-zero exit on failure. — evidence:
      `PASS: editor client tests — 100 checks`, exit 0.
- [x] E2E test `tests/e2e/test_editor_plugin.py` — pytest, skipif no Godot
      binary (`CONTINUITYLAB_GODOT_BIN`); pure mode, live mode (real
      `continuitylab serve` against a scaffolded demo project with a gate
      requirement added: parses real health/project/versions/runs/jobs and
      completes a real gate job round-trip asserting
      `gate_passed=false` / `verdict=regression`), unreachable mode (closed
      port, graceful), packaging (plugin.cfg keys, editor-API-free client).
      — evidence: `4 passed`.
- [x] `docs/EDITOR_PLUGIN.md` — install (copy into a game project's
      `addons/`; standalone = copy per project), enable in editor, connect,
      usage walkthrough, limitations (requires running serve; loopback trust
      model per SECURITY.md §4 item 4; Godot 4.x compatibility statement),
      manual editor-load verification steps for the owner.
- [x] Full suite green with the new tests included.

## Modified files

- `editor-plugin/plugin.cfg` — addon metadata (author kaykriz, version 0.2.0).
- `editor-plugin/plugin.gd` — EditorPlugin: registers/removes the dock.
- `editor-plugin/editor_dock.gd` — dock UI + HTTP plumbing (runtime APIs only).
- `editor-plugin/editor_client.gd` — pure RefCounted client logic.
- `tests/godot/test_editor_client.gd` — headless SceneTree test (100 checks).
- `tests/e2e/test_editor_plugin.py` — pytest e2e (4 tests).
- `docs/EDITOR_PLUGIN.md` — user/owner documentation.
- `docs/handoffs/v020-editor-plugin.md` — this record.

## Technical decisions

- **Pure RefCounted client** (`editor_client.gd`): all URL building, response
  parsing (`{"ok": ...}` envelopes) and formatting are static pure functions —
  headlessly testable without editor APIs, per ADR 0007.
- **Headless coroutine pattern**: `godot --headless --script` with
  `extends SceneTree`; a plain `_process` loop is NOT reliably driven headless
  (the tree exits when idle) — all async work uses `await process_frame` /
  `await create_timer(...).timeout`, verified by probe. HTTPRequest nodes must
  be added to the tree before `request()` (one `await process_frame` after
  `add_child`).
- **GDScript `or` returns a bool** (unlike Python): `str(x.get("error") or "")`
  produced `"true"` for string errors — replaced with an explicit
  `_string_or_empty` helper. Caught by the fake-payload tests.
- **Godot 4.7.2 API facts verified against the installed engine** (pinned by
  the e2e suite): `EditorPlugin.remove_control_from_docks` is plural;
  `EditorDock` is a native class (the preloaded dock const is named
  `ContinuityLabDock` to avoid shadowing); `HTTPRequest.RESULT_*` constants
  accessed directly on the class; `OS.get_cmdline_user_args()` needs a `--`
  separator; Godot's ConfigFile strips surrounding quotes from plugin.cfg
  values (pytest normalises accordingly).
- **Manual query percent-encoding** instead of `String.uri_encode()` — keeps
  the client compatible with all Godot 4.x minors.
- **Boundary assertions via `get_instance_base_type()`**: client →
  RefCounted, dock → VBoxContainer, plugin → EditorPlugin. (Godot 4.7
  registers editor classes at runtime, so plugin.gd parses headlessly but
  cannot function without the editor.)
- **Polling, not WebSocket**, for job progress (MVP scope per ADR 0007; the
  `/api/ws` endpoint is deferred).
- **No git commits from this track** beyond what the lead already committed
  (`fdb0645` contains the addon + tests); docs committed separately at the
  end of this task.

## Test results

```
# headless client test (pure mode) — from repo root
LIBGL_ALWAYS_SOFTWARE=1 /home/ry/AI/tools/godot-4.7.2/godot --headless --script tests/godot/test_editor_client.gd
PASS: editor client tests — 100 checks   (exit 0)

# e2e (skipped without CONTINUITYLAB_GODOT_BIN; run with it set)
CONTINUITYLAB_GODOT_BIN=/home/ry/AI/tools/godot-4.7.2/godot .venv/bin/python -m pytest tests/e2e/test_editor_plugin.py -q
4 passed in 4.03s

# full suite
CONTINUITYLAB_GODOT_BIN=/home/ry/AI/tools/godot-4.7.2/godot .venv/bin/python -m pytest tests/ -q
232 passed, 1 warning in 23.04s
```

Note: the pure-mode run prints one expected stderr `ERROR: Parse JSON failed`
line — that is the invalid-JSON test path exercising `JSON.parse_string`'s
own error logging; stdout carries the PASS marker and exit code is 0.

## Unresolved issues

- **Editor-GUI load is NOT verified.** It cannot be verified headlessly; the
  owner must perform the manual step documented in `docs/EDITOR_PLUGIN.md`
  (enable plugin in Project Settings → Plugins, confirm dock appears,
  Connect/Refresh/Run gate/Open report/Copy gate command behave, graceful
  failure with the server stopped). This is stated in the docs and here —
  do not treat it as verified.
- **Older Godot 4.x minors** (4.0–4.6) are expected to work but are not
  covered by CI (only 4.7.2 tested).
- **Dock interaction is not automated** (button clicks, ItemList selection):
  headless CI cannot drive editor UI; the `_ready()` construction path is
  covered, interactions are covered by the owner manual step.

## Exact next steps

1. Lead: integrate `docs/EDITOR_PLUGIN.md` + this handoff + the final
   `tests/godot/test_editor_client.gd` revision (dock `_ready()` check added
   after `fdb0645`) and fold into `DEVELOPMENT_STATUS.md`.
2. Owner: perform the manual editor-load verification (steps 1–5 in
   `docs/EDITOR_PLUGIN.md` § "Manual verification").
3. Deferred per ADR 0007 (not in MVP): run creation from the dock, WebSocket
   progress, waiver UI, webview-based report rendering.

## Verified vs unfinished

**Verified:**
- Pure URL building + parsing of fake health/project/versions/runs/jobs/gate
  payloads + verdict formatting (100 headless checks, exit 0).
- Live parsing of REAL API responses from `continuitylab serve`, including a
  real gate job round-trip (`gate_passed=false`, `verdict=regression` on the
  demo project) — e2e live mode.
- Graceful failure against an unreachable server (closed port): clean
  connection-class error, no hang/crash — e2e unreachable mode.
- Addon packaging: plugin.cfg metadata (author kaykriz, version 0.2.0),
  editor-API-free pure client — e2e packaging test.
- Client + dock scripts load headlessly without editor APIs; dock `_ready()`
  builds its UI headlessly; plugin.gd is editor-only by design.
- Full suite: 232 passed (no regressions to other tracks).

**Unfinished / unverified:**
- In-editor GUI behaviour (plugin enable, dock rendering, button actions) —
  owner manual step, documented, NOT claimed verified.
- Godot 4.0–4.6 compatibility — reasoned from API usage, not CI-tested.
