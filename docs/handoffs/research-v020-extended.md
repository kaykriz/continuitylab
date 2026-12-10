# Handoff record: research-v020-extended

**Owner:** research-extended (research specialist, delegated by lead)
**Updated:** 2026-12-10T21:35+05:30
**Status:** complete

## Current objective

Investigate existing implementations and prior art for **eight v0.2.0-alpha capability candidates** (numbered 4–11) and produce a design-investigation document mapping each onto ContinuityLab's existing architecture (adapter protocol, FastAPI API, React dashboard, SQLite museum, scenario/contract schemas). For each capability: (a) prior-art survey with named projects + verified URLs, (b) existing vs ContinuityLab-added value, (c) concrete design sketch + effort estimate + risks, (d) recommendation (implement / adapt / defer). Deliverables: `docs/research/v020-prior-art-extended.md` and this handoff. Constraints honoured: one writer per file (I own only these two files), scratch under `.audit-scratch/`, no publication/push, no product-code modification.

## Completed work

- [x] Read project context: `ARCHITECTURE.md`, `docs/ADAPTER_PROTOCOL.md`, `docs/BEHAVIOUR_CONTRACTS.md`, all six ADRs, `DEVELOPMENT_STATUS.md`, `ROADMAP.md`, `docs/PRIOR_ART.md`, `docs/handoffs/_TEMPLATE.md`, `AGENTS.md`.
- [x] Inspected the actual codebase to ground design sketches: `src/continuitylab/{museum,reports,api,core}/`. **Key findings:**
  - `museum/database.py` **already has** a `compatibility_history` table (`fixture_id`, `candidate_version_id`, `run_id`, `verdict`, `created_at`) + index + `history_for_fixture()` accessor → Capability 8 foundation exists.
  - `reports/generator.py` **already produces** a self-contained HTML report (`generate_html`) from `RunRecord` → Capability 10 foundation exists.
  - Adapter protocol has optional `checkpoint`/`restore_checkpoint` (§3.8) for *in-memory* exploration rewind (distinct from persisted save fixtures); `execute_action` supports `save_game`-style actions returning `save_path`.
  - Game versions are git tags + `scripts/materialise_versions.sh`; `continuitylab gate` has stable exit codes (0/1/2/3/4) → already a valid `git bisect run` predicate (Capability 11).
- [x] Researched all eight capabilities with `web_search` + targeted retrieval; verified licenses for adapt-candidates (Cytoscape.js/React Flow/dagre MIT; pixelmatch ISC; odiff MIT; vis-timeline Apache-2.0/MIT; pytest-html MPL-2.0; **SingleFile AGPL-3.0 — prior art only, do not embed**; pygit2 GPLv2 — prefer dulwich MIT).
- [x] Wrote `docs/research/v020-prior-art-extended.md` (419 lines): method/verification standard, per-capability sections (4–11) each with prior-art survey / existing-vs-added value / design sketch + effort + risks / recommendation, a summary table, suggested v0.2.0 sequencing, cross-cutting risks/honesty notes, and a references list.

## Modified files

- `docs/research/v020-prior-art-extended.md` — created (the primary deliverable; 419 lines).
- `docs/handoffs/research-v020-extended.md` — created (this record; mandated by AGENTS.md persistent-memory policy).
- `docs/research/` directory — created (did not exist before).

No product code, tests, dashboard, game or config files were modified. `git status --porcelain` shows only `?? docs/research/` attributable to me.

## Technical decisions

- **Verification standard inherited from `docs/PRIOR_ART.md` §2:** a project counts as verified only if its repo/package/docs page was retrieved and read; facts from search-result excerpts only are marked *(via search snippet)*. No unsupported novelty claims — the document explicitly defers positioning to `PRIOR_ART.md` §6 and frames its own contribution as capability-level design value.
- **Design sketches grounded in real code:** each capability's effort estimate and "foundation in codebase" column reflect the inspected source (e.g. Capabilities 8 and 10 marked S–M because their data/report layers already exist).
- **Recommendations:** Implement = 4, 6, 7, 8, 9, 11; Adapt/enhance = 10 (foundation exists); Defer = 5 (full visual playback; scope-creep risk, competes with mature tools). Suggested sequencing: quick wins 8+10 → headline 7+9 → demonstrability 6 → compounding 4 → cheap attribution 11 → defer 5.
- **License cleanliness flagged:** recommended adaptations are permissively licensed; SingleFile (AGPL) and pygit2 (GPLv2) explicitly called out as do-not-embed / prefer-alternative.

## Test results

n/a — research/documentation task; no code executed. Deliverable verification:

```
$ wc -l docs/research/v020-prior-art-extended.md
419 docs/research/v020-prior-art-extended.md
$ grep -c "^## Capability" docs/research/v020-prior-art-extended.md
8
$ git status --porcelain
?? docs/research/
```

