# Handoff record: v0.2.0 Phase 2 — engine backend (track-engine2)

**Owner:** track-engine2 (backend/protocol engineer, delegated by lead)
**Updated:** 2026-12-11T06:20+05:30
**Status:** complete (integration pending — lead owns commits)

## Current objective

Implement backend capabilities 9 (determinism substrate), 7 (matrix runs),
4 (auto checkpoints), 11 (git investigation), 10 (self-contained HTML
reports), plus two correctness fixes (wire `GateRequirement.require_no_regressions`
via `is_satisfied`; cooperative job cancellation), per ADRs 0011/0012.
Deliver the agreed API/CLI contract for the dashboard track, tests, and this
handoff. **Nothing committed** — lead integrates.

## Completed work

- [x] **Capability 9 — determinism substrate** (ADR 0011): `src/continuitylab/determinism/probe.py`
  (`DeterminismProbe.check`, `check_determinism`, `analyse_repeats`,
  `RepeatAnalysis`); canonical hashing of repeated observations; honest
  diagnostics (per-path per-repeat hashes, truncation at 200 reported paths);
  artifacts persisted to `data/determinism/<check_id>.json`. Validation errors
  (unknown version/fixture, repeats<2) raise — never an "error" verdict.
  Evidence: `tests/unit/test_determinism.py` (10), `tests/e2e/test_phase2_engine.py::test_determinism_e2e_real_build`
  (real Godot build, 3 repeats, byte-identical).
- [x] **Capability 7 — matrix runs**: `src/continuitylab/matrix/runner.py`
  (`MatrixRunner`, `MatrixCell`, `MatrixSummary`, `aggregate_cells`,
  `new_matrix_id`) + `src/continuitylab/matrix/store.py` (`MatrixRunStore`,
  traversal-safe ids, atomic save). Scenario × fixture set × version pair;
  bounded concurrency via own `ThreadPoolExecutor` (never the job executor —
  no deadlock); substrate gate checks BOTH versions and refuses pass/fail on
  unstable substrate (all cells inconclusive, `deterministic_substrate=false`,
  execution skipped); per-cell verdicts; partial failures preserved in
  `errors[]`; cancellation marks unstarted cells `cancelled` and persists an
  honest `cancelled` record (never left `running`, never a pass).
  Evidence: `tests/unit/test_matrix.py` (10), `tests/integration/test_phase2_api.py`
  (matrix endpoints), `tests/e2e/test_phase2_engine.py::test_matrix_e2e_real_builds`
  (real builds: substrate gate + regression cell with paths).
- [x] **Capability 4 — automatic checkpoints**: `src/continuitylab/checkpoints.py`
  (`CheckpointService.capture`): save snapshots captured at milestones into the
  Save Museum via the safe-import path; config-driven (`continuitylab.json`
  `checkpoints` section: enabled/on_pass/actions/tags/fixture_prefix/max_fixtures);
  content-addressed fixture ids `{prefix}-{version}-{sha256[:12]}`; provenance
  `{trigger, source_version, source_fixture, run_id, captured_at, actions, automatic}`;
  save_path containment check (must resolve inside session workdir); advisory
  max_fixtures warning (never deletes — museum immutability ADR-0005).
  Wired into `gate` (config-driven, on satisfied pass/waived) and `run
  --checkpoint-on-pass` (capture failure warns, never changes exit code).
  Evidence: `tests/unit/test_checkpoints.py` (8), `tests/integration/test_phase2_cli.py`
  (checkpoint command + run/gate capture tests).
- [x] **Capability 11 — git investigation**: `scripts/bisect_regression.sh`
  (guided `git bisect run` over materialised builds; predicate written outside
  the repo so the harness cannot change mid-bisection; dirty-tree/unknown-rev
  refusals; exit-code mapping 0→good, 1→bad, 2/3/4→125 skip; `--dry-run`;
  honesty caveats printed on completion) + `docs/GIT_INVESTIGATION.md`
  (correlation≠causation §1; SZZ limits §4 citing prior-art §11; prior-art
  summary §5; limitations §6). Verified end-to-end in a throwaway clone:
  introduced regression in a 32-commit range → bisect reported the exact
  first-bad commit SHA. Main repo history untouched.
