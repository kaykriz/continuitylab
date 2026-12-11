# Handoff record: review-v020 (independent senior review of v0.2.0 diff)

**Owner:** review-v020 (subagent of lead)
**Updated:** 2026-12-11T06:52+05:30
**Status:** complete

## Current objective

Independent review-only assessment of the full v0.2.0 diff (`git diff 13e1257..HEAD`;
v0.1.1-alpha tag → HEAD, 25 commits, 146 files, +21099/−304) across six risk-prioritised
areas: A security/boundaries, B correctness, C honesty/docs, D test quality,
E license/attribution, F performance. **No source was modified, nothing committed or
pushed.** This file is the sanctioned deliverable.

## Completed work

- [x] **Area A — security & boundaries.** Full API surface mapped (33 routes,
      `src/continuitylab/api/routes.py`). Path-traversal probes executed live against the
      app (null-byte, encoded-slash, `..%2F` on bundle/report/history/waiver/profile/matrix
      routes → all 400/404, no 500, no disclosure). SQL verified parameterized
      (`museum/database.py:308-325` `history_for_game`). HTML report escaping verified
      systematically (`reports/generator.py` `esc()` = `html.escape(quote=True)` at every
      user-controllable interpolation; only static `<script>`; banner colors from internal
      dicts). Body cap verified (`api/app.py:32` 4 MiB, Content-Length + streamed, 413
      tested `tests/integration/test_phase2_api.py:450`). Loopback + DNS-rebinding defence
      verified (`api/app.py:113-121` TrustedHostMiddleware; no CORS → JSON POST endpoints
      are CSRF-preflight-protected). Cancellation RLock fix verified correct
      (`api/jobs.py:74-77,157-191`). Museum write-once integrity verified
      (`museum/fixtures.py:62-124`: idempotent re-import, different-content rejection,
      copy-hash verification, read-time tamper detection, read-only chmod). Checkpoint
      containment verified (`checkpoints.py:114-118`). `PUT /api/contracts/{id}` verified
      (pattern + null-byte + URL/payload id match + containment + atomic tmp+replace,
      `routes.py:355-399`).
- [x] **Area B — correctness.** Gate `require_no_regressions` verified both directions
      (`config.py:51-60` `is_satisfied`; consumed by CLI gate and API gate route
      `routes.py:760`; tests `tests/unit/test_gate_semantics.py`). Determinism probe
      verdicts verified (`determinism/probe.py:188-208`; repeats<2 → SessionError pre-try;
      CancelledError/SessionError re-raised; other exceptions → `error` verdict). Matrix
      aggregation honesty verified (`matrix/runner.py:88-100,192-237,333-340`: everything
      non-pass/waived/regression → inconclusive; unstable substrate refuses verdicts;
      cancelled persisted, never a pass; own ThreadPoolExecutor avoids job-executor
      deadlock). Converter coverage honesty verified (`recording/converter.py:98-130,166-182`:
      uncovered excluded + reported; failed-covered kept; no catalog → refuse). Waiver
      scope/expiry verified (`contracts/evaluation.py:357-384`: expiry inclusive — valid
      through `expires` date; malformed expiry refuses to apply; scope pair/tag
      intersection; ISO dates validated at schema boundary `contracts/schema.py:152-160`).
      Quest projection legacy compat verified (`game/services/game_state.gd` `_ensure_shape`
      /`_project_quests`/`_refresh_quest_availability`; fixtures carry only
      locked/active/completed; completed→done mapping). Adapter session logging verified
      (`game/adapter/cl_adapter.gd` READ_WRITE + seek_end append; engine writes
      meta/catalog before first execute_action `recording/recorder.py:102-134`; oversize
      records skipped with stderr; logging failures never break protocol; e2e
      `tests/e2e/test_recording_godot.py` passes against real Godot 4.7.2).
- [x] **Area C — honesty & docs.** README verified honest (platform matrix, pre-release
      status, AI-assistance disclosure, no novelty claims). LIMITATIONS.md verified
      comprehensive and matching code (18 items incl. cooperative cancellation, quest-graph
      deps gap, waiver read-time join, editor-plugin manual load). ADAPTER_PROTOCOL §6 quest
      shape verified against game projection **and** real fixture data (fixtures carry only
      locked/active/completed — all handled). BEHAVIOUR_CONTRACTS §8 **executed verbatim**:
      §8.1 harness, §8.2 pattern_preservation (pass + regression), §8.4 set_compare,
      §8.5 numeric_delta + type guard, §8.6 waiver end-to-end + gate — every documented
      verdict line, divergence message and exit code reproduced exactly. PRIOR_ART §6
      verified as a hedged absence-of-evidence claim ("not a claim of global novelty").
      GIT_INVESTIGATION bisect verified: dry-run works on main repo; full bisect verified
      on throwaway clone (honestly stated); limitations explicit. ROADMAP/DEVELOPMENT_STATUS
      found stale (findings C1/C2).
