# Tutorial: integrating ContinuityLab into an existing Godot game

This walkthrough shows an external Godot developer how to add behavioural
save-compatibility testing to a game that already exists. It assumes a Godot 4.x
project with persistent saves and a Python 3.11+ environment. Nothing here
changes your game's architecture: ContinuityLab drives your game through an
adapter process and compares observations between two builds.

Time budget: roughly an hour for the first end-to-end run, more for contract
authoring.

> New to ContinuityLab itself (as opposed to integrating it into Godot)? Start
> with [ONBOARDING.md](ONBOARDING.md): install, a mock-adapter first run with
> no engine, contract authoring, gating and the dashboard. This tutorial picks
> up from there with real builds.

## 0. Prerequisites

- Your game builds headless (`godot --headless --path <project>` works).
- Python 3.11+.
- ContinuityLab installed (it is **not** on PyPI):

```bash
python -m venv .venv
source .venv/bin/activate          # Linux / macOS
# .venv\Scripts\activate           # Windows
pip install https://github.com/kaykriz/continuitylab/releases/download/v0.2.0-alpha/continuitylab-0.2.0-py3-none-any.whl
```

- A Godot 4.7.x executable available to ContinuityLab via `--godot-bin` or the
  `CONTINUITYLAB_GODOT_BIN` environment variable (any Godot 4.x that runs your
  game headless should work; 4.7.2 is the version the reference adapter is
  verified against).

## 1. Create a lab project

Keep ContinuityLab's data (fixtures, runs, reports) next to, but separate from,
your game repository:

```bash
continuitylab init my-game-lab --project-id my-game-lab --name "My Game compatibility lab"
cd my-game-lab
```

This creates `continuitylab.json`, `contracts/`, `scenarios/` and a `data/`
directory.

## 2. Add the reference adapter to your game

Copy the two adapter scripts from the ContinuityLab repository into your game
project (for example under `addons/continuitylab/`):

- `game/adapter/cl_adapter.gd` — implements the `cl_protocol: 1` stdio protocol.
- `game/adapter/canonical_hash.gd` — deterministic observation hashing.

Read them together with `docs/ADAPTER_PROTOCOL.md` (normative message shapes)
and the reference wiring in `game/main.gd`, `game/services/game_state.gd` and
`game/services/save_system.gd`. The adapter is deliberately thin: it maps
protocol methods onto your game's own systems:

| Protocol method | What you map it to |
|---|---|
| `hello` | engine/game identity, save schema version, capabilities |
| `load_save` | your save-loading path (restore a fixture save) |
| `migrate_save` | your save-migration routine (optional) |
| `enumerate_actions` | your action catalog (semantic actions, not raw input) |
| `observe_state` | a canonical snapshot of the state your contracts care about |
| `execute_action` | one semantic action through your real gameplay systems |
| `checkpoint` / `restore_checkpoint` | optional fast state capture |
| `terminate` | clean shutdown (exit 0) |

Rules that matter (full list in `docs/ADAPTER_PROTOCOL.md`):

- Communication is newline-delimited JSON over the adapter's stdin/stdout only.
- Never write protocol data to stderr; stderr is for human-readable logs.
- Messages are capped at 16 MiB; summarise or paginate large observations.
- Observations must be canonical: same game state ⇒ same observation JSON.

## 3. Register your game versions

Build two snapshots of your game (baseline and candidate) and register them:

```bash
continuitylab version add v1.0 --game-id my-game --label "v1.0 baseline" \
  --adapter godot \
  --command "{godot_bin} --headless --no-header --path {project_dir}/builds/game-v1.0 -- --adapter"
continuitylab version add v1.1 --game-id my-game --label "v1.1 candidate" \
  --adapter godot \
  --command "{godot_bin} --headless --no-header --path {project_dir}/builds/game-v1.1 -- --adapter"
```

`{godot_bin}`, `{project_dir}`, `{data_dir}`, `{session_dir}` are placeholders
the engine substitutes. Point `--path` at each build's project directory. The
demo game in the ContinuityLab repository (`game/` plus
`scripts/materialise_versions.sh`) is a complete worked example of three
version snapshots.

## 4. Import a representative save

Take a real save from your baseline build and import it as a fixture (the Save
Museum stores immutable, hashed fixtures):

```bash
continuitylab fixture import /path/to/save.dat --id my-save-001 --version v1.0
```

Pick saves that exercise the systems you care about (quest progress, inventory,
unlocked regions). Multiple fixtures let you catch different regression classes.

## 5. Write behavioural contracts

Contracts declare what must *not* change. Start with two or three rules that
matter most to your players. See `docs/BEHAVIOUR_CONTRACTS.md` §3 for the four
contract rule kinds (`pattern_preservation`, `value_compare`, `set_compare`,
`numeric_delta`); profile actions separately support membership and path
action kinds. A contract file lives in `contracts/` and is validated with:

```bash
continuitylab validate contract contracts/my-contract.json
```

## 6. Define a scenario

A scenario binds a fixture, two versions, an ordered list of semantic actions
and the contracts to evaluate (schema `cl-scenario/1`):

```json
{
  "schema": "cl-scenario/1",
  "scenario_id": "my-quest",
  "title": "Quest continuation after update",
  "fixture_id": "my-save-001",
  "baseline_version_id": "v1.0",
  "candidate_version_id": "v1.1",
  "actions": [{"action_id": "collect_scrap"}, {"action_id": "craft_coil", "params": {"amount": 1}}],
  "contracts": ["my-contract.json"]
}
```

Validate the scenario file with `continuitylab validate scenario scenarios/my-quest.json`.

## 7. Run and inspect

```bash
continuitylab run --project my-game-lab --scenario scenarios/my-quest.json
continuitylab serve --project my-game-lab   # dashboard at http://127.0.0.1:8765
```

A worked project layout with fixtures and configuration lives in
`examples/demo-project/` in the repository.

The run report shows the first meaningful divergence, contract results and a
minimised reproduction (labelled "locally minimised (ddmin); not proven
globally shortest"). Waive intentional changes through the contract waiver
record (justification, approver, date, optional expiry) rather than deleting
rules.

## 8. Gate your releases

Declare gate requirements in `continuitylab.json` and wire the gate into your
CI so a regressed candidate fails the build:

```yaml
- run: pip install https://github.com/kaykriz/continuitylab/releases/download/v0.2.0-alpha/continuitylab-0.2.0-py3-none-any.whl
- run: continuitylab gate --project my-game-lab
```

Exit codes: 0 pass, 1 gate failure, 2 configuration error, 3 execution error,
4 inconclusive. Treat 4 as "not proven safe", not as success.

## Checklist

- [ ] Adapter implements every mandatory method and exits 0 on `terminate`.
- [ ] Observations are canonical and stable for identical state.
- [ ] Two version builds registered with headless launch commands.
- [ ] At least one representative save imported as a fixture.
- [ ] Contracts validated; scenarios reference real action ids.
- [ ] Gate requirements declared; CI treats exit 1 and 4 as blocking.
- [ ] Waiver process documented for intentional behaviour changes.

## Further reading

- `docs/ONBOARDING.md` — the full new-developer journey (install → first run
  → contracts → gate → dashboard), mock adapter first.
- `docs/ADAPTER_PROTOCOL.md` — normative protocol.
- `docs/BEHAVIOUR_CONTRACTS.md` — rule kinds and authoring guidance; §8 has
  runnable worked examples for all four rule kinds.
- `docs/TESTING.md` — how the engine tests itself.
- `docs/PRIOR_ART.md` — what already exists in this space and why this design.