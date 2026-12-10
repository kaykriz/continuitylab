# ADR 0012 — Attribution layer: portable HTML reports and Git-revision
# investigation

**Status:** accepted (v0.2.0-alpha)
**Date:** 2026-12-10
**Related:** `docs/research/v020-prior-art-extended.md` §10, §11

## Context

Two capabilities help a developer answer "which change broke compatibility,
and can I show it to others": portable self-contained HTML regression reports
(capability 10) and regression investigation across Git revisions
(capability 11). Prior art: pytest-html `--self-contained-html` (MPL-2.0),
Allure/VelvetReport single-file reports; `git bisect run` with exit-code
predicates, mozregression, SZZ-style correlation research.

## Decision

1. **Reports (capability 10):** extend the existing `reports/generator.py`
   `generate_html` into a fully self-contained single-file HTML report
   (embedded CSS/JS, no external fetches, no CDN): run metadata, contract
   results, first divergence, minimised reproduction, waiver records, matrix
   summary where applicable. Verified by opening the file in a browser with
   network blocked in the e2e test.
2. **Git investigation (capability 11), docs-first:** `continuitylab gate`
   already has stable exit codes (0 pass / 1 failure), making it a valid
   `git bisect run` predicate. v0.2.0 ships (a) documentation and a helper
   script `scripts/bisect_regression.sh` that drives `git bisect run` over
   materialised version builds, and (b) honest labelling: bisect correlates
   revisions with gate outcomes; it does not prove causation (SZZ-style
   correlation limits documented).
3. No Git library dependency for the MVP (dulwich MIT noted as future option;
   pygit2 GPLv2 rejected for license compatibility).

## Consequences

- Positive: shareable evidence artifacts; cheap, high-value attribution tooling
  reusing existing exit codes.
- Negative: bisect over materialised builds is slower than bisect over source;
  documented. Correlation ≠ causation stated everywhere.