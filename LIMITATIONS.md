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
5. **Job cancellation is not implemented.** Jobs run in a bounded
   `ThreadPoolExecutor(max_workers=2)`; a started job runs to completion or
   timeout. (Tracked in the roadmap for v0.2.0.)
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

## Reporting gaps

- Incomplete exploration is reported as incomplete everywhere (`partial_*`
  outcomes, gate exit 4); it is never presented as proof that no regression
  exists.
- Alpha software: rough edges are expected; report friction via issue #5.