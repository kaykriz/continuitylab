# Handoff record: track-recorder (Capability 2 — semantic gameplay recording, ADR 0008)

**Owner:** track-recorder (backend/protocol engineer)
**Updated:** 2026-12-11T01:03:00+05:30
**Status:** complete (v0.2.0-alpha scope; see "Verified vs unfinished" for limits)

## Current objective

Implement capability 2 of the v0.2.0-alpha roadmap: semantic-first gameplay
recording per ADR 0008 — a `cl-session/1` session log (adapter-side logging of
every `execute_action` invocation), a converter from session log to
`cl-scenario/1` with **honest coverage reporting**, CLI commands
(`record`, `scenario-from-session`), and tests (unit / integration / Godot e2e).

## Completed work

- [x] `cl-session/1` schema + typed errors + bounded-IO writer/reader —
      evidence: `tests/unit/test_recording.py` (29 tests, all pass)
- [x] Adapter session logging: Godot reference adapter (`CL_SESSION_LOG` env
      var) + mock adapter (injected writer) — evidence: smoke run against
      `build/game-v1.2` + `tests/e2e/test_recording_godot.py`
- [x] Converter session → `cl-scenario/1` with coverage report (covered /
      uncovered counts + ids; uncovered excluded, never silently dropped;
      partial scenarios labelled in metadata/description) —
      evidence: unit + integration tests, sample output below
- [x] CLI: `continuitylab record` and `continuitylab scenario-from-session`
      with stable exit codes (0 ok / 2 usage / 3 execution) —
      evidence: `tests/integration/test_recording_pipeline.py` (9 tests)
- [x] Integration: mock-adapter record → convert → `validate scenario` →
      run pipeline (pass **and** regression verdicts) — evidence: integration tests
- [x] E2E: real session recorded from the demo game (outpost-1.2), converted,
      scenario run v1.0 vs v1.2 → pass — evidence:
      `tests/e2e/test_recording_godot.py` (2 tests, skipif no Godot bin)
- [x] Full-suite regression check: 232 passed (unit + integration + e2e)

## Modified files

- `src/continuitylab/recording/__init__.py` — new module; public surface exports
- `src/continuitylab/recording/schema.py` — `SCHEMA_SESSION="cl-session/1"`,
  record models (`SessionMeta`, `CatalogRecord`, `CatalogAction`,
  `ActionRecord`), size caps (`MAX_RECORD_BYTES`=1 MiB,
  `MAX_SESSION_FILE_BYTES`=64 MiB), `SESSION_LOG_ENV_VAR="CL_SESSION_LOG"`