- [x] **Area D — test quality.** Suite executed: 285 unit+integration passed (6.94s),
      30 e2e passed with Godot 4.7.2 (30.36s). Adversarial coverage sampled: traversal
      (matrix store, history, reports, waiver-API encoded traversal, profiles), oversize
      413, cancellation (running/unknown/409), waiver expiry, malformed-waiver rejection,
      id-mismatch rejection, fixture tamper/zip-slip. Gaps found: no Godot/browser e2e in
      per-PR CI (D1); no XSS-escaping regression test (D2); bench explore nan (D3/F1).
- [x] **Area E — license/attribution.** THIRD_PARTY_NOTICES.md cross-checked
      programmatically against `dashboard/package-lock.json`: **all 135 packages covered,
      zero license-label mismatches** (MIT 117, Apache-2.0 2, CC-BY-4.0 1, ISC 13,
      BSD-3-Clause 2). React Flow (`@xyflow/react`) explicitly attributed with transitive
      deps listed; on-screen attribution kept visible (`dashboard/src/views/QuestGraph.tsx:352`
      `proOptions={{ hideAttribution: false }}`). GAME_ASSETS.md provenance complete (all
      assets original, local managed pipelines, job ids/seeds/prompts; every listed file
      present under `game/assets/`). MIT LICENSE intact (Copyright (c) 2026 kaykriz).
- [x] **Area F — performance.** `scripts/bench.py --reps 3` executed; results compared
      against `docs/v020-audit.md` §4. **No regressions >25%; all operations equal or
      improved** (table below). Explore measured manually (bench harness emits nan on fresh
      checkout — finding F1).

## Modified files

- `docs/handoffs/review-v020.md` — this review record (the only file written; review-only
  constraint honoured: no source edits, no commits, no pushes).
- `.audit-scratch/review/bench.json` — benchmark output (scratch, gitignored).
- `.audit-scratch/review/lab/`, `.audit-scratch/review/demo-proj/` — scratch projects used
  to execute BEHAVIOUR_CONTRACTS §8 examples and the explore benchmark (scratch, gitignored).

## Technical decisions

- **Review-only discipline.** No source file was modified. All verification was executed
  against the working tree as-is; scratch artefacts confined to `.audit-scratch/review/`.
- **Live probes over static reading for security claims.** Traversal/null-byte/oversize
  behaviour was confirmed by executing requests against `create_app` (TestClient), not
  inferred from code alone.
- **Documentation claims verified by execution.** BEHAVIOUR_CONTRACTS §8 "copy-paste
  runnable and verified" was tested by running every documented command and diffing the
  output against the documented text.

## Test results

```
.venv/bin/python -m pytest tests/unit tests/integration -q
  → 285 passed in 6.94s

CONTINUITYLAB_GODOT_BIN=/home/ry/AI/tools/godot-4.7.2/godot LIBGL_ALWAYS_SOFTWARE=1 \
  .venv/bin/python -m pytest tests/e2e -q
  → 30 passed in 30.36s

.venv/bin/python scripts/bench.py --reps 3 --json .audit-scratch/review/bench.json
  → demo_s 0.181 · gate_s 0.164 · explore_s nan (harness gap, see F1)
    canonicalize_ms 10.419 · diff_same_ms 59.308 · diff_div_ms 63.005

explore measured manually (generated demo project, median of 3): 0.475 s

BEHAVIOUR_CONTRACTS §8 examples executed verbatim (§8.1 harness, §8.2, §8.4, §8.5, §8.6):
  → all documented verdict lines, divergence messages and exit codes reproduced exactly

scripts/bisect_regression.sh --good v0.1.1-alpha --bad HEAD --dry-run
  → setup complete (preflight, baseline materialisation, predicate generation OK)
```

### Performance comparison vs docs/v020-audit.md §4 baseline

