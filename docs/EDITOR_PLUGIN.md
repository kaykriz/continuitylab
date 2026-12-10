# EDITOR_PLUGIN.md — Godot editor integration (ADR 0007)

The `editor-plugin/` directory is a **thin Godot 4 editor addon**: a dock panel
that surfaces ContinuityLab compatibility runs, contracts and gate results
inside the Godot editor. It is a **pure HTTP client** of the loopback API
started by `continuitylab serve` — it never launches processes, never parses
or writes project files, and performs no privileged operations.

```
editor-plugin/
├── plugin.cfg        # addon metadata (name, description, author, version)
├── plugin.gd         # EditorPlugin: registers the dock (editor-only)
├── editor_dock.gd    # the dock UI + HTTPRequest plumbing (runtime APIs only)
└── editor_client.gd  # pure URL building / response parsing / formatting
                      # (RefCounted, headlessly testable — no editor APIs)
```

The split follows ADR 0007: all parsing and formatting logic lives in
`editor_client.gd` as pure functions so it can be tested headlessly
(`tests/godot/test_editor_client.gd`); the plugin and dock are thin wrappers.

## Requirements

- **Godot 4.x** (developed and tested against 4.7.2; the addon uses only
  stable Godot 4 APIs — see [Compatibility](#compatibility)).
- A running ContinuityLab API server: `continuitylab serve` (default
  `http://127.0.0.1:8765`). The dock cannot show anything without it, and
  degrades to a status message when the server is unreachable.

## Installation

### Into a game project (recommended)

1. Copy the `editor-plugin/` directory into your game project as an addon,
   e.g. `<your-project>/addons/continuitylab_editor/`:

   ```
   my-game/
   ├── project.godot
   └── addons/
       └── continuitylab_editor/
           ├── plugin.cfg
           ├── plugin.gd
           ├── editor_dock.gd
           └── editor_client.gd
   ```

   The directory name under `addons/` is up to you; `plugin.cfg` travels with
   it. (Keeping the source in the ContinuityLab repo and copying or symlinking
   it into each game project works the same way.)

2. Open the project in the Godot editor.

3. Open **Project → Project Settings → Plugins**, find **ContinuityLab
   Editor** and set its active toggle to **On**. The **ContinuityLab** dock
   appears in the editor's left panel (upper-left dock slot).

### Standalone (no game project)

The addon needs a Godot *project* to enable (the editor loads addons from
`res://addons/`), so "standalone" means: keep `editor-plugin/` in the
ContinuityLab repo and copy it into whatever project you are working on when
you want the dock. There is no separate standalone editor mode.

## Connecting to the API

1. Start the server in your ContinuityLab project directory:

   ```
   continuitylab serve --project /path/to/your-project
   ```

   (default host `127.0.0.1`, port `8765`; see `continuitylab serve --help`).

2. In the editor, open the **ContinuityLab** dock. The base URL field
   defaults to `http://127.0.0.1:8765` and is remembered across editor
   sessions (`user://continuitylab_editor.cfg`).

3. Press **Connect**. The status line reports:
   - `connected — ContinuityLab <version> (project <id>)` on success
     (`GET /api/health`),
   - `server unreachable: cannot connect — is 'continuitylab serve' running?`
     (or timeout/DNS variants) on failure — the dock never crashes or hangs;
     every HTTP failure mode maps to a status message.

On a successful connect the dock refreshes automatically:

- **Versions** — registered versions (`GET /api/versions`), with label and
  adapter.
- **Runs** — recent compatibility runs with their verdicts
  (`GET /api/runs`); verdicts are colour-coded (pass green, regression red,
  waived amber, inconclusive grey, error magenta).
- **Jobs** — if a run/gate/import job is in flight when you connect (e.g.
  started from the CLI or dashboard), the dock picks it up and polls its
  progress (`GET /api/jobs`).

## Using the dock

- **Refresh** — re-fetch project, versions, runs and jobs.
- **Run gate** — `POST /api/gate`. The gate runs as a job; the dock polls it
  (~1.5 s interval) and shows progress, then renders the gate result:
  `gate PASSED/FAILED (n/m requirements satisfied)` plus one line per
  requirement with its verdict. If the project has no gate requirements the
  server answers `400` and the dock says so instead of failing silently.
- **Open report** — select a run in the runs list, then press **Open report**
  to open that run's HTML report (`GET /api/runs/{id}/report.html`) in your
  default browser via `OS.shell_open`.
- **Copy gate command** — copies the CLI equivalent of the gate action to the
  clipboard (`DisplayServer.clipboard_set`): `continuitylab gate`, or
  `continuitylab gate --project "<dir>"` when the connected server reported
  its project directory. Useful for CI or for re-running the gate from a
  terminal.

## Limitations

- **Requires a running server.** The dock is a client only: it never starts
  `continuitylab serve` itself. With no server (or a wrong base URL) it shows
  an unreachable/invalid-URL status and stays inert.
- **Loopback trust model.** The API has no authentication and assumes a
  trusted local user (SECURITY.md §4, item 4). The dock only ever talks to
  the base URL you type; keep it pointed at loopback unless you have
  deliberately rebound the server and understand the consequences.
- **Read-mostly surface.** The MVP dock displays state and triggers the gate;
  run creation, waivers, fixture import and version management stay in the
  CLI/dashboard (ADR 0007 defers them).
- **Job progress is polling-based.** The dock polls `GET /api/jobs/{id}`
  rather than using the `/api/ws` WebSocket; progress granularity is the
  poll interval.
- **Editor-load verification is manual.** See below — headless CI cannot
  verify the in-editor experience.

## Compatibility

Tested against **Godot 4.7.2** (`--headless` client tests and the e2e suite).
The addon uses only stable Godot 4.x APIs (`EditorPlugin`, `HTTPRequest`,
`ItemList`, `OS.shell_open`, `DisplayServer.clipboard_set`, `ConfigFile`);
query encoding is implemented manually rather than via
`String.uri_encode()` to avoid depending on newer minor-version additions.
Two 4.7-specific API facts were verified against the installed engine and
the e2e suite pins them: `EditorPlugin.remove_control_from_docks` (plural)
and `EditorDock` being a native class name (the plugin therefore names its
preloaded dock script `ContinuityLabDock`). Older 4.x minors are expected to
work but are not covered by CI.

## Manual verification (owner step)

Headless tests prove the client logic and the HTTP layer, but **loading the
plugin inside the Godot editor GUI cannot be verified headlessly** — that
step belongs to the owner:

1. Copy `editor-plugin/` into a game project's `addons/` (see above).
2. Open the project in the Godot editor (4.7.2 or another 4.x).
3. Enable the plugin: **Project → Project Settings → Plugins →
   ContinuityLab Editor → On**. Expect no script errors in the editor's
   Output/Debugger panels and a **ContinuityLab** dock in the left panel.
4. With `continuitylab serve` running, press **Connect** and confirm the
   status line, version list, run list and (after **Run gate**) the gate
   result render; press **Open report** and **Copy gate command** and confirm
   the browser opens and the clipboard contains the command.
5. Stop the server and press **Refresh**: expect the graceful
   "server unreachable" status, no crash and no hang.

## Automated coverage

- `tests/godot/test_editor_client.gd` — headless SceneTree script: pure URL
  building + parsing of representative fake API payloads (health, project,
  versions, runs, jobs, gate), verdict formatting, and the editor-API
  boundary (client/dock load headlessly; plugin.gd is editor-only). Run:
  `godot --headless --script tests/godot/test_editor_client.gd` from the repo
  root.
- `tests/e2e/test_editor_plugin.py` — pytest e2e (skipped without a Godot
  binary; set `CONTINUITYLAB_GODOT_BIN`): runs the headless script in pure,
  live (against a real `continuitylab serve` + scaffolded demo project,
  including a real gate job round-trip) and unreachable modes, and checks the
  addon packaging. Run:
  `CONTINUITYLAB_GODOT_BIN=/path/to/godot .venv/bin/python -m pytest tests/e2e/test_editor_plugin.py -q`.
