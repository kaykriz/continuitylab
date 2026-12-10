# ADR 0009 — Visual behavioural contract builder

**Status:** accepted (v0.2.0-alpha)
**Date:** 2026-12-10
**Related:** ADR 0003, `docs/research/v020-prior-art-core.md` §3

## Context

The dashboard Contracts view is a JSON textarea with live validation;
hand-writing contract JSON is the friction for new users. Prior art:
schema-driven forms (rjsf, Apache-2.0), JSON-schema editors (MIT), guided rule
wizards (Drools Business Central), decision tables (dmn-js, source-available).
None edits behavioural compatibility contracts over game-state observations.
Our contract surface is small and stable: four closed rule kinds
(`pattern_preservation`, `value_compare`, `set_compare`, `numeric_delta`).

## Decision

1. Build a **bespoke per-rule-kind form builder** in the dashboard (React,
   existing stack) rather than adopting rjsf/dmn-js: discriminated unions and
   `$qid` pattern syntax fit poorly, and the four-kind surface does not justify
   a new dependency.
2. Add one API endpoint `GET /api/profiles/{game_id}/paths` exposing
   observation path autocomplete derived from recorded observations (no new
   inference).
3. Keep a **two-way JSON escape hatch**: the form edits the same contract
   object the textarea shows; invalid intermediate states are surfaced, not
   hidden.
4. Structured **waiver editor** (approver, timestamp, reason, optional expiry)
   replacing free-text waiver entry — also resolves issue #2.
5. Accessibility: WAI-ARIA form patterns, keyboard navigation, visible error
   states (dashboard already follows ARIA APG patterns).

## Consequences

- Positive: onboarding friction removed; waiver records become structured and
  auditable.
- Negative: form↔JSON sync is a maintenance surface; mitigated by keeping one
  source of truth (the contract object) and live validation.
- No new runtime dependencies; dashboard bundle size impact measured and
  recorded in the release notes.