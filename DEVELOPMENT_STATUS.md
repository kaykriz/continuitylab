# DEVELOPMENT_STATUS.md — Live project status

**Last updated:** 2026-12-11 (v0.2.0-alpha in progress; all Phase-1/2 tracks integrated, full suite 315+ passed; independent review APPROVE WITH COMMENTS, findings being addressed).

Previous record: 2026-12-10T21:20+05:30 (v0.1.1-alpha PUBLISHED with owner approval: release https://github.com/kaykriz/continuitylab/releases/tag/v0.1.1-alpha with wheel+sdist+SHA256SUMS; CI, Release Gate and mandatory Release Candidate workflows green on revision 13e1257; published wheel hash matches local build; see `docs/handoffs/v0.1.1-release.md`)
**Updated by:** orchestrator at every verified increment.

## v0.2.0-alpha product upgrade (PUBLISHED 2026-12-11 with owner approval)

Publication record: release https://github.com/kaykriz/continuitylab/releases/tag/v0.2.0-alpha
(tag v0.2.0-alpha on revision 7b9ca1d; wheel + sdist + SHA256SUMS; wheel hash
098ff423… identical to the pre-tag build, sdist rebuilt from the tagged
revision). CI, Release Candidate and Release Gate workflows green on 7b9ca1d.
Issues #1–#4 closed with commit + release references; #5 remains open as the
community-feedback channel and now carries the release link.

Post-publication verification (2026-12-11): published assets re-downloaded and
checked against SHA256SUMS (wheel 098ff423… OK, sdist b728d696… OK); remote tag
v0.2.0-alpha resolves to 7b9ca1d, matching the local tag and the CI/RC/gate-green
revision. Community PRs #6 and #7 (worked examples; waiver walkthrough) reviewed
against the current evaluator and closed as superseded by the shipped v0.2.0
content (BEHAVIOUR_CONTRACTS.md §8; examples/waiver-workflow/) with thanks and
references. Visual regression playback (capability 5) stays on the local
roadmap with ADR 0010 revisit criteria met after capability-9 verification. A CI-definition defect (duplicate workflow_dispatch
key) introduced with the scheduled-e2e job was fixed in 7b9ca1d before the tag
was finalized; the tag therefore points at the CI-fixed revision.

Release verification on the exact revision (local, 2026-12-11):
full suite 318 passed with Godot 4.7.2 + Playwright; mandatory RC checks
re-run locally (Godot e2e 12 passed no-skip; browser e2e 8 passed no-skip;
gate outcomes verified: regressed blocks, corrected passes); performance
re-measured via scripts/bench.py (demo 0.185 s, gate 0.167 s, explore 0.460 s,
canonicalize 11.15 ms, diff 58.8/62.0 ms — equal or improved vs v0.1.1 audit
baseline); independent review APPROVE WITH COMMENTS, all findings addressed
(2bae382); pip-audit clean (dependency set unchanged); wheel + sdist 0.2.0
built and clean-install verified (288 unit+integration passed against each);
SHA256SUMS generated. Awaiting owner approval to push, tag v0.2.0-alpha and
publish the GitHub release; issues #1–#4 close only after publication.

Design committed (`c16d340`): ADRs 0007–0012 + ROADMAP Milestone 8. Audit
record: `docs/v020-audit.md` (state recovery, issue review, limitations
inventory, measured performance baseline). Prior art:
`docs/research/v020-prior-art-core.md`, `docs/research/v020-prior-art-extended.md`.
LIMITATIONS.md created (closes ROADMAP milestone-6 gap).

| Track | Scope | Status |
|---|---|---|
| track-editor | Capability 1: Godot EditorPlugin dock (ADR 0007) | running |
| track-dashboard | Capability 3 + issue #2: contract builder, waiver editor, paths endpoint (ADR 0009) | ✅ integrated; 234 passed |
| track-recorder | Capability 2: semantic recording cl-session/1 + converter (ADR 0008) | ✅ integrated `12698fd`; 232 passed |
| track-docs | Issues #1, #3 + onboarding; #4 scaffold for Phase 2 | ✅ integrated `abfd113`; verified |
| track-engine2 | Phase 2: caps 9,7,4,11,10 + cancellation + require_no_regressions fix | ✅ integrated `7913058`; 315 passed |
| track-dash2 | Phase 2 views: history, matrix, quest graph, report download, cancel | ✅ integrated `c8e60d4`; e2e 8 passed |
| track-game | Echoes of Outpost 7 polish: artwork, audio, quest data, screenshots | CPU scope ✅ `5ad0b7a`; GPU batch in progress |
| lead | bench harness (scripts/bench.py), integration, audits, reviews, release prep | in progress |

**Delegation policy (owner, 2026-12-11):** inference-heavy specialists run
**one at a time** (sequential delegation for implementation and independent
reviews); parallel execution is reserved for independent tool operations that
do not compete for inference. The three Phase-2 tracks already running were
allowed to complete safely rather than be interrupted.

Correctness findings from integration (Phase 2 fixes):
- `GateRequirement.require_no_regressions` (config.py:39) is defined but not
  consumed by the gate command — accepted-and-ignored config field; wire it
  with tests or document+remove (track-docs disclosure).
- PASS runs can show a first-divergence attribution line (dashboard UX wart;
  documented in BEHAVIOUR_CONTRACTS.md §8.3).
- Run ordering: `db.list_runs` sorts by `created_at DESC, run_id DESC` with
  second-granularity timestamps; fast consecutive runs tie-break on random
  run_id. Dashboard e2e made order-independent; revisit if ordering matters
  to users (track-dashboard disclosure).

Phase 2 (after Phase 1 lands): capabilities 8, 10 (quick wins), 9 → 7
(determinism before matrix), 6, 4, 11; dashboard history/matrix/quest views;
game polish (managed GPU); cancellation; #4 finish; audits; reviews; release
prep. Capability 5 deferred (ADR 0010).

## Internal maintenance backlog (maintainer-executed)

Per the maintenance policy (updated 2026-12-11) these tasks are executed by
maintainer agents and tracked in ROADMAP.md / this file only; no public
issues are created or kept for our own planned work. Maintainer-created
issues #1–#4 close once fixes are verified and published (v0.2.0-alpha);
issue #5 stays open as the community-feedback channel. Reconciliation:
`docs/ISSUE_RESOLUTION_0.1.1.md` (+ addendum).

- ✅ #1 — Worked examples for all four contract rule kinds: delivered in v0.2.0 (BEHAVIOUR_CONTRACTS.md §8, `abfd113`); close after publication.
- ✅ #2 — Waiver approver/timestamp/reason on dashboard run detail: implemented by the v0.2.0 contract-builder track (structured waiver editor + run-detail disclosure); close after v0.2.0 publication.
- ✅ #3 — Gate/waiver integration tests: 16 tests in tests/integration/test_gate_waivers.py (`abfd113`); close after publication.
- ✅ #4 — Waiver-workflow example project: finished and verified end-to-end (`b79d434`); close after publication.
- ✅ #5 — Standing community-feedback channel (open by design; volunteer
  interest on #2 acknowledged with a voluntary-contribution invitation).

## Corrective release v0.1.1-alpha (published 2026-12-10 with owner approval)

External review items and disposition:

| # | Item | Status |
|---|---|---|
| 1 | Fresh-clone install fix in published release | ✅ fix committed (`7eaf52c`); included in v0.1.1 tag |
| 2 | README quick start: venv activation + release-asset install | ✅ README rewritten |
| 3 | Linux/Windows/macOS instructions, tested vs untested | ✅ platform support matrix (Linux tested; macOS/Windows untested, stated) |
| 4 | Consistent version (metadata, CLI, tag, changelog, release docs) | ✅ pyproject + `__init__` 0.1.1; tag `v0.1.1-alpha`; CHANGELOG cut; RELEASE_PROCESS checklist |
| 5 | CI badges + prominent release download link | ✅ README badges + download block |
| 6 | CI installs/tests actual wheel + sdist in clean envs | ✅ ci.yml `artifacts` job |
| 7 | Mandatory Godot + browser RC checks, pinned verified deps | ✅ release-candidate.yml (Godot 4.7.2 pinned+asserted; playwright 1.65.3; skip = fail) |
| 8 | Both gate outcomes verified (regressed fails, corrected passes) | ✅ `scripts/verify_gate_outcomes.sh` local run: regressed=1, corrected=0; CI release-candidate runs it |
| 9 | Fresh-clone install without local/untracked files | ✅ clean clone at tag: editable install + suite 138 passed/1 skipped with a Godot binary present (126 passed/13 skipped without); wheel+sdist clean-env smokes pass |
| 10 | Godot integration tutorial | ✅ docs/TUTORIAL_GODOT_INTEGRATION.md |
| 11 | PyPI-assuming docs corrected | ✅ RELEASE_PROCESS + README use release URLs; no-PyPI policy documented |
| 12 | All README images/GIFs/doc links/download links verified | ✅ link check: 26 OK, 0 broken; 4 v0.1.1 release URLs pending publication |
| 13 | SHA256SUMS with release downloads | ✅ scripts/make_sha256sums.sh; release procedure updated |
| 14 | Licenses, notices, dependency security, privacy recheck | ✅ no lock drift; notices now bundled in wheel; pip-audit clean; privacy rescan clean (one path string sanitized) |

Constraints honoured: architecture, MIT license, attribution and security
corrections preserved; no new features, redesign or demo-game polish; v0.1.0-alpha
tag untouched; publication only after checks pass and owner approval.

Legend: ✅ verified complete · 🚧 in progress · ⏳ pending · ❓ uncertain/needs evidence

## Milestone 1 — Research and foundations

| Item | Status | Evidence |
|---|---|---|
| Environment inspection (Python 3.14.4, Node 24.22, Godot 4.7.2 stable, uv 0.13.13, Blender, FFmpeg, SearXNG) | ✅ | session logs 2026-12-10 |
| Git repository initialised (branch `main`) | ✅ | `git log` |
| Project skeleton + pyproject + venv + dependency install | ✅ | `uv pip install -e .[dev]` succeeded; imports verified |
| Charter, architecture, ADRs 0001–0006, security model, roadmap, contributing, changelog | ✅ | files in repo root and docs/adr |
| Prior-art investigation (docs/PRIOR_ART.md) | ✅ | 322 lines; all four named projects verified against primary sources; handoff in docs/handoffs/research-prior-art.md; commit pending |
| Persistent-memory / checkpointing policy (AGENTS.md + docs/handoffs/) | ✅ | AGENTS.md rule 2 + handoff template + lead.md |
| End-to-end vertical slice | ⏳ | requires Milestones 2–4 components |

## Milestone 2 — Core compatibility engine

| Item | Status | Evidence |
|---|---|---|
| Canonical observation model + canonicalisation | ✅ | core/canonical.py; 9 unit tests |
| Path resolution (wildcards, set paths) | ✅ | core/paths.py; 8 unit tests |
| Comparison + first-divergence detection | ✅ | core/comparison.py; 10 unit tests (incl. identical-failure semantics) |
| Contract schema + closed rule evaluator + waivers | ✅ | contracts/{schema,evaluation,predicates}.py; 17 unit tests |
| Save Museum (immutable fixtures + SQLite metadata + safe import) | ✅ | museum/{database,fixtures,imports}.py; 15 integration tests (tamper detection, zip-slip, traversal) |
| Adapter protocol (envelope, validators) + process supervision + mock adapter | ✅ | adapters/{protocol,process,base}.py; mock adapter exercised by pipeline tests |
| Project config + services layer | ✅ | config.py + services.py; used by all integration tests |
| Run orchestration + reproducibility metadata | ✅ | core/session.py; 9 pipeline integration tests (pass/regression/waived/inconclusive, persistence, fixture immutability) |
| Report generation (markdown/JSON/self-contained HTML) | ✅ | reports/generator.py; commit 2225b5b |
| Reproduction bundle export/inspect/extract | ✅ | reports/bundle.py (zip-slip-safe) |
| Full CLI (init/version/fixture/validate/run/gate/report/bundle/explore/serve) | ✅ | cli/main.py; stable exit codes; 11 CLI integration tests |
| Unit + integration tests (mock adapter) | ✅ | **116 tests passing at v0.1.1** (historical; v0.2.0 current: 285 unit+integration) |

## Milestone 3 — Exploration and minimisation

| Item | Status | Evidence |
|---|---|---|
| Bounded explorer (BFS, seeds, limits, state-pair dedup, honest outcomes) | ✅ | exploration/explorer.py; 9 integration tests (regression discovery, determinism, max_depth/max_states/timeout, non-reproducibility) |
| Reachability goals | ✅ (as contracts) | Expressed as `value_compare` contracts over state paths; evaluated like any rule (docs/BEHAVIOUR_CONTRACTS.md) |
| Exploration CLI + API job | ✅ | `continuitylab explore`; `POST /api/explore`; exit codes 0/1/3/4 |
| ddmin-style minimisation with fresh-run validation | ✅ | minimisation/minimiser.py; 4 integration tests (local minimum, dependency-aware invalid-skip, honest label); `run --minimise` CLI + API `minimise` flag; stored under `reproducibility["minimisation"]`; shown in reports |
| Reproduction bundle export/import | 🚧 | bundle export exists; minimised-reproduction included in run record/reports |

## Milestone 4 — Godot integration and demonstration game

| Item | Status | Evidence |
|---|---|---|
| Adapter protocol spec (docs/ADAPTER_PROTOCOL.md) | ✅ | commit 22c300a |
| Engine-side process supervision | ✅ | adapters/process.py; exercised by 12 e2e tests |
| Godot reference adapter (cl_protocol:1, stdio NDJSON) | ✅ | game/adapter/{cl_adapter,canonical_hash}.gd + main.gd loop; hello/health/load_save/migrate_save/enumerate_actions/observe_state/execute_action/checkpoint/restore_checkpoint/terminate |
| Echoes of Outpost 7 gameplay systems | ✅ | game/services/{game_state,save_system}.gd; quests/inventory/abilities/5 regions/NPC Ren/energy; 10 semantic actions; UI + adapter modes share GameState |
| Three versions (1.0/1.1/1.2) as directory snapshots + materialisation | ✅ | game/history/v1.0 (schema 1), v1.1 (schema 2, TWO real regressions), game/=v1.2 (schema 3, fixed); scripts/materialise_versions.sh → build/game-v1.x |
| Historical saves captured through gameplay | ✅ | scripts/capture_fixtures.py → examples/demo-project/fixtures/ (3× v1.0 schema-1 + 1× v1.1 schema-2 + manifest.json sha256) |
| Real-game e2e tests | ✅ | tests/e2e/test_godot_adapter.py; **12 passed** (conformance ×3, observe §6, enumerate, execute+failure, save/load round-trip, terminate, migration drops/preserves flags, compatibility v1.1=regression / v1.2=pass) via real ProcessAdapter + RunOrchestrator |
| Demo project config | ✅ | examples/demo-project/continuitylab.json (registers outpost-1.0/1.1/1.2) + README.md |

**v1.1 regressions (real code, verified by execution):** (1) `restore_power` completes q_reactor but never unlocks `scan`; (2) schema 1→2 migration erases `npc.dialogue.ren.flags`. v1.2 repairs both. Detectable via an `abilities-never-lost` set_compare contract.

**Integration note:** the game/scripts/fixtures files first landed in engine milestone commits (c5c0f7e/759c092/f13a911) because the Godot subagent worked in parallel and the lead used `git add -A`; the final e2e test + demo config + handoff are committed separately here. History is functional but not perfectly split per-component.

## Milestone 5 — Dashboard

| Item | Status | Evidence |
|---|---|---|
| FastAPI routes + jobs + websocket progress | ✅ | api/{app,routes,jobs}.py; thread-safe Database; 11 API integration tests; `serve` CLI |
| React/TS dashboard views | ✅ | dashboard/ (Vite+React+TS, hash routing, no router dep); views: Overview, Runs, Run detail (regression inspector: metadata, first divergence, contract results, step timeline, minimised reproduction, save/reload), state diff viewer (flattened dot-path side-by-side), Save Museum (list/detail/history/import), Scenarios (list + full detail), Contracts (live-validation editor), Explore (launch + live job progress + results), Versions (add/remove), Settings/diagnostics; built to dashboard/dist, served by `serve` |
| Accessibility + empty states + error handling | ✅ | empty/loading/error states per view; verdict + job badges; dark professional theme; responsive sidebar |
| Dashboard e2e verification | ✅ | tests/e2e/test_dashboard.py (skipif no browser): serves a real project, renders all views with live data, asserts no console/page errors; **8 passed** (v0.2.0: +history, matrix, quest graph, report download, cancel); screenshots verified visually |

## Milestone 6 — Hardening and verification

| Item | Status | Evidence |
|---|---|---|
| Malformed-input / crash-recovery tests | ✅ | tests/integration/test_process_adapter.py (malformed JSON, oversized >16 MiB, crash, hang/timeout, error envelope → typed errors, no hangs); plus existing traversal/zip-slip/oversized-member, fixture tamper/re-import, invalid-contract, execution-error→inconclusive, exploration-timeout tests |
| Cancellation | ✅ v0.2.0 | cooperative cancellation implemented: POST /api/jobs/{id}/cancel (202/409/404), dashboard Cancel control, RLock deadlock fix; cancelled jobs recorded honestly (never a pass); step-boundary granularity documented in LIMITATIONS #5 |
| Defect-injection verification | ✅ | `continuitylab demo` + minimisation/pipeline tests + Godot e2e all detect injected regressions (v1.1 / mock_regressions) and pass on corrected builds |
| Playwright browser acceptance | ✅ | tests/e2e/test_dashboard.py renders every view against a live server with real data; asserts 0 console/page errors (skipif no browser); screenshots inspected visually |
| Security review | ✅ | SECURITY.md trust boundaries; safe import (validate_relative_path/resolve_inside/safe_extract_zip), write-once hashed fixtures, closed contract evaluator (no code execution), 127.0.0.1-only bind |

## Milestone 7 — Release preparation

| Item | Status | Evidence |
|---|---|---|
| Release candidate + install instructions | ✅ | README quickstart (`pip install -e .`, `continuitylab demo`, `serve`); docs/RELEASE_PROCESS.md; `uv build` produces clean sdist+wheel (no cache/venv/node_modules leakage) |
| CI workflows + release gate | ✅ | .github/workflows/ci.yml (pytest matrix 3.11–3.14, dashboard build, package build, scheduled e2e job skip=fail); .github/workflows/release-gate.yml (gate blocks a regressed candidate + detection self-test) |
| Final acceptance vs charter criteria | ✅ local | full suite green (see Test results); public GitHub release deliberately **pending owner approval** (AGENTS.md rule 9) |

## Known uncertainties

- ✅ Python 3.14 compatibility resolved: full suite passes on 3.14.4 (136 tests at v0.1.1; 315+ at v0.2.0).
- ✅ Playwright resolved: installed in-venv; Chromium cached; dashboard e2e runs and
  passes (skips cleanly where no browser is present).
- ✅ Godot 4.7.2 headless adapter runtime verified (Milestone 4): stdin/stdout stdio
  works in exported runs; 12 e2e tests pass against real builds.
- ✅ Prior-art question resolved: all four named projects exist and were verified
  (docs/PRIOR_ART.md). Nearest portfolio: KanadeK SaveCompat + Desync Doctor (both
  MIT); patent CN122045036A covers cross-version dual-launch regression (pending,
  presentation-layer comparison). ContinuityLab's positioning is documented in §6
  of PRIOR_ART.md as a hedged absence-of-evidence claim.
- ✅ Mid-job cancellation implemented in v0.2.0 (cooperative, step boundaries; honest cancelled records).