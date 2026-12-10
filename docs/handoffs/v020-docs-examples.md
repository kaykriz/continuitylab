# Handoff record: v0.2.0 docs/examples track (track-docs)

**Owner:** track-docs (subagent of lead)
**Updated:** 2026-12-11T00:31+05:30
**Status:** complete (issues #1, #3 + onboarding delivered; #4 scaffolded, UNFINISHED by design)

## Current objective

Resolve internal-backlog issues #1 (worked examples for all four contract rule
kinds) and #3 (integration tests for gate behaviour with waived violations),
improve onboarding (new `docs/ONBOARDING.md` + cross-links), and prepare — but
not finish — issue #4 (waiver-approval workflow example) which depends on the
Phase-1 structured waiver API/CLI.

## Completed work

- [x] **Issue #1 — runnable worked examples** for all four rule kinds
  (`pattern_preservation`, `value_compare`, `set_compare`, `numeric_delta`) in
  `docs/BEHAVIOUR_CONTRACTS.md` §8: harness (mock-adapter lab with clean +
  regressed candidates), per-kind contract snippet + observation shape + one
  passing and one failing example with **real verified outputs** and exact
  reproduce commands; §8.6 waiver/gate end-to-end walkthrough; §8.7
  reproduction notes. Every documented command was executed and verified with
  `.venv/bin/continuitylab` (see Test results).
- [x] **Issue #3 — `tests/integration/test_gate_waivers.py`** (16 tests, all
  passing, no Godot required): valid waiver → `waived` verdict + exit 0 +
  run-record/report audit trail; gate honours `allowed_verdicts` (waived-pass
  exit 0 vs waived-blocked exit 1, incl. the default `["pass","waived"]`);
  unwaived violation blocks; multi-requirement aggregation; empty requirements
  → exit 2; expired waiver does not waive (+ today-expiry boundary applies);
  malformed `date`/`expires` rejected at the schema boundary (exit 2 — can
  never waive); unknown `rule_id` rejected; scope (version pairs / fixture
  tags) enforced both directions.
- [x] **Onboarding — `docs/ONBOARDING.md`**: full journey (install wheel or
  source → `hello` → `demo` → `init` → register versions, mock first / Godot
  second → fixture import → first contract linking §8 worked examples →
  scenario → run + exit codes → gate + `allowed_verdicts` → dashboard `serve`
  → session recording **marked Phase-1 pending** (ADR 0008; recorder docs land
  with track-recorder) → explore/minimise → help via issue #5 channel).
- [x] **Cross-links**: one-line ONBOARDING pointer in `README.md` quick-start
  area only; intro note + Further-reading entries in
  `docs/TUTORIAL_GODOT_INTEGRATION.md`.
- [x] **Issue #4 — `examples/waiver-workflow/` scaffold** (UNFINISHED by
  design): `continuitylab.json` (two mock versions + gate requirement),
  `contracts/intended-change.json` (waiver-target rule, `waivers[]` empty),
  `scenarios/quest.json`, `fixtures/quest-save.bin` + sha256 `manifest.json`,
  `README.md` describing the 4-step waiver loop with an explicit UNFINISHED
  banner. The interim hand-edit path was verified end-to-end **on the scaffold
  itself** (import → REGRESSION exit 1 → hand-edit waiver → WAIVED exit 0 →
  gate PASSED exit 0 → report shows waived + justification), then restored to
  shipped state (empty waivers, no `data/`).
- [x] **Doc-accuracy fix (disclosed)**: `docs/BEHAVIOUR_CONTRACTS.md` §3.1
  claimed "a single-element pattern list applies to every element" — the
  implementation (`contracts/predicates.py`, module docstring included)
  requires equal list lengths; verified empirically
  (`collect_bindings({"abilities": {"unlocked": ["$a"]}}, 2-element list)` →
  `[]`). Corrected the bullet. One-line change outside the worked-examples
  section; flagged here for lead review.

## Modified files

- `docs/BEHAVIOUR_CONTRACTS.md` — added §8 (runnable worked examples, 8.1–8.7);
  pointer from §7; §3.1 list-semantics bullet corrected (disclosed above).
- `docs/ONBOARDING.md` — **new**: full onboarding journey.
- `docs/TUTORIAL_GODOT_INTEGRATION.md` — onboarding cross-links (intro note +
  Further reading).
