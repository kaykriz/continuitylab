# ADR 0011 — Batch matrix runs on a determinism substrate

**Status:** accepted (v0.2.0-alpha)
**Date:** 2026-12-10
**Related:** `docs/research/v020-prior-art-extended.md` §7, §9;
`docs/v020-audit.md` §3

## Context

Batch compatibility testing across historical saves (capability 7) multiplies
run count by fixture count; on a non-deterministic substrate, matrix results
are untrustworthy (flaky verdicts). Prior art: pytest parametrize/xdist and CI
matrices for orchestration; Save Compatibility Tester and Wrye Bash for
save-matrix UX; pytest-flakefighters/DeFlaker, rr and Desync Doctor for
determinism diagnostics. ContinuityLab already detects per-state
non-reproducibility (`non_reproducible` exploration outcome) and stores
reproducibility metadata per run.

## Decision

1. **Determinism substrate first (capability 9):** a `continuitylab
   determinism` check repeats N observations of the same state/action sequence
   on one build and reports per-path instability with honest diagnostics
   (which paths varied, hash deltas). Runs record a determinism verdict;
   matrix runs refuse to present pass/fail when the substrate is flagged
   non-deterministic (verdict `inconclusive`, exit 4 semantics preserved).
2. **Batch matrix runs (capability 7):** a matrix run = scenario × fixture set
   (from the museum) × version pair, executed through the existing run
   orchestration with bounded concurrency; results aggregate into a matrix
   report with per-cell verdicts and an overall gate-compatible summary.
   Partial failures are reported honestly (never aggregated away).
3. Concurrency stays bounded and local (no distributed execution); the
   existing job executor's limits are reused and measured.

## Consequences

- Positive: matrix results are trustworthy; determinism diagnostics underwrite
  every other capability's claims.
- Negative: matrix runs are slower by design (bounded concurrency); measured
  timings recorded in release notes rather than speculated.
- Compatibility history (capability 8) builds on the existing
  `compatibility_history` table and endpoint; the matrix view consumes it.