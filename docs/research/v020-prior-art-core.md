# ContinuityLab — v0.2.0 Core Capabilities: Prior Art & Design Investigation

**Date:** 2026-12-10
**Author:** research-core (research specialist)
**Status:** Verified research snapshot. Every named project/URL below was inspected on 2026-12-10 via web search, direct page retrieval, the GitHub REST API, the npm registry API, or HTTP status checks. Items that could not be fully verified are marked as such. This document is a design investigation, not a legal opinion and not an exhaustive landscape survey.
**Companion document:** [`docs/PRIOR_ART.md`](../PRIOR_ART.md) covers the *core product* positioning (save-compatibility tools, contract/waiver model, minimisation). This document does not repeat it; it investigates three **v0.2.0-alpha candidate features** and builds on that baseline where relevant.

---

## 0. Scope and method

Three prioritised capabilities were investigated as v0.2.0-alpha candidates:

1. **Native Godot editor integration** — surfacing ContinuityLab inside the Godot editor.
2. **Gameplay recording → semantic test scenarios** — recording a player session and converting it into a `cl-scenario/1` scenario.
3. **Visual behavioural contract builder** — a dashboard UI for authoring `cl-contract/1` rules visually.

For each: (a) prior-art survey with named projects and verified URLs, (b) what already exists vs what ContinuityLab would add, (c) a concrete design sketch fitted to our architecture (adapter protocol, FastAPI API, React dashboard, scenario/contract schemas) with effort estimate and risks, (d) an explicit implement / adapt / defer recommendation.

**Verification standard.** A project is treated as *verified* when its repository page, package registry entry, asset-store listing or official documentation page was retrieved and its described capabilities read directly (GitHub/npm API metadata where available). Facts taken only from search-result snippets are marked "via search snippet". Star counts and push dates are point-in-time signals from 2026-12-10. ACM DL pages block direct retrieval (HTTP 403 to curl); those papers' abstracts were confirmed through search results and are cross-referenced with `docs/PRIOR_ART.md`, which inspected them earlier.

**Architecture anchors** (from `ARCHITECTURE.md`, `docs/ADAPTER_PROTOCOL.md`, `docs/BEHAVIOUR_CONTRACTS.md`, ADR-0001…0006):

- Engine: Python 3.11+, FastAPI local API (`127.0.0.1`), React+TS+Vite dashboard served by the API, SQLite + immutable Save Museum, click CLI with stable exit codes.
- Adapter protocol `cl_protocol: 1`: subprocess stdio NDJSON; methods `hello`/`health`/`load_save`/`migrate_save`/`enumerate_actions`/`observe_state`/`execute_action`/`checkpoint`/`restore_checkpoint`/`terminate`; game profile `cl-game-profile/1` declares queries, `set_paths` and the **action catalog** (data, never code).
- Scenario `cl-scenario/1`: fixture + baseline/candidate version ids + ordered semantic actions (`{action_id, params}`) + contract references + exploration limits.
- Contracts `cl-contract/1`: four closed rule kinds (`pattern_preservation`, `value_compare`, `set_compare`, `numeric_delta`) + auditable waivers; closed first-party evaluator, no code execution (ADR-0003).
- Reference game: Echoes of Outpost 7 (Godot 4.7), reference adapter addon at `game/addons/continuitylab_adapter/`; three materialised versions (1.0/1.1/1.2).

---

## 1. Capability 1 — Native Godot editor integration

### 1.1 Prior-art survey

#### 1.1.1 Godot editor plugin architecture (the substrate)

Godot's editor is itself built with Godot ("the Godot editor is a Godot game"), and third-party tooling extends it through **editor plugins**: a `plugin.cfg` manifest under `addons/<name>/` plus an `EditorPlugin` script (GDScript or C#). Plugins are pure scenes/scripts — no engine recompile — and can add dock panels, bottom panels, main-screen toolbar controls, inspector sections, project-settings pages and import/export hooks. Verified official references:

- Editor plugins tutorial (custom node + custom dock walkthrough, `plugin.cfg` format): <https://docs.godotengine.org/en/stable/tutorials/plugins/editor/making_plugins.html> (HTTP 200)
- `EditorPlugin` class reference (`add_dock`, bottom-panel/toolbar control registration, layout persistence): <https://docs.godotengine.org/en/stable/classes/class_editorplugin.html> (200)
- `EditorDock` class (dockable container, slot enums): <https://docs.godotengine.org/en/stable/classes/class_editordock.html> (200)
- Plugins index: <https://docs.godotengine.org/en/stable/tutorials/plugins/editor/index.html> (200)

