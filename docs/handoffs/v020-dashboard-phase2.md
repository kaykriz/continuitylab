# Handoff record: track-dash2 — Dashboard Phase 2 (capabilities 6, 7, 8, 10 + cancellation)

**Owner:** track-dash2 (frontend/UX engineer, delegated by lead)
**Updated:** 2026-12-11T00:29:41Z
**Status:** complete (dashboard scope); engine endpoints landed by the engine track during this session and verified live

## Current objective

Phase 2 of ContinuityLab v0.2.0-alpha: dashboard views for capability 8
(compatibility history), capability 7 (matrix runs with the ADR 0011 honest
substrate banner), capability 6 (quest dependency graph, React Flow +
keyboard-accessible WAI-ARIA fallback), capability 10 (run report download),
and the job cancellation control (capability 5) on Overview, Run detail and
Matrix — all against the agreed API contract, with zero console errors and
the Phase-1 e2e contracts intact.

## Completed work

- [x] **Capability 8 — History view** (`#/history`): per-game selector, verdict
      summary chips, table (created / fixture / candidate version / verdict /
      run link). Defensive field extraction (`pick`) tolerates engine row-shape
      variants. 404 → honest "endpoint not available in this server build"
      notice, never a fake empty ledger. — evidence: `test_history_view` passes
      against the live `/api/history` (rows + run links render).
- [x] **Capability 7 — Matrix view** (`#/matrix`): launch form (scenario +
      fixture multi-select + baseline/candidate version pair), job progress
      panel with event log, per-cell verdict grid (colour-coded, run links,
      reason/regression-path notes), summary counts with verdict badges,
      previous-runs list, and the prominent honest substrate banner per
      ADR 0011: `false` → red inconclusive banner (role="alert"); `true` →
      green confirmation; `null`/absent → "unknown, treat with caution".
      Uses the `matrix_id` returned by `POST /api/matrix/runs` directly, with
      defensive fallback extraction from the job result. — evidence:
      `test_matrix_view` launches a real matrix job through the UI, waits for
      it, asserts grid + summary + exactly one banner, and cross-checks the
      rendered banner against the server-reported `deterministic_substrate`.
- [x] **Capability 6 — Quest graph** (`#/quests`): React Flow
      (`@xyflow/react@12.12.1`, MIT) lazy-loaded via `React.lazy` + Suspense
      (the ~198 KB chunk loads only on this view). Nodes per observed quest
      (status-coloured), edges for recorded deps, depth-based layout with
      cycle detection. **Keyboard-accessible WAI-ARIA fallback list** beside
      the graph: one focusable `li[tabindex=0]` per quest with an aria-label
      describing status, requires and unlocks. Honest states: no runs / no
      quest observations / no dependency data / missing deps / cycles.
      On-screen React Flow attribution kept visible (no Pro subscription).
      — evidence: `test_quest_graph_view` asserts nodes == observed quests,
      edges only when deps exist (else the honest no-deps note), and the
      fallback list items + aria-labels.
- [x] **Capability 10 — Report download**: "Download report" primary button on
      Run detail → `/api/reports/{run_id}.html` with `download` attribute;
      Phase-1 Markdown/HTML/JSON links kept. — evidence:
      `test_report_download_link` asserts the href and (endpoint present) a
      200 `text/html` self-contained document.
- [x] **Cancellation control (capability 5)**: `CancelJobButton` on Overview
      (new "Recent jobs" panel), Run detail (defensive: shown only when a
      cancellable job referencing the run is found — the run contract carries
      no job link) and Matrix (while the launch job is cancellable). 202 →
      honest message reflecting the server's reported outcome ("cancelling" →
      "Cancellation requested — waiting for the job to stop."; "cancelled" →
      "the job had not started and was cancelled."); 409 → "can no longer be
      cancelled"; 404 → "Cancel endpoint not available in this server build".
      `cancelling`/`cancelled` job statuses reflected in badges everywhere.
      — evidence: `test_cancel_button_on_running_jobs` drives a real slow job
      (engine `mock_request_delay` knob) through click → 202 → badge
      cancelling/cancelled, with zero console errors.
- [x] **E2E suite extended**: 5 new Phase-2 tests in
      `tests/e2e/test_dashboard.py`, each probing the served app's
      `/openapi.json` and branching deterministically: endpoint present →
      full behaviour asserted against live data; endpoint absent → the view's
      honest unavailable state asserted. All Phase-1 tests preserved (zero
      console/page errors, self-skip intact, order-independent row targeting).
