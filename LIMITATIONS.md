# Limitations

ContinuityLab is honest about what it does and does not prove. This file
consolidates every documented limitation; `SECURITY.md` §4 carries the security
framing, `docs/v020-audit.md` §3 the audit inventory.

## Product and algorithmic limitations

1. **Adapter processes are not sandboxed.** A malicious game build can do
   anything the user account can. This is inherent to testing arbitrary games
   locally; run untrusted builds in an isolated environment.
2. **Contract evaluation uses closed rule kinds** (`pattern_preservation`,
   `value_compare`, `set_compare`, `numeric_delta`). Complex invariants may
   need new rule kinds rather than expressive user code; no user code is
   executed by the evaluator (a deliberate security property).
3. **Exploration is bounded.** `partial_limit`, `partial_timeout` and
   `non_reproducible` outcomes mean the search stopped short; absence of
   detected regressions under limits is **not** proof of compatibility. Gate
   exit 4 (inconclusive) must be treated as blocking, not as success.
4. **Minimisation is local.** Reproductions are ddmin-minimised with fresh-run
   validation and labelled "locally minimised; not proven globally shortest".
5. **Job cancellation is cooperative.** Jobs can be cancelled via
   `POST /api/jobs/{id}/cancel` (202/409/404) and the dashboard; cancellation
   takes effect at step boundaries, so a started step runs to completion or
   timeout. Cancelled jobs are recorded honestly (`cancelled`, never counted
   as pass). Workers remain a bounded `ThreadPoolExecutor(max_workers=2)`;
   matrix concurrency is bounded the same way and measured, not distributed.
6. **The localhost API has no authentication.** It assumes a trusted local
   user and binds to 127.0.0.1 only; any rebind beyond loopback is an explicit
   user decision with the consequences in SECURITY.md §4.
7. **The Save Museum is hash-verified, not cryptographically signed.** A
   determined attacker with write access to the data directory could forge
   metadata alongside files (RELEASE_AUDIT F-30). The data directory is
   trusted local state.
8. **Fixture import accepts arbitrary local paths by design** (importing the
   user's own saves is the feature). On the loopback API this is a trusted-user
   operation; no file content is returned through the API (RELEASE_AUDIT F-25).
9. **API error details echo absolute local paths** (422 bodies,
   `/api/diagnostics`). Acceptable on loopback; undesirable if the API is
   rebound to a non-loopback interface (RELEASE_AUDIT F-31).

## Platform limitations

10. **Linux is the tested platform** (CI matrix, development, release
    verification). macOS and Windows instructions are provided but untested;
    community verification is welcome via issues.
11. **Headless rendering on GPU-less machines** relies on software GL
    (`LIBGL_ALWAYS_SOFTWARE=1`) for Godot e2e checks.

## v0.2.0-alpha additions

12. **Git-revision investigation correlates, it does not prove.**
    `scripts/bisect_regression.sh` drives `git bisect run` over materialised
    version builds using gate exit codes; the located revision is the first
    revision where the gate outcome changes, not a proven causal change
    (SZZ-style correlation limits; see `docs/GIT_INVESTIGATION.md` §4).
13. **Quest graph edges need dependency data.** The dashboard quest view
    renders dependency edges only when observations carry `deps`; adapters
    whose quest observations lack `deps` (e.g. the mock adapter) show an
    honest "no dependency data" note instead of inferred edges.
14. **Determinism probes cost repeats.** `continuitylab determinism` and the
    matrix substrate gate multiply observation cost by the repeat count;
    matrix runs on an unstable substrate report `inconclusive` (exit 4)
    rather than pretending to a verdict.
15. **Self-contained HTML reports embed everything.** Reports are single-file
    with no external fetches; very large runs produce proportionally large
    files (no streaming or pagination yet).
16. **Editor plugin GUI load is a manual step.** The dock's client logic is
    verified headlessly and against a live API in e2e; loading the addon in
    the Godot editor GUI requires the owner's manual verification step
    documented in `docs/EDITOR_PLUGIN.md`.
17. **Waiver records on run detail reflect the current contract file.**
    Run-time justification always remains in `verdict.details`; historical
    waiver snapshots would need a schema change and a new ADR.
18. **Side-by-side visual regression playback is deferred** (capability 5,
    ADR 0010); semantic first-divergence side-by-side is the interim.

## Reporting gaps

- Incomplete exploration is reported as incomplete everywhere (`partial_*`
  outcomes, gate exit 4); it is never presented as proof that no regression
  exists.
- Alpha software: rough edges are expected; report friction via issue #5.