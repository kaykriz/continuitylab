# Issue-resolution report — v0.1.1-alpha cycle

**Date:** 2026-12-10 · **Repository:** https://github.com/kaykriz/continuitylab
**Scope:** all open GitHub issues and pull requests at the start of the
v0.1.1-alpha corrective-release cycle, reconciled against the actual
implementation per the autonomous-maintenance policy.

## Repository state at review

- Open issues: #1, #2, #3, #4, #5 (all maintainer-created starter issues from
  the discovery pass; #5 additionally serves as the community-feedback channel).
- Open pull requests: none.
- Issue #2 carried one external comment: a volunteer offering to work on it.

## Classification and disposition

| Issue | Classification | Reproduction | Disposition |
|---|---|---|---|
| #1 docs: worked examples for the four contract rule kinds | Documentation enhancement (maintainer-created task) | N/A — not a defect | Migrated to internal backlog (ROADMAP.md, DEVELOPMENT_STATUS.md); `good first issue` label removed; kept open as public suggestion record; clarifying comment posted |
| #2 dashboard: waiver approver/timestamp/reason | Enhancement (maintainer-created task) | N/A — not a defect | Migrated to internal backlog; `help wanted` label removed; volunteer reply posted welcoming a voluntary PR without making assistance a dependency; kept open |
| #3 testing: gate behaviour with waived violations | Testing enhancement (maintainer-created task) | N/A — not a defect | Migrated to internal backlog; `help wanted` label removed; kept open as public record |
| #4 examples: waiver approval workflow project | Enhancement (maintainer-created task) | N/A — not a defect | Migrated to internal backlog; `good first issue` label removed; kept open as public record |
| #5 alpha feedback channel | Community feedback (open by design) | N/A | Kept open as the standing feedback channel; clarifying comment posted |

**Confirmed defects: none.** No issue reported a defect, so no defect
reproduction was applicable and no bug-fix regression tests were required.
Security concerns: none reported. Duplicates: none. Unsupported requests:
none.

## Issues resolved in this release

None of #1–#4 falls inside the approved v0.1.1-alpha corrective scope (the
14-item corrective release). Per policy they remain open with accurate status
rather than being closed while unresolved; they are scheduled in the internal
maintenance backlog (ROADMAP.md) for maintainer-agent implementation after
this release.

## Associated regression tests

No bug-fix regression tests were added because no confirmed bugs existed.
Preventive verification added by this release instead:

- CI `artifacts` job installing the built wheel and sdist into clean venvs.
- Release-candidate workflow with mandatory Godot 4.7.2 and pinned-Playwright
  e2e checks (skip = fail).
- `scripts/verify_gate_outcomes.sh` verifying both gate outcomes.
- `docs/TESTING.md` documenting the test layers and mandatory checks.

## Fix commits

No fix commits for issues (no confirmed defects). Release commits:
`bb25ec4` (corrective release preparation), `d3cffbc` (notices in wheel,
TESTING.md, handoff sanitisation), plus the issue-policy commit in this cycle.

## Issues closed

None. Policy: close only when the reported problem is genuinely resolved;
#1–#4 are unresolved enhancements tracked internally, #5 is an open feedback
channel by design. No issue was closed to reduce the open count.

## Remaining unresolved issues and justification

- **#1–#4** — open, de-labelled, tracked in ROADMAP.md / DEVELOPMENT_STATUS.md
  as maintainer-executed backlog. Justification: outside the approved
  corrective scope; policy requires keeping unresolved issues open with an
  accurate explanation; voluntary contributions welcome but not a dependency.
- **#5** — open by design as the community-feedback channel. Justification:
  policy keeps GitHub Issues enabled for genuine feedback.

## Policy compliance

- No help-wanted or good-first-issue requests created; recruitment labels
  removed from all maintainer-created tasks (#1–#4).
- No placeholder issues created; no public assistance requests for
  maintainer-completable tasks.
- Internal tasks maintained in ROADMAP.md and DEVELOPMENT_STATUS.md.
- Issues remain enabled for genuine bug reports, feature suggestions and
  community feedback; voluntary contributions welcomed (#2 reply) without
  external assistance becoming a dependency.

## Addendum (2026-12-11): maintenance-policy update

Owner policy update: do not create public GitHub issues for our own planned
work; maintain the development backlog locally; close existing issues once
their fixes are verified; publish completed, tested improvements through
release notes; request owner approval before publishing releases.

Consequence for #1–#4: the 2026-12-10 disposition ("kept open as public
suggestion records") is superseded. These maintainer-created tasks are tracked
only in ROADMAP.md / DEVELOPMENT_STATUS.md; each will be closed with a
technical explanation referencing the verifying commit and the v0.2.0-alpha
release once its fix is verified and published. #5 remains open as the
community-feedback channel (bug reports, feature requests, feedback).
