# ContinuityLab

[![CI](https://github.com/kaykriz/continuitylab/actions/workflows/ci.yml/badge.svg)](https://github.com/kaykriz/continuitylab/actions/workflows/ci.yml)
[![Release Gate](https://github.com/kaykriz/continuitylab/actions/workflows/release-gate.yml/badge.svg)](https://github.com/kaykriz/continuitylab/actions/workflows/release-gate.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![Release v0.1.1-alpha](https://img.shields.io/badge/release-v0.1.1--alpha-orange.svg)](https://github.com/kaykriz/continuitylab/releases/tag/v0.1.1-alpha)

**⬇️ [Download v0.1.1-alpha](https://github.com/kaykriz/continuitylab/releases/tag/v0.1.1-alpha)** —
[wheel](https://github.com/kaykriz/continuitylab/releases/download/v0.1.1-alpha/continuitylab-0.1.1-py3-none-any.whl) ·
[sdist](https://github.com/kaykriz/continuitylab/releases/download/v0.1.1-alpha/continuitylab-0.1.1.tar.gz) ·
[SHA256SUMS](https://github.com/kaykriz/continuitylab/releases/download/v0.1.1-alpha/SHA256SUMS.txt)

**Local-first cross-version gameplay compatibility laboratory.**

Game updates break player saves in ways that "the save loads fine" never tells you.
ContinuityLab detects *behavioural* regressions — broken quest progression, lost
abilities, unreachable regions, inventory corruption, crafting exploits, save/reload
drift — by loading historical saves into both a baseline and a candidate game
version, executing equivalent semantic gameplay actions, and comparing the results
against declared behavioural compatibility contracts.

```
baseline game (v1.0)  ──▶  load historical save  ──▶  run actions  ──▶  observations ──┐
                                                                                        ├─▶ contracts ─▶ regressions
candidate game (v1.1) ──▶  migrate + load save   ──▶  run actions  ──▶  observations ──┘        │
                                                                                                 ▼
                                              first divergence ─▶ minimisation ─▶ reproducible evidence
```

## See it in action

![Animated demo: dashboard journey — overview, runs, regression inspector, contracts, Save Museum, versions](media/demo.gif)

| Overview | Regression inspector |
|---|---|
| ![Dashboard overview](media/screenshots/overview.png) | ![Regression inspector with first divergence and minimised reproduction](media/screenshots/run-detail.png) |

| Contracts | Save Museum |
|---|---|
| ![Contracts editor](media/screenshots/contracts.png) | ![Save Museum](media/screenshots/fixtures.png) |

Captured from `continuitylab demo` (mock adapter, no Godot required). Alpha UI;
screenshots and demo are regenerated per release.

## Why

Save-compatibility tooling answers *"can the save be loaded?"*. Players care about
*"can I keep playing?"*. A migration can succeed structurally while silently breaking
quest chains, deleting abilities, duplicating items, or locking regions forever.
ContinuityLab investigates the continuation, not just the load.

## Features

- **Engine-independent compatibility engine** — scenarios, save fixtures, semantic
  actions, canonical observations, behavioural comparison, structured reports.
- **Declarative behavioural contracts** — express compatibility expectations
  ("completed quests stay completed") without writing code; approve intentional
  changes explicitly. No arbitrary code execution in contract files.
- **Game adapter protocol** — versioned JSON messages over stdio; a reference
  Godot 4 adapter ships with the project.
- **Bounded scenario exploration** — deterministic, seeded, state-deduplicated
  traversal with honest completeness reporting.
- **Regression minimisation** — delta-debugging-style reduction of failing action
  sequences, each candidate validated in a fresh isolated run.
- **Save Museum** — immutable, hashed historical save fixtures with compatibility
  history and validation status.
- **Local web dashboard** — project overview, version comparison, contract editor,
  live exploration, regression inspector, side-by-side timelines, report export.
- **CLI + release gate** — scriptable workflows with stable exit codes and a
  GitHub Actions gate that fails a release when contracts are violated.

Everything runs locally. No telemetry. No external AI services. No accounts.

## Quick start

> New to ContinuityLab? The full new-developer journey — install, first run,
> contracts, gating, dashboard — is in [docs/ONBOARDING.md](docs/ONBOARDING.md).

**Option A — install the released wheel (no build needed):**

```bash
python -m venv .venv
source .venv/bin/activate          # Linux / macOS
# .venv\Scripts\activate           # Windows (PowerShell or CMD)
pip install https://github.com/kaykriz/continuitylab/releases/download/v0.1.1-alpha/continuitylab-0.1.1-py3-none-any.whl
```

**Option B — install from a source clone:**

```bash
python -m venv .venv
source .venv/bin/activate          # Linux / macOS
# .venv\Scripts\activate           # Windows (PowerShell or CMD)
pip install -e ".[dev]"
```

Either way, verify and try it:

```bash
continuitylab --version

# One-command self-contained demo: scaffolds a project, registers a baseline and
# a regressed candidate (mock adapter — no Godot needed), runs the scenario,
# minimises the failure and exits 1 on the detected regression.
continuitylab demo

# Inspect it in the local dashboard + API
continuitylab serve --project demo-project   # http://127.0.0.1:8765
```

## Platform support

| Platform | Status | Notes |
|---|---|---|
| Linux | **Tested** | Development platform; CI matrix (Python 3.11–3.14), release gate and e2e checks run here. |
| macOS | Untested | Same commands; activate the venv with `source .venv/bin/activate`. Please file issues with your results. |
| Windows | Untested | Activate with `.venv\Scripts\activate`. The `scripts/*.sh` helpers are bash (Linux/macOS); the Python CLI works natively. Point `CONTINUITYLAB_GODOT_BIN` at your Godot executable. |

Only Linux has been verified in CI and development. macOS and Windows
instructions are provided but **untested**; community verification is welcome
via issues.

See [docs/](docs/) for the adapter protocol, contract format and testing
strategy, [LIMITATIONS.md](LIMITATIONS.md) for what ContinuityLab does not
prove, and [PROJECT_CHARTER.md](PROJECT_CHARTER.md) for scope and acceptance
criteria.

## Demonstration game

**Echoes of Outpost 7** is a small science-fiction exploration RPG bundled as a
realistic integration target: an abandoned research outpost on a distant moon,
with inventory, crafting, energy management, NPC dialogue, quest progression,
locked sectors and versioned saves. Three game versions ship with it — a stable
1.0 baseline, a 1.1 candidate containing deliberately documented regressions, and
a 1.2 corrected build — so every detection claim is reproducible.

The game and its `cl_protocol:1` reference adapter live in [game/](game/) with
version snapshots in `game/history/`. Materialise the builds and run the real-game
end-to-end suite (requires a Godot 4.x binary):

```bash
./scripts/materialise_versions.sh --force
.venv/bin/python -m pytest tests/e2e/test_godot_adapter.py -q
```

## Building from source

```bash
# Install the released wheel directly (no local build needed):
# pip install https://github.com/kaykriz/continuitylab/releases/download/v0.1.1-alpha/continuitylab-0.1.1-py3-none-any.whl

# Python package (editable install for development)
python -m venv .venv && .venv/bin/pip install -e ".[dev]"

# Dashboard from source (dashboard/dist is a committed build artifact;
# rebuild with `npm run build` after UI changes)
cd dashboard && npm ci && npm run build && cd ..

# Full test suite (real-game tests run when a Godot binary and materialised
# builds are available; they skip visibly otherwise)
.venv/bin/python -m pytest -q

# Release artifacts (wheel + sdist)
.venv/bin/python -m pip install build && .venv/bin/python -m build
```

## Contributing

Issues and pull requests are welcome on the public repository; see
[CONTRIBUTING.md](CONTRIBUTING.md) for the workflow, testing expectations and
code style. Contributions are licensed under the MIT License (inbound =
outbound). The license and provenance position of dependencies, tooling and
research references is documented in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)
and [ACKNOWLEDGMENTS.md](ACKNOWLEDGMENTS.md).

## Status

Pre-release. See [DEVELOPMENT_STATUS.md](DEVELOPMENT_STATUS.md) for what is
implemented, tested and verified.

## Development assistance

This project was developed with the assistance of local AI agents running on
the owner's own machine, under the owner's direction, review and verification.
The software has **no mandatory AI dependency**: everything runs locally with no
remote or paid AI services, no telemetry and no accounts. See
[ACKNOWLEDGMENTS.md](ACKNOWLEDGMENTS.md) for the full statement.

## License

MIT — see [LICENSE](LICENSE). Copyright (c) 2026 kaykriz.
Third-party attribution: [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md);
research and tooling acknowledgments: [ACKNOWLEDGMENTS.md](ACKNOWLEDGMENTS.md).