- [x] **Capability 10 — self-contained HTML reports**: `reports/generator.py`
  extended: waiver records (read-time join, honest "record unavailable"
  fallback), matrix summary section, determinism substrate section, embedded
  CSS/JS (`clToggleAll`), zero external references. New route
  `GET /api/reports/{run_id}.html` (distinct from legacy
  `GET /api/runs/{run_id}/report.html`; both work). CLI `report --html OUT`.
  Evidence: `tests/integration/test_phase2_api.py` (report tests),
  `tests/e2e/test_phase2_engine.py` (Playwright file:// network-blocked:
  zero external requests, render + embedded JS verified).
- [x] **Fix — `require_no_regressions` wired**: `GateRequirement.is_satisfied`
  (`config.py`): flag=True blocks any regression regardless of
  `allowed_verdicts`; flag=False defers entirely to `allowed_verdicts`
  (extended additively to include `regression`/`inconclusive`). Wired in API
  gate route + CLI gate. Evidence: `tests/unit/test_gate_semantics.py` (5),
  `tests/integration/test_phase2_cli.py` (both ways).
- [x] **Fix — cooperative cancellation**: `Job.cancel_event` +
  `JobManager.request_cancel`/`is_cancelled` (`api/jobs.py`); cancel checks at
  step boundaries in `run_scenario` (`cancel_check`), determinism probe, and
  matrix runner; cancelled jobs recorded honestly (verdict `cancelled`,
  reproducibility `cancelled: true`, record persisted; never a pass).
  `POST /api/jobs/{id}/cancel` → 202 `{status: cancelling|cancelled}` / 409
  finished / 404 unknown. Evidence: `tests/unit/test_cancellation.py` (7),
  `tests/integration/test_phase2_api.py::test_cancel_running_job` etc.
- [x] **API endpoints** (all tested in `tests/integration/test_phase2_api.py`,
  16 tests): `POST /api/determinism/run`, `POST /api/matrix/runs`,
  `GET /api/matrix/runs`, `GET /api/matrix/runs/{matrix_id}`,
  `GET /api/history?game_id=`, `GET /api/reports/{run_id}.html`,
  `POST /api/jobs/{id}/cancel`. Contract shapes exactly as agreed with the
  dashboard track (extra fields allowed). Malformed input → 422; traversal
  ids → 400/404; unknown resources → 404; oversize body → 413; project
  mismatch → 422.
- [x] **CLI** (`cli/main.py`): `determinism`, `matrix`, `checkpoint` commands
  with the agreed exit-code contract; `run --checkpoint-on-pass`;
  `report --html`; gate wired with `is_satisfied` + config-driven checkpoint
  capture. Evidence: `tests/integration/test_phase2_cli.py` (13).
- [x] **Mock adapter knobs** (`adapters/base.py`): `nondeterministic`
  (monotonic `mock_tick` in observations), `request_delay` (per-request sleep
  for cancellation testing); wired through version metadata in
  `_default_adapter_factory`.
- [x] **Museum history** (`museum/database.py`): `history_for_game(game_id)`
  join powering `GET /api/history`.

## Modified files

- `src/continuitylab/config.py` — `GateRequirement.is_satisfied`,
  `allowed_verdicts` extension, `CheckpointsConfig`, `Project.determinism_dir`/
  `matrix_dir`.
- `src/continuitylab/core/errors.py` — `CancelledError`, `CheckpointError`.
- `src/continuitylab/core/models.py` — `RunRecord.verdict` += `cancelled`.
- `src/continuitylab/core/session.py` — `cancel_check` plumbing + cancel
  boundaries; `start_single_session`; adapter factory passes mock knobs.
- `src/continuitylab/adapters/base.py` — `MockAdapter` nondeterminism/delay knobs.
- `src/continuitylab/api/jobs.py` — cancel support; **RLock fix** (see
  technical decisions); `max_workers` property.