GDExtensions also load inside the editor (editor-run behaviour is configurable; see the gdext `EditorRunBehavior` docs at <https://godot-rust.github.io/docs/gdext/master/godot/init/enum.EditorRunBehavior.html>, via search snippet), which is how native-code editor tooling can participate.

#### 1.1.2 Addons that embed external tooling or webviews in the Godot editor

The established community pattern for "external tool ↔ Godot editor" is an **editor-side addon plus an out-of-process server/client bridge** (HTTP, WebSocket or MCP):

| Project | License / signal | What it actually does (verified) |
|---|---|---|
| **hybridindie/godot-mcp** — <https://github.com/hybridindie/godot-mcp>, PyPI `godot-editor-mcp` <https://pypi.org/project/godot-editor-mcp/> | MIT; 83 stars; pushed 2026-12-09 | Godot addon + MCP server that drives a **live editor** from an AI agent: inspect/mutate scenes, edit scripts, run the game headless, control editor play sessions, export builds, "drive input, record replays, take screenshots, profile performance". 201 tools (stable, Godot 4.4–4.7), 208 (beta, 4.8). Docker image available. |
| **KeeVeeG/godot-mcp** — <https://github.com/KeeVeeG/godot-mcp> | MIT; 31 stars | 300+ tools over a **WebSocket bridge** between AI assistants and the editor; includes "input recording and replay — record player sessions, replay at variable speed", screenshot-based visual regression checks. |
| **hi-godot/godot-ai** — <https://github.com/hi-godot/godot-ai> | (README via search-fetched raw; license not inspected) | Connects MCP clients to a live Godot editor; 46 tools; ships an AssetLib addon with an **editor dock** containing client-configuration UI. |
| **rayxuln/hastur-operation-plugin** — <https://github.com/rayxuln/hastur-operation-plugin> (200) | (license not inspected) | Editor plugin that executes GDScript snippets on demand via an HTTP API through a broker server with bearer-token auth — an explicit "external process commands the editor" pattern with a documented security boundary. |
| **Godot Stagehand** (MrMark) — <https://godotengine.org/asset-library/asset/5440> (200), <https://github.com/mrf/godot-stagehand> | MIT; 9 stars | WebSocket JSON-RPC server **inside the running game** + a Go binary exposing MCP server and a CLI scenario runner (JUnit output, stable exit codes). "Playwright, but for a game engine": click buttons, read/set properties, record/replay input, assert. |
| **Godot UI Automation** (graydwarf) — <https://godotengine.org/asset-library/asset/4665> (200), <https://github.com/graydwarf/godot-ui-automation> | MIT; 22 stars | Record/replay/validate UI interactions (mouse/keyboard) with screenshot validation and configurable tolerance; test manager with categories and step editing. |

**Webview embedding** (rendering our React dashboard inside the editor) has two verified building blocks, both runtime-oriented:

- **Godot WRY** (DoceAzedo) — <https://godotengine.org/asset-library/asset/3426> (200), <https://github.com/doceazedo/godot_wry> (MIT, 541 stars): cross-platform native-webview GDExtension for HTML/CSS/JS UI. Documented caveats: *webview always renders on top*, different browser engines per platform, Linux support X11-only.
- **godot-servo** (shiena) — <https://store.godotengine.org/asset/shiena/godot-servo/> (200): embeds the Servo browser engine as a GDExtension, hands the page over as a GPU texture; the listing explicitly mentions "a web app hosted inside an editor tool" as a use case.

**Closest compatibility-tool analogue:** **Godot Save Shape Check** (Karrden) — <https://store.godotengine.org/asset/karrden/godot-save-shape-check/> (200; MIT; verified in `PRIOR_ART.md` §4.5): a Godot **editor plugin** plus dependency-free Python CLI and GitHub Action that compares representative JSON saves between releases. Its own description disclaims proving "gameplay still works" — i.e. the editor-plugin + CLI + CI triad is the established shape for compatibility tooling in the Godot ecosystem, and none of the existing tools executes gameplay continuation.

#### 1.1.3 Cross-engine analogues (testing/compatibility tooling in editors)

- **Unity Test Runner** — <https://docs.unity3d.com/Manual/test-framework/test-framework-introduction.html> (200): testing tooling embedded in the editor as a first-class window (Window > General > Test Runner) with EditMode/PlayMode runners, NUnit-based, also runnable from CLI. The canonical "test runner lives in the editor" pattern.
- **Unreal Engine** — editor plugins with editor modules, toolbar/tool-shelf integration and Slate editor windows: <https://dev.epicgames.com/documentation/en-us/unreal-engine/slate-editor-window-quickstart-guide-for-unreal-engine> (200). (Plugin-architecture overview also referenced in a UE5 thesis, via search snippet.)
- **rust-analyzer** — <https://rust-analyzer.github.io/book/> (200): a language server (external process) speaking LSP to thin editor clients. The "external tooling via a protocol, editor stays a client" pattern — directly analogous to our stdio NDJSON adapter protocol, but in the reverse direction (tool↔editor instead of engine↔adapter).
- **godot-vscode-plugin** (official Godot Foundation) — <https://github.com/godotengine/godot-vscode-plugin> (MIT, 2147 stars): GDScript tooling (LSP, debug adapter) living *outside* the editor in VS Code. Shows the ecosystem tolerates external-tool integration when the editor itself stays simple.
- Community interest in engine-embedded speedrun/TAS tooling was discussed on the Godot forum (2026-05): <https://forum.godotengine.org/t/include-the-tas-tools-assisted-to-godot-engine/139392> (200) — relevant to Capability 2 more than 1.

### 1.2 What already exists vs what ContinuityLab would add

**Already exists:** the full editor-plugin substrate (official, stable, documented); several working examples of external processes ↔ live editor bridges (godot-mcp family, Stagehand, hastur); webview building blocks (WRY, servo); a compatibility-tool editor plugin that stops at save-shape checking (Save Shape Check); editor-embedded test runners in Unity/Unreal.

**Would be new for ContinuityLab:** no verified public tool surfaces a *cross-version gameplay compatibility* workflow (run gate, run scenario, inspect contracts/runs) inside the Godot editor. The godot-mcp family exposes editor capabilities *to AI agents*; nothing exposes ContinuityLab's engine *to the editor developer*. Our differentiator is not the plugin mechanism (established) but the workflow: one-click compatibility runs and gate verdicts next to the game project, using the adapter protocol we already specify.

### 1.3 Design sketch (fits our architecture)

**Recommended shape: a thin `EditorPlugin` addon ("ContinuityLab Editor") that is an HTTP client of our existing FastAPI API.** No new engine-side protocol surface is needed — the API already exposes everything: `GET /api/health`, `GET /api/project`, `GET /api/versions`, `GET /api/contracts`, `GET /api/scenarios`, `POST /api/runs` (202 + job polling), `POST /api/gate`, `GET /api/jobs/{id}`, `GET /api/runs/{id}/report.{fmt}`.

Components:

1. **Addon layout** `addons/continuitylab_editor/` with `plugin.cfg` + `plugin.gd` (`extends EditorPlugin`, tool script), mirroring our existing reference-adapter addon conventions.
2. **Dock panel "ContinuityLab"** (`EditorDock` or plain `Control` via `add_dock`):
   - Status row: API reachable? project name, registered versions (from `GET /api/project` + `/api/versions`).
   - Buttons: **Run gate** (`POST /api/gate`), **Run scenario…** (scenario picker → `POST /api/runs`), **Open dashboard** (`OS.shell_open("http://127.0.0.1:<port>")`), **Start/stop API** (`OS.create_process` with the configured `continuitylab serve` command; process handle kept, stdout routed to editor Output panel).
   - Results area: poll `GET /api/jobs/{id}` until done; render verdict badge (pass/regression/waived/inconclusive) and a link to the run-detail report.
3. **Toolbar button** (optional, `add_control_to_container(CONTAINER_TOOLBAR)`): one-click gate.
4. **Async discipline:** all HTTP via `HTTPRequest` nodes / async calls; never block the editor main thread; timeouts and "API not running" states surfaced in the dock (the dashboard already models these states; reuse the semantics).
5. **Configuration:** API base URL + serve command in an editor setting or a small `continuitylab_editor.cfg` in the project; defaults to `127.0.0.1` + the port from project config.
6. **Distribution:** GitHub release + AssetLib listing (AssetLib is how Stagehand/UI Automation/WRY ship); keep it out of the runtime adapter addon so games that don't use ContinuityLab are unaffected.

**Considered and rejected for v0.2.0:**

- **Webview embed of the React dashboard** (WRY/servo): tempting ("our dashboard inside the editor") but both are runtime-oriented GDExtensions; WRY's "webview always renders on top" caveat is hostile to dock UX; per-platform browser engines add a support matrix we don't want; editor-side loading of a webview GDExtension is unproven. The dashboard already works in a browser tab — `OS.shell_open` gets us 90% of the value at ~0% of the risk. **Defer.**
- **MCP server direction** (godot-mcp style): exposes the *editor* to external agents; that is a different product surface (AI-assisted development), not our compatibility workflow. Not needed for v0.2.0; revisit if AI-agent integration is ever requested.
- **Reimplementing dashboard views as native Godot UI**: duplicates the React dashboard, violates one-writer-per-surface sanity, and Godot's UI toolkit is a poor fit for tables/diffs. Rejected.

**API/engine changes required:** none for the MVP. Optional niceties later: a `GET /api/project/summary` already covers status; a websocket progress channel exists for runs/explore if the dock wants live progress instead of polling.

**Effort estimate:** ~3–5 dev-days (M): dock UI + HTTP client + process supervision + settings + docs. Testing: the HTTP/process logic is testable with the mock adapter and a live `serve` instance (pytest against the API as today); EditorPlugin UI itself is verified manually in the editor and via a headless `--editor --script` smoke if feasible (Godot's headless editor support for plugin UI is limited — document as manual-verification territory, consistent with our existing Godot e2e approach).

**Risks:**

| Risk | Severity | Mitigation |
|---|---|---|
| Godot editor API drift between versions (docks/toolbar APIs have changed across 4.x minors) | Medium | Pin supported range (4.4–4.7, matching godot-mcp's validated range); CI smoke on the pinned Godot build we already use (4.7.2). |
| Editor main-thread blocking / UI jank | Medium | Async HTTP only; polling with backoff; no synchronous process waits. |
| Launching `continuitylab serve` from the editor = launching a process | Low | Same trust boundary as CLI today (documented in SECURITY.md); make the command configurable, default to detecting an already-running API first. |
| Plugin quality bar in a community ecosystem (AssetLib reviews) | Low | Keep surface minimal; ship early; follow existing addon conventions. |
| Scope creep toward webview/native rewrite | Medium | This document's recommendation explicitly defers webview; require an ADR to revisit. |

### 1.4 Recommendation

**IMPLEMENT (thin editor plugin), DEFER webview embed.**

Justification: the mechanism is mature and documented; the workflow gap is real (no public tool surfaces cross-version compatibility runs in the editor); our API already exposes every needed operation, so the plugin is a pure client — low risk, ~M effort, high discoverability value for the Godot-first audience (ADR-0004). The Save Shape Check precedent shows exactly this plugin+CLI+CI shape is welcome in the ecosystem, and its explicit "does not prove gameplay still works" boundary is precisely our differentiator. Webview embedding is the high-risk, low-marginal-value path and should require an ADR and evidence that browser-tab embedding is insufficient.

---

## 2. Capability 2 — Gameplay recording → semantic test scenarios

### 2.1 Prior-art survey

#### 2.1.1 Raw input recording / replay (TAS lineage, engine tooling)

| Project | License / signal | What it actually does (verified) |
|---|---|---|
| **BizHawk / EmuHawk** (TASVideos) — <https://tasvideos.org/BizHawk/FAQ> (200) | open source (emulator project) | The TAS gold standard: movie **record/playback** of controller input, frame stepping, rewinding, memory view, savestates. Movies are input traces replayed against the *same* emulator core. |
| **jfmherokiller/godot-demo-recorder** — <https://github.com/jfmherokiller/godot-demo-recorder> | MIT; 0 stars; pushed 2026-10-25 | Godot 4 addon: records every player input tick-by-tick to a plain-text `.gddemo` (action states + raw `InputEvent`s), deterministic playback in editor/build/headless; optional **state watches** (per-tick CSV + checksum) that localise the first desynced tick; TAS-style debug pause/stepping; stdlib-only Python CLI (timelines, per-tick tables, trace diffing). (Also in `PRIOR_ART.md` §3.2.) |
| **ro-nan/godot-demo-recorder** — <https://github.com/ro-nan/godot-demo-recorder> | **no license stated** | Frame-based session recording (~380 KB/12 s, lossless 60 FPS), scrubbing, camera angles, custom debug variables; instant-replay/cheat-detection use cases. Recording/review tool, not a regression instrument. (`PRIOR_ART.md` §3.2.) |
| **playcal** — <https://pypi.org/project/playcal/> | **no license stated** (PyPI) | `playcal replay`: "record a session's input once, then play it back after every change and see whether the game still does the same thing"; `Mark(...)` values compared frame-by-frame with per-frame divergence reports; Unity or Godot live editor. Input record/replay *regression checking* within one project. (`PRIOR_ART.md` §3.2.) |
| **Godot UI Automation** (graydwarf) — <https://github.com/graydwarf/godot-ui-automation> | MIT; 22 stars | Record/replay/validate UI interactions (clicks, drags, keys) with visual cursor feedback, pause/resume, screenshot baseline validation with tolerance, test manager. |
| **Godot Stagehand** (mrf) — <https://github.com/mrf/godot-stagehand> | MIT; 9 stars | External process drives a *running* game over WebSocket JSON-RPC: click, read/set properties, wait for signals, screenshots, **record and replay input**, assert performance counters; CLI scenario runner with JUnit + stable exit codes. |
| **KeeVeeG/godot-mcp** — <https://github.com/KeeVeeG/godot-mcp> | MIT; 31 stars | "Input recording and replay — record player sessions, replay at variable speed, simulate keyboard/mouse/action input"; screenshot visual-regression checks. |
| **hybridindie/godot-mcp** — <https://github.com/hybridindie/godot-mcp> | MIT; 83 stars | "Drive input, record replays, take screenshots, and profile performance" as part of its editor-driving toolset. |
| **Unity Input System `InputEventTrace`** — <https://docs.unity3d.com/Packages/com.unity.inputsystem%401.6/api/UnityEngine.InputSystem.LowLevel.InputEventTrace.ReplayController.html> (200) | Unity (official API) | Engine-native input recording: capture `InputEvent`s, `ReplayController` replays per-event or per-frame (frame markers), device remapping. The Unity equivalent of the TAS movie concept. |
| **pie-studio** (db-lyon) — <https://github.com/db-lyon/pie-studio> | **no license stated**; 5 stars | For `ue-mcp` (Unreal Engine 5.8): PIE **record/replay/observe/input injection**; editor toolbar buttons ("Record (arm)", "Record + Play") + dockable panel; arms an input recorder that captures all input during Play-In-Editor. Notable as *editor-integrated* input recording for Unreal. |
| **Klotho** (xpTURN) — <https://godotengine.org/asset-library/asset/5234> (200) | Apache-2.0 | Deterministic Godot(.NET) netcode: 32.32 fixed-point + seeded RNG; "the network sends inputs only and verifies with a hash" — the determinism discipline that makes input replay meaningful. |
| **Desync Doctor** (KanadeK) — <https://github.com/KanadeK/desync-doctor> | MIT | (From `PRIOR_ART.md` §3.3.) Diagnoses first divergent frame/field between paired NDJSON traces; **shrinks failing input sequences** with bounded delta debugging. Adjacent machinery for "which input broke it". |

**Academic mapping:** Mioto & Petrillo, *"A Mapping of Recording-based Game Test Automation Tools"*, GAS 2025 (IEEE/ACM 9th Int'l Workshop on Games and Software Engineering) — maps 20 record-and-replay game-testing tools into game-specific vs general-purpose categories, evaluating compatibility, input simulation, scripting and engine integration (<https://dl.acm.org/doi/abs/10.1109/GAS66647.2025.00006>; abstract via search, ACM blocks direct fetch; proceedings listed at <https://dblp.org/db/conf/icse-gas/icse-gas2025.html>). Already cited in `PRIOR_ART.md` §3.2: record/replay is an established game-testing pattern, and the surveyed tools operate at the **input** level.

#### 2.1.2 Semantic-level recording analogues (outside games)

- **Selenium IDE** — <https://www.selenium.dev/documentation/ide/> (200): records user actions in the browser and stores them as **semantic test steps** (click/typing/navigation commands), replayable and editable — the canonical "record a session → editable scenario" pattern, at the DOM/semantic level rather than raw pixels/keys.
- **Playwright codegen** — <https://playwright.dev/docs/codegen> (200): records interactions and emits a maintainable script.
- **TestCase Studio** (Chrome extension) — records user actions as English sentences + screenshots + generated XPath/code (via Chrome Web Store listing, search snippet; not deeply inspected).
- **Clickies** (FDG 2026) — <https://dl.acm.org/doi/10.1145/3815598.3815712> (abstract via search; ACM blocks direct fetch): a recording medium combining a **precise input log**, screen recording and a **complete record of system state over time**, enabling re-entry at any saved state — evidence that "inputs + state" together are the right capture unit for re-enterable play.

#### 2.1.3 Semantic-action abstraction in testing literature

Already covered in `PRIOR_ART.md` §4.2–4.3 and not repeated here: model-based testing (actions drawn from a model, not raw input), stateful property-based testing (Hypothesis stateful rules, quickcheck-state-machine), and MBT-for-games (Prasetya, ICSTW 2025). The consistent lesson: **tests are written against a semantic action interface with pre/postconditions, not against raw input events**, because raw input couples the test to one build's timing and determinism.

### 2.2 What already exists vs what ContinuityLab would add

**Already exists (abundant):** raw input recording/replay for Godot (three+ addons), Unity (official `InputEventTrace`), Unreal (pie-studio), emulators (BizHawk movies); input-replay regression checking (playcal); desync localisation and input shrinking (Desync Doctor, jfmherokiller state watches); semantic recording in web testing (Selenium IDE/Playwright); the academic confirmation that record/replay game testing is an established pattern.

**Would be new for ContinuityLab:** no verified public tool converts a recorded session into a **cross-version compatibility scenario** — i.e. a `cl-scenario/1` artefact (fixture + baseline/candidate versions + ordered *semantic* actions + contracts) that the engine then executes against two game builds and judges against behavioural contracts. Every recorder found operates at the input level within one project/build; none produces version-independent semantic action sequences, none binds a recorded session to save fixtures, and none feeds a contract evaluator. The **semantic-action layer is our existing asset**: `enumerate_actions`/`execute_action` already define a validated action catalog per game (`cl-game-profile/1`), and scenarios already consume `{action_id, params}` sequences. What's missing is (i) a recorder that captures sessions *at that semantic level* and (ii) a converter from session artefact → scenario.

**Critical design constraint (the reason raw input is the wrong primary substrate):** replaying raw input across versions requires determinism, the same build semantics and frame-accurate timing — it tests *one version against itself*. Semantic actions are version-independent and are exactly what our comparison/contract machinery consumes. Note also the patent exposure flagged in `PRIOR_ART.md` §7.6: CN115510454A (NetEase) covers replaying recorded real-player control data against target versions; a semantic-action recording→scenario pipeline differs materially (no control-data replay; scenarios re-execute through the adapter), but this should be noted for any future filing.

### 2.3 Design sketch (fits our architecture)

**Principle: record semantics, keep inputs as an optional debug layer.**

```
┌─ game side (reference adapter addon, extended) ─────────────────┐
│  Recording mode (autoload, alongside cl_adapter):               │
│   1. semantic action log — the game's action layer emits        │
│      (tick, action_id, params, result) for every semantic       │
│      action the player triggers (same code path execute_action  │
│      uses; the adapter already funnels actions through it)      │
│   2. observation snapshots — periodic observe_state during      │
│      play (drift detection + fixture candidate)                 │
│   3. (optional) raw input trace — tick-accurate InputEvent log  │
│      (jfmherokiller .gddemo pattern, MIT) for reproduction/     │
│      debugging only; NOT the scenario source                    │
│   → writes a cl-session/1 artefact (JSON, NDJSON-friendly)      │
└──────────────────────────────────────────────────────────────────┘
┌─ engine side (new, Python) ─────────────────────────────────────┐
│  continuitylab record convert <session.json>                    │
│   - validate semantic events against the target game's action   │
│     catalog (profile.actions); drop/flag unknown action_ids     │
│   - import the captured save into the Save Museum (existing     │
│     safe-import path) → fixture_id                             │
│   - emit cl-scenario/1: fixture_id + baseline/candidate         │
│     version ids (user-chosen) + ordered ActionSpec list +       │
│     contract set (user-chosen or default)                       │
│   - honest report: mapping coverage (% events mapped), unmapped │
│     segments, determinism warnings                              │
│  API: POST /api/recordings/convert (job) + GET status           │
└──────────────────────────────────────────────────────────────────┘
```

New schema (strict pydantic, versioned like everything else): `cl-session/1` — `{schema, recording_id, game_id, game_version, recorded_at, fixture_candidate (save bytes or museum ref), semantic_events: [{tick, action_id, params, ok, error}], input_trace? (opaque), observations? [{tick, hash}]}`. Untrusted-data rules apply on import (strict validation, no execution — consistent with SECURITY.md).

**Mapping strategy (the hard part, stated honestly):**

1. **Semantic-first (primary):** when the game's action layer is instrumented (our reference adapter does this for free — `execute_action` already routes through it), human play produces semantic events directly. Coverage depends on how much of play goes through the action layer vs raw engine input (movement, camera, UI pan may have no semantic equivalent). The converter reports coverage honestly; partial scenarios are allowed but labelled.
2. **Observation-inference (fallback, experimental):** infer candidate actions from observation deltas between snapshots. Ambiguous by nature (many action sequences yield the same delta); useful only as a suggestion layer, never as ground truth. **Defer** — research-grade, and the honest-outcome culture of the project (ADR-0006, explorer honesty) demands we not present inference as fact.
3. **Raw-input replay (out of scope for scenarios):** retained only as a debug/reproduction artefact per recording. If a game has *no* semantic action layer, the honest answer is "ContinuityLab cannot build a scenario from this recording" — not "we replayed your inputs".

**Dashboard integration:** a "Recordings" view (list sessions, convert → scenario preview → run), reusing the existing jobs/websocket progress pattern.

**Effort estimate:** ~10–15 dev-days (L) for the scoped version: recording mode in the reference adapter + `cl-session/1` schema + converter CLI/API + Save Museum import integration + dashboard view + tests (mock-adapter e2e: record → convert → run → verdict). The general raw-input→semantic inference layer is **deferred** (not estimated; research problem).

**Risks:**

| Risk | Severity | Mitigation |
|---|---|---|
| Semantic coverage gaps (player actions with no catalog equivalent) | High | Honest coverage reporting; scenarios may be partial but must be labelled; document that full coverage requires a well-designed action catalog (a game-design concern, not a tool bug). |
| Recorded sessions don't reproduce (non-determinism) | Medium | Scenarios re-execute through the adapter, not by input replay — non-determinism affects the *run*, which the engine already reports honestly (inconclusive/non_reproducible outcomes). |
| Ambiguity in observation-inferred actions | High | Inference is a suggestion layer only; converter never fabricates actions; defer to post-v0.2.0. |
| Patent exposure (CN115510454A replay-based regression) | Low-Medium | Our pipeline is semantic-action recording → scenario, not control-data replay; note in any filing; `PRIOR_ART.md` §7.6 already flags it. |
| Scope creep into a full TAS suite | Medium | v0.2.0 scope is recording→scenario conversion only; TAS-style stepping/editing explicitly out. |
| License hygiene if adapting jfmherokiller patterns | Low | MIT — adapt with attribution in THIRD_PARTY_NOTICES.md; do not vendor code without checking the repo's actual state (0 stars, early). |

### 2.4 Recommendation

**IMPLEMENT (scoped, semantic-first), ADAPT (input-trace layer), DEFER (general raw-input→semantic inference).**

Justification: the recording→scenario conversion is the capability that most extends our core value (it feeds the engine real player-derived scenarios instead of hand-written ones) and it is genuinely unclaimed in the verified prior art — every recorder stops at input-level replay within one build. But the feature is only sound if built on the **semantic action layer we already have**; building it on raw input would duplicate playcal/BizHawk-lineage tooling and inherit their determinism constraints. Scope v0.2.0 to the reference adapter + demo game (semantic-first recording, converter, honest coverage), adapt the MIT jfmherokiller recorder *patterns* for the optional input-trace debug layer, and defer observation-inference and general raw-input mapping until there is evidence they're needed. This is the highest-effort, highest-risk of the three; if v0.2.0 capacity is tight, it is the one to descope first (see summary).

---

## 3. Capability 3 — Visual behavioural contract builder

### 3.1 Prior-art survey

#### 3.1.1 Contract-testing tooling (how contracts are authored today)

- **Schemathesis** — <https://github.com/schemathesis/schemathesis> (MIT, 3879 stars, pushed 2026-12-10), docs <https://schemathesis.readthedocs.io/en/stable/> (200): property-based API testing generated *from* OpenAPI/GraphQL specs — the spec is the contract, authored as schema, not as visual rules. CLI-first (`st run`). Its commercial companion **Schemathesis.io** visualises *results*, not rule authoring (<https://github.com/schemathesis/schemathesis/blob/f35cec5adf3e5a2a8f576f48f7941453c97b0f7c/docs/service.rst>, "Schemathesis as a Service": visual navigation of test results, schema coverage "coming soon").
- **Dredd** — <https://dredd.io/en/latest/> (200), <https://github.com/apiaryio/dredd> (200): CLI contract testing of HTTP APIs against API Blueprint/JSON Schema expectations. Authoring is text/markup; no visual builder.
- **Postman** — assertions are JavaScript in the Scripts tab (`pm.test(...)`); the "Visualizer" feature renders Handlebars response templates. Verified: <https://learning.postman.com/docs/writing-scripts/script-references/test-examples/> (200). **No first-party visual rule/assertion builder exists** (a commercial competitor, EchoAPI, markets "visual assertions" — via a comparison blog, weak source; noted only as market signal).

**Lesson:** contract-testing tools overwhelmingly author contracts as *text/schema/code*; visual rule authoring is the exception, not the rule. Our `cl-contract/1` is already declarative JSON with a closed rule set — a good substrate for visual editing precisely because it is small and closed (ADR-0003).

#### 3.1.2 Visual rule / schema builders (the actual prior art for this feature)

| Project | License / signal | What it actually does (verified) |
|---|---|---|
| **react-jsonschema-form (rjsf)** — <https://github.com/rjsf-team/react-jsonschema-form> (Apache-2.0, 15955 stars), docs <https://react-jsonschema-form.readthedocs.io/en/latest/> (200) | Apache-2.0; very mature | React component that builds HTML forms **from a JSON Schema**; `uiSchema` controls rendering (widgets, order, labels). The reference pattern for schema-driven form editing in React. |
| **@jsonschema-editor/react / @jsonschema-editor/vue** — npm registry (MIT, v0.1.18) | MIT; new (2026) | "JSON Schema form editor and fillable form" — visual schema editing + generated forms for React/Vue 3. |
| **@crego/json-logic-builder** — npm registry (MIT, v1.0.1) | MIT | "A visual builder for JsonLogic rules with drag-and-drop support": React + Radix + dnd-kit; IF/THEN/ELSE conditional logic, comparison operators (=, !=, >, >=, <, <=, in), AND/OR/NOT combinators, nested conditions, read-only mode. The closest existing analogue to "visually compose a comparison rule". |
| **Drools Business Central guided rules** (IBM Business Automation Manager) — <https://www.ibm.com/docs/en/ibamoe/8.0.x?topic=services-designing-decision-service-using-guided-rules> (200) | proprietary (IBM) | UI-based **guided rules designer**: fields/options constrained by the underlying data model, rules compiled to Drools Rule Language. The enterprise precedent for "wizard-style rule authoring over a typed model" — exactly our situation (four rule kinds over a typed observation model). |
| **dmn-js / bpmn.io** (Camunda) — <https://github.com/bpmn-io/dmn-js> (377 stars, license NOASSERTION — source-available, verify before reuse), <https://bpmn.io/> (200) | source-available | Browser-based DMN editor: **decision tables**, DRDs, literal/boxed expressions, embeddable in web apps. The precedent for tabular rule editing. |
| **Axelor DMN visual editor** — <https://docs.axelor.com/studio/3.3/bpm-docs/DMN/dmn_visual_editor.html> (200) | (Axelor, open-source ERP) | React-based DMN editor on dmn-js: palette, properties panel, toolbar, grid↔editor integration. Shows the embed-in-dashboard pattern. |
| **plasmatic-engg** — npm user listing (via search snippet) | **unverified** | Claims a React JSONLogic rule builder with flow-diagram view and live execution tracing. **Not found in npm registry search on 2026-12-10** — excluded from claims; listed only as a lead. |

#### 3.1.3 Accessibility / UX considerations

- **W3C WAI-ARIA Authoring Practices Guide (APG)** — <https://www.w3.org/WAI/ARIA/apg/> (200): the canonical patterns for accessible forms, comboboxes, listboxes, tabs and alerts — directly applicable to rule-type pickers, path autocomplete and validation-error announcement. Our dashboard already carries an accessibility pass (DEVELOPMENT_STATUS Milestone 5); the contract builder must not regress it.
- Established UX lessons from the surveyed tools: guided/wizard authoring constrains users to valid states (Drools); drag-and-drop composition suits boolean combinators (@crego); schema-driven forms remove hand-writing entirely (rjsf) but struggle with discriminated unions and bespoke syntax; tabular editors suit uniform rule grids (dmn-js) but not heterogeneous rule kinds.

### 3.2 What already exists vs what ContinuityLab would add

**Already exists:** schema-driven form generation (rjsf, @jsonschema-editor), visual boolean-rule composition (@crego/json-logic-builder), guided rule wizards (Drools), embeddable rule editors (dmn-js/Axelor), result-visualisation platforms (Schemathesis.io).

**Would be new for ContinuityLab:** nothing in the verified prior art edits *behavioural compatibility contracts over game-state observations* — the rule kinds (pattern preservation with capture bindings, set comparisons over declared set paths, numeric deltas with excluded skeletons) and the waiver model are specific to us. But the *patterns* are all established; this is an integration/UX task, not a research task. Our current dashboard state (`dashboard/src/views/Contracts.tsx`, 131 lines) is a JSON textarea with debounced live validation against `POST /api/contracts/validate` — functional but hand-writing JSON, with no path assistance and no per-rule-type guidance.

### 3.3 Design sketch (fits our architecture)

**Recommended shape: bespoke structured editors per rule kind inside the existing dashboard, with the JSON editor kept as a two-way escape hatch.**

Why bespoke rather than a generic schema-form library (rjsf/@jsonschema-editor): `cl-contract/1` is a **discriminated union** (four rule kinds with mutually exclusive field sets — e.g. `value_compare` cross vs literal forms) plus a bespoke pattern syntax (`$qid` capture bindings, `$any`, conjunction semantics) that no generic JSON-Schema form library models well. Four closed kinds is a small, stable surface; hand-built forms give us type-safe fields, inline guidance and validation-message placement that rjsf would fight. (rjsf remains a reasonable *future* option if the schema grows many more kinds; not for v0.2.0.)

Components:

1. **Contract-level form:** `contract_id` (pattern-validated `[A-Za-z0-9][A-Za-z0-9._-]{0,63}`), `title`, `description`.
2. **Rule list editor:** add-rule picker (the four kinds, each with a one-line plain-language explanation from BEHAVIOUR_CONTRACTS.md); per-rule card with:
   - common fields: `rule_id`, `severity` (regression/warning/info), `description`, `rationale`;
   - **pattern_preservation:** when/then pattern editor. This is the hard 20%: start with (a) guided templates for the common shapes ("completed stays completed", "unlocked keeps flags") and (b) a nested key/value sub-editor with an "insert capture binding" control (`$name` key / `$name` value / `$any`), falling back to a JSON sub-textarea for complex patterns. Do not attempt a full visual pattern language in v0.2.0.
   - **value_compare:** form discriminator (cross vs literal), op dropdown (eq/ne/lt/lte/gt/gte/exists/missing), path inputs, literal value input (typed per op).
   - **set_compare:** `set_op` dropdown (superset/subset/equal/disjoint) + two path inputs.
   - **numeric_delta:** two (wildcard-capable) path inputs + tolerance number + `exclude_skeletons` list editor.
3. **Path assistance:** autocomplete over dotted paths sourced from the **game profile** (`set_paths`, `queries`, and the observation shape). Requires a small API addition: `GET /api/profiles/{game_id}/paths` (profiles already arrive via adapter `hello`; cache the declared profile per registered version). This is the single highest-UX-value piece — path typos are the dominant authoring error.
4. **Waiver editor:** structured form (rule_id picker from the contract's rules, justification ≥10 chars with counter, approved_by, date, optional expires, optional scope version-pairs/fixture-tags) — waivers are audit artefacts (BEHAVIOUR_CONTRACTS.md §4); structured editing prevents malformed ones.
5. **Live validation:** unchanged — the form serialises to `cl-contract/1` JSON and calls the existing `POST /api/contracts/validate`; server errors map back to field-level messages where the validator provides them.
6. **JSON escape hatch:** "Edit JSON" toggle; two-way sync with a single source of truth (form state → JSON on edit; JSON parse → form on toggle, with a merge warning if the JSON contains fields the forms don't model). Power users keep full control; the strict schema still gates everything.
7. **Optional dry-run (post-MVP):** `POST /api/contracts/{id}/dry-run` evaluating the contract against a mock-adapter session (the mock adapter already exists for tests) so authors get immediate behavioural feedback, not just schema validity. Estimate separately (~2–3 days); not required for v0.2.0.
8. **Accessibility:** WAI-ARIA APG patterns — labelled fields, `aria-describedby` validation messages, keyboard-navigable rule list, combobox patterns for path autocomplete, status conveyed without colour alone (consistent with the existing dashboard's verdict badges).

**API/engine changes required:** one new read endpoint (profile paths) for autocomplete; everything else reuses existing routes. No schema changes; no evaluator changes (ADR-0003 untouched).

**Effort estimate:** ~5–8 dev-days (M): four rule forms + waiver form + path autocomplete endpoint + two-way JSON sync + a11y pass + tests (form↔JSON round-trip tests; Playwright dashboard e2e extension). The pattern_preservation editor is the bulk of the estimate.

**Risks:**

| Risk | Severity | Mitigation |
|---|---|---|
| Pattern-syntax UX complexity (`$qid` bindings, conjunction semantics) | High | Templates + capture-insert control + JSON sub-editor fallback; document that complex patterns may be hand-written. |
| Form↔JSON sync drift (especially with the escape hatch) | Medium | Single source of truth + round-trip tests; warn on unmodelled fields. |
| Profile-paths endpoint depends on adapter `hello` having run | Low | Cache declared profiles per version; degrade gracefully to free-text paths when no profile is cached. |
| Schema evolution (cl-contract/2) | Low | Version-gate the editor; forms target the schema version they ship with. |
| Dependency weight / license (rjsf Apache-2.0, dmn-js NOASSERTION) | Low | Avoided entirely by bespoke forms; no new runtime dependencies. |

### 3.4 Recommendation

**IMPLEMENT (bespoke structured forms), do NOT adopt a generic schema-form library as a core dependency.**

Justification: hand-writing `cl-contract/1` JSON is the clearest authoring friction in the current product (the existing dashboard view proves the demand — it already ships live validation, i.e. people edit contracts in the browser); the rule set is small and closed, so bespoke forms are cheap, type-safe and dependency-free; every UX pattern needed is established prior art (guided wizards, schema-driven forms, visual rule composition) and none requires novel research. This is the lowest-risk, highest-certainty-value of the three capabilities and a natural fit for the existing React dashboard stack. The pattern editor's complexity is the only genuinely hard part and is mitigated by templates + JSON fallback.

---

## 4. Summary table

| # | Capability | Key prior art (verified) | What exists vs what we'd add | Effort | Risk | Recommendation |
|---|---|---|---|---|---|---|
| 1 | **Godot editor integration** | Godot editor-plugin docs (EditorPlugin/plugin.cfg/docks); godot-mcp family (MIT, editor↔external bridges); Godot Stagehand & UI Automation (MIT); Godot WRY/servo (webview); Unity Test Runner; Unreal Slate windows; rust-analyzer/godot-vscode-plugin (LSP pattern); **Godot Save Shape Check** (MIT editor plugin for a save-compat tool — closest analogue) | Editor-plugin mechanism + external-tool bridges are established; **no public tool surfaces cross-version compatibility runs/gates in the editor**. We add the workflow, not the mechanism. | **M** (~3–5 d) | Low-Med (editor API drift; main-thread discipline; process-launch trust already documented) | **IMPLEMENT** thin EditorPlugin dock (HTTP client of existing API); **DEFER** webview embed (needs ADR + evidence) |
| 2 | **Recording → semantic scenarios** | BizHawk TAS movies; jfmherokiller godot-demo-recorder (MIT); ro-nan recorder (no license); playcal (no license); Godot UI Automation & Stagehand (MIT); KeeVeeG/hybridindie godot-mcp input recording; Unity InputEventTrace; pie-studio (Unreal, no license); Klotho (Apache-2.0); Desync Doctor (MIT); Selenium IDE/Playwright codegen (semantic recording); Clickies (FDG 2026); GAS 2025 mapping study | Raw input record/replay is abundant **within one build**; **no tool converts a session into a cross-version semantic scenario** (fixture + versions + semantic actions + contracts). We add the semantic layer (our action catalog) + converter. | **L** (~10–15 d scoped) | Med-High (semantic coverage gaps; inference ambiguity; CN115510454A patent note; scope creep) | **IMPLEMENT scoped** (semantic-first recording in reference adapter + converter); **ADAPT** jfmherokiller MIT patterns for optional input-trace layer; **DEFER** raw-input→semantic inference |
| 3 | **Visual contract builder** | rjsf (Apache-2.0, 16k★); @jsonschema-editor/react+vue (MIT); @crego/json-logic-builder (MIT, visual rule composition); Drools Business Central guided rules; dmn-js/bpmn.io decision tables (source-available); Axelor DMN editor; Schemathesis/Dredd/Postman (text/schema/code authoring — no visual builders); WAI-ARIA APG | Schema-driven forms and guided rule wizards are established; **nothing edits behavioural compatibility contracts over game observations**. We add per-rule-kind forms + path assistance + waiver editor over our closed rule set. | **M** (~5–8 d) | Low-Med (pattern-editor complexity; form↔JSON sync; a11y) | **IMPLEMENT** bespoke structured forms (no generic schema-form dependency); keep JSON escape hatch; dry-run endpoint post-MVP |

**Suggested v0.2.0 ordering if capacity is constrained:** 3 (contract builder) → 1 (editor plugin) → 2 (recording). Capability 3 is lowest-risk/highest-certainty; 1 is cheap and high-discoverability; 2 is the most valuable *and* the most research-adjacent — scope it to the demo game or defer it whole rather than shipping a half-covered semantic mapper.

---

## 5. References (all inspected 2026-12-10)

**Godot / editor integration**
- <https://docs.godotengine.org/en/stable/tutorials/plugins/editor/making_plugins.html> · <https://docs.godotengine.org/en/stable/classes/class_editorplugin.html> · <https://docs.godotengine.org/en/stable/classes/class_editordock.html> · <https://docs.godotengine.org/en/stable/tutorials/plugins/editor/index.html>
- <https://github.com/hybridindie/godot-mcp> · <https://pypi.org/project/godot-editor-mcp/> · <https://github.com/KeeVeeG/godot-mcp> · <https://github.com/hi-godot/godot-ai> · <https://github.com/rayxuln/hastur-operation-plugin>
- <https://godotengine.org/asset-library/asset/5440> (Stagehand) · <https://github.com/mrf/godot-stagehand> · <https://godotengine.org/asset-library/asset/4665> (UI Automation) · <https://github.com/graydwarf/godot-ui-automation>
- <https://godotengine.org/asset-library/asset/3426> (Godot WRY) · <https://github.com/doceazedo/godot_wry> · <https://store.godotengine.org/asset/shiena/godot-servo/> · <https://store.godotengine.org/asset/karrden/godot-save-shape-check/>
- <https://forum.godotengine.org/t/include-the-tas-tools-assisted-to-godot-engine/139392>

**Cross-engine analogues**
- <https://docs.unity3d.com/Manual/test-framework/test-framework-introduction.html> · <https://dev.epicgames.com/documentation/en-us/unreal-engine/slate-editor-window-quickstart-guide-for-unreal-engine> · <https://rust-analyzer.github.io/book/> · <https://github.com/godotengine/godot-vscode-plugin>

**Recording / replay**
- <https://tasvideos.org/BizHawk/FAQ> · <https://github.com/jfmherokiller/godot-demo-recorder> · <https://github.com/ro-nan/godot-demo-recorder> · <https://pypi.org/project/playcal/>
- <https://docs.unity3d.com/Packages/com.unity.inputsystem%401.6/api/UnityEngine.InputSystem.LowLevel.InputEventTrace.ReplayController.html> · <https://github.com/db-lyon/pie-studio> · <https://godotengine.org/asset-library/asset/5234> (Klotho)
- <https://www.selenium.dev/documentation/ide/> · <https://playwright.dev/docs/codegen> · <https://dl.acm.org/doi/10.1145/3815598.3815712> (Clickies; abstract via search) · <https://dl.acm.org/doi/abs/10.1109/GAS66647.2025.00006> (GAS 2025 mapping; abstract via search) · <https://dblp.org/db/conf/icse-gas/icse-gas2025.html>

**Contract builders**
- <https://github.com/schemathesis/schemathesis> · <https://schemathesis.readthedocs.io/en/stable/> · <https://github.com/schemathesis/schemathesis/blob/f35cec5adf3e5a2a8f576f48f7941453c97b0f7c/docs/service.rst>
- <https://dredd.io/en/latest/> · <https://github.com/apiaryio/dredd> · <https://learning.postman.com/docs/writing-scripts/script-references/test-examples/>
- <https://github.com/rjsf-team/react-jsonschema-form> · <https://react-jsonschema-form.readthedocs.io/en/latest/> · npm registry: `@jsonschema-editor/react`, `@jsonschema-editor/vue`, `@crego/json-logic-builder` (all MIT)
- <https://www.ibm.com/docs/en/ibamoe/8.0.x?topic=services-designing-decision-service-using-guided-rules> · <https://github.com/bpmn-io/dmn-js> · <https://bpmn.io/> · <https://docs.axelor.com/studio/3.3/bpm-docs/DMN/dmn_visual_editor.html>
- <https://www.w3.org/WAI/ARIA/apg/>

**Internal anchors:** `ARCHITECTURE.md` · `docs/ADAPTER_PROTOCOL.md` · `docs/BEHAVIOUR_CONTRACTS.md` · `docs/adr/0001…0006` · `docs/PRIOR_ART.md` · `DEVELOPMENT_STATUS.md` · `SECURITY.md`