- `README.md` — one-line ONBOARDING.md pointer in the Quick start area.
- `tests/integration/test_gate_waivers.py` — **new**: 16 gate/waiver
  integration tests (issue #3).
- `examples/waiver-workflow/` — **new scaffold** (README.md,
  continuitylab.json, contracts/, scenarios/, fixtures/): issue #4, UNFINISHED.
- `docs/handoffs/v020-docs-examples.md` — this record.

No commits made by this track (per AGENTS.md rules 4/10 integration + commits
are the orchestrator's job). The lead integrated all track-docs files in
commit `fdb0645` (2026-12-11); see the `my-lab/` contamination note under
Unresolved issues.

## Technical decisions

- **Mock adapter as the examples substrate** — Godot is not available in this
  environment and the mock's `mock_regressions=true` candidate deterministically
  loses the `scan` ability on `restore_power`, giving every failing example a
  reproducible source. Rationale: copy-paste runnable for all readers, no
  engine dependency (matches issue #1's "mock adapter or examples/demo-project"
  allowance).
- **One rule per kind that can both pass and fail**, except `numeric_delta`:
  the mock injects no numeric drift, so its failing example demonstrates the
  documented type guard (§3.4 "non-numeric at matched path → violated") via a
  wrong-kind authoring mistake — framed honestly as such, not as fake drift.
- **`value_compare` failing example uses a short scenario** (quest never
  completed) rather than index paths into set-canonicalised lists (fragile
  pedagogy). The PASS run's first-divergence attribution line is explained in
  §8.3 (per-step evaluation attributes; verdict comes from final evaluation).
- **Waiver tests pin contract-file-recorded behaviour** — there is no waiver
  API/CLI yet; tests document this in the module docstring so Phase-1 waiver
  API work cannot silently change gate semantics.
- **Scaffold generated via CLI** (`init` + `version add`) so
  `continuitylab.json` is correct by construction; runtime `data/` removed from
  shipped scaffold; fixture ships as bytes + sha256 manifest (hash-verified on
  import, ADR 0005).

## Test results

```
.venv/bin/python -m pytest tests/integration/test_gate_waivers.py -q
16 passed in 0.46s

.venv/bin/python -m pytest tests/integration/test_gate_waivers.py \
    tests/integration/test_cli.py tests/integration/test_run_pipeline.py -q
39 passed in 2.79s
```

Full-suite runs during this track (moving target — parallel tracks landing
work): `tests/integration` showed transient failures **only** in
track-dashboard's untracked in-progress files (`test_profiles_api.py`,
`test_waiver_api.py` — e.g. `PUT /api/contracts/{id}` → 405, endpoint not yet
wired). None of my files were involved; my three test files above pass
consistently. Full `tests/` run at that point: 153 passed, 12 skipped (e2e
Godot/browser), 1–2 failed (other tracks' in-progress files). **Lead should
re-run the full suite after all Phase-1 tracks land.**

Every documented command in `docs/BEHAVIOUR_CONTRACTS.md` §8 and
`docs/ONBOARDING.md` was executed against `.venv/bin/continuitylab` (Python
3.14.4, CLI 0.1.1): init / version add ×3 / fixture import / validate contract
×6 / validate scenario ×4 / run ×10 (pass, regression, waived, expired,
scope-mismatch ×2, tag-mismatch, malformed-rejection, type-guard) / gate ×5
(waived-pass 0, waived-blocked 1, unwaived 1, empty-config 2, --json) /
report / bundle export+inspect / serve (curl `/api/health` + dashboard root) /
hello / demo. Scaffold walkthrough verified on `examples/waiver-workflow/`
itself (steps 0–4, interim path), then restored.

## Unresolved issues

- **`my-lab/` contamination in commit `fdb0645`** (lead's integration commit):
  the lead's `git add` swept in `my-lab/continuitylab.json` — a verification
  artifact I created while executing the ONBOARDING.md commands, then deleted
  from the working tree (git shows an unstaged deletion). **Fix:** commit the
  deletion (`git add -A` or `git rm my-lab/continuitylab.json`). The file is
  not referenced by any doc (ONBOARDING.md's `my-lab/` is a user-created
  example location). All other track-docs files in `fdb0645` match the working
  tree exactly.
- **Issue #4 Phase-2 remainder** (by design): waiver approval via structured
  waiver API/CLI once Phase 1 lands (track-dashboard is building it —
  `test_waiver_api.py` exists, contract-save endpoint not wired yet). Then:
  wire the final command/endpoint name into the scaffold README, verify the
  full loop end-to-end with real outputs, optionally extend to the Godot demo
  project, remove the UNFINISHED marker.
- **`GateRequirement.require_no_regressions`** is defined in `src/.../config.py`
  but never referenced by the `gate` command (vestigial). src/ is outside my
  write scope — flagged for lead.
- **PASS runs can show a first-divergence attribution line** (per-step
  contract evaluation fires mid-run for absolute-state rules). Documented in
  §8.3; possible dashboard UX wart — flagged, not fixed (src out of scope).
- **Recorder docs**: `docs/ONBOARDING.md` §10 marks session recording as
  Phase-1 pending (ADR 0008; `src/continuitylab/recording/` untracked,
  track-recorder in progress). Update the section when recorder docs land.
- **§3.1 correction** (disclosed above) — lead to review/accept.

## Exact next steps

1. Lead: review + commit this track's files (list under "Modified files");
   re-run the full suite once Phase-1 tracks land.
2. Phase 2 (after waiver API/CLI lands): finish `examples/waiver-workflow/`
   per its README "What remains for Phase 2" list.
3. When recorder docs land: replace the pending marker in
   `docs/ONBOARDING.md` §10 with real links.
4. Optional: consider wiring `require_no_regressions` or removing it (src
   decision, lead's call).

## Verified vs unfinished

**Verified:** issue #1 worked examples (all commands + outputs executed);
issue #3 tests (16/16 passing, no Godot); onboarding doc (all commands
executed, `serve` smoke-tested via curl); scaffold interim loop (executed on
the scaffold itself, then restored); §3.1 list-semantics correction (empirical
check).

**Unfinished (by design):** issue #4 — scaffold only; waiver-approval step
awaits the Phase-1 structured waiver API/CLI; clearly marked UNFINISHED in
`examples/waiver-workflow/README.md` and above.