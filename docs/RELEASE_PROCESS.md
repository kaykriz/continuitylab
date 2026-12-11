# Release Process

How ContinuityLab is versioned, verified and (with owner approval) published.

## Release-link guard

Before tagging, run `scripts/check_release_links.py`: it asserts every release
download/tag URL and artifact filename in the public doc set (README,
CONTRIBUTING, onboarding, tutorials, launch doc, release process, examples)
references the release being cut. Historical records (CHANGELOG,
DEVELOPMENT_STATUS, handoffs, ADRs, audit/resolution records) are excluded and
keep their original references. CI runs the same check on every push/PR, so a
stale download instruction cannot merge.

## Versioning

- Semantic versioning `MAJOR.MINOR.PATCH` in `pyproject.toml` and
  `src/continuitylab/__init__.py::__version__` (kept in sync; the CLI reports it via
  `continuitylab --version`, which reads the installed package metadata).
- `CHANGELOG.md` records every user-visible change under an `Unreleased` heading until
  a release cut.
- **Version consistency checklist (all must match at release time):**
  1. `pyproject.toml` `version`
  2. `src/continuitylab/__init__.py` `__version__`
  3. `CHANGELOG.md` release heading
  4. Git tag `v<version>` (never rewrite or move an existing tag)
  5. GitHub release title/body and asset filenames (`continuitylab-<version>-…`)
  6. README badges and release-download links
- **ContinuityLab is not published on PyPI.** Install references in documentation
  must use the GitHub release asset URLs or a source install; verify any PyPI
  availability claim before writing one.

## Pre-release verification (must all pass locally)

```bash
.venv/bin/python -m pytest tests/ -q            # unit + integration + available e2e
.venv/bin/python -m pytest tests/e2e/ -q        # Godot + dashboard e2e (needs binaries)
cd dashboard && npm run build                   # dashboard compiles to dist/
python -m build                                 # sdist + wheel in dist/
./scripts/make_sha256sums.sh                    # dist/SHA256SUMS.txt
continuitylab demo --dir /tmp/rel-demo --force  # end-to-end detection sanity (exit 1)
./scripts/verify_gate_outcomes.sh /tmp/gate-verify  # gate blocks regressed, passes corrected
```

The CI workflows mirror these steps:

- `.github/workflows/ci.yml` — pytest matrix (3.11–3.14), dashboard build with a
  committed-dist freshness guard, package build, and an **artifacts** job that
  installs the built wheel and sdist into clean virtual environments and runs
  the test suite against the installed distributions.
- `.github/workflows/release-gate.yml` — the compatibility release gate: scaffolds a
  project whose candidate carries a deliberate regression and asserts `continuitylab gate`
  **blocks** it (non-zero exit), plus a detection self-test.
- `.github/workflows/release-candidate.yml` — mandatory release-candidate checks on
  `v*` tags: real Godot 4.7.2 e2e and pinned-playwright browser e2e (a skipped
  mandatory check fails the workflow), both release-gate outcomes via
  `scripts/verify_gate_outcomes.sh`, using pinned verified dependencies.

## The compatibility release gate (for studios)

Wire the gate into your own CI so a game release is blocked when declared behavioural
contracts are violated:

```yaml
# ContinuityLab is not on PyPI; install from the GitHub release asset.
- run: pip install https://github.com/kaykriz/continuitylab/releases/download/v0.2.0-alpha/continuitylab-0.2.0-py3-none-any.whl
- run: continuitylab gate --project path/to/your-project
```

`continuitylab gate` reads `gate.requirements` from `continuitylab.json`, runs each
requirement's scenario against baseline and candidate, and exits:

| exit | meaning |
|---|---|
| 0 | all requirements satisfied |
| 1 | gate failure (a contract was violated) |
| 2 | configuration / usage error |
| 3 | execution / environment error |
| 4 | inconclusive (e.g. one-sided execution error) |

A non-zero exit fails the CI job and therefore blocks the release. Requirements may
allow `pass` / `waived` verdicts; waived changes are intentional and reviewed via the
contract waiver record (justification, approver, date, optional expiry).

## Cutting a release

1. Confirm the pre-release verification above is green and `CHANGELOG.md` is current;
   run the version consistency checklist.
2. Bump the version in `pyproject.toml` and `__init__.py`; move `Unreleased` notes under
   the new version heading with the date.
3. Verify from a clean environment: fresh clone at the release revision, install the
   built wheel and sdist into clean venvs, run the suite and both gate outcomes.
4. Commit; create the tag `vX.Y.Z` (pre-release suffixes such as `-alpha` are allowed;
   never rewrite or move an existing tag).
5. Push and publish **only with explicit owner approval** (AGENTS.md rule 9).
6. Build distributions (`python -m build`), generate `dist/SHA256SUMS.txt`, and create
   the GitHub release with wheel, sdist and SHA256SUMS attached — again only with
   owner approval. There is no package-index publication step.

## Honesty guarantees

- Incomplete exploration is reported as incomplete (`partial_*` outcomes, exit 4); it is
  never presented as proof that no regression exists.
- Minimised reproductions are labelled "locally minimised (ddmin); not proven globally
  shortest".
- Test results in documentation link to executable evidence; nothing is fabricated.