- `src/continuitylab/recording/errors.py` — typed errors subclassing
  `ContinuityLabError`: `SessionLogError` (E_CL_SESSION_LOG),
  `SessionLogMalformedError`, `SessionLogOversizeError`, `SessionLogTruncatedError`
  (core/errors.py is outside this track's write scope, so errors live here)
- `src/continuitylab/recording/writer.py` — `SessionLogWriter`: writes meta +
  catalog records on open, appends action records; enforces per-record and
  whole-file caps (oversize → typed error, never silent truncation)
- `src/continuitylab/recording/reader.py` — `read_session_log`: streaming
  bounded-IO reader; strict ordering (meta first, catalog second, actions
  after), strictly increasing step indexes, trailing-newline requirement
  (truncation refused), unknown fields/types rejected
- `src/continuitylab/recording/converter.py` — `convert_session_to_scenario` +
  `CoverageReport`; coverage validated against the catalog captured at record
  time (or an explicit override); refuses when no catalog exists
- `src/continuitylab/recording/recorder.py` — `SessionRecorder`: drives a
  registered adapter with session logging enabled (process adapters get
  `CL_SESSION_LOG` in env; mock adapters get the writer injected after
  `hello`); reads the session log back at the boundary and reports
  requested-vs-recorded action counts
- `src/continuitylab/adapters/base.py` — `MockAdapter`: optional `session_log`
  writer; `_log_session_action` records every `execute_action` with canonical
  observation hash (mock profile set paths); logging failures become events,
  never protocol breakage
- `game/adapter/cl_adapter.gd` — session logging when `CL_SESSION_LOG` is set:
  appends one NDJSON action record per `execute_action` (action id, params,
  observation hash via `CanonicalHash`, step index, ok/error, timestamp);
  failures go to stderr, protocol unchanged (no new mandatory methods)
- `src/continuitylab/cli/main.py` — `record` + `scenario-from-session` commands
- `tests/unit/test_recording.py` — new (29 tests)
- `tests/integration/test_recording_pipeline.py` — new (9 tests)
- `tests/e2e/test_recording_godot.py` — new (2 tests, skipif no Godot bin)

## Technical decisions

- **Session log layout**: NDJSON with strict ordering — meta record (first),
  optional catalog record (second), action records after. Rationale: the
  catalog captured at record time is the converter's coverage baseline, so
  conversion is self-contained and honest without re-querying a game.
  (ADR 0008; meta carries project/game/version/fixture/adapter ids as specified.)
- **Who writes what**: the engine writes meta+catalog (it knows project,
  fixture, recording id; catalog comes from `hello`); adapters append action
  records (Godot game-side via `CL_SESSION_LOG`; mock engine-side via injected
  writer). Ordering is safe because meta+catalog are written before the first
  `execute_action` is dispatched and adapters only append on invocations.
  Rationale: ADR 0008 puts action logging adapter-side; no new protocol
  methods/events are required (ADR 0002 preserved).
- **Godot append semantics verified empirically** (Godot 4.7.2):
  `FileAccess.WRITE` **truncates** an existing file; appending requires
  `READ_WRITE` + `seek_end()`. Using WRITE would have destroyed the
  engine-written meta/catalog records. Evidence:
  `.audit-scratch/recorder/fileaccess_test.gd` run against the pinned binary.
- **Honest coverage**: actions whose id is not in the recorded catalog are
  reported (step index + id) and excluded; failed-but-catalogued actions are
  **kept** (the run pipeline judges asymmetric failures on both versions);
  partial scenarios are labelled via `metadata.semantic_coverage` +
  description. No catalog at all → converter refuses (typed error) rather
  than guessing. (Charter honesty rule; prior-art §2.3.)
- **Bounded IO** (SECURITY.md §2.1): 1 MiB per record, 64 MiB per file,
  streaming line-by-line reads; malformed/oversize/truncated are distinct
  typed errors. Session logs carry no save content beyond hashes + params.
- **Step indexes** are assigned by the logging side (writer/adapter),
  strictly increasing; gaps are tolerated (e.g. an oversize record skipped by
  the adapter) but order violations are rejected at the reader boundary.
- **`record` action sources**: `--scenario FILE` (executes the scenario's
  actions) or repeatable `--action ID` (no params); with neither, an
  action-less session (meta+catalog) is recorded with a warning. The base
  signature `record --project P --version V --fixture F --out SESSION` works
  as specified.
- **`scenario-from-session` defaults**: baseline = candidate = the session's
  recorded version (a legitimate self-consistency/determinism check);
  `--baseline`/`--candidate` override; `--project` validates versions +
  fixture against the project museum (exit 2 otherwise).

## Test results

```
$ .venv/bin/python -m pytest tests/unit tests/integration -q
213 passed, 1 warning in 6.57s

$ CONTINUITYLAB_GODOT_BIN=/home/ry/AI/tools/godot-4.7.2/godot LIBGL_ALWAYS_SOFTWARE=1 \
    .venv/bin/python -m pytest tests/e2e -q
19 passed, 1 warning in 17.45s

$ CONTINUITYLAB_GODOT_BIN=/home/ry/AI/tools/godot-4.7.2/godot LIBGL_ALWAYS_SOFTWARE=1 \
    .venv/bin/python -m pytest tests/ -q
232 passed, 1 warning in 25.59s
```

New-test breakdown: 29 unit + 9 integration + 2 e2e = 40 new tests, all
passing. The existing Godot protocol e2e tests (hello/observe/execute/save/
migration across v1.0/v1.1/v1.2) still pass with the modified reference
adapter — protocol semantics unchanged.

Sample coverage report (mock adapter, real CLI output):

```
$ continuitylab record --project P --version game-1.0 --fixture save-001 \
      --out session.ndjson --scenario source.json
session recorded: .../session.ndjson
recording id:  rec-9b1eba15f86c
game/version:  mock-game @ game-1.0 (adapter: mock)
fixture:       save-001
actions:       5 recorded of 5 requested (catalog: 6 actions)

$ continuitylab scenario-from-session session.ndjson --out scenario.json \
      --contract abilities.json --baseline game-1.0 --candidate game-1.1
scenario written: .../scenario.json (session-rec-9b1eba15f86c)
session:   .../session.ndjson (rec-9b1eba15f86c)
versions:  baseline=game-1.0 candidate=game-1.1
coverage: 4/5 recorded actions covered by the catalog (6 catalogued); 1 uncovered
uncovered actions (excluded from the scenario — no catalogued semantic action matches):
  step 4: 'fly' (game-level failure during session)
note: the scenario is partial — uncovered actions were excluded; see the coverage report above
```

## Unresolved issues

- **Semantic-coverage limits (inherent, documented per ADR 0008):** coverage
  depends on how much of play goes through the semantic action layer. Player
  actions with no catalogued equivalent (movement outside `explore`, camera,
  UI pan, raw input) are reported uncovered and excluded — full coverage
  requires a well-designed action catalog (a game-design concern, not a tool
  bug). The converter never fabricates actions to close gaps.
- **Raw-input inference deferred (ADR 0008 decision):** observation-delta
  inference and raw-input→semantic mapping are out of scope for v0.2.0-alpha
  (research-grade, ambiguous; honesty culture demands it not be presented as
  fact). The `cl-session/1` schema leaves room for an optional opaque
  `input_trace` record later without breaking the reader (unknown record
  types are currently rejected — adding a type is a schema-version bump).
- **UI-mode play is not logged:** only adapter-mode (`execute_action`) is
  instrumented. The reference game's UI mode calls `GameState.execute_action`
  directly; logging it would require a game-side autoload hook outside this
  track's write scope (`game/main.gd`, `game/services/`). Deferred.
- **Frozen version snapshots lack session logging:** `game/history/v1.0` and
  `v1.1` are historical builds and were deliberately not modified; recording
  works against builds whose adapter carries the logging (currently v1.2 /
  `game/`). Recording against older builds yields meta+catalog only, and the
  CLI warns ("the adapter did not log every requested action").
- **`docs/ADAPTER_PROTOCOL.md` not updated** (outside this track's write
  scope): the `CL_SESSION_LOG` env var and the `cl-session/1` record shapes
  should be documented there by the docs/integration track.
- **Dashboard/API integration not done** (API/dashboard are outside this
  track's write scope): a `POST /api/recordings/convert` job endpoint and a
  Recordings view would reuse `SessionRecorder` + `convert_session_to_scenario`
  directly (prior-art §2.3 sketch).

## Exact next steps

1. Integrate: review this track's diff (`src/continuitylab/recording/`,
   `adapters/base.py`, `game/adapter/cl_adapter.gd`, `cli/main.py`, tests),
   fold into `DEVELOPMENT_STATUS.md`, commit at the verified milestone.
2. Docs track: add `CL_SESSION_LOG` + `cl-session/1` to
   `docs/ADAPTER_PROTOCOL.md`; mention `record`/`scenario-from-session` in
   the README/CLI docs.
3. Optional follow-ups (post-alpha): API/dashboard recording endpoints;
   game-side UI-mode logging hook; `input_trace` schema extension (version
   bump) if raw-input debugging is ever required.

## Verified vs unfinished

**Verified:**
- `cl-session/1` writer/reader round trip, strict boundary validation
  (malformed/oversize/truncated/order/step-index → typed errors), bounded IO
  — 29 unit tests.
- Mock-adapter session logging end-to-end: record → session file with meta +
  catalog + action records (observation hashes, honest failures) —
  integration tests.
- Godot reference adapter session logging against the real materialised
  v1.2 build: 7-action real session recorded, converted (6/7 coverage,
  `fly` uncovered), scenario validated and run v1.0 vs v1.2 → pass —
  e2e tests (skipif no Godot bin; ran with Godot 4.7.2 + software GL).
- Converter coverage honesty: uncovered reported + excluded, failed-covered
  kept, partial scenarios labelled, no-catalog refusal — unit + integration.
- CLI exit codes: 0 success, 2 usage (unknown version/fixture, malformed
  session, unknown project versions), 3 execution — integration tests.
- Full suite regression: 232 passed (no existing test broken; protocol
  conformance e2e still green with the modified adapter).

**Unfinished (deliberately, per scope):**
- API/dashboard recording surface (outside write scope).
- `docs/ADAPTER_PROTOCOL.md` documentation of `CL_SESSION_LOG` (outside write
  scope; flagged for docs track).
- UI-mode (non-adapter) play logging (outside write scope; deferred).
- Raw-input trace / observation-inference layers (deferred by ADR 0008).