- `src/continuitylab/api/routes.py` — 7 new endpoints; gate/explore/run wired
  with `is_satisfied` + cancellation; 4 MiB body cap retained.
- `src/continuitylab/cli/main.py` — 3 new commands + 2 extended commands.
- `src/continuitylab/museum/database.py` — `history_for_game`.
- `src/continuitylab/reports/generator.py` — waiver/matrix/determinism sections.
- `src/continuitylab/exploration/explorer.py`, `src/continuitylab/minimisation/minimiser.py`
  — `except CancelledError: raise` before `except ContinuityLabError`
  (CancelledError is a ContinuityLabError subclass).
- NEW: `src/continuitylab/determinism/{__init__,probe}.py`,
  `src/continuitylab/matrix/{__init__,runner,store}.py`,
  `src/continuitylab/checkpoints.py`.
- NEW: `scripts/bisect_regression.sh`, `docs/GIT_INVESTIGATION.md`.
- NEW tests: `tests/unit/_phase2_helpers.py`, `tests/unit/test_{gate_semantics,
  determinism,matrix,checkpoints,cancellation}.py`,
  `tests/integration/test_phase2_{api,cli}.py`,
  `tests/e2e/test_phase2_engine.py`.
- NOT touched (other tracks): `dashboard/`, `game/`, `editor-plugin/`,
  `tests/e2e/test_dashboard.py`, `THIRD_PARTY_NOTICES.md`,
  `docs/BEHAVIOUR_CONTRACTS.md` (docs track — see next steps).

## Technical decisions

- **RLock in JobManager** (`api/jobs.py`): `request_cancel` holds the job lock
  and calls `_broadcast`, which re-acquired the same non-reentrant lock →
  self-deadlock (would hang `POST /api/jobs/{id}/cancel` in production).
  Fixed with `threading.RLock()`; safe because critical sections are short,
  non-blocking, and only `put_nowait`. — rationale: correctness of the cancel
  path under contention.
- **Matrix cells never submitted to the job executor**: MatrixRunner uses its
  own `ThreadPoolExecutor` sized from `JobManager.max_workers` — submitting
  cells to the job executor would deadlock (job worker waiting on job-worker
  pool). — rationale: ADR 0011 "reuse the job executor's limits" means the
  concurrency *bound*, not the pool itself.
- **Error cells normalised to `inconclusive`** with the failure preserved in
  `cell.error` + record `errors[]`: keeps the agreed contract's verdict
  vocabulary strict while never aggregating failures away.
- **Cancelled matrix records are persisted** (status `cancelled`, unstarted
  cells `cancelled`) via a top-level `except CancelledError` in
  `MatrixRunner.run` — a cancelled run must never be left `running` or
  reported `succeeded`.
- **Checkpoint fixture ids are content-addressed**
  (`{prefix}-{version}-{sha256[:12]}`): idempotent captures, no museum
  pollution; version part falls back to `sha256(version_id)[:10]` when the id
  is too long. Save snapshots reflect game *state* (mock adapter), so distinct
  checkpoints require distinct loaded states.
- **Bisect predicate lives outside the repo** (written to a context dir before
  `git bisect run`): the harness itself cannot change mid-bisection. Exit-code
  mapping is explicit (2/3/4 → 125) because git bisect treats 1–127≠125 as BAD.
- **`git bisect run` output parsing** for the first-bad commit (HEAD is not
  reliably left at the first-bad commit across git versions).

## Test results

```
.venv/bin/python -m pytest tests/unit tests/integration -q
→ 285 passed, 1 warning in 14.30s
  (baseline before phase 2: 213 passed; +72 new: 43 unit, 16 API integration,
   13 CLI integration)

CONTINUITYLAB_GODOT_BIN=/home/ry/AI/tools/godot-4.7.2/godot LIBGL_ALWAYS_SOFTWARE=1 \
  .venv/bin/python -m pytest tests/e2e -q
→ 30 passed, 1 warning in 32.47s
  (includes tests/e2e/test_phase2_engine.py: 2 Godot substrate e2e +
   2 Playwright self-contained-report e2e; other tracks' e2e unaffected)

Bisect script verification (throwaway clone, main repo untouched):
  git clone → introduce scan regression commit → 
  scripts/bisect_regression.sh --good 862a8a9 --bad HEAD
→ "first-bad commit: <exact regression SHA>" (32-commit range, ~5 bisect steps,
   real Godot 4.7.2 builds); predicate standalone run also verified.

Preflight refusals verified: dirty tree (tracked changes) → exit 2;
unknown revision → exit 2.
```

