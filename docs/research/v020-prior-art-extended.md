# ContinuityLab — v0.2.0 Extended Prior-Art & Design Investigation

**Date:** 2026-12-10
**Author:** research-extended (research specialist, delegated by lead)
**Scope:** Prior-art survey and design investigation for **eight v0.2.0-alpha capability candidates** (numbered 4–11), each mapped onto ContinuityLab's existing architecture.
**Companion document:** [`docs/PRIOR_ART.md`](../PRIOR_ART.md) covers the *core* positioning (SaveCompat, Desync Doctor, Godot Demo Recorder, Quest'n'Click, differential testing, MBT, stateful PBT, delta debugging, save-migration testing). This document does **not** repeat that material; it extends into the eight capability areas below.
**Status:** Verified research snapshot. Every named project links to a URL actually retrieved on 2026-12-10. Facts taken only from a search-result excerpt (rather than a directly fetched page) are marked *(via search snippet)*. This is not a legal opinion and not an exhaustive landscape survey; absence of evidence is not evidence of absence.

---

## 0. Method and verification standard

Research performed 2026-12-10 with the built-in `web_search` tool (targeted queries per capability) plus direct page retrieval where a claim was load-bearing. Verification standard, inherited from [`docs/PRIOR_ART.md`](../PRIOR_ART.md) §2:

- A project is **verified** when its repository / package / documentation page was retrieved and its described capabilities, license and scope read directly.
- Facts sourced only from a search-result excerpt are marked *(via search snippet)*.
- Inferences and design proposals are labelled as such.
- Licenses relevant to an "adapt" recommendation were checked against package metadata / LICENSE files where possible.

**Architecture grounding.** Design sketches reference the *actual* current codebase, inspected directly for this document:

- Adapter protocol `cl_protocol: 1` — methods `hello`, `health`, `load_save`, `migrate_save`, `enumerate_actions`, `observe_state`, `execute_action`, `checkpoint`/`restore_checkpoint`, `terminate` ([`docs/ADAPTER_PROTOCOL.md`](../ADAPTER_PROTOCOL.md)); the optional `checkpoint`/`restore_checkpoint` pair (§3.8) captures *in-memory* state for exploration, **not** a persisted save fixture.
- Save Museum — write-once, content-addressed fixtures (`museum/fixtures/<id>/<sha256>.bin`), SQLite metadata, hash verified on read (ADR-0005; `src/continuitylab/museum/`).
- SQLite schema (`src/continuitylab/museum/database.py`) **already contains** a `compatibility_history` table (`fixture_id`, `candidate_version_id`, `run_id`, `verdict`, `created_at`) with an index on `fixture_id`, plus `runs`, `fixtures`, `versions`, `contracts`, `scenarios` tables, and a `history_for_fixture()` accessor.
- FastAPI routes (`src/continuitylab/api/routes.py`) already expose `/fixtures`, `/fixtures/{id}`, `/fixtures/{id}/history`, `/runs`, `/gate`, `/explore`, `/ws`, etc.
- Report generation (`src/continuitylab/reports/generator.py`) **already produces** Markdown, JSON and a **self-contained HTML** report (`generate_html`) from the persisted `RunRecord`.
- Contracts (`cl-contract/1`, ADR-0003) are declarative JSON with a closed rule evaluator and waivers; the game profile (`cl-game-profile/1`) declares queries, set-paths and the action catalog as **data, never code**.
- Game versions are maintained as **git tags** and materialised by `scripts/materialise_versions.sh` (ADR-0004); `continuitylab gate` has stable exit codes (0 pass / 1 regression / 2 usage / 3 execution / 4 inconclusive).

These existing hooks materially lower the effort of several capabilities and are called out explicitly below.

---

## Capability 4 — Automatic historical save checkpoints

**Goal:** automatically capture save snapshots at meaningful moments (version upgrades, milestones) into the Save Museum as immutable hash-verified fixtures.

### 4a. Prior-art survey

**Automatic / periodic save capture (consumer tools):**

- **game-save-manager** (`mcthesw`) — <https://github.com/mcthesw/game-save-manager>. A game-save manager with *configurable retention limit for automatic backups* and *snapshot management features with branching support*; preserves file timestamps during backup/restore *(features via search snippet from the project's release notes; repo page retrieved but truncated)*. Demonstrates the "automatic backup + retention + snapshot branch" pattern for player saves.
- **ScumBag** (`rthomasv3`) — <https://github.com/rthomasv3/ScumBag>. "Automatically backs up your save files at a given interval and lets you restore to any point"; only backs up when files actually change; reads Steam libraries to find games; *takes a screenshot of the game window when the save file changes* *(via search snippet)*. Closest consumer analogue to "checkpoint at a meaningful moment + capture evidence".
- **FolderRewind** (`Leafuke`) — <https://github.com/Leafuke/FolderRewind>. WinUI/.NET backup tool for documents/engineering/game saves; interval, scheduled and *conditional* (file-release trigger) automatic backups; Full/Smart(incremental)/Rolling archive modes *(via search snippet)*. Evidence of trigger-based automatic versioned capture as a recognised pattern.
- **RetroArch rewind / autosave** — <https://raw.githubusercontent.com/libretro/RetroArch/master/config.def.h>. `rewind_enable` maintains a rolling save-state buffer (`rewind_buffer_size`, `rewind_granularity`) for time-rewind; `autosave_interval` "saves non-volatile SRAM at a regular interval" *(retrieved)*. Canonical example of *automatic periodic state snapshotting* in an emulator frontend.

**Immutable / versioned fixture stores (the "museum" side):**

- **Delta Lake time travel** — <https://learn.microsoft.com/en-gb/training/modules/use-delta-lake-azure-databricks/05-data-versioning-and-time-travel-in-delta-lake>. Each transaction gets a unique, **immutable** version number; a transaction log acts as a ledger of every change; `DESCRIBE HISTORY` lists all versions with timestamps/operations; `VERSION AS OF` / `TIMESTAMP AS OF` revisit any point *(retrieved)*. The strongest data-engineering analogue of "immutable hash-verified snapshots + a history ledger".
- **Software Heritage** — <https://docs.softwareheritage.org/devel/swh-storage/index.html>. Long-term archive of source code stored content-addressed in an object store with metadata *(retrieved)*; precedent for a durable, integrity-checked archive of artefacts.
- **DVC (Data Version Control)** — <https://s.dvc.org/start>. "Git for data": tracks large datasets/checkpoints/models alongside code, content-addressed, git-like checkout *(retrieved)*.
- **golden / snapshot testing** — `franiglesias/golden` (Go) — <https://pkg.go.dev/github.com/franiglesias/golden>. Persists the output of the current behaviour as a "snapshot"/golden master, then verifies later runs match it *(retrieved)*. The testing-side analogue of an immutable expected-output fixture.

**In-engine autosave/checkpoint systems (game side):**