All eight capability sections present; only `docs/research/` is new/untracked from my work.

## Unresolved issues

- **Some prior-art detail came via search-result excerpts** rather than a direct page fetch (e.g. ScumBag/FolderRewind feature lists, Unity SavePoint/Engraver descriptions, Percy/Chromatic positioning, Flyway/Liquibase/Prisma table specifics). These are marked *(via search snippet)* in the document. Impact: minor — none is load-bearing for a recommendation; the load-bearing claims (existing codebase foundations, licenses, git bisect exit codes, Delta Lake time travel, BackstopJS/pixelmatch, git bisect/mozregression/SZZ) were retrieved directly.
- **Capability 5 (visual playback) effort is the least certain** (L–XL) because it depends on a protocol change + Godot viewport capture + rendering determinism. Impact: the recommendation is to defer, so the estimate need not be precise now.
- **No exhaustive landscape sweep** (asset stores, patents, non-English tooling) — consistent with `PRIOR_ART.md`'s stated limits; absence of evidence ≠ evidence of absence.

## Exact next steps

1. **Lead:** review `docs/research/v020-prior-art-extended.md`; fold the summary table (§12) and sequencing into `DEVELOPMENT_STATUS.md` / `ROADMAP.md` for the v0.2.0 cycle, and open an ADR if any capability choice is significant (e.g. an ADR on deferring Capability 5, or on the quest-graph schema for Capability 6).
2. **Lead:** commit `docs/research/v020-prior-art-extended.md` + this handoff at a verified milestone (per AGENTS.md rule 10). I did not commit — commits are the orchestrator's job.
3. **Optional follow-up research** if a capability is picked up: for Capability 6, validate the React Flow + dagre integration against the existing dashboard build; for Capability 11, prototype `git bisect run continuitylab gate` against the demo game to confirm exit-code mapping; for Capability 9, design the repeat-run probe against the existing explorer's `non_reproducible` path.

## Verified vs unfinished

**Verified:** all eight capabilities (4–11) covered with named prior-art projects and retrieved URLs; each has the required four subsections (prior art / existing-vs-added / design sketch + effort + risks / recommendation); design sketches grounded in the inspected codebase (existing `compatibility_history` table, existing `generate_html`, gate exit codes, git-tag versions); licenses checked for adapt-candidates; summary table + sequencing + cross-cutting risks + references present; no product code modified; only my two files (+ `docs/research/` dir) are new.
**Unfinished:** nothing outstanding for this task. The "unresolved issues" above are documented limitations of research scope, not incomplete work.

## Key reference URLs (resumable index)

Full annotated list in `docs/research/v020-prior-art-extended.md` §14. Most load-bearing:
- Cap 4: <https://learn.microsoft.com/en-gb/training/modules/use-delta-lake-azure-databricks/05-data-versioning-and-time-travel-in-delta-lake> · <https://github.com/mcthesw/game-save-manager> · <https://raw.githubusercontent.com/libretro/RetroArch/master/config.def.h>
- Cap 5: <https://github.com/garris/BackstopJS> · <https://www.npmjs.com/package/pixelmatch> · <https://docs.rs/raylib/6.0.0/raylib/core/automation/index.html>
- Cap 6: <https://reactflow.dev/> · <https://github.com/cytoscape/cytoscape.js> · <https://github.com/cpettitt/dagre> · <https://store.godotengine.org/asset/tomazod/blue-godot-quest-editor-addon/> · <https://assetstore.unity.com/packages/tools/visual-scripting/nodecanvas-14914>
- Cap 7: <https://assetstore.unity.com/packages/tools/utilities/save-compatibility-tester-save-migration-regression-testing-402638> · <https://docs.github.com/.../run-job-variations>
- Cap 8: <https://chromium.googlesource.com/external/github.com/mdn/browser-compat-data/> · <https://github.com/visjs/vis-timeline> · <https://pypi.org/project/buf-bin/>
- Cap 9: <https://pypi.org/project/pytest-flakefighters/> · <https://rr-project.org/> · <https://docs.pytorch.org/docs/2.14/generated/torch.use_deterministic_algorithms.html> · <https://www.gafferongames.com/post/deterministic_lockstep/>
- Cap 10: <https://github.com/pytest-dev/pytest-html> · <https://www.getsinglefile.com/> (AGPL — prior art only) · <https://pypi.org/project/velvet-report/>
- Cap 11: <https://git-scm.com/docs/git-bisect> · <https://mozilla.github.io/mozregression/quickstart.html> · <https://ar5iv.labs.arxiv.org/html/1903.01742> (SZZ Unleashed) · <https://ieeexplore.ieee.org/document/10541859>