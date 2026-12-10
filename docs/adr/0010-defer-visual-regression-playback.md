# ADR 0010 — Defer side-by-side visual regression playback (capability 5)

**Status:** accepted (deferral, v0.2.0-alpha)
**Date:** 2026-12-10
**Related:** `docs/research/v020-prior-art-extended.md` §5

## Context

Side-by-side visual regression playback (frame/screenshot comparison between
baseline and candidate during replay) is the highest-effort candidate
capability (L–XL): it needs deterministic rendering, frame capture per step,
pixel-diff tooling (pixelmatch ISC, odiff MIT) and storage for image sets.
Prior art (BackstopJS, Percy, Chromatic) targets DOM/UI rendering, not game
frames; game-side replay visualisers are engine-specific.

## Decision

**Defer capability 5 for v0.2.0-alpha.** Rationale:

1. Effort/uncertainty is the least certain of all eleven capabilities and the
   largest storage/performance footprint.
2. Its value depends on capability 9 (non-determinism detection): pixel diffs
   on a non-deterministic substrate produce false positives; the determinism
   substrate must land first.
3. A narrowed interim exists and ships instead: the run detail already shows
   semantic side-by-side state diffs; v0.2.0 adds **divergence snapshots**
   (observation-state side-by-side at first divergence) as an honest interim.

Revisit criteria: after capability 9 is verified, if measured non-determinism
on the demo game is zero across the matrix, re-scope capability 5 with a new
ADR and evidence.

## Consequences

- Positive: release scope stays honest and achievable; no half-shipped visual
  playback.
- Negative: users wanting frame-level visual diffs must wait; documented in
  LIMITATIONS.md and the roadmap revisit criteria.