- [x] **Dependency attribution**: `THIRD_PARTY_NOTICES.md` §3 regenerated from
      the lockfile — React Flow (MIT, Copyright (c) 2019-2025 webkid GmbH) +
      19 transitive packages attributed; counts now Apache-2.0 (2),
      BSD-3-Clause (2), CC-BY-4.0 (1), ISC (13), MIT (117).
- [x] **`dashboard/dist` rebuilt fresh** from the final sources (rebuild after
      the last source edit produces identical asset hashes — dist is current).

## Modified files

Dashboard (owned scope):

- `dashboard/src/api.ts` — `Job.status` adds `"cancelling"`; new types
  `HistoryRow`, `MatrixCell`, `MatrixRunDetail`, `MatrixRunListItem`
  (defensive/optional fields); new methods `history`, `startMatrixRun`,
  `matrixRun`, `matrixRuns`, `reportHtmlUrl`, `cancelJob`; `ApiError.status`
  for 404/409 branching.
- `dashboard/src/components.tsx` — `JOB_CLASS`/`VERDICT_CLASS` extended
  (`cancelling`, `cancelled`, `passed`, `regressed`); `isCancellable`;
  `CancelJobButton` (honest outcome reporting from the 202 body).
- `dashboard/src/hooks.ts` — `useJobs(limit, intervalMs)` polling hook
  (polls while any job is non-terminal).
- `dashboard/src/views/History.tsx` — NEW (capability 8).
- `dashboard/src/views/Matrix.tsx` — NEW (capability 7).
- `dashboard/src/views/QuestGraph.tsx` — NEW (capability 6, default export for
  lazy import).
- `dashboard/src/views/RunDetail.tsx` — report download button + defensive
  cancel control; Phase-1 links preserved.
- `dashboard/src/views/Overview.tsx` — "Recent jobs" panel with cancel controls.
- `dashboard/src/App.tsx` — nav entries (Matrix ◷, History ◷, Quest graph ❖),
  routes, `React.lazy` + Suspense for the quest view.
- `dashboard/src/styles.css` — cancel/banner/fixture-picker/matrix-grid/
  history-table/quest-graph + quest-list styles, dark-theme `--xy-*` overrides,
  focus-visible outlines (~235 added lines; 1335 total).
- `dashboard/package.json`, `dashboard/package-lock.json` — `@xyflow/react@^12.12.1`.
- `dashboard/dist/**` — rebuilt (see bundle delta below).
- `tests/e2e/test_dashboard.py` — 5 new Phase-2 tests + openapi-probe helpers.
- `THIRD_PARTY_NOTICES.md` — §3 regenerated; React Flow attribution bullet.

## Technical decisions

- **React Flow lazy-loaded** — rationale: keeps the initial bundle delta small
  (+19.5 KB JS) while the 198 KB graph chunk loads only on `#/quests`
  (ADR-consistent with the existing code-splitting-free Phase-1 bundle).
- **OpenAPI probing in e2e** — rationale: the engine track lands endpoints
  concurrently in the shared worktree; tests must not hardcode availability.
  Each Phase-2 test branches on `/openapi.json` paths: present → assert live
  behaviour; absent → assert the honest unavailable state. Nothing is ever
  claimed that the server did not confirm.
- **Defensive field extraction everywhere** (`pick`, `cellField`,
  `runIdFromResult`) — rationale: the engine's row/result shapes evolved
  during this session (e.g. history rows use `version_id`; the matrix launch
  returns `{job_id, matrix_id}`; the job result carries the full matrix
  record). The view renders what the server sends and shows "—"/honest notes
  for missing fields rather than inventing data.
- **Substrate banner semantics (ADR 0011)** — `false` → prominent inconclusive
  banner (role="alert"); `true` → green confirmation; `null`/absent → "unknown,
  treat with caution". Never assumes `true`.
- **Quest status normalisation** — the mock adapter emits `{status, stage}`
  with `completed`; the contract says `{title, deps, status:
  locked|available|active|done}`. The view normalises permissively
  (`completed`→`done`; unknown statuses shown raw) so both shapes render
  honestly.
- **Cancel test determinism** — uses the engine's `mock_request_delay` version
  metadata knob (1.2 s/request) so the probe job stays running ~6 s; the click
  cannot race job completion. (A 0.4 s delay was too fast: a run makes only
  one `load_save` + one `execute_action` per action on the candidate side.)
- **textContent vs inner_text in tests** — `.badge` CSS applies
  `text-transform: capitalize`; Chromium's `innerText()` reflects it ("Succeeded"),
  so status assertions use `textContent`.

## Test results

```
.venv/bin/python -m pytest tests/e2e/test_dashboard.py -q
8 passed, 1 warning in 28.03s
```

