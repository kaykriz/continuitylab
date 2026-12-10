# ONBOARDING — your first compatibility investigation

**Audience:** developers joining a game project (or evaluating ContinuityLab)
who want the full journey from install to a gated, waived-aware compatibility
check — without needing Godot on day one.

**Status:** verified against v0.1.1-alpha tooling on Linux (Python 3.14).
Commands below run **from the repository root of a source checkout** and use
`.venv/bin/continuitylab`; with a release wheel installed in an activated venv,
drop the path prefix (`continuitylab …`). The lab project lives at `my-lab/`
(any location works — pass it via `--project`).

Related reading, in order: this document →
[`BEHAVIOUR_CONTRACTS.md`](BEHAVIOUR_CONTRACTS.md) (contract authoring, incl.
the runnable worked examples in §8) →
[`TUTORIAL_GODOT_INTEGRATION.md`](TUTORIAL_GODOT_INTEGRATION.md) (real-engine
integration) → [`TESTING.md`](TESTING.md) (running the suite).

---

## 1. Install

Two options (the README quick start repeats both):

```bash
# Option A — released wheel (no build needed)
python -m venv .venv
source .venv/bin/activate          # Linux / macOS
# .venv\Scripts\activate           # Windows (PowerShell or CMD)
pip install https://github.com/kaykriz/continuitylab/releases/download/v0.1.1-alpha/continuitylab-0.1.1-py3-none-any.whl

# Option B — source checkout (development)
git clone https://github.com/kaykriz/continuitylab.git
cd continuitylab
python -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
```

Verify the install:

```bash
.venv/bin/continuitylab --version
.venv/bin/continuitylab hello
# → continuitylab CLI operational
```

## 2. See it work in one command (optional but recommended)

```bash
.venv/bin/continuitylab demo
```

This scaffolds a self-contained project (`demo-project/` in the current
directory) with a baseline and a **deliberately regressed** candidate built on
the mock adapter (no Godot), runs a quest scenario, minimises the failure and
exits 1 on the detected regression:

```text
verdict: REGRESSION — verdict=regression; rules=1 violated=1 waived=0; first_divergence=step 3 (contract)
first divergence: step 3 (restore_power) — contract: abilities/abilities-superset: candidate set missing baseline elements: ['scan']
minimised reproduction: craft_coil → restore_power
```

Exit code 1 here is the *expected* result — the demo exists to prove detection
works. Inspect it afterwards with
`.venv/bin/continuitylab serve --project demo-project`.

## 3. Start your own lab project

```bash
.venv/bin/continuitylab init my-lab --project-id my-game --name "My Game Lab"
```

`init` creates `my-lab/continuitylab.json` (project config, including the
`gate` section) plus `my-lab/contracts/`, `my-lab/scenarios/` and `my-lab/data/`
(museum, runs, exports). Every command below passes `--project my-lab`.

## 4. Register game versions

A *version* is a build of your game plus how to launch it. Start with the
**mock adapter** — an in-process deterministic game model, no engine needed —
then add real builds later (§4b).

```bash
# Baseline: the mock game without injected regressions.
.venv/bin/continuitylab version add game-1.0 --project my-lab \
  --game-id my-game --adapter mock --command true \
  --meta mock_regressions=false

# Candidate: the same mock game WITH the injected regression
# (restore_power forgets to unlock the `scan` ability).
.venv/bin/continuitylab version add game-1.1 --project my-lab \
  --game-id my-game --adapter mock --command true \
  --meta mock_regressions=true

.venv/bin/continuitylab version list --project my-lab
```

`--command` is required by the CLI but unused by the mock adapter; real
adapters launch through it (see §4b).

### 4b. Real engines (Godot and others)

For a real Godot project, register versions with `--adapter godot` (or
`custom` for any stdio NDJSON adapter speaking `cl_protocol:1`) pointing at
your exported builds. The full walkthrough — reference adapter, protocol
handshake, save migration, three-version history — is
[`TUTORIAL_GODOT_INTEGRATION.md`](TUTORIAL_GODOT_INTEGRATION.md). The demo
game's three-version setup (`examples/demo-project/`) is a worked reference
for the same pattern.

## 5. Import a historical save (Save Museum)

Fixtures are immutable, hash-verified save files — the "past" your candidate
builds are checked against:

```bash
printf 'MY-SAVE-BYTES' > /tmp/my-save.bin
.venv/bin/continuitylab fixture import /tmp/my-save.bin --project my-lab \
  --id save-001 --version game-1.0 --schema 1 --tag quest

.venv/bin/continuitylab fixture list --project my-lab
.venv/bin/continuitylab fixture show save-001 --project my-lab
```

Re-importing the same id with different bytes is rejected (write-once
immutability, ADR-0005). Tags are used for waiver scoping (§8).

## 6. Write your first behavioural contract

Contracts are declarative JSON (`cl-contract/1`) — no executable code (ADR
0003). Four rule kinds: `pattern_preservation`, `value_compare`,
`set_compare`, `numeric_delta`.

Save this as `my-lab/contracts/abilities.json`:

```json
{
  "schema": "cl-contract/1",
  "contract_id": "abilities",
  "title": "Ability preservation",
  "rules": [
    {
      "kind": "set_compare",
      "rule_id": "abilities-superset",
      "description": "Abilities unlocked in the baseline must never be lost.",
      "set_op": "superset",
      "baseline_path": "abilities.unlocked",
      "candidate_path": "abilities.unlocked"
    }
  ],
  "waivers": []
}
```

Validate it:

