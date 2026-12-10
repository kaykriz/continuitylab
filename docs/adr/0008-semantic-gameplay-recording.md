# ADR 0008 — Semantic-first gameplay recording (cl-session/1)

**Status:** accepted (v0.2.0-alpha)
**Date:** 2026-12-10
**Related:** ADR 0002, ADR 0003 (contract evaluator),
`docs/research/v020-prior-art-core.md` §2

## Context

Raw input record/replay is abundant within a single build (BizHawk TAS movies,
godot-demo-recorder, Unity InputEventTrace, Playwright codegen) but tests one
build against itself. No surveyed tool converts a played session into a
**cross-version semantic scenario**. ContinuityLab already models semantic
actions (`enumerate_actions` / `execute_action`) consumed by `cl-scenario/1`,
so the version-independent layer exists. PRIOR_ART §7.6 notes a replay-related
patent (CN115510454A); design avoids raw-input replay claims.

## Decision

1. **Semantic-first recording:** the reference adapter (and any adapter that
   opts in) logs each `execute_action` invocation — action id, params,
   resulting observation hash, wall-clock step index — into a session log
   (`cl-session/1`, NDJSON) alongside the existing protocol traffic.
2. A converter turns a session log into a `cl-scenario/1` scenario: fixture
   reference, baseline/candidate versions, ordered semantic actions, contract
   references. The converter reports **honest coverage**: actions in the
   session that map to no catalogued semantic action are listed as uncovered
   and excluded, never silently dropped.
3. An optional **input-trace debug layer** (adapted from the MIT
   godot-demo-recorder pattern) may be added later for diagnosing
   non-determinism; it is not part of the MVP.
4. **Defer** raw-input→semantic inference (research-grade; ambiguity risk).

## Consequences

- Positive: recordings become reproducible cross-version scenarios; the
  museum/scenario pipeline is reused unchanged.
- Negative: semantic coverage gaps must be reported (charter honesty rule);
  adapters that do not log sessions simply cannot record (documented).
- Security: session logs contain no save content beyond hashes and params;
  they are local files under the project data directory.