## Unresolved issues

- **Full `git bisect run` across a range with a *historical* regression is
  unverified in the main repo** — the repo's game/ history has no natural
  good/bad pair (the v1.1 regression lives in `game/history/` snapshots, not
  in game/ evolution), and creating commits is the lead's job. The mechanism
  is verified in a clone with an introduced regression; a main-repo bisect
  smoke test is a nice-to-have for integration.
- **`docs/BEHAVIOUR_CONTRACTS.md` §6 not updated** for the
  `require_no_regressions` semantics (flag=False defers to `allowed_verdicts`;
  `allowed_verdicts` now includes `regression`/`inconclusive`) — docs track
  owns that file.
- **Dashboard track consumption unverified against a live server** — the API
  contract is pinned by integration tests, but the dashboard's actual fetch
  layer is the dashboard track's responsibility.

## Exact next steps (for lead / integration)

1. Review + commit the phase 2 engine work (this handoff lists all files;
   nothing is committed by design).
2. Docs track: update `docs/BEHAVIOUR_CONTRACTS.md` §6 with the
   `require_no_regressions`/`allowed_verdicts` semantics and the new CLI
   exit-code contract (`determinism` 0/1/2/3; `matrix` 0/1/4/2; `checkpoint`
   0/2/3; gate unchanged).
3. Dashboard track: consume the new endpoints against a live server
   (`continuitylab serve`); contract shapes are pinned by
   `tests/integration/test_phase2_api.py`.
4. Optional: main-repo bisect smoke test (needs a commit pair exhibiting a
   detectable regression in game/).
5. Update `DEVELOPMENT_STATUS.md` with phase 2 engine completion.

## Deferred items (honest status)

- **Distributed execution** — matrix runs are local, bounded-concurrency only
  (ADR 0011 explicitly scopes this out; the job executor's limits are reused
  as the concurrency bound).
- **WebSocket matrix streaming** — matrix progress is pollable via
  `GET /api/matrix/runs/{id}` and job status; live streaming over the existing
  WebSocket is not implemented.
- **API checkpoint policy endpoint** — checkpoint capture is config-driven +
  CLI/API-triggered; a dedicated policy-management endpoint is not implemented.
- **SZZ-style correlation** — deliberately not implemented; see
  `docs/GIT_INVESTIGATION.md` §4 for the rationale (heuristic noise, needs a
  fix-commit anchor, answers a different question).

## Verified vs unfinished

**Verified:**
- All 7 new API endpoints + 2 extended commands against TestClient/CliRunner
  (285 unit+integration tests; contract shapes pinned).
- Determinism probe + matrix runner on REAL Godot 4.7.2 builds (substrate
  reproducibility; regression cell with honest paths; unstable-substrate
  refusal covered in integration).
- Self-contained report: Playwright file:// network-blocked, zero external
  requests, render + embedded JS verified.
- Cancellation: queued/running/finished state machine, honest cancelled
  records (run + matrix), no deadlocks (RLock fix).
- `require_no_regressions` both ways (unit + CLI).
- Bisect script: preflight refusals, dry-run setup, predicate chain, and full
  `git bisect run` first-bad-commit identification (clone-verified).
- Checkpoint provenance + content-addressed ids + containment + advisory
  retention.

**Unfinished:**
- Main-repo bisect smoke test (needs lead's commits; mechanism clone-verified).
- `docs/BEHAVIOUR_CONTRACTS.md` §6 update (docs track).
- Live-server dashboard consumption check (dashboard track).
- WebSocket matrix streaming, distributed execution, checkpoint policy
  endpoint (deferred by design — see above).