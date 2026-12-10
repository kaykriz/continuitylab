# v0.2.0-alpha audit record

**Date:** 2026-12-10 · **Baseline revision:** `1b3adab` (v0.1.1-alpha published)
**Purpose:** recover project state, review issues and documented limitations,
establish a measured performance baseline, and record audit targets for the
v0.2.0-alpha upgrade. Companion to `DEVELOPMENT_STATUS.md` and
`docs/ROADMAP.md`; prior-art investigations live in `docs/research/`.

## 1. State recovery

- Git history intact from project inception through `1b3adab`; published
  releases `v0.1.0-alpha` and `v0.1.1-alpha` untouched.
- Durable records: `DEVELOPMENT_STATUS.md`, `ROADMAP.md`, `SECURITY.md`,
  `RELEASE_AUDIT.md`, ADRs 0001–0006, handoffs in `docs/handoffs/`
  (research, godot-game, release-audit, release-audit-review, public-release,
  v0.1.1-release, v0.1.1-specialist-review).
- Published v0.1.1-alpha: wheel/sdist/SHA256SUMS; CI, Release Gate and Release
  Candidate workflows green on `13e1257`.

## 2. Issue review (all open issues retrieved)

| Issue | Classification | v0.2.0 disposition |
|---|---|---|
| #1 docs: worked examples for four rule kinds | Documentation requirement (maintainer-created) | Resolve: worked examples in `docs/BEHAVIOUR_CONTRACTS.md` |
| #2 dashboard: waiver approver/timestamp/reason on run detail | Outstanding implementation requirement | Resolve with dashboard improvements (v0.2.0) |
| #3 testing: gate behaviour with waived violations | Outstanding implementation requirement | Resolve: integration tests for waived gate verdicts |
| #4 examples: waiver approval workflow project | Outstanding implementation requirement | Resolve: second example project |
| #5 alpha feedback channel | Community feedback (open by design) | Keep open |

No confirmed defects, security reports, duplicates or unsupported requests.
No open pull requests. Closure of #1–#4 only after verified corrections are
published (maintenance policy).

## 3. Documented limitations inventory

From `SECURITY.md` §4 (must stay documented) and other records:

1. Adapter processes are not sandboxed (inherent to local game testing).
2. Contract evaluation uses closed rule kinds by design.
3. Exploration is bounded; absence of findings under limits is not proof.
4. Localhost API has no authentication; loopback-only bind assumed.
5. Museum is hash-verified but not cryptographically signed; data directory is
   trusted local state (F-30).
6. `POST /api/fixtures/import` accepts arbitrary local paths by design (F-25).
7. API error details echo absolute local paths; acceptable on loopback (F-31).
8. Job cancellation: not implemented — jobs run in a bounded
   `ThreadPoolExecutor(max_workers=2)` (DEVELOPMENT_STATUS milestone 6).
9. Minimisation is locally ddmin-minimised, not proven globally shortest.
10. macOS and Windows untested (README platform matrix).
11. `ROADMAP.md` milestone 6 references a `LIMITATIONS.md` that does not
    exist — gap closed in v0.2.0 by consolidating the above.

### Algorithmic limitations investigated

- **Exploration** (`core/exploration/explorer.py`): breadth-first over the
  semantic action space with state dedup, deterministic seeds, contract
  evaluation per new state, honest outcomes (`complete`, `partial_limit`,
  `partial_timeout`, `failed`, `non_reproducible`). Limits: `max_states`,
  `timeout_seconds`. The existing `non_reproducible` outcome is the hook for
  capability 9 (non-determinism detection and diagnostics).
- **Minimisation** (`minimisation/minimiser.py`): ddmin-style with fresh-run
  validation; labelled "locally minimised; not proven globally shortest".
- **Comparison** (`core/comparison.py`): closed rule evaluator; no user code
  execution (security property preserved).
- **Cancellation**: absent; v0.2.0 candidate improvement (job cancel API +
  dashboard control) — tracked in the roadmap, not silently dropped.

## 4. Measured performance baseline (Python 3.14, this workstation)

| Operation | Measured |
|---|---|
| `continuitylab demo --force` (full pipeline, mock adapter) | 0.243 s |
| `continuitylab gate` (1 requirement, regressed project) | 0.228 s |
| `continuitylab explore` (demo scenario, mock adapter) | 0.572 s |
| Full pytest suite (139 tests, Godot e2e included) | 12.49 s |
| `canonical.canonicalize`, 5k-leaf observation | 13.75 ms |
| `comparison.diff_observations`, identical 5k-leaf | 62.01 ms |
| `comparison.diff_observations`, divergent 5k-leaf | 67.00 ms |

These are baselines for v0.2.0 regression comparison; v0.2.0 must re-measure
the same operations after feature work and record deltas honestly.

## 5. Security / dependency / correctness audit targets

- Re-run `pip-audit` over runtime requirements at v0.2.0 release (clean at
  v0.1.1); re-check `uv.lock` / `package-lock.json` drift and notices.
- Preserve audit-era corrections: Host validation, request body caps,
  traversal-safe paths, write-once hashed fixtures, bounded adapter IO and
  shutdown, 127.0.0.1-only bind, closed contract evaluator.
- New API surface from v0.2.0 capabilities (recorder, reports, batch runs,
  git-revision investigation) must pass malformed-input, traversal, oversize
  and injection tests before release.
- Correctness invariants preserved: gate exit codes (0/1/2/3/4), honest
  partial outcomes, waiver semantics, canonical observation stability.

## 6. Verified vs unfinished (at audit time)

- Verified: state recovery, issue classification, limitations inventory,
  performance baseline (measured above), security posture carried from
  RELEASE_AUDIT corrections.
- Unfinished: prior-art investigations (in progress), roadmap, ADRs,
  implementation, verification, release preparation.