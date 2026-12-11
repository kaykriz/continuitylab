# SECURITY.md — Security model and trust boundaries

**Status:** living document · reviewed at every milestone

## 1. Threat model summary

ContinuityLab is a **local-first developer tool**. It processes untrusted *data*
(save fixtures, scenario files, contract files, export bundles) and launches
**user-configured executables** (game builds). It does not expose network services
beyond a localhost API, and it sends no data off the machine.

Primary threats addressed:

| Threat | Mitigation |
|---|---|
| Malicious fixture/scenario/contract files | Strict schema validation; size limits; no code execution from data |
| Path traversal via imported files/bundles | Canonicalised path checks; rejection of `..`, absolute paths and symlinks in archives; member count/size limits |
| Unsafe archive extraction | Zip-slip protection, per-member size caps, no symlink/hardlink members |
| Adapter process misbehaviour | Bounded startup/request timeouts; kill + cleanup; message size caps; structured errors |
| Fixture tampering | Write-once read-only museum files; SHA-256 verified on every read |
| Accidental modification of player saves | Museum isolation; runs operate on temporary copies only |
| Local API exposure | Binds 127.0.0.1 by default; no authentication needed for loopback; documented if rebound |
| Supply chain | Pinned dependency resolution (uv lock); reproducible install documented |

## 2. Trust boundaries

### 2.1 Untrusted data (fixtures, scenarios, contracts, bundles)

- Parsed with strict pydantic models; unknown fields rejected where they change semantics.
- File paths inside data are **identifiers**, never filesystem paths, unless they
  resolve inside the project data directory after canonicalisation.
- Import of bundles: archive members are validated (no absolute paths, no `..`, no
  symlinks, size/count caps) before extraction; extracted content is re-validated.
- **No command or code is ever taken from imported data.** Adapter launch commands
  come only from project configuration written by the project owner.

### 2.2 Trusted executables (game builds)

Launching a game binary executes arbitrary code. ContinuityLab's position:

- Game executables are declared in **project configuration** (`continuitylab.json`),
  which is trusted project state written by the repository owner.
- The engine documents this clearly: *adding a version to a project is an act of
  trust equivalent to running that build locally.*
- Imported fixtures/scenarios/bundles **cannot** introduce launch commands.
- Adapters run with a per-session working directory and are supervised (timeouts,
  kill, cleanup). They are not sandboxed beyond OS process isolation; this is a
  documented limitation (see §4).

### 2.3 Local services

- The API/dashboard binds `127.0.0.1` by default. Rebonding to other interfaces is
  an explicit, documented configuration decision that exposes engine control to the
  network; the settings UI warns about it.
- **Host-header validation:** the API rejects requests whose `Host` header is
  not an allowed local name (`localhost`, `127.0.0.1`, `[::1]`, plus any
  explicitly bound non-loopback address) with `400` before routing. This blocks
  DNS-rebinding attacks that would otherwise let a remote page drive the
  unauthenticated loopback API (RELEASE_AUDIT F-24).
- No telemetry, no update checks, no external AI services, no analytics.

## 3. Data handling

- **Production player saves are never touched.** ContinuityLab operates on imported
  copies in its own museum directory.
- Run artifacts (observations, reports) may contain game-state data; export bundles
  include only what the user selects, with a hash manifest.
- Logs avoid dumping large binary payloads; fixture contents are referenced by hash.

## 4. Known limitations (must stay documented)

1. Adapter processes are **not sandboxed**; a malicious game build can do anything the
   user account can. This is inherent to testing arbitrary games locally.
2. Contract evaluation is deliberately limited (closed rule kinds); complex invariants
   may need new rule kinds rather than expressive user code.
3. Exploration is bounded; absence of detected regressions under limits is not proof
   of compatibility.
4. The localhost API has no authentication; it assumes a trusted local user. Any
   rebind beyond loopback must be an explicit user decision.
5. Hash verification detects tampering but the museum is not cryptographically
   signed; a determined attacker with write access to the data directory could
   forge metadata alongside files. The same applies to database rows: a forged
   fixture `file_path` carrying a matching sha256 would turn fixture reads into
   an arbitrary-file read oracle for a data-directory writer (RELEASE_AUDIT
   F-30). The data directory is trusted local state.
6. `POST /api/fixtures/import` accepts arbitrary local file paths by design:
   importing the user's own saves from anywhere on disk is the feature. On the
   loopback API this is a trusted-user operation; the import-time sha256 can
   act as a hash oracle only for files the local user can already read, and no
   file content is returned through the API (RELEASE_AUDIT F-25).
7. API error details (422 bodies) and `/api/diagnostics` echo absolute local
   paths. Acceptable on loopback; undesirable if the API is rebound to a
   non-loopback interface (RELEASE_AUDIT F-31).

### 4.8 Build-tooling advisory (dev-only exposure)

`npm audit` at the v0.2.0 pin reports GHSA-67mh-4wv8-2f99 (moderate/high chain
through `esbuild` → `vite` → `@vitejs/plugin-react`): the esbuild **development
server** may answer requests from any website. Exposure is limited to running
`vite dev`/`npm run dev` on a non-loopback interface; the default dev server
binds to localhost, CI and release builds use `vite build` (no dev server), and
the shipped dashboard artifacts contain no dev-server code. No upstream fixed
version existed at the pin time ("No fix available"); re-run `npm audit` each
release and upgrade when a fix lands. Recorded here per the dependency-audit
policy; not a runtime exposure of the installed package.

## 5. Reporting vulnerabilities

Please report security issues privately to the project maintainers (see
CONTRIBUTING.md once published). Do not open public issues for unpatched
vulnerabilities.