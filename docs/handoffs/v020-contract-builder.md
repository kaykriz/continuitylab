# Handoff record: track-dashboard — v0.2.0 capability 3 (contract builder + waivers)

**Owner:** track-dashboard (frontend/UX engineer subagent)
**Updated:** 2026-12-11T01:58:00+05:30
**Status:** complete (working tree; commits are the lead's job — nothing committed by me)

## Current objective

Implement capability 3 per ADR 0009: a visual behavioural contract builder +
structured waiver editor in the dashboard, resolving GitHub issue #2 (waiver
approver/timestamp/reason on run detail). Scope owned: `dashboard/src/**`,
`src/continuitylab/api/profiles.py` (new), `src/continuitylab/api/routes.py`
(waiver + profiles + save registration), `tests/integration/test_profiles_api.py`
(new), `tests/integration/test_waiver_api.py` (new), `tests/e2e/test_dashboard.py`
(extended). No new npm dependencies. Dashboard rebuilt; dist fresh in working tree.

## Completed work

- [x] **Backend: path-candidates endpoint** `GET /api/profiles/{game_id}/paths`
  (`src/continuitylab/api/profiles.py`) — derives observation-path autocomplete
  candidates from *persisted run records only* (adapter-declared profiles from
  hello + stored step observations). Bounded: MAX_RUNS_EXAMINED=200, MAX_PATHS=500,
  MAX_DEPTH=8, MAX_LIST_SAMPLE=8. Traversal-safe `game_id` (pattern
  `^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$`), 400 on malformed, 404 on unknown game,
  empty list + explanatory note when a game has no runs. Evidence:
  `tests/integration/test_profiles_api.py` (8 tests).
- [x] **Backend: contract save endpoint** `PUT /api/contracts/{contract_id}`
  (`src/continuitylab/api/routes.py`) — added because the e2e acceptance requires
  "create/edit contracts via forms, validate, save" and no save endpoint existed.
  Strict `cl-contract/1` validation via `load_contract_file` before writing (422 on
  invalid, nothing written), id-mismatch rejection, traversal-safe id (400),
  directory-containment gate (400), atomic write (tmp + replace).
- [x] **Backend: run-detail waiver enrichment (issue #2)** — `GET /api/runs/{run_id}`
  now joins structured waiver records from the current contract files at read time
  (`verdict.waiver` = full record or null; `waiver_note` explains the join). The
  persisted run record is untouched (additive, no silent schema change). Evidence:
  `tests/integration/test_waiver_api.py` (25 tests).
- [x] **Frontend: visual contract builder** (`dashboard/src/contract-builder/`):
  - `types.ts` — draft model, per-kind defaults, templates, payload stripping of
    UI-only keys (`_form`, `_scopeEnabled`).
  - `PathInput.tsx` — WAI-ARIA APG combobox (role=combobox/listbox/option,
    aria-activedescendant, Up/Down/Home/End/Enter/Escape, mouse selection),
    fed by the profiles endpoint; wildcard suggestions hidden for concrete-path
    fields (value_compare/set_compare reject `*`).
  - `PatternEditor.tsx` — guided pattern editor for pattern_preservation when/then
    (literals, `$name` key captures, `$any` keys/values, bindings, objects, lists,
    depth cap 6, mix-rule warnings) + per-side JSON sub-textarea fallback; invalid
    intermediate JSON is surfaced, never hidden.
  - `RuleForms.tsx` — typed forms for all four closed rule kinds with exact schema
    fields: pattern_preservation (when/then + templates), value_compare (cross XOR
    literal form, 8 operators, exists/missing gating), set_compare (4 set ops),
    numeric_delta (tolerance ≥ 0, exclude_skeletons list).
  - `WaiverEditor.tsx` — structured waiver cards: waiver_id, rule picker (from
    contract rules), approver, approval date, optional expiry, reason with ≥10-char
    live counter, optional scope (version pairs + fixture tags). Client checks mirror
    the strict schema; the validate API remains the authority.
  - `ContractBuilder.tsx` — orchestrator: Form⇄JSON tabs (role=tablist), two-way
    JSON sync with surfaced parse errors, debounced (500 ms) live validation +
    immediate first validation, Save button (enabled only when valid), game selector
    for path candidates, rule add/remove/kind-change/collapse, waiver section.
- [x] **Frontend: Contracts view rewrite** (`dashboard/src/views/Contracts.tsx`) —
  registered-contracts list (click loads into builder) + builder panel. Preserves
  the existing e2e contract: exactly one `.validate-result` element reading
  "✓ Valid contract: N rule(s)" when valid (no "invalid" substring when valid).
- [x] **Frontend: run-detail waiver disclosure (issue #2)**
  (`dashboard/src/views/RunDetail.tsx`) — waived verdicts render a
  `<details class="waiver-details">` disclosure: approver, approval date, reason,
  expiry, scope; honest fallback text when the record cannot be resolved (the
  run-time justification always remains in `verdict.details`); `waiver_note` shown
  under the contract results.
- [x] **Styles** (`dashboard/src/styles.css`) — builder/waiver/disclosure styles
  matching the existing dark GitHub theme (CSS vars, `.btn`, `.badge`, `.table`
  conventions); keyboard focus-visible outlines. ~400 added lines.
- [x] **Dashboard rebuilt** — `npm ci` (workspace-local cache; see Unresolved) +
  `npm run build` (tsc strict + vite). No new npm dependencies.
- [x] **E2E extended** (`tests/e2e/test_dashboard.py`) — fixture now also creates a
  waived contract + scenario and runs it (verdict "waived" asserted server-side);
  new `test_contract_builder_flow` (form edit → combobox path pick → JSON round-trip
  → structured waiver → validate → save → registered list → saved file carries the
  structured waiver) and `test_waiver_disclosure_on_run_detail` (approver/timestamp/
  reason/expiry/scope visible; zero console/page errors). Self-skip preserved
  (`_playwright_available()`). Original test kept; its first-row click made
  order-independent (see Technical decisions).
- [x] **Full suite green** — see Test results.

## Modified files

- `src/continuitylab/api/profiles.py` — NEW: honest-source path derivation.
- `src/continuitylab/api/routes.py` — `PUT /contracts/{id}` save; `GET
  /profiles/{game_id}/paths`; run-detail waiver enrichment (`_find_waivers_by_contract`,
  `_attach_waiver_records`).
- `tests/integration/test_profiles_api.py` — NEW: 8 tests (empty-but-valid before
  runs; derived-from-runs incl. profile/observation/wildcard kinds; unknown game 404;
  malformed ids 400; encoded traversal rejected with no stray files; cross-game
  isolation).
- `tests/integration/test_waiver_api.py` — NEW: 25 tests (structured validate
  round-trip; malformed-waiver rejection; save persistence + invalid-waiver no-write;
  id mismatch; malformed/encoded-traversal ids; run-detail waiver records; unresolvable
  record degrades honestly; unknown run 404; expired waiver not applied).
- `dashboard/src/api.ts` — `WaiverRecord`/`WaiverScope`/`ProfilePathCandidate`/
  `ProfilePathsResponse` types; `api.saveContract`, `api.profilesPaths`; verdict
  `waiver?` + `waiver_note?`.
- `dashboard/src/contract-builder/{types,PathInput,PatternEditor,RuleForms,WaiverEditor,ContractBuilder}.tsx|ts` — NEW.
- `dashboard/src/views/Contracts.tsx` — rewritten around the builder.
- `dashboard/src/views/RunDetail.tsx` — waiver disclosure + note.
- `dashboard/src/styles.css` — builder styles appended.
- `dashboard/dist/**` — rebuilt (fresh in working tree; **lead must commit** for the
  CI freshness guard `.github/workflows/ci.yml` `git diff --exit-code -- dashboard/dist`).
- `tests/e2e/test_dashboard.py` — extended (waived fixture run + 2 new tests +
  order-independent row targeting).

## Technical decisions

- **Paths endpoint sources honestly from persisted run records only** — adapter
  profiles (from hello) + stored step observations; no fabrication, no museum/session
  dirs (not sources), no in-memory-only state. Rationale: the endpoint must never
  invent paths a rule could not match. Games without runs → 200 + empty list + note.
  Documented in the module docstring.
- **Waiver records joined at read time** — `RuleVerdict` persists only `waiver_id` +
  `details` (details embeds the run-time justification text). The run-detail API
  enriches verdicts with the *current* contract file's record (`verdict.waiver`).
  Rationale: no silent schema change to persisted records; if the contract file was
  edited/removed after the run, the UI says so honestly and the run-time justification
  remains visible in `details`. Caveat documented in code + UI.
- **Save endpoint added** (`PUT /api/contracts/{id}`) — the e2e acceptance requires
  form-based create+save; none existed. Strict validation before write, traversal-safe
  id, containment gate, atomic write. Rationale documented in routes.py.
- **E2E row-order fix** — `db.list_runs` orders by `created_at DESC, run_id DESC`
  and `utc_now_iso` has *second* granularity, so with two fast mock runs the row order
  is decided by the random run_id tiebreak (observed: waived run first). The original
  test's "click first row → regression" was made order-independent via
  `filter(has_text=re.compile(r"reactor-quest(?!-waived)"))`. This is a pre-existing
  ordering property, not a regression I introduced.
- **Guided pattern editor is assistance, not a full visual pattern language** — per
  ADR 0009; complex patterns use the per-side JSON sub-textarea. The strict validator
  remains the authority everywhere.
- **No new npm dependencies** — combobox, tabs, editors are hand-rolled against the
  existing React 18 + Vite toolchain.

## Test results

```
.venv/bin/python -m pytest tests/integration -q
  → 129 passed (incl. 8 profiles + 25 waiver tests)

.venv/bin/python -m pytest tests/e2e/test_dashboard.py -q
  → 3 passed (renders-with-real-data, contract-builder-flow, waiver-disclosure)

.venv/bin/python -m pytest tests/ -q
  → 216 passed, 18 skipped (skips = pre-existing godot-binary absence), 1 warning
```

Dashboard build (`cd dashboard && npm ci --no-audit --no-fund --cache <workspace> && npm run build`):
tsc strict clean; vite build clean.

**Bundle delta** (baseline → current):
- JS: `index-uMO9c2AT.js` 180,499 B → `index-D9RFi4ms.js` 217,254 B (**+36,755 B, +20.4%**; gzip 64.48 kB)
- CSS: `index-DctqTBLD.css` 8,500 B → `index-n14-Cs9E.css` 13,306 B (**+4,806 B, +56.5%**; gzip 3.21 kB)
- dist total: 189,499 B → 231,060 B (**+41,561 B**)

## Unresolved issues

- **Lead's mid-work commits captured an intermediate frontend state.** HEAD
  (`a05c8bf`) contains e.g. `PatternEditor.tsx` with the unused-`id` TS error and
  `ContractBuilder.tsx` with a duplicate `.validate-result green` class; the working
  tree fixes both. Impact: none if the lead commits the current working tree; the
  committed intermediate state would not pass `tsc -b`.
- **CI freshness guard**: `dashboard/dist` is rebuilt but uncommitted (old assets
  deleted, new assets untracked). The lead must `git add dashboard/dist` + commit,
  or `.github/workflows/ci.yml` (`git diff --exit-code -- dashboard/dist`) fails.
- **npm cache**: the default `~/.npm` cache is read-only under the session sandbox;
  `npm ci` needs `--cache <workspace-path>` (used `.audit-scratch/npm-cache`). Not a
  project issue — environment note for anyone rebuilding.
- **Deferred (honest status)**:
  - Guided pattern editor covers literals/captures/bindings/`$any`/objects/lists to
    depth 6; deeper or exotic patterns require the JSON sub-view (by design, ADR 0009).
  - Path autocomplete only offers paths seen in persisted runs; a game with no runs
    shows an empty candidate list + explanatory note (typing still works; validation
    is the authority).
  - Waiver records on run detail reflect the *current* contract file; historical
    records of since-edited contracts are not reconstructable (run-time justification
    text in `verdict.details` always remains).
  - `DEVELOPMENT_STATUS.md` line 35 ("⏳ #2 — Waiver approver/timestamp/reason on
    dashboard run detail") is the lead's to flip — I did not touch that file (not in
    my write scope).

## Exact next steps

1. Lead: review + commit the working tree (all files above), **including
   `dashboard/dist`** (freshness guard). Suggested message: "Capability 3: visual
   contract builder + structured waivers (issue #2) — 216 tests pass".
2. Lead: flip `DEVELOPMENT_STATUS.md` #2 line to verified once integrated.
3. Optional polish (not blocking): code-split the builder chunk if the +36.8 kB JS
   delta matters later; persist waiver snapshots on runs if historical fidelity is
   ever required (would be a schema change — needs an ADR).

## Verified vs unfinished

**Verified:**
- Path endpoint: 8 integration tests (derivation, bounds, 400/404, traversal, isolation).
- Save endpoint: strict validation, no-write-on-invalid, id safety, atomic write
  (integration tests + e2e save flow).
- Run-detail waiver enrichment: structured records, honest degradation, expired-waiver
  non-application (25 integration tests).
- Builder UI end-to-end in a real browser: form edit, combobox path pick from the
  live endpoint, JSON round-trip, structured waiver, live validation, save, registered
  list refresh, saved file carries the waiver (e2e, zero console/page errors).
- Issue #2 disclosure in a real browser: approver/timestamp/reason/expiry/scope visible
  on a waived run (e2e).
- Full suite: 216 passed, 18 skipped (godot-binary absence, pre-existing).
- Dashboard builds clean under strict tsc; no new npm deps.

**Unfinished:**
- Nothing implemented-but-unverified in my scope. Deferred items above are design
  boundaries (documented), not incomplete work.
- Commits + `DEVELOPMENT_STATUS.md` update are the lead's job (per AGENTS.md rules 4/10).