```bash
.venv/bin/continuitylab validate contract my-lab/contracts/abilities.json
# → OK   my-lab/contracts/abilities.json (abilities, 1 rules, 0 waivers)
```

**Runnable worked examples for all four rule kinds** — each with a passing and
a failing run, real outputs and exact commands — are in
[`BEHAVIOUR_CONTRACTS.md` §8](BEHAVIOUR_CONTRACTS.md). Waiver semantics (the
`waivers[]` array) are documented in §4 of the same file.

## 7. Define a scenario

A scenario (`cl-scenario/1`) is a fixture id, a version pair, an action
sequence and the contracts to evaluate. Save this as
`my-lab/scenarios/reactor-quest.json`:

```json
{
  "schema": "cl-scenario/1",
  "scenario_id": "reactor-quest",
  "title": "Reactor quest continuation",
  "fixture_id": "save-001",
  "baseline_version_id": "game-1.0",
  "candidate_version_id": "game-1.1",
  "actions": [
    {"action_id": "collect_scrap"},
    {"action_id": "collect_scrap"},
    {"action_id": "craft_coil", "params": {"amount": 1}},
    {"action_id": "restore_power"}
  ],
  "contracts": ["abilities.json"],
  "check_save_reload": true
}
```

Validate it:

```bash
.venv/bin/continuitylab validate scenario my-lab/scenarios/reactor-quest.json
```

## 8. Run and gate

```bash
.venv/bin/continuitylab run --project my-lab \
  --scenario my-lab/scenarios/reactor-quest.json
echo "exit=$?"
```

With the regressed candidate this exits **1**:

```text
verdict: REGRESSION — verdict=regression; rules=1 violated=1 waived=0; first_divergence=step 3 (contract)
first divergence: step 3 (restore_power) — contract: abilities/abilities-superset: candidate set missing baseline elements: ['scan']
```

Run verdicts and exit codes: `pass`/`waived` → 0, `regression` → 1,
`error` → 3, `inconclusive` → 4. Reports (markdown/JSON/self-contained HTML)
are written under `my-lab/data/exports/<run-id>/`;
`.venv/bin/continuitylab report <run-id> --project my-lab` re-renders them,
and `.venv/bin/continuitylab bundle export <run-id> --project my-lab` packages
a reproduction bundle.

**Gating** turns runs into release policy. Add requirements to the `"gate"`
section of `my-lab/continuitylab.json`:

```json
"gate": {
  "requirements": [
    {
      "requirement_id": "quest-continuity",
      "description": "Reactor quest continuity in the candidate build",
      "scenario": "reactor-quest",
      "allowed_verdicts": ["pass", "waived"]
    }
  ]
}
```

Then:

```bash
.venv/bin/continuitylab gate --project my-lab
echo "exit=$?"
```

Gate exit codes: **0** every requirement satisfied, **1** at least one
unsatisfied, **2** configuration error (e.g. no requirements), 3 execution
error, 4 inconclusive. `allowed_verdicts` controls waived-pass vs
waived-blocked: `["pass", "waived"]` (the default) accepts a waived run;
`["pass"]` blocks it. The full matrix — including expired/malformed waivers
and scope enforcement — is pinned by
`tests/integration/test_gate_waivers.py`.

## 9. Open the dashboard

```bash
.venv/bin/continuitylab serve --project my-lab
# → http://127.0.0.1:8765
```

The local dashboard (API on `127.0.0.1` only) shows versions, the Save
Museum, scenarios, a live contract editor, run detail with the regression
inspector (first divergence, contract results, minimised reproduction) and
state diffs.

## 10. Record gameplay sessions — Phase 1, pending

Semantic gameplay recording (`cl-session/1`: play a session, convert it into
a cross-version scenario) is designed in
[ADR 0008](adr/0008-semantic-gameplay-recording.md) and is being implemented
now (track-recorder, v0.2.0-alpha). **User-facing docs land with that track** —
until then, write scenarios by hand (§7) or convert them from the demo game's
action list (`enumerate_actions` via the reference adapter). Watch
`DEVELOPMENT_STATUS.md` for the recorder track's status.

## 11. Explore, minimise, go deeper

- `.venv/bin/continuitylab explore --project my-lab --scenario my-lab/scenarios/reactor-quest.json`
  — bounded BFS over action sequences to *discover* regressions you did not
  think to test (exit 1 when violations are found).
- `.venv/bin/continuitylab run --project my-lab --minimise --scenario my-lab/scenarios/reactor-quest.json`
  — ddmin-style reduction of a failing scenario, re-validated with fresh runs.
- [`BEHAVIOUR_CONTRACTS.md`](BEHAVIOUR_CONTRACTS.md) — contract authoring
  guide; §8 has runnable examples for every rule kind plus the waiver/gate
  walkthrough.
- [`TUTORIAL_GODOT_INTEGRATION.md`](TUTORIAL_GODOT_INTEGRATION.md) — real
  engine integration.
- [`TESTING.md`](TESTING.md) — run the project's own suite
  (`.venv/bin/python -m pytest tests/ -q`).

## 12. Get help

- **Community feedback channel:** the project keeps an open feedback channel
  (issue #5) — questions, rough edges and feature ideas are welcome there.
- **Bug reports / contract semantics:** open a GitHub issue on
  `kaykriz/continuitylab`.
- **Design decisions:** `docs/adr/` (why the evaluator is closed, why
  fixtures are immutable, why waivers are explicit records).
- **Current state:** `DEVELOPMENT_STATUS.md` and `ROADMAP.md`.