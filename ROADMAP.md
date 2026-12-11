# ContinuityLab — Roadmap

**Updated:** 2026-12-11 · See [DEVELOPMENT_STATUS.md](DEVELOPMENT_STATUS.md) for the live status.

Convention: a roadmap item is checked only when the work is verified and either published
(releases) or integrated and verified (internal items). GitHub issues are closed only after
the verified fix is published; maintainer-created tasks are tracked here, not as public issues.

## Milestone 1 — Research and foundations ✅ (complete)

- [x] Inspect available development tools (Python 3.14, Node 24, Godot 4.7.2, uv, Blender, FFmpeg).
- [x] Initialise Git repository, project skeleton, dependency management (uv + pyproject).
- [x] Project charter, architecture, ADRs, acceptance criteria.
- [x] Prior-art investigation → `docs/PRIOR_ART.md` (delegated, in progress).
- [x] End-to-end vertical slice: one historical save, one real action in two game
      versions, detection of an intentional regression, displayed evidence.

## Milestone 2 — Core compatibility engine

- [x] Canonical observation model + comparison + first-divergence detection.
- [x] Contract schema + closed rule evaluator + waivers.
- [x] Save Museum: immutable fixtures, SQLite metadata, safe imports.
- [x] Run orchestration, reproducibility metadata, report generation.
- [x] Unit + integration tests (mock adapter).

## Milestone 3 — Exploration and minimisation

- [x] Bounded explorer: deterministic seeds, limits, state dedup, honest outcomes.
- [x] Reachability goals for continuations.
- [x] ddmin-style regression minimisation with fresh-run validation and dependency awareness.
- [x] Export/import of reproduction bundles (traversal-safe).

## Milestone 4 — Godot integration and demonstration game

- [x] Adapter protocol specification + engine-side process supervision.
- [x] Godot reference adapter addon (GDScript).
- [x] Echoes of Outpost 7: exploration, inventory, crafting, energy, NPCs, dialogue,
      quests, locked sectors, persistent world state, versioned saves.
- [x] Three versions (1.0 / 1.1 with documented regressions / 1.2 corrected) as git tags.
- [x] Historical saves captured through actual gameplay.
- [x] Real-game e2e tests.

## Milestone 5 — Dashboard

- [x] FastAPI resource routes + job model + websocket progress.
- [x] React/TS dashboard: overview, versions, museum, scenarios, contract editor,
      live exploration, regression inspector, timeline, state diff, reproduction
      viewer, report export, settings/diagnostics.
- [x] Accessibility, keyboard navigation, empty states, error handling.

## Milestone 6 — Hardening and verification

- [x] Malformed-input tests, cancellation, crash recovery, security review.
- [x] Defect-injection verification of the test suite.
- [x] Playwright browser acceptance tests.
- [x] Fix all findings; update LIMITATIONS.md.

## Milestone 7 — Public release preparation

- [x] Versioned release candidate, installation instructions, screenshots.
- [x] Sample projects, checksums, GitHub Actions workflows, release gate.
- [x] Final acceptance against the charter criteria; owner approval for publication.

## Milestone 8 — v0.2.0-alpha product upgrade

Prioritised per owner direction and the verified prior-art investigations
(`docs/research/v020-prior-art-core.md`, `docs/research/v020-prior-art-extended.md`;
audit in `docs/v020-audit.md`). Design decisions: ADRs 0007–0012.

**Prioritised capabilities (owner priority first):**

- [x] 1. Godot editor integration — thin EditorPlugin dock as HTTP client of
      the existing API (ADR 0007); webview embed deferred.
- [x] 2. Gameplay recording → semantic scenarios — semantic-first session
      logging (`cl-session/1`) + converter with honest coverage (ADR 0008).
- [x] 3. Visual behavioural contract builder — per-rule-kind forms, paths
      autocomplete endpoint, structured waiver editor (ADR 0009; resolves
      issue #2).
- [x] 8. Compatibility history across game versions — surface the existing
      `compatibility_history` table/endpoint in the dashboard.
- [x] 10. Portable self-contained HTML regression reports — extend
      `generate_html`; network-blocked e2e verification (ADR 0012).
- [x] 9. Non-determinism detection and diagnostics — repeat-observation
      checks; matrix runs refuse pass/fail on unstable substrate (ADR 0011).
- [x] 7. Batch compatibility testing across historical saves — matrix runs
      with bounded concurrency and honest aggregation (ADR 0011).
- [x] 6. Quest dependency and progression visualisation — dashboard graph view
      from quest/progression observations (React Flow, MIT).
- [x] 4. Automatic historical save checkpoints — auto-capture at milestones
      into the Save Museum.
- [x] 11. Regression investigation across Git revisions — docs-first
      `git bisect run` helper with correlation caveats (ADR 0012).
- [ ] Deferred: 5. Side-by-side visual regression playback (ADR 0010).
      Kept on the local roadmap: capability 9 (determinism) is implemented and
      review-verified in v0.2.0, so the ADR 0010 revisit criteria are met;
      scheduled as a candidate for the next upgrade, pending owner approval.

**Supporting work:**

- [x] Dashboard professional improvements (waiver UI, history/matrix/quest
      views, report download, accessibility pass).
- [x] Echoes of Outpost 7 polish: original/licensed artwork and audio via
      managed GPU coordination.
- [x] Onboarding: quickstart, tutorial updates, editor-plugin guide.
- [x] Internal backlog: issues #1 (worked examples), #3 (waived-gate tests);
      #4 (waiver-workflow example project) finished in v0.2.0; job cancellation implemented
      (cooperative, LIMITATIONS §5).
- [ ] Audits: security, dependency, correctness, performance (re-measure the
      `docs/v020-audit.md` §4 baseline); independent specialist reviews.
- [ ] Verification: unit/integration/adversarial/security/performance/Godot/
      browser tests; measured performance deltas recorded honestly.

**Sequencing:** tracks 1–3 in parallel (disjoint write scopes), then quick
wins 8+10, then 9→7 (determinism before matrix), then 6, 4, 11; game polish
and docs/examples tracks run alongside under GPU coordination.

## Explicitly out of scope (for now)

- Automatic game understanding without integration work.
- Cloud/multiplayer analysis, telemetry, external AI services.
- Windows-specific installer polish (design is cross-platform-conscious; CI covers Linux).
## Internal maintenance backlog (maintainer-executed)

Per the maintenance policy (updated 2026-12-11), these tasks are executed by
maintainer agents and tracked here and in DEVELOPMENT_STATUS.md only; no
public GitHub issues are created or kept for our own planned work. The
maintainer-created issues #1–#4 are closed once their fixes are verified and
published (see `docs/ISSUE_RESOLUTION_0.1.1.md` addendum). Issue #5 remains
open as the community-feedback channel.

- [x] #1 — Worked examples for all four contract rule kinds in
      `docs/BEHAVIOUR_CONTRACTS.md`.
- [x] #2 — Surface waiver approver, timestamp and reason on the dashboard run
      detail (currently only the waiver id is shown).
- [x] #3 — Integration tests for gate behaviour with waived violations.
- [x] #4 — Example project demonstrating the waiver approval workflow.