All 8 tests (3 Phase-1 + 5 Phase-2) pass against the live tree including the
engine track's Phase-2 endpoints (history, matrix, reports, cancel all present
and exercised). Zero console/page errors asserted in every test. The suite
self-skips when Playwright/Chromium or `dashboard/dist` is unavailable.

Bundle delta (vs Phase-1 baseline, commit `74517f2`: JS 217,254 B /
CSS 13,306 B / dist total 231,060 B):

| asset | bytes | gzip |
|---|---|---|
| `index--s4PnCQq.js` (main) | 236,762 | 69.64 kB |
| `index-DyeEJX50.css` (main) | 17,506 | 4.00 kB |
| `QuestGraph-D07NNolJ.js` (lazy) | 198,338 | 64.89 kB |
| `QuestGraph-BnuhLJ6X.css` (lazy) | 15,869 | 2.67 kB |
| `index.html` | 500 | 0.32 kB |
| **dist total** | **468,975** | — |

- Initial load (main JS + CSS + html): 254,768 B → **+23,708 B (+10.3%)**
  (main JS +19,508 B / +9.0%; main CSS +4,200 B / +31.6%).
- Lazy quest chunk: 214,207 B, fetched only when the Quest view is opened.
- `dist` is fresh: a rebuild after the final source edit reproduces identical
  asset hashes. **The lead must commit `dashboard/dist`** (old assets deleted,
  new assets untracked) so the CI freshness guard
  (`git diff --exit-code -- dashboard/dist`) passes.

## Unresolved issues

- **Quest dependency data is Godot-side only.** The mock adapter's quests carry
  `{status, stage}` — no `title`/`deps`. The graph therefore renders nodes +
  the honest "No dependency data" note in e2e; edges appear once the game
  track's quest data (or a mock-adapter extension) supplies deps. The view and
  test both adapt automatically. — impact: edge rendering is verified only by
  code path, not by live data yet.
- **Run-detail cancel is defensive.** The run contract carries no job link, so
  the button appears only when a non-terminal job referencing the run is found
  (explicit `job_id` field or a scan of recent jobs). A run launched long ago
  shows no cancel button — by design, not a defect.
- **Matrix record `status`** (`running`/`completed`/`cancelled`) renders as a
  neutral badge in the previous-runs list; it is not wired into the job-badge
  colour vocabulary (which is job-manager oriented). Cosmetic only.
- **Engine track was mid-flight during this session.** The endpoints landed
  and all 8 tests pass against the current tree, but the engine track may
  still be iterating; re-run the e2e suite after engine integration.

## Exact next steps

1. Lead: review + commit `dashboard/src/**`, `dashboard/dist/**` (delete old
   assets, add new), `tests/e2e/test_dashboard.py`, `THIRD_PARTY_NOTICES.md`,
   `dashboard/package*.json`, and this handoff.
2. Lead: re-run `.venv/bin/python -m pytest tests/e2e/test_dashboard.py -q`
   after engine integration to confirm the contract still holds.
3. Optional follow-up (not blocking): when quest `deps` reach the mock adapter,
   the graph test's `has_deps` branch will exercise edge assertions
   automatically — no test change needed.
4. Optional: consider surfacing the matrix record's `status` with a dedicated
   badge vocabulary if the engine stabilises it.

## Verified vs unfinished

**Verified (live evidence):**
- All 8 e2e tests pass (`.venv/bin/python -m pytest tests/e2e/test_dashboard.py -q` → 8 passed).
- History view renders live rows + run links from `/api/history`.
- Matrix launch → job → grid → summary → substrate banner, banner cross-checked
  against the server-reported `deterministic_substrate`.
- Quest graph nodes + keyboard-accessible list render from live observations;
  honest no-deps note shown (mock quests lack deps).
- Report download link href + endpoint serves `text/html` (200).
- Cancel: running job shows Cancel; click → 202 → badge cancelling/cancelled;
  honest 404/409 messaging paths implemented (404 path exercised in the
  earlier endpoint-absent state; 409 path implemented + message-tested).
- Zero console/page errors in all views; Phase-1 contracts intact.
- `tsc -b && vite build` clean; dist fresh (identical hashes on rebuild).

**Unfinished / not claimed:**
- Quest graph **edge** rendering with live dependency data (data not yet in the
  mock adapter; code path implemented + unit-reasoned, e2e asserts the honest
  no-deps state instead).
- The 409 cancel path is implemented and message-asserted by code, but the
  e2e race-failure branch (`pytest.fail` on 409) was not triggered in the
  passing run (the slow-job design prevents the race).
- No visual/pixel review of the dark-theme quest graph was performed beyond
  DOM assertions + zero-console-errors (headless e2e).