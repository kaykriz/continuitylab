# Changelog

All notable changes to this project are documented here.
The format follows [Keep a Changelog](https://keepachangelog.com/), and the project
adheres to [Semantic Versioning](https://semver.org/).

## [Unreleased]

## [0.2.0-alpha] - 2026-12-11

### Added
- **Godot editor integration (capability 1, ADR 0007):** `editor-plugin/`
  EditorPlugin addon with a dock that is a pure HTTP client of the loopback
  API (status, versions, runs, gate, jobs, open report, copy gate command);
  headless client test (100 checks) + live-API e2e; `docs/EDITOR_PLUGIN.md`.
- **Semantic gameplay recording (capability 2, ADR 0008):** `cl-session/1`
  session logs (bounded IO, typed boundary errors), converter to
  `cl-scenario/1` with honest coverage reporting, `continuitylab record` and
  `continuitylab scenario-from-session`; adapter semantic logging (Godot +
  mock) with the protocol unchanged.
- **Visual behavioural contract builder (capability 3, ADR 0009):**
  per-rule-kind forms for the four closed rule kinds with two-way JSON escape
  hatch, path autocomplete (`GET /api/profiles/{game_id}/paths`), structured
  waiver editor (approver/timestamp/reason/expiry/scope) and run-detail waiver
  disclosure (issue #2).
- **Automatic historical save checkpoints (capability 4):** config-driven
  capture into the Save Museum with provenance metadata;
  `continuitylab checkpoint`, `run --checkpoint-on-pass`.
- **Quest dependency and progression visualisation (capability 6):** dashboard
  graph view (React Flow, MIT, lazy-loaded) over quest observations with a
  keyboard-accessible fallback list; quest observation model documented in
  `docs/ADAPTER_PROTOCOL.md` §6.
- **Batch compatibility testing (capability 7, ADR 0011):** matrix runs
  (scenario × fixtures × version pair) with bounded concurrency, per-cell
  verdicts, honest aggregation and an inconclusive banner on unstable
  substrate; `continuitylab matrix`.
- **Compatibility history across versions (capability 8):** dashboard history
  timeline over the existing `compatibility_history` table (`GET /api/history`).
- **Non-determinism detection and diagnostics (capability 9, ADR 0011):**
  repeat-observation probes with unstable-path diagnostics; matrix substrate
  gate; `continuitylab determinism`.
- **Portable self-contained HTML reports (capability 10, ADR 0012):**
  single-file reports (embedded CSS/JS, no external fetches) with waiver
  records, matrix summary and determinism section; network-blocked e2e;
  `GET /api/reports/{run_id}.html`, `continuitylab report --html`.
- **Regression investigation across Git revisions (capability 11, ADR 0012):**
  `scripts/bisect_regression.sh` driving `git bisect run` over materialised
  builds with gate exit codes; `docs/GIT_INVESTIGATION.md` with
  correlation-≠-causation caveats.
- **Job cancellation:** `POST /api/jobs/{id}/cancel` (202/409/404), dashboard
  Cancel control, cooperative step-boundary cancellation, honest `cancelled`
  records (never counted as pass).
- **Echoes of Outpost 7 polish:** original generated artwork (7 images),
  theme music and 6 SFX (provenance in `docs/GAME_ASSETS.md`), themed UI,
  quest panel/HUD/dialogue, genuine inspected screenshots in `docs/media/`.
- **Docs:** `docs/ONBOARDING.md`, worked examples for all four rule kinds
  (`docs/BEHAVIOUR_CONTRACTS.md` §8, issue #1), waiver-workflow example project
  verified end-to-end (issue #4), `LIMITATIONS.md` v0.2.0 additions, ADRs
  0007–0012, scheduled weekly e2e CI job (skip=fail).

### Changed
- Gate requirements honour `require_no_regressions` in both directions
  (previously accepted-and-ignored); documented in `docs/BEHAVIOUR_CONTRACTS.md` §8.
- Dashboard: history/matrix/quest-graph views, report download, cancel control;
  React Flow attribution in `THIRD_PARTY_NOTICES.md`.
- Performance (measured, `scripts/bench.py`): demo 0.243→0.185 s, gate
  0.228→0.167 s, explore 0.572→0.460 s, canonicalize 13.75→11.15 ms,
  diff 62.0→58.8 ms (identical) / 67.0→62.0 ms (divergent) vs the v0.1.1
  audit baseline — equal or improved, no regressions.

### Fixed
- `JobManager.request_cancel` self-deadlock (non-reentrant lock re-acquired via
  broadcast) — cancellation would have hung every job.
- Markdown report escaping extended (backslash/backtick/asterisk/underscore/
  brackets); HTML report payload-escaping regression tests added.
- Bundle download route validates run ids consistently; matrix `fixture_ids`
  bounded (max 256, 422 beyond).

### Deferred
- Side-by-side visual regression playback (capability 5, ADR 0010): revisit
  after determinism verification; semantic first-divergence side-by-side is
  the interim.

## [0.1.1-alpha] - 2026-12-10

### Added
- CI `artifacts` job: installs the built wheel and sdist into clean virtual
  environments and runs the test suite against the installed distributions.
- `Release Candidate` workflow (on `v*` tags and manual dispatch): mandatory
  real Godot 4.7.2 e2e and pinned Playwright 1.65.3 browser e2e — a skipped
  mandatory check fails the workflow — plus verification of both release-gate
  outcomes (regressed blocks, corrected passes).
- `scripts/verify_gate_outcomes.sh` and `scripts/make_sha256sums.sh`
  (generates `dist/SHA256SUMS.txt` for release downloads).
- `docs/TUTORIAL_GODOT_INTEGRATION.md`: practical walkthrough for external
  Godot developers integrating ContinuityLab into an existing game.
- README: CI / Release Gate / license badges, prominent v0.1.1-alpha download
  links, platform support matrix (Linux tested; macOS and Windows untested) and
  a "See it in action" media section.
- `docs/COMMUNITY_LAUNCH.md`: owner-gated community outreach plan; community
  feedback channel #5 (maintainer-created tasks #1–#4 are tracked internally
  per ROADMAP.md; see `docs/ISSUE_RESOLUTION_0.1.1.md`).

### Changed
- README quick start: virtual-environment activation for Linux/macOS/Windows
  and direct installation from GitHub release assets.
- `docs/RELEASE_PROCESS.md`: version consistency checklist, explicit no-PyPI
  policy, and a release-cut procedure including clean-environment verification
  and SHA256SUMS.
- Maintenance policy: internal development tasks are tracked in ROADMAP.md and
  DEVELOPMENT_STATUS.md and executed by maintainer agents; recruitment labels
  removed from maintainer-created issues #1–#4 (kept open as suggestion
  records); issue reconciliation reported in `docs/ISSUE_RESOLUTION_0.1.1.md`.

### Fixed
- Fresh-clone installation: `dashboard/dist` is now a committed build artifact
  with a CI freshness guard, fixing the hatchling "Forced include not found"
  failure that broke every fresh-clone install (CI jobs, release gate and
  contributor onboarding).
- Documentation that assumed PyPI publication now uses GitHub release asset
  URLs.

## [0.1.0-alpha] - 2026-12-10

### Added
- Project foundations: charter, architecture, ADRs 0001–0006, security model,
  roadmap, contribution and agent workflow documents.
- Python package skeleton with strict dependency set (FastAPI, pydantic v2, click,
  rich, httpx) and reproducible uv-based installation.
- MIT license.
- Engine-independent compatibility engine: scenarios, immutable hashed save fixtures
  (Save Museum), canonical observations, behavioural comparison, first-divergence
  attribution, structured Markdown/HTML/JSON reports and reproduction bundles.
- Versioned adapter protocol (`cl_protocol: 1`) over stdio with a supervised subprocess
  client (bounded startup, per-request timeouts, crash/oversize/malformed handling) and
  a reference Godot 4 adapter.
- Declarative behavioural contracts (closed evaluator, no arbitrary code execution) with
  explicit, auditable waivers; bounded deterministic scenario exploration with honest
  completeness reporting; ddmin-style regression minimisation with fresh-run validation.
- CLI (`continuitylab`) with stable exit codes: init, version, fixture, validate, run,
  explore, gate, report, bundle, serve, hello, demo.
- Local web dashboard (React + TS + Vite): overview, runs, regression inspector, state
  diff, Save Museum, scenarios, contract editor, live exploration, versions, settings;
  served by `continuitylab serve`.
- Demonstration game **Echoes of Outpost 7** (Godot 4) with three version snapshots and
  a `cl_protocol:1` reference adapter; real-game end-to-end tests.
- Self-contained `continuitylab demo` command (mock adapter) for one-command onboarding.
- CI (`.github/workflows/ci.yml`) and compatibility release gate
  (`.github/workflows/release-gate.yml`); `docs/RELEASE_PROCESS.md`.
- Process-adapter robustness tests (malformed/oversized/crash/timeout/error envelopes).

### Changed
- Nothing yet — pre-release.

### Deprecated / Removed / Fixed / Security
- Nothing yet — pre-release.