# CONTRIBUTING.md

Thanks for your interest in ContinuityLab!

## Ground rules

1. **Read the charter first.** [PROJECT_CHARTER.md](PROJECT_CHARTER.md) defines scope,
   invariants and acceptance criteria. [ARCHITECTURE.md](ARCHITECTURE.md) describes the
   system; [AGENTS.md](AGENTS.md) describes the working workflow (it applies to human
   contributors too).
2. **One writer per file.** Coordinate before touching files others are working on.
3. **Verify before claiming.** Link executable evidence (test runs, logs) with every
   substantive change. Never fabricate results.
4. **Honesty about completeness.** Report bounded/inconclusive results as such.

## Feedback, bug reports and planned work

Community feedback, bug reports and feature requests are welcome as GitHub
issues — issue #5 is the standing alpha-feedback channel. Maintainer-planned
work is tracked in the **internal backlog** (`ROADMAP.md`,
`DEVELOPMENT_STATUS.md`) and is deliberately **not** filed as public issues;
please do not open issues for roadmap items, and do not expect a public issue
to be the source of truth for planned work. Completed, tested improvements are
announced through release notes. Pull requests are reviewed against the
internal backlog; work that duplicates shipped functionality may be closed as
superseded with an explanation and references.

## Development setup

```bash
# Python 3.11+ recommended (3.14 verified in development)
python -m venv .venv
.venv/bin/pip install -e ".[dev]"

# Optional: browser acceptance tests
.venv/bin/pip install -e ".[browser-tests]"
.venv/bin/playwright install chromium

# Dashboard source build (dashboard/dist is a committed build artifact that is
# bundled into releases; after changing dashboard/src, run `npm run build` and
# commit the rebuilt dist — CI fails if the committed copy is stale)
cd dashboard && npm ci && npm run build && cd ..

# Godot 4.7+ is required for the demonstration game and real-game tests.
# Point the test suite at it via CONTINUITYLAB_GODOT_BIN or config.
```

## Workflow

1. Fork/branch; keep changes focused.
2. Add or update tests **with** the change. New engine behaviour needs unit tests;
   new boundary behaviour needs integration tests.
3. Run the suite: `.venv/bin/pytest`. Real-game tests run when a Godot binary and
   materialised builds are available; they skip visibly otherwise.
4. Update the relevant docs (`docs/`, ADRs for significant decisions,
   `DEVELOPMENT_STATUS.md` for progress).
5. Commit with a message describing **what was verified**.

## Testing expectations

See [docs/TESTING.md](docs/TESTING.md). Key invariants every change must preserve:

- Historical fixtures are never modified (hash-verified before/after).
- Exploration outcomes are deterministic for a given seed and limits.
- Incomplete exploration is reported as incomplete.
- Imported data never executes code; path traversal is rejected.

## Code style

- Python: strict pydantic models at boundaries; type hints; small modules with
  explicit interfaces; no hidden global state.
- TypeScript/React: functional components, typed props, no placeholder views.
- GDScript: follow Godot conventions; the adapter addon stays self-contained.

## License

By contributing you agree your contributions are licensed under the MIT License.
The license and provenance position of dependencies, tooling and research
references is documented in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) and
[ACKNOWLEDGMENTS.md](ACKNOWLEDGMENTS.md); keep both up to date when you add or
change a dependency.