- **SavePoint** (Unity Asset Store) — <https://assetstore.unity.com/packages/tools/utilities/savepoint-save-load-system-387160>. "Save slots, quick save, **rotating autosaves and checkpoints**" with reusable saveable components *(via search snippet)*.
- **Engraver** (Unity Asset Store) — <https://assetstore.unity.com/packages/tools/game-toolkits/engraver-saving-system-393208>. Crash-safe atomic writes, **save history, versioning & migration** so old saves keep loading *(via search snippet)*. Shows save-history/versioning is a first-class concern in shipped-game tooling.

### 4b. Existing vs ContinuityLab-added value

- **Already exists in ContinuityLab:** the Save Museum *is* an immutable, hash-verified, content-addressed fixture store with SQLite provenance metadata (ADR-0005) — functionally comparable to the "museum" half of Delta Lake / Software Heritage, but scoped to game saves. `scripts/capture_fixtures.py` already captures historical saves *through gameplay* for the demo game, and the adapter's `execute_action` supports `save_game`-style actions that return a `save_path` (ADAPTER_PROTOCOL §3.7).
- **Genuinely missing:** the **automatic trigger**. Today capture is a manual/scripted step. No mechanism captures a fixture *because* a version was registered, a milestone tag was cut, or a schedule fired, and files it into the museum with provenance.
- **Added value of automating it:** the museum's value grows passively over time; every version upgrade and milestone accrues a verified historical corpus without manual effort, which directly feeds Capability 7 (batch/matrix testing) and Capability 8 (compatibility history). This is a *combination* value, not a new primitive.

### 4c. Design sketch

- **Checkpoint policy** in `continuitylab.json` (project config): declarative triggers, e.g. `{"on": "version_registered" | "milestone_tag" | "schedule", "actions": ["save_game"], "tags": ["auto", "v1.2"], "retain": N}`. Data-only, consistent with the project's "config is data" stance.
- **Capture flow:** on trigger, start the candidate adapter, `load_save` the latest relevant fixture (or a seeded state), execute the declared save action(s), read the returned `save_path`, then import the file through the **existing safe-import path** (`museum/imports.py`) so it becomes a write-once, sha256-addressed fixture with provenance `{"trigger": "...", "source_version": "...", "captured_at": "..."}`.
- **Reuse, don't reinvent:** the adapter `checkpoint`/`restore_checkpoint` methods (§3.8) are for *in-memory* exploration rewind and should **not** be conflated with persisted save fixtures; keep them separate.
- **API/dashboard:** `POST /api/checkpoints/policy`, a "Checkpoints" panel listing auto-captured fixtures with trigger provenance; reuse the existing Museum views.
- **Effort:** **M** (~2–4 days). Most plumbing exists (safe import, museum DB, adapter save action); the new work is the trigger engine + policy schema + provenance fields.
- **Risks:** (1) defining "meaningful moment" triggers that don't spam the museum (mitigate with retention + dedup-by-hash, which the content-addressed store already gives); (2) save-file size growth; (3) provenance accuracy if a trigger fires against the wrong state. Low security risk — capture goes through the existing validated import path.

### 4d. Recommendation — **IMPLEMENT**

High value, low architectural risk, and it *compounds*: an automatically-growing museum is the fuel for Capabilities 7 and 8. Prior art (Delta Lake time travel, game-save-manager/ScumBag/RetroArch autosave) confirms the automatic-snapshot + immutable-store pattern is sound and well understood. Scope the first iteration to two triggers only (`version_registered`, `milestone_tag`).

---

## Capability 5 — Side-by-side visual regression playback

**Goal:** play a recorded scenario against baseline and candidate builds simultaneously with visual comparison (screenshots/frames per step).

### 5a. Prior-art survey

**Visual regression testing (web/UI):**

- **BackstopJS** (`garris`) — <https://github.com/garris/BackstopJS>. "Automates visual regression testing … comparing screenshots over time"; `backstop init/test/approve`; reference vs test screenshots with an in-browser **visual diff inspector** and a scrubber; MIT license *(repo + license verified)*.
- **Percy** (BrowserStack) — SaaS visual testing; SDK plugs into Storybook/Playwright/Selenium, cloud renders and diffs, AI-assisted triage, PR status checks *(positioning via search snippet from a third-party research doc)*.
- **Chromatic** — SaaS, Storybook-native; stores baselines server-side, compares each build against the last approved; "Story Modes" multiply baselines by viewport/theme/locale *(via search snippet)*.
- **Argos** — SaaS/open-source visual testing (named in the task; ecosystem surveys list it alongside Percy/Chromatic/BackstopJS).
- **Playwright `toHaveScreenshot()`** — captures a baseline screenshot on first run and compares subsequent runs; pixel-level differences fail the test *(retrieved via Microsoft docs excerpt)*. Playwright also ships an HTML report (see Capability 10).
- **jest-image-snapshot** — snapshot testing for images (named in ecosystem surveys).

**Image-diff engines (the comparison layer):**

- **pixelmatch** (`mapbox`) — <https://www.npmjs.com/package/pixelmatch>. "Pixel-level image comparison … accurate anti-aliased pixels detection and perceptual color difference metrics"; implements OKLab colour space + HyAB metric; ISC license; zero deps, Node + browser *(retrieved)*.
- **odiff** (`dmtrKovalenko`) — MIT; `compare(a, b, …)` + `ODiffServer`; described in a visual-diff research doc alongside pixelmatch *(via search snippet)*.

**Game replay / frame-accurate playback:**

- **Photon Quantum replays** — <https://doc.photonengine.com/…/quantum/v1/manual/replay_notes>. "An unaltered compiled application that re-runs the game simulation with the exact same input … and game assets, from a recorded session"; determinism makes playback reproduce results *(retrieved)*.
- **raylib automation** — <https://docs.rs/raylib/6.0.0/raylib/core/automation/index.html>. "Event recording and playback for deterministic input replay … captured into an `AutomationEventList`, persisted to disk, and replayed frame-by-frame. Useful for scripted demos, regression tests" *(retrieved)*.
- **TAS / emulator movie formats** — BizHawk `.bk2`, FCEUX `.fm2/.fm3`, etc.; per-frame controller input + ROM hash for verification (documented in the `Nexen` engine's movie/TAS subsystem) *(via search snippet)*.
- **Godot Demo Recorder** (`jfmherokiller`) — see [`docs/PRIOR_ART.md`](../PRIOR_ART.md) §3.2: tick-by-tick input record/replay with state-watch checksums and first-desync-tick detection.

### 5b. Existing vs ContinuityLab-added value

- **Already exists:** ContinuityLab already executes a scenario's semantic actions on **both** versions and collects per-step observations, with a dashboard "side-by-side timeline" and "state diff viewer" (DEVELOPMENT_STATUS Milestone 5). The *semantic* side-by-side comparison is built.
- **Genuinely missing:** **visual frames**. The adapter protocol has no frame/screenshot capture method, and observations deliberately exclude "volatile/rendering data" (ADAPTER_PROTOCOL §3.6). There is no per-step image, no pixel diff, no visual playback.
- **Added value:** a visual layer would make divergences *legible* to humans (a picture of the broken quest UI beats a JSON diff) and would pair naturally with Capability 10 (embed the frames in the HTML report). But it is **orthogonal** to the core semantic-contract thesis.

### 5c. Design sketch (if pursued)

- **Protocol change:** add an optional capability `frame_capture` and a method `capture_frame` (params: `{}`; result: `{image_base64 | path, width, height}`), gated behind `hello.capabilities`. This is a **protocol version-relevant addition** (ADAPTER_PROTOCOL §2/§3) and needs a Godot reference implementation (viewport `get_texture().get_image()` → PNG).
- **Capture policy:** capture only at meaningful steps (e.g. before/after the first-divergence step, or every N steps) to bound storage — never every frame.
- **Diff engine:** reuse **pixelmatch** (ISC) or **odiff** (MIT) for the per-step visual diff; do not build a diff algorithm.
- **Storage:** frames are *run artefacts*, not museum fixtures — store under `runs/<run_id>/frames/` and reference them from the run record; keep them out of the immutable museum (they are derived, not historical evidence).
- **Dashboard:** a "visual playback" panel with a scrubber across steps showing baseline vs candidate frames + diff overlay (BackstopJS-style).
- **Effort:** **L–XL** (~1–2+ weeks). The protocol method + Godot capture + storage + dashboard viewer + diff integration is a substantial vertical slice, and rendering non-determinism (animation, particles) adds noise.
- **Risks:** (1) **scope creep** into building a full visual-regression product (a mature, crowded field — BackstopJS/Percy/Chromatic already own the web-UI niche); (2) rendering non-determinism produces false-positive visual diffs unless the game is frozen/deterministic during capture (ties to Capability 9); (3) storage growth; (4) protocol surface increase.

### 5d. Recommendation — **DEFER** (or scope to a minimal "divergence screenshot")

The core thesis is *semantic* compatibility, and the semantic side-by-side already exists. Full visual regression playback is high-effort, risks competing with mature dedicated tools, and depends on determinism work (Capability 9) landing first. **Recommended:** defer the full feature; if the team wants a visual aid, implement a *narrow* "capture a frame at the first-divergence step for both versions, embed in the report" enhancement (subset of 5c) as a stretch goal, reusing pixelmatch for the diff. Do **not** attempt to replicate BackstopJS/Percy.

---

## Capability 6 — Quest dependency and progression visualisation

**Goal:** graph visualisation of quest/progression dependencies from game data.

### 6a. Prior-art survey

**Quest / dialogue graph authoring & visualisation tools:**

- **NodeCanvas** (Unity) — <https://assetstore.unity.com/packages/tools/visual-scripting/nodecanvas-14914>. Visual scripting with three switchable modules: reactive **behaviour trees**, **hierarchical state machines**, and **multi-character dialogue trees**; a node editor with undo/redo, minimap, JSON import/export, sub-graph nesting *(via search snippet)*. A production-grade example of graph-based game-logic authoring.
- **BLUE — Godot Quest Editor Addon** — <https://store.godotengine.org/asset/tomazod/blue-godot-quest-editor-addon/>. "Visual quest graphs with dialogue, choices, IF/ELSE conditions, and nested quests", variables, screenplay + timeline editors *(retrieved)*. Direct Godot-side prior art for visual quest graphs.
- **Quest Manager for Godot 4** (`hellboy-heaven`) — <https://store.godotengine.org/asset/hellboy-heaven/questmanager/>. "Visual Quest Graph" node-based editor, **stage action graphs**, **event-driven dependencies** between action nodes *(retrieved)*.
- **Questify** (`deanljohnson`) — <https://github.com/deanljohnson/Questify>. A *procedural quest generator* in JavaScript (generates quest structures from entity lists) *(retrieved)* — note: generation, not visualisation; a name collision with the Minecraft "Questify" quest-system mod *(via search snippet)*.
- **articy:draft X** — <https://www.articy.com/en/>. Commercial narrative-design tool; nested **Flow View** for branching stories, auto-layout, version control, Unity/Unreal integrations *(retrieved)*. The commercial reference for large-scale narrative flow graphs.
- **Ink** (inkle), **Yarn Spinner**, **Twine** — narrative authoring tools; Ink is a writer-first scripting language (knots/stitches/diverts), Yarn Spinner and Twine model conversations as node graphs *(retrieved via a dialogue-tools reference)*.

**Graph rendering / layout libraries (the dashboard side):**

- **Cytoscape.js** — <https://js.cytoscape.org/> / <https://github.com/cytoscape/cytoscape.js>. "Graph theory (network) library for visualisation and analysis"; **MIT** for core + first-party extensions; used in production *(license verified)*.
- **React Flow** (`@xyflow/react`) — <https://reactflow.dev/>. "Customizable React component for building node-based editors and interactive diagrams"; **MIT** (attribution shown unless Pro subscription) *(license verified)*. Natural fit for the existing React/TS dashboard.
- **dagre** — <https://github.com/cpettitt/dagre>. Client-side **directed-graph layout** (Sugiyama layered); **MIT** *(license verified)*.
- **elkjs** (Eclipse Layout Kernel JS) — <https://rtsys.informatik.uni-kiel.de/~biblio/downloads/papers/arxiv23c.pdf>. Compound-graph layered layout; **EPL-2.0** (weak copyleft) *(license verified)*.
- **Sigma.js + graphology** — <https://www.sigmajs.org/>. Graph rendering on top of the graphology data structure; supports GEXF/JSON/CSV *(retrieved)*.
- **Mermaid** — <https://mermaid.js.org/>. "Diagrams … using text and code"; Markdown-inspired definitions rendered in the browser; `py2mermaid` generates Mermaid from Python *(retrieved)*. Useful for *static, report-embedded* dependency diagrams.

### 6b. Existing vs ContinuityLab-added value

- **Already exists:** the demo game has real quest progression (`quests.<id>.status/stage` in observations), and the game profile declares semantic **queries** (`quest_status`) as data (ADAPTER_PROTOCOL §5). The dashboard already renders run timelines and state diffs.
- **Genuinely missing:** a **dependency graph** of quests/progression and a way to **overlay runtime compatibility state** on it (which quests are completed/active/broken, and how that differs baseline vs candidate).
- **Added value:** this is the most *demo-compelling* capability — it turns the abstract "quest progression regression" (the v1.1 `restore_power`/`scan` bug in DEVELOPMENT_STATUS) into a visible graph where the broken dependency lights up. It also reuses the contract story: a `pattern_preservation` rule ("completed quests stay completed") can be visualised as a graph edge that turned red.

### 6c. Design sketch

- **Declarative quest graph in the game profile:** extend `cl-game-profile/1` (or add a sibling `cl-quest-graph/1`) with a **data-only** node/edge description: `{"nodes": [{"id": "q_reactor", "title": "...", "requires": ["q_power"], "unlocks": ["scan"]}], "edges": [...]}`. This honours ADR-0003 (data, never code) and keeps the graph engine-agnostic.
- **Derivation (optional):** where a game stores quest prerequisites in its own data, a small adapter-side exporter can emit the graph; otherwise authors maintain it declaratively. Keep it optional so the core engine never interprets game internals.
- **API:** `GET /api/quest-graph` (returns the declared graph +, per run, the observed status of each node from baseline/candidate observations).
- **Dashboard:** a new "Quest Graph" view using **React Flow** (MIT, fits the existing React/TS stack) with **dagre** (MIT) for layered auto-layout; colour nodes by observed status (completed/active/locked/failed) and by baseline-vs-candidate divergence; click a node to jump to the run step where its contract first fired.
- **Report integration:** emit a **Mermaid** (or static SVG) rendering of the graph into the HTML report (Capability 10) so dependency state travels with the evidence.
- **Effort:** **M** (~3–5 days). Graph schema + API + one dashboard view; React Flow/dagre are drop-in.
- **Risks:** (1) authoring burden to keep the declared graph in sync with real game quest data (mitigate with an optional exporter + a validation test); (2) graph size for large games (mitigate with filtering/clustering); (3) React Flow attribution policy (keep attribution or subscribe — minor).

### 6d. Recommendation — **IMPLEMENT**

Strong value-to-effort ratio and high demonstrability. It reuses existing observation data and the contract model, fits the React dashboard naturally, and uses only MIT-licensed libraries (React Flow, dagre, Cytoscape.js). Recommended as a flagship v0.2.0 dashboard feature. Start with React Flow + dagre; consider Cytoscape.js only if analysis (not just rendering) is needed later.

---

## Capability 7 — Batch compatibility testing across historical saves

**Goal:** run a scenario/contract suite across many imported save fixtures (matrix runs) with aggregate reporting.

### 7a. Prior-art survey

- **pytest parametrise + xdist** — `@pytest.mark.parametrize` for data-driven test matrices; `pytest-xdist` for parallel execution (`pytest -n auto`) *(retrieved via multiple sources)*. The Python-native pattern for fixture-driven test grids.
- **GitHub Actions matrix strategy** — `jobs.<id>.strategy.matrix` creates one job per variable combination (e.g. versions × OS) *(retrieved)*. The CI pattern for "run the suite across a matrix".
- **Save Compatibility Tester** (Kordzor, Unity) — <https://assetstore.unity.com/packages/tools/utilities/save-compatibility-tester-save-migration-regression-testing-402638>. "Keep anonymized save files from previous releases as fixtures … and **test every historical save from one window**. The tool reports whether each save passed, produced a warning, or failed" *(retrieved)*. **The closest commercial analogue** to batch-across-historical-saves — but it tests the save loader/migration, not gameplay continuation (see [`docs/PRIOR_ART.md`](../PRIOR_ART.md) §4.5).
- **Wrye Bash "Saves" tab** — <https://github.com/wrye-bash/wrye-bash>. Manages game saves (`.ess`), `.bak` backups and mod "cosaves" (`.pluggy/.obse/.skse`) in a list UI *(retrieved)*. Evidence that save-corpus management is a first-class concern in modding tooling (the "save-compatibility matrix in modding tools" the task asks about); it manages/inspects saves rather than running a behaviour matrix.
- **Python multi-version CI matrix** — standard practice of testing a package across interpreter versions via matrix *(retrieved)*.

### 7b. Existing vs ContinuityLab-added value

- **Already exists:** single runs are orchestrated end-to-end (scenario × fixture × version pair → verdict), persisted to SQLite + `runs/<run_id>/`, and the `compatibility_history` table already records `(fixture, candidate_version, run, verdict)` over time. A bounded `ThreadPoolExecutor(max_workers=2)` already runs background jobs.
- **Genuinely missing:** **matrix orchestration** (fan a scenario/contract suite across *many* fixtures and/or *many* version pairs in one operation), **aggregate reporting** (a grid/matrix of verdicts), and bounded **parallelism** across runs.
- **Added value:** "does this candidate build keep *every* historical save playable?" is the single most important question for a save-compatibility tool, and answering it as one aggregate matrix (rather than N manual runs) is a clear, high-value capability. The museum + history table are exactly the right substrate.

### 7c. Design sketch

- **Matrix definition:** a new declarative `cl-matrix/1` (or a `matrix` section in project config): `{"scenarios": [...], "fixtures": {"tags": ["quest"], "limit": N} | [ids], "version_pairs": [["outpost7-1.0","outpost7-1.2"], ...], "contracts": [...]}`. Data-only.
- **Runner:** a `MatrixRunner` service that enumerates the cross-product, enqueues each cell as a job on the existing `JobManager`/executor, and records each cell's verdict into `compatibility_history` (reuse the existing table). Respect a configurable concurrency cap (start at 2–4; game launches are heavy).
- **Aggregate report:** a new `generate_matrix_report()` producing a **verdict grid** (fixtures × version pairs) with per-cell verdict, first-divergence summary and links to each run; emit Markdown/JSON/HTML (reuse `reports/generator.py`).
- **API/dashboard:** `POST /api/matrix` (202 + job), `GET /api/matrix/{id}` (status + grid), a "Compatibility Matrix" dashboard view rendering the grid with colour-coded verdicts and drill-down to run detail.
- **Effort:** **M** (~3–5 days). Orchestration + aggregate report + one view; the per-cell run machinery already exists.
- **Risks:** (1) **runtime explosion** — fixtures × pairs × game launches can be slow; mitigate with concurrency caps, fixture sampling/tags, and caching by `(fixture_hash, version_pair, scenario_hash)`; (2) partial-failure handling (one cell erroring must not abort the matrix — record `inconclusive`/`error` per cell, consistent with the honesty invariant); (3) executor saturation (the current `max_workers=2` may need revisiting for matrix throughput).

### 7d. Recommendation — **IMPLEMENT**

High value, builds directly on existing run/history machinery, and is the natural "scale" companion to the core loop. Prior art (pytest matrices, CI matrix strategy, Save Compatibility Tester's "test every historical save") confirms the pattern and shows the demand. Recommended as a v0.2.0 headline capability, paired with Capability 8 (the matrix is a snapshot of the history ledger).

---

## Capability 8 — Compatibility history across game versions

**Goal:** a timeline/history view of which versions passed which contracts over time (compatibility ledger).

### 8a. Prior-art survey

**Migration "history ledger" tables (closest structural analogue):**

- **Flyway** — maintains a `flyway_schema_history` metadata table recording applied migrations (success flag, execution time, checksum) *(retrieved via a migration-tooling comparison)*.
- **Liquibase** — `DATABASECHANGELOG` (changelog of applied changesets) plus a separate `DATABASECHANGELOGLOCK` table *(retrieved)*.
- **Prisma Migrate** — `_prisma_migrations` table with a multi-statement progress counter for partial-apply detection *(retrieved via a ledger-schema research note)*.
- A survey of migration systems concludes: "Every migration system studied maintains at least a 'which migrations were applied' record in the database" *(via search snippet)*. This is exactly the "ledger" concept ContinuityLab needs.

**Compatibility matrices / support tables:**

- **MDN Browser Compatibility Data (BCD)** — <https://chromium.googlesource.com/external/github.com/mdn/browser-compat-data/>. "Machine-readable browser … compatibility data for Web technologies … used in MDN Web Docs, CanIUse, Visual Studio Code, WebStorm" *(retrieved)*. The canonical machine-readable compatibility matrix.
- **Can I Use** — the consumer-facing browser-support table built on BCD *(named in the task; referenced by BCD)*.
- **buf breaking** — <https://github.com/bufbuild/buf> (via PyPI `buf-bin`). "Breaking-change detection … run `buf breaking` against Git, a BSR module, a tarball … before merge" *(retrieved)*. Detects *which* schema changes break compatibility between versions — a compatibility-gate analogue.

**Timeline UIs:**

- **vis-timeline** — <https://github.com/visjs/vis-timeline>. "Interactive visualization chart to visualize data in time … items can take place on a single date, or have a start and end date"; **dual-licensed Apache-2.0 OR MIT** *(license verified)*.
- **TimelineJS** (Knight Lab) — narrative timeline visualisation (named in the task; not separately fetched here).

### 8b. Existing vs ContinuityLab-added value

- **Already exists — unusually far:** the SQLite schema **already has** a `compatibility_history` table (`fixture_id`, `candidate_version_id`, `run_id`, `verdict`, `created_at`) with an index, a `history_for_fixture()` accessor, and a `GET /fixtures/{id}/history` endpoint. The data layer for a compatibility ledger is **already built**; the Save Museum view already shows per-fixture history (DEVELOPMENT_STATUS Milestone 5).
- **Genuinely missing:** the **aggregate timeline/matrix view** across *versions and contracts over time* (not just per-fixture), trend detection ("v1.1 regressed `abilities-never-lost`, v1.2 fixed it"), and a ledger-style audit trail.
- **Added value:** a compatibility ledger answers "over the project's history, which (version, contract) pairs have been green/red, and when did that change?" — the governance/audit view that makes the tool trustworthy for release decisions.

### 8c. Design sketch

- **Data:** extend (or add a view over) the existing `compatibility_history` table; optionally add `contract_id`/`rule_id` columns so history can be sliced *per contract* (currently it is per-run verdict). A small additive migration in `museum/database.py` `_migrate()`.
- **API:** `GET /api/history` (aggregate: version pairs × contracts × verdicts over time), `GET /api/history/timeline`, `GET /api/history/matrix`.
- **Dashboard:** a "Compatibility History" view with (1) a **timeline** of runs/verdicts (vis-timeline, Apache-2.0/MIT, or a lightweight custom D3/SVG timeline to avoid a dep), (2) a **version × contract matrix** (rows = candidate versions, cols = contracts/rules, cells = latest verdict + trend arrow), (3) drill-down to the run behind any cell.
- **Report integration:** emit a history/matrix section into the HTML report (Capability 10).
- **Effort:** **S–M** (~1–3 days). The ledger data + per-fixture history already exist; the work is aggregation queries + one or two dashboard views.
- **Risks:** (1) low — additive schema change and read-only views; (2) keeping per-contract history bounded as runs accumulate (paginate/aggregate); (3) if `vis-timeline` is added, respect its dual license (fine for MIT project) or omit the dependency.

### 8d. Recommendation — **IMPLEMENT** (quick win)

This is the **lowest-effort, highest-readiness** capability: the ledger table, accessor and per-fixture history endpoint already exist. It completes the governance story started by Capability 7 (matrix = a snapshot; history = the trend). Recommended as an early v0.2.0 deliverable. Prefer a lightweight custom timeline/matrix in the existing dashboard over adding a heavy dependency, unless vis-timeline's interaction is clearly wanted.

---

## Capability 9 — Non-determinism detection and diagnostics

**Goal:** detect when the same actions on the same state produce different observations (RNG, timing, floating point) and diagnose sources.

### 9a. Prior-art survey

**Flaky-test detection (software testing):**

- **pytest-flakefighters** — <https://pypi.org/project/pytest-flakefighters/>. "Flaky test failure detection and classification"; implements the **DeFlaker** algorithm and traceback-matching classifiers; optionally reruns flaky failures; contrasts itself with rerun-based plugins *(retrieved)*.
- **pytest-rerunfailures** — <https://pytest-rerunfailures.readthedocs.io/>. Reruns failed tests; `--fail-on-flaky` fails the run when reruns are detected; `@pytest.mark.flaky` with `rerun`/`only_rerun` *(retrieved)*.
- **pytest-flaky** — decorator-based rerun of flaky tests (named in pytest-flakefighters' comparison).

**Determinism via record/replay and controlled execution:**

- **rr** — <https://rr-project.org/>. "Record a failure once, then debug the recording, deterministically, as many times as you want. The same execution is replayed every time"; reverse execution under gdb; used for Firefox *(retrieved)*. The canonical record/replay determinism tool.
- **PyTorch reproducibility** — <https://docs.pytorch.org/docs/2.14/generated/torch.use_deterministic_algorithms.html> + the Reproducibility notes. `torch.use_deterministic_algorithms(True)` forces deterministic algorithms (raising where none exist); documents that CPU vs GPU and cross-version reproducibility are not guaranteed *(retrieved)*. A strong example of *explicit determinism control + honest documentation of residual non-determinism*.
- **Deterministic lockstep** — Gaffer On Games (Glenn Fiedler), <https://www.gafferongames.com/post/deterministic_lockstep/>. "Sending only the inputs … if each peer's simulation gives the *exact same result* for a given starting state and inputs … otherwise states desync over time" *(retrieved)*. The game-networking framing of determinism; also documented in the Ursina engine's networking docs *(retrieved)*.

**Game-specific divergence diagnosis:**

- **Desync Doctor** (`KanadeK`) — see [`docs/PRIOR_ART.md`](../PRIOR_ART.md) §3.3: compares paired NDJSON traces, finds the first divergent frame/field, and **ranks common causes (wall clock, RNG state, iteration order, float drift, capture gaps)**; probes JS simulation adapters under deliberately different clock and ambient-random profiles. **The closest prior art for *diagnosing* non-determinism sources.**

### 9b. Existing vs ContinuityLab-added value

- **Already exists:** reproducibility metadata records seeds, per-step observation hashes and adapter `hello` payloads; the explorer reports an honest `non_reproducible` outcome when a revisited state's hash changes; save/reload drift is recorded (ARCHITECTURE §5.3, §7). The determinism *requirements* are documented for adapters (ADAPTER_PROTOCOL §4).
- **Genuinely missing:** an **active determinism probe** — deliberately re-execute the same action sequence on the same state and *measure* whether observations diverge — plus **source diagnosis** (RNG vs timing vs float) and flaky-run detection across repeats.
- **Added value:** this directly serves the charter's determinism invariant ("non-reproducible outcomes are reported as such, never hidden") and *protects every other capability* — exploration, minimisation and matrix runs are only meaningful on a deterministic substrate. It is a trust/credibility feature.

### 9c. Design sketch

- **Determinism probe mode:** a `continuitylab determinism` CLI command + `POST /api/determinism` job that, for a given scenario/fixture, runs the action sequence **N times** (configurable repeats) on one version, canonicalises + hashes each step's observation, and reports per-step hash stability. Reuse the existing run pipeline and `state_hash`.
- **Source diagnosis (controlled probes, Desync-Doctor-style):** run targeted sub-probes that isolate a cause — e.g. (1) same seed, same actions → compare (RNG); (2) freeze/vary a deterministic clock → compare (timing); (3) compare integral vs tolerant float comparison → compare (float drift). Report the most likely cause category, honestly labelled as a *heuristic ranking*, not proof.
- **Flaky detection:** classify a run as `flaky` when repeated identical runs disagree; surface a flaky badge in run detail and exclude flaky runs from gate verdicts (or flag them `inconclusive`), consistent with the honesty invariant.
- **Adapter guidance:** document determinism-probe usage in ADAPTER_PROTOCOL §4 (seed handling, deterministic clock).
- **Effort:** **M** (~3–5 days). Repeat-run orchestration + hashing comparison + a diagnosis heuristic + dashboard badge.
- **Risks:** (1) distinguishing *game* non-determinism from *engine/adapter* non-determinism (probe design must control for both); (2) cost of N repeats (bound repeats, cache by state hash); (3) float comparison subtleties (the codebase already documents integral-float normalisation edges — ARCHITECTURE §15); (4) diagnosis is heuristic — must be labelled as such, never as definitive root cause.

### 9d. Recommendation — **IMPLEMENT**

High strategic value: it underwrites the credibility of exploration, minimisation and matrix testing, and matches the project's stated honesty invariant. Prior art (pytest-flakefighters/DeFlaker, rr, PyTorch determinism, Desync Doctor's cause ranking) confirms both the need and the diagnostic approach. Recommended for v0.2.0, scoped to: repeat-run detection + hash-stability reporting first; cause-diagnosis heuristics second (clearly labelled heuristic).

---

## Capability 10 — Portable, self-contained HTML regression reports

**Goal:** single-file HTML reports (embedded assets) of a run: contracts, divergences, waivers, minimised repro.

### 10a. Prior-art survey

- **pytest-html** — <https://github.com/pytest-dev/pytest-html> (MPL-2.0, license verified via Debian copyright). "Generates an HTML report … **The report can be a single self-contained file** … Tests and plugins can attach extra content … such as text, URLs, images or videos"; `--self-contained-html` inlines assets to respect CSP *(retrieved)*. The direct Python prior art.
- **SingleFile** (`gildas-lormeau`) — <https://www.getsinglefile.com/> / <https://github.com/gildas-lormeau/SingleFile>. Browser extension that saves "an entire web page, including all its resources … as a single HTML file"; **AGPL-3.0** (license verified via GitHub API) *(retrieved)*. The canonical "single-file HTML with embedded assets" reference — **note the AGPL license: prior art only, do not embed in an MIT codebase.**
- **monolith** (`Y2Z`) — <https://github.com/Y2Z/monolith>. "CLI tool for saving complete web pages as a single HTML file"; Rust; **CC0-1.0** (per Arch Linux package metadata) *(via search snippet)*.
- **VelvetReport** — <https://pypi.org/project/velvet-report/>. "Zero-dependency, self-contained, 100% offline HTML test reporting engine … converts JUnit XML into an interactive, single-file dashboard" *(retrieved)*.
- **reporting-labs** — <https://pypi.org/project/reporting-labs/>. "One beautiful HTML report for pytest, Playwright, Selenium and Robot Framework … a single self-contained HTML file: no server, no upload, no login" *(retrieved)*.
- **Allure Report** — named in the task; requires a Java runtime / HTTP server to view (contrasted by VelvetReport's pitch) — i.e. **not** single-file-portable.
- **MHTML / web-archive** — the MIME HTML format is the underlying standard for single-file web archives (referenced by SingleFile-style tooling).

### 10b. Existing vs ContinuityLab-added value

- **Already exists — substantially:** `reports/generator.py` **already generates a self-contained HTML report** (`generate_html`) from the persisted `RunRecord`, with verdict/status colour labels, and `write_reports()` emits Markdown + JSON + HTML. Reports are reproducible artefacts generated only from persisted data.
- **Genuinely missing / to enhance:** embedded **visual evidence** (screenshots/frames if Capability 5 lands), richer **divergence visuals** (the state-diff tree), explicit **waiver** presentation (approver/timestamp/justification — also tracked as maintenance issue #2), and the **minimised reproduction** rendered readably. Also: a *matrix* report (Capability 7) and *history* section (Capability 8) in the same single file.
- **Added value:** a portable, dependency-free, email/CI-attachable single-file report is exactly what a compatibility tool needs for sharing regression evidence; ContinuityLab is already most of the way there.

### 10c. Design sketch

- **Reuse and extend `generate_html`:** keep the single-file, inline-asset approach (inline CSS/JS; embed images as **base64 `data:` URIs** to stay truly single-file). No external CDN (matches the local-first, no-telemetry stance).
- **Add sections:** (1) contract results table with per-rule status + waiver details; (2) first-divergence + state-diff tree; (3) minimised reproduction (action list + validation outcome); (4) optional embedded divergence frames (Capability 5); (5) matrix grid (Capability 7) and history timeline (Capability 8) when those land.
- **Attachment API:** pytest-html-style "attach extra content" — allow attaching images/text/URLs to a run record so they render in the report.
- **Effort:** **S–M** (~1–3 days) for the enhancements; the single-file generator already exists.
- **Risks:** (1) file size if many/large images are embedded (cap + downscale embedded frames); (2) CSP — inline assets are the point, but document it; (3) **do not copy SingleFile (AGPL)** — reference it as prior art only; the existing first-party generator is the right base.

### 10d. Recommendation — **ADAPT / ENHANCE** (foundation exists)

This is not a build-from-scratch capability — the self-contained HTML generator already exists. Recommended: **enhance** the existing `generate_html` to embed divergence visuals, waiver details and minimised repro, and to add matrix/history sections as those capabilities land. Treat pytest-html/SingleFile/monolith as prior art validating the pattern; keep the implementation first-party (MIT) and dependency-free.

---

## Capability 11 — Regression investigation across Git revisions

**Goal:** correlate detected regressions with Git history (bisect-style assistance: which commit range introduced the behaviour change).

### 11a. Prior-art survey

- **git bisect** — <https://git-scm.com/docs/git-bisect>. "Use binary search to find the commit that introduced a bug"; `git bisect run <cmd>` automates it — the command exits **0 = good, 1–127 (except 125) = bad, 125 = skip** *(retrieved)*. The foundational tool.
- **"Fighting regressions with git bisect"** (kernel.org / Junio Hamano) — <https://www.kernel.org/pub/software/scm/git/docs/git-bisect-lk2009.html>. Documents `git bisect run` for **performance regressions** and other non-crash regressions with custom test scripts *(retrieved)*.
- **mozregression** (Mozilla) — <https://mozilla.github.io/mozregression/>. "Regression range finder for Firefox"; bisects nightly builds between good/bad dates or releases; `--command 'test-command {binary}'` for **automatic bisection** (exit 0 = good, else bad); `--find-fix` to bisect the other way *(retrieved)*. The canonical "bisect builds to find a regression range" tool.
- **rustynes `scripts/regression-bisect/`** — <https://github.com/doublegate/rustynes/blob/.../scripts/regression-bisect/README.md>. Automated `git bisect run` workflows for an **NES emulator** (a game-adjacent project): a `bisect_runner.sh` wrapper translating harness exit codes into bisect semantics, plus a temp-worktree overlay pattern *(retrieved)*. Direct evidence of bisect-automation applied to game/emulator regression hunting.
- **Godot "Bisecting regressions"** — <https://github.com/AThousandShips/godot-docs/.../contributing/workflow/bisecting_regressions.rst>. The Godot project's own bisect workflow, recommending official builds to narrow the range first *(retrieved)*.
- **SZZ algorithm** — Śliwerski, Zimmermann & Zeller (2005); "SZZ Unleashed: An Open Implementation" — <https://ar5iv.labs.arxiv.org/html/1903.01742>; "Evaluating SZZ Implementations: An Empirical Study on the Linux Kernel" — <https://ieeexplore.ieee.org/document/10541859>. SZZ connects **bug-fixing commits to the earlier commits that introduced bugs** by analysing changed lines; used for defect prediction *(retrieved)*. The research-side "regression correlation" analogue.
- **Python Git libraries** (integration patterns for driving git): **pygit2** (libgit2 bindings, GPLv2), **GitPython** (shells out to git, BSD, maintenance mode), **dulwich** (pure-Python, MIT) — compared in community and project sources *(retrieved)*. **Gource** — <https://manpages.debian.org/unstable/gource/gource.1.en.html> — OpenGL 3D visualisation of repository history *(retrieved)*.

### 11b. Existing vs ContinuityLab-added value

- **Already exists:** game versions are **git tags** (ADR-0004); `scripts/materialise_versions.sh` materialises runnable builds from tags; `continuitylab gate` has **stable exit codes** (0 pass / 1 regression) — i.e. ContinuityLab is *already* a valid `git bisect run` predicate today.
- **Genuinely missing:** a **guided bisect workflow** that (a) materialises a game build at an arbitrary commit (not just tags), (b) runs the gate/contract suite against it, (c) records good/bad per commit, and (d) correlates the first-bad commit with the specific regressed contract/rule.
- **Added value:** turns "v1.1 regressed `abilities-never-lost`" into "the regression was introduced by commit range X–Y", closing the loop from *detection* to *attribution*. This is a natural, high-leverage extension of the existing gate + version-materialisation machinery.

### 11c. Design sketch

- **Immediate, zero-cost win:** document that `git bisect run continuitylab gate --json` works today (exit 0/1 map to good/bad; 125 for untestable commits). This requires **no code** — just docs.
- **Guided bisect command:** `continuitylab bisect --bad <ref> --good <ref> --scenario S --contract C` that: for each candidate commit, checks out/materialises the game build (extend `materialise_versions.sh` to materialise *arbitrary commits*, not only tags), registers it as a temporary `VersionRef`, runs the gate, and records good/bad; binary-searches to the first-bad commit; reports the commit range and the first contract/rule that flipped.
- **Correlation (optional, SZZ-inspired):** once the first-bad commit is found, surface the commits touching the relevant game systems (quest/ability code paths) to aid root-causing — clearly labelled heuristic.
- **Git integration:** drive git via **dulwich** (MIT, pure-Python, no native dep) or shell out to `git` (avoids a dependency); avoid GPLv2 pygit2 if license cleanliness is a priority.
- **API/dashboard:** a "Bisect" panel showing the search progress, the narrowing commit range, and the first-bad commit linked to the regressed contract.
- **Effort:** **M** (~3–5 days) for the guided command; **S** for the docs-only `git bisect run` guidance.
- **Risks:** (1) **build cost** — materialising + launching a game build per commit is expensive (binary search keeps it to O(log n), but each step is a full build/run); (2) the game repo must be accessible and buildable at arbitrary commits (tags are guaranteed; arbitrary commits may not build — handle with `125`/skip semantics); (3) bisect assumes a monotonic good→bad transition (non-monotonic history needs `--first-parent` or careful range choice); (4) SZZ-style correlation is heuristic — label it as such.

### 11d. Recommendation — **IMPLEMENT** (docs first, then guided command)

High value and unusually cheap to start: `continuitylab gate`'s stable exit codes already make it a drop-in `git bisect run` predicate, so the **documentation-only** guidance is a same-day win. The guided `continuitylab bisect` command is a natural M-sized extension of the existing version-materialisation machinery and completes the detection→attribution story. Prior art (git bisect run, mozregression, rustynes' emulator bisect automation, SZZ) strongly validates the approach. Recommended: ship the docs guidance in v0.2.0; implement the guided command if build-materialisation cost is acceptable.

---

## 12. Summary table

Effort scale: **S** ≈ 1–3 days · **M** ≈ 3–5 days · **L** ≈ 1–2 weeks · **XL** > 2 weeks. "Foundation" = relevant machinery already exists in the codebase.

| # | Capability | Nearest prior art | Foundation in codebase | Effort | Recommendation |
|---|---|---|---|---|---|
| 4 | Automatic historical save checkpoints | Delta Lake time travel; game-save-manager / ScumBag / RetroArch autosave; SavePoint/Engraver | Save Museum (immutable, hash-verified) + safe import + adapter save action | M | **Implement** — auto-trigger the existing capture path |
| 5 | Side-by-side visual regression playback | BackstopJS / Percy / Chromatic; pixelmatch / odiff; Quantum / raylib / TAS replay | Semantic side-by-side timeline + state diff (no frames) | L–XL | **Defer** (or narrow "divergence screenshot"); avoid competing with mature visual-regression tools |
| 6 | Quest dependency / progression visualisation | NodeCanvas; BLUE Quest Editor / Quest Manager (Godot); articy:draft; Cytoscape.js / React Flow / dagre | Quest observations + game-profile queries | M | **Implement** — flagship dashboard view (React Flow + dagre, MIT) |
| 7 | Batch compatibility testing (matrix) | pytest parametrize/xdist; CI matrix; Save Compatibility Tester; Wrye Bash | Run orchestration + `compatibility_history` + job executor | M | **Implement** — headline scale capability |
| 8 | Compatibility history / ledger | Flyway / Liquibase / Prisma history tables; MDN BCD; buf breaking; vis-timeline | **`compatibility_history` table + history endpoint already exist** | S–M | **Implement** — quick win, highest readiness |
| 9 | Non-determinism detection & diagnostics | pytest-flakefighters (DeFlaker); rr; PyTorch determinism; Desync Doctor cause-ranking | Reproducibility metadata + `non_reproducible` outcome + seeds | M | **Implement** — underwrites credibility of all comparison claims |
| 10 | Self-contained HTML reports | pytest-html `--self-contained-html`; SingleFile (AGPL, prior art only); monolith; VelvetReport | **`generate_html` self-contained report already exists** | S–M | **Adapt / enhance** — extend existing generator |
| 11 | Regression investigation across Git revisions | git bisect run; mozregression; rustynes bisect automation; SZZ | Versions are git tags + `materialise_versions.sh` + gate exit codes | S (docs) / M (guided) | **Implement** — docs-first; guided `bisect` command next |

### Suggested v0.2.0 sequencing

1. **Quick wins (foundation exists):** Capability 8 (ledger/timeline UI) and Capability 10 (report enhancements).
2. **Headline value:** Capability 7 (matrix) + Capability 9 (determinism) — they reinforce each other (matrix runs are only trustworthy on a deterministic substrate).
3. **Demonstrability:** Capability 6 (quest graph) as the flagship dashboard feature.
4. **Compounding:** Capability 4 (auto-checkpoints) grows the museum that fuels 7 and 8.
5. **Cheap attribution:** Capability 11 docs guidance now; guided bisect if build cost allows.
6. **Defer:** Capability 5 (full visual playback); revisit only as a narrow divergence-screenshot enhancement after determinism (9) lands.

---

## 13. Cross-cutting risks and honesty notes

1. **No novelty claims.** Every ingredient above has verified prior art. ContinuityLab's defensible value is the *combination* (immutable save museum + dual-version execution + semantic contracts/waivers + minimisation + local-first), as stated with appropriate hedging in [`docs/PRIOR_ART.md`](../PRIOR_ART.md) §6. This document adds capability-level design value, not novelty claims.
2. **License cleanliness.** Recommended adaptations use permissive libraries (React Flow/dagre/Cytoscape.js MIT; pixelmatch ISC; odiff MIT; vis-timeline Apache-2.0/MIT). **SingleFile is AGPL-3.0 — prior art only, do not embed.** pygit2 is GPLv2 — prefer dulwich (MIT) or shelling out to git. pytest-html is MPL-2.0 (file-level copyleft) — fine as inspiration; keep the report generator first-party.
3. **Determinism is a prerequisite.** Capabilities 5, 7 and 9 all assume (or test) deterministic runs; Capability 9 should land early to protect the others.
4. **Honesty invariant.** Non-determinism, partial matrix failures and heuristic bisect/SZZ correlations must be reported as such, never presented as proof — consistent with ARCHITECTURE §7 and the charter.
5. **Scope discipline.** Capability 5 is the main scope-creep risk; the other capabilities are bounded extensions of existing machinery.

---

## 14. References (URLs retrieved 2026-12-10)

**Capability 4:** <https://github.com/mcthesw/game-save-manager> · <https://github.com/rthomasv3/ScumBag> · <https://github.com/Leafuke/FolderRewind> · <https://raw.githubusercontent.com/libretro/RetroArch/master/config.def.h> · <https://learn.microsoft.com/en-gb/training/modules/use-delta-lake-azure-databricks/05-data-versioning-and-time-travel-in-delta-lake> · <https://docs.softwareheritage.org/devel/swh-storage/index.html> · <https://s.dvc.org/start> · <https://pkg.go.dev/github.com/franiglesias/golden> · <https://assetstore.unity.com/packages/tools/utilities/savepoint-save-load-system-387160> · <https://assetstore.unity.com/packages/tools/game-toolkits/engraver-saving-system-393208>

**Capability 5:** <https://github.com/garris/BackstopJS> · <https://www.npmjs.com/package/backstopjs> · <https://www.npmjs.com/package/pixelmatch> · <https://learn.microsoft.com/.../playwright-samples/advanced-testing> (toHaveScreenshot) · <https://doc.photonengine.com/zh-cn/quantum/v1/manual/replay_notes> · <https://docs.rs/raylib/6.0.0/raylib/core/automation/index.html> · <https://github.com/TheAnsarya/Nexen/blob/master/~docs/MOVIE-TAS.md> · (Percy/Argos/Chromatic via ecosystem surveys)

**Capability 6:** <https://assetstore.unity.com/packages/tools/visual-scripting/nodecanvas-14914> · <https://store.godotengine.org/asset/tomazod/blue-godot-quest-editor-addon/> · <https://store.godotengine.org/asset/hellboy-heaven/questmanager/> · <https://github.com/deanljohnson/Questify> · <https://www.articy.com/en/> · <https://js.cytoscape.org/> · <https://github.com/cytoscape/cytoscape.js> · <https://reactflow.dev/> · <https://github.com/cpettitt/dagre> · <https://rtsys.informatik.uni-kiel.de/~biblio/downloads/papers/arxiv23c.pdf> (ELK/elkjs) · <https://www.sigmajs.org/> · <https://mermaid.js.org/intro/> · <https://pypi.org/project/py2mermaid/>

**Capability 7:** <https://docs.github.com/.../run-job-variations> (matrix strategy) · <https://assetstore.unity.com/packages/tools/utilities/save-compatibility-tester-save-migration-regression-testing-402638> · <https://github.com/wrye-bash/wrye-bash> (Saves tab) · (pytest parametrize/xdist via multiple sources)

**Capability 8:** <https://chromium.googlesource.com/external/github.com/mdn/browser-compat-data/> · <https://github.com/visjs/vis-timeline> · <https://pypi.org/project/buf-bin/> (buf breaking) · (Flyway/Liquibase/Prisma history tables via migration-tooling sources)

**Capability 9:** <https://pypi.org/project/pytest-flakefighters/> · <https://pytest-rerunfailures.readthedocs.io/> · <https://rr-project.org/> · <https://docs.pytorch.org/docs/2.14/generated/torch.use_deterministic_algorithms.html> · <https://www.gafferongames.com/post/deterministic_lockstep/> · (Desync Doctor: see PRIOR_ART.md §3.3)

**Capability 10:** <https://github.com/pytest-dev/pytest-html> (via Debian copyright, MPL-2.0) · <https://www.getsinglefile.com/> / <https://github.com/gildas-lormeau/SingleFile> (AGPL-3.0) · <https://github.com/Y2Z/monolith> (CC0-1.0) · <https://pypi.org/project/velvet-report/> · <https://pypi.org/project/reporting-labs/>

**Capability 11:** <https://git-scm.com/docs/git-bisect> · <https://www.kernel.org/pub/software/scm/git/docs/git-bisect-lk2009.html> · <https://mozilla.github.io/mozregression/quickstart.html> · <https://mozilla.github.io/mozregression/documentation/automatic-bisection.html> · <https://github.com/doublegate/rustynes/blob/.../scripts/regression-bisect/README.md> · <https://github.com/AThousandShips/godot-docs/.../contributing/workflow/bisecting_regressions.rst> · <https://ar5iv.labs.arxiv.org/html/1903.01742> (SZZ Unleashed) · <https://ieeexplore.ieee.org/document/10541859> (SZZ on Linux kernel) · <https://manpages.debian.org/unstable/gource/gource.1.en.html>

**Internal:** [`docs/PRIOR_ART.md`](../PRIOR_ART.md) · [`docs/ADAPTER_PROTOCOL.md`](../ADAPTER_PROTOCOL.md) · [`docs/BEHAVIOUR_CONTRACTS.md`](../BEHAVIOUR_CONTRACTS.md) · [`docs/adr/`](../adr/) · [`DEVELOPMENT_STATUS.md`](../../DEVELOPMENT_STATUS.md) · `src/continuitylab/{museum,reports,api,core}/`