| Operation | Baseline (audit §4) | v0.2.0 measured | Delta | Verdict |
|---|---|---|---|---|
| `demo --force` | 0.243 s | 0.181 s | −25.5% | improved |
| `gate` (regressed) | 0.228 s | 0.164 s | −28.1% | improved |
| `explore` (demo scenario) | 0.572 s | 0.475 s (manual) | −17.0% | improved |
| `canonicalize` 5k-leaf | 13.75 ms | 10.419 ms | −24.2% | improved |
| `diff` identical 5k-leaf | 62.01 ms | 59.308 ms | −4.4% | within noise |
| `diff` divergent 5k-leaf | 67.00 ms | 63.005 ms | −6.0% | within noise |

No operation regressed; the >25% regression threshold is not approached.

## Findings table

| ID | Severity | Area | Finding & evidence | Recommended fix |
|----|----------|--------------------------|------------------|
| R-01 | Medium | C (docs) | **ROADMAP.md stale/contradictory.** Milestones 1–7 all `[ ]` (`ROADMAP.md:10-58`) despite v0.1.0/v0.1.1 being published (CHANGELOG records them complete); Milestone 1 header "✅ (in progress)" (`:5`); prior-art "in progress" (`:10`) vs DEVELOPMENT_STATUS ✅ (`DEVELOPMENT_STATUS.md:98`); internal backlog #1–#4 `[ ]` (`ROADMAP.md:125-130`) while the same file's supporting-work says "#1/#3/#4 finished in v0.2.0" (`:99-101`) and DEVELOPMENT_STATUS marks all ✅ (`:56-59`); "Updated: 2026-12-10" header (`:3`) vs content citing 2026-12-11 policies (`:118`). A fresh session resuming from ROADMAP gets contradictory signals — contrary to AGENTS.md rules 1/11. | Sync checkboxes with reality (or state the "closed = published" convention explicitly at the backlog section); fix the Milestone 1 header and the Updated date. |
| R-02 | Medium | C (docs) | **DEVELOPMENT_STATUS.md partially stale.** "Last updated" header is v0.1.1 (`:3`) despite v0.2.0 track integration; "Known uncertainties" (`:185`) and Milestone 6 (`:160`) state "explicit mid-job cancellation is not implemented" — contradicted by implemented cooperative cancellation (track table `:20`, LIMITATIONS #5, ROADMAP `:100-101`); test counts stale (116 `:117`, 136 `:175` vs current 285+30); CI matrix "3.11–3.13" (`:170`) vs actual 3.11–3.14 (`ci.yml`); dashboard e2e "1 passed" (`:153,162`) vs 8. | Refresh the header, the cancellation statements, test counts, CI matrix range and dashboard e2e count; the v0.2.0 track table is current and should be folded into the milestone tables. |
| R-03 | Medium | D (tests) | **No XSS-escaping regression test for the HTML report.** The generator escapes systematically (`reports/generator.py` `esc()` at every interpolation — verified by reading), and `test_self_contained_report_html` (`tests/integration/test_phase2_api.py:326`) checks self-containedness, but **no test injects malicious user strings** (e.g. `<script>` in scenario title, waiver justification, adapter error) and asserts escaping. Reports are opened from `file://` (no server sandbox); a future unescaped interpolation would pass the suite. | Add a test that runs a scenario/contract carrying `<script>`/`"`/`'` payloads and asserts `&lt;script&gt;` (and no raw `<script`) in `GET /api/reports/{id}.html`. |
| R-04 | Medium | D (tests) | **Per-PR CI runs zero Godot/browser e2e.** `ci.yml` runs `pytest tests/` with all Godot/browser e2e self-skipping (no binaries; `ci.yml` comment acknowledges this). The riskiest integration paths — real adapter protocol, session recording over the wire, dashboard rendering, editor plugin — are enforced only by `release-candidate.yml` (tag/manual, skip=fail). Regressions there can land on main between releases. Documented tradeoff, but the highest-risk surface has the weakest per-commit coverage. | Consider a scheduled (nightly) or label-triggered CI job that installs Godot 4.7.2 + Playwright and runs `tests/e2e` with skip=fail, so main-branch regressions surface before the next release cut. |
| R-05 | Low | A (security) | **Markdown report escaping incomplete.** `reports/generator.py:165-166` `_md_escape` escapes only `|` and newlines; `record.summary` (`:62`), `contract_id` (`:70`), `d['reason']` (`:92`) and save/reload status/error (`:127`) are inserted raw. A crafted summary rendered by a markdown viewer allowing raw HTML could inject content. Impact limited: the API serves report.md as `text/plain` (`routes.py:863-866`), so direct browser impact is low. | Extend `_md_escape` (or use an established markdown-escaping helper) for all interpolated user strings; alternatively document that .md reports are plain-text artefacts, not for rendering. |
| R-06 | Low | A (security) | **Inconsistent id validation on bundle/report routes.** `GET /api/bundles/{run_id}/download` (`routes.py:922-931`) lacks `_validate_id` and any DB gating, unlike `/reports/{run_id}.html` (`:1201`) and `/runs/{run_id}/report.{fmt}` (`:855-857`, DB-gated). Live probes confirm no exploit today: null-byte → pathlib `is_file()` catches ValueError → 404 (verified, no 500); traversal ids cannot match the route. Defense-in-depth/consistency gap only. | Apply `_validate_id(run_id, "run_id")` to `download_bundle` (and optionally `get_report`/`make_bundle`) for consistency with the rest of the surface. |
| R-07 | Low | A/B (bounds) | **Unbounded matrix fixture list.** `MatrixRunRequest.fixture_ids` (`routes.py:1055`) has `min_length=1` but no `max_length`; bounded only by the 4 MiB body cap. A large list yields many cells → long-running job (each cell spawns two game builds). Loopback-only, trusted-user model — a DoS note, not a vulnerability. CLI `matrix --fixtures` is likewise unbounded (`cli/main.py`). | Add a sane `max_length` (e.g. 256) to the request model and/or a CLI cap, returning a clear 422/usage error beyond it. |
| R-08 | Low | F (perf harness) | **bench.py explore benchmark silently emits `nan` on fresh checkout.** `scripts/bench.py:80-86` measures explore against `REPO/demo-project/scenarios/demo-quest.json` — a gitignored runtime-generated path (`.gitignore:36`); `examples/demo-project` ships no `scenarios/`. The audit §4 mandate ("v0.2.0 must re-measure the same operations and record deltas honestly") is undermined for one operation unless the operator manually generates `demo-project/` first. (Explore was measured manually for this review: 0.475 s vs 0.572 s baseline — improved.) | Have bench.py generate the demo project itself (as it does for demo/gate) or point at a committed scenario; fail loudly instead of emitting nan. |
| R-09 | Low | B (docs) | **Waiver expiry inclusivity undocumented.** Implementation treats a waiver as valid *through* its `expires` date (`contracts/evaluation.py:371` `if expires_at < run_at: continue`), i.e. `expires == today` still applies. BEHAVIOUR_CONTRACTS §4 (`:184`) says only "expired waivers are ignored" without stating whether the expiry date is inclusive. | State the convention explicitly in §4 ("a waiver applies through, and expires after, its `expires` date"). |
| R-10 | Info | A (security) | **Checkpoint capture TOCTOU (accepted).** `checkpoints.py:114-118` checks containment (`resolve()` + `is_relative_to`) then `read_bytes()` at `:122`; a symlink swap between check and read could redirect the read. The adapter/game process is already outside the trust boundary (LIMITATIONS #1: adapters not sandboxed), so this adds no new exposure under the documented model. | No action required under the loopback/trusted-user model; optionally re-open with `O_NOFOLLOW` if the trust model ever changes. |
| R-11 | Info | C (docs) | **CHANGELOG.md `[Unreleased]` empty** — no v0.2.0 entry yet (`CHANGELOG.md:7-8`). Expected pre-release, but the task brief referenced a "CHANGELOG-draft"; no draft was found committed in the repo. | Cut the v0.2.0-alpha CHANGELOG entry at release time (RELEASE_PROCESS checklist item). |
| R-12 | Info | A (security) | **Fixture import accepts arbitrary absolute paths by design** (`routes.py:269-285`, LIMITATIONS #8, SECURITY.md F-31). Consistent with the loopback trusted-user model (the API can already register arbitrary launch commands); no file content is returned through the API. | None required; keep the documented framing if the API is ever rebound. |

### Verified-clean areas (no findings)

- **Path traversal / SQL injection / HTML XSS (live report):** all new endpoints validate
  ids against strict patterns (`routes.py:42` `_ID_PATTERN`, `api/profiles.py:50`
  `GAME_ID_PATTERN`, `museum/fixtures.py:174-181`); SQL parameterized; HTML report escapes
  every user-controllable interpolation. Live probes (null-byte, `..%2F`, encoded slash)
  return 400/404 with no disclosure.
- **Gate semantics:** `require_no_regressions=True` blocks any regression regardless of
  `allowed_verdicts`; `False` defers entirely to `allowed_verdicts` — verified in code,
  CLI, API route and tests, both directions.
- **Determinism/matrix honesty:** unstable substrate refuses pass/fail (all cells
  inconclusive, exit 4); cancelled runs/jobs/matrix records are persisted as `cancelled`,
  never counted as a pass; per-cell errors preserved in the record.
- **Museum integrity:** write-once, content-addressed, hash-verified on read; tamper
  detection and zip-slip/traversal tests present and passing.
- **License/attribution:** full lockfile coverage, exact license labels, React Flow
  attribution with visible on-screen credit, complete asset provenance, MIT intact.
- **Performance:** no regressions; all six operations equal or improved vs the audit §4
  baseline (table above).

## Unresolved issues

- **R-01/R-02 (stale status docs)** — impact: a fresh session or external reviewer
  resuming from ROADMAP.md / DEVELOPMENT_STATUS.md receives contradictory signals about
  completed milestones and implemented cancellation. Should be fixed before the v0.2.0
  release cut (docs/release track), not a code blocker.
- **R-03/R-04 (test gaps)** — impact: the HTML-report escaping invariant and the
  Godot/browser integration paths lack per-commit regression protection. Recommend
  addressing before release; neither blocks the current diff's correctness.
- **R-05/R-06/R-07/R-08/R-09** — low-severity hardening/consistency items; address at
  the maintainer's discretion.
- Known-unverified items carried from the track handoffs and **confirmed still open** by
  this review: editor-plugin GUI load is a manual owner step (LIMITATIONS #16,
  EDITOR_PLUGIN.md §"Manual verification"); quest-graph edge rendering cannot be exercised
  by the mock adapter (no `deps` — LIMITATIONS #13; the view degrades honestly); the
  409 cancel e2e race branch (cancel arriving between status check and terminal state) is
  inherently untriggerable in tests (cooperative cancellation, LIMITATIONS #5).

## Exact next steps

1. **Docs/release track:** fix R-01/R-02 (sync ROADMAP + DEVELOPMENT_STATUS with verified
   state), then cut the v0.2.0-alpha CHANGELOG entry (R-11) per RELEASE_PROCESS.
2. **QA track:** add the HTML-report XSS-escaping regression test (R-03); consider a
   scheduled Godot+Playwright e2e CI job (R-04).
3. **Engine track (optional hardening):** R-05 markdown escaping, R-06 `_validate_id` on
   bundle download, R-07 matrix fixture-list cap, R-08 bench explore harness, R-09 waiver
   expiry doc.
4. **Owner:** manual editor-plugin GUI load verification (EDITOR_PLUGIN.md) before
   publication; owner approval for any publication (AGENTS.md rule 9).

## Verified vs unfinished

**Verified (this review, with evidence):**
- Full v0.2.0 API surface security posture (live traversal/null-byte/oversize probes;
  parameterized SQL; systematic HTML escaping; body cap; loopback + TrustedHost; RLock
  cancellation fix; museum write-once; checkpoint containment; contract save containment).
- Correctness invariants: gate both directions, determinism verdicts, matrix aggregation
  honesty, converter coverage honesty, waiver scope/expiry, quest projection legacy compat,
  adapter session-log append semantics (e2e against real Godot 4.7.2).
- Test suite: 285 unit+integration + 30 e2e passing; adversarial coverage sampled.
- BEHAVIOUR_CONTRACTS §8 examples execute verbatim (all five subsections reproduced).
- License/attribution: 135/135 lockfile packages covered, labels exact, React Flow
  attributed, asset provenance complete, MIT intact.
- Performance: no regressions vs audit §4 (all six operations equal or improved).

**Unfinished / not covered by this review:**
- No code changes were made (review-only mandate); all findings are recommendations.
- The full bisect workflow was not re-run end-to-end on the main repo (dry-run verified;
  full verification was performed by the engine track on a throwaway clone, honestly
  stated in GIT_INVESTIGATION.md §3).
- Editor-plugin GUI load remains a manual owner step (out of scope for headless review).
- Dashboard visual quality was assessed only via the e2e suite and code reading, not by
  manual browser inspection.

## Overall verdict

**APPROVE WITH COMMENTS.**

No Critical or High findings. The security boundaries hold under the documented
loopback/trusted-user trust model; the correctness invariants (gate semantics,
determinism/matrix honesty, cancellation, museum integrity, waiver scope/expiry) are
verified in both directions; the documentation is largely honest and the runnable worked
examples reproduce exactly; license/attribution is complete and accurate; performance
shows no regressions. The Medium findings (R-01…R-04) are documentation-sync and
test-coverage gaps that should be addressed before the v0.2.0 release cut but do not
block the correctness or security of the current diff.