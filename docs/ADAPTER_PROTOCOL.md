# ContinuityLab Adapter Protocol — `cl_protocol: 1`

**Status:** normative for adapter implementers. Reference implementation:
`src/continuitylab/adapters/` (engine side) and the Godot reference adapter in
`game/addons/continuitylab_adapter/` (game side).

This document specifies how a game build exposes its behaviour to
ContinuityLab. Implementations exist for any engine: the protocol is
engine-independent (ADR-0002).

---

## 1. Transport

- **Channel:** the adapter process's **stdin/stdout**. The engine launches the
  game process and communicates exclusively over these pipes.
- **Framing:** newline-delimited JSON (NDJSON). Every message is exactly one
  UTF-8 JSON object on one line, terminated by `\n`. No pretty-printing, no
  embedded raw newlines inside strings (JSON escaping handles this).
- **Size cap:** each message must not exceed **16 MiB** encoded. Larger
  observations must be paginated or summarised by the adapter.
- **stderr:** reserved for human-readable logs. The engine captures it to a
  per-version log file; the adapter must never write protocol data to stderr.
- **Encoding:** UTF-8. No BOM.

## 2. Envelope

Every message (request or response) is an envelope object:

```json
{
  "cl_protocol": 1,
  "type": "request",
  "id": "req-0001",
  "method": "observe_state",
  "params": { }
}
```

| Field | Type | Notes |
|---|---|---|
| `cl_protocol` | int | Always `1`. Messages with any other value are rejected. |
| `type` | `"request" \| "response" \| "event"` | Direction/kind. |
| `id` | string \| null | Request correlation id. Responses must echo it. |
| `method` | string \| null | Request method name (requests only). |
| `event` | string \| null | Event name (adapter→engine events only). |
| `params` | object \| null | Request parameters. |
| `result` | any \| null | Response payload (success). |
| `ok` | bool \| null | Response success flag. |
| `error` | object \| null | Response error payload (failure). |

Unknown envelope fields are **rejected** (strict validation).

### 2.1 Request → response

The engine sends a request with a unique `id` and waits for the response with
the same `id`. The adapter must respond to every request exactly once, in any
order (the engine multiplexes by id).

Success response:

```json
{"cl_protocol": 1, "type": "response", "id": "req-0001", "ok": true, "result": { }}
```

Failure response:

```json
{"cl_protocol": 1, "type": "response", "id": "req-0001", "ok": false,
 "error": {"code": "E_CL_ADAPTER_ACTION_FAILED", "message": "not enough scrap", "details": {}}}
```

Error `code` is a stable machine-readable string (any string; the engine
propagates it). `message` is human-readable. `details` is optional structured
context.

### 2.2 Events (optional, adapter → engine)

The adapter may emit events at any time (unsolicited responses are **not**
allowed — events only):

```json
{"cl_protocol": 1, "type": "event", "event": "log", "params": {"level": "info", "message": "..."}}
```

Supported event names: `log` (params: `level`, `message`), `progress`
(params: `stage`, `percent`). Unknown event names are logged and ignored by the
engine. Events are advisory; the engine never blocks on them.

### 2.3 Timeouts and lifecycle

- The engine applies a **startup timeout** (default 60 s) to the `hello`
  handshake and a **per-request timeout** (default 30 s) to every other request.
  On timeout the engine kills the process and reports an execution error.
- The engine always sends `terminate` as the last request (shutdown timeout
  default 10 s), then kills the process if it has not exited.
- The adapter must exit cleanly after `terminate` (exit code 0 preferred).

## 3. Methods

All methods are invoked by the engine. Parameters and results below are
normative. Results marked *validated* are checked by the engine at the
boundary; adapters must produce exactly these shapes.

### 3.1 `hello` — handshake (first request, mandatory)

Request params: `{}`.

Result (*validated*):

```json
{
  "engine": {"name": "godot", "version": "4.7.2"},
  "game": {"id": "echoes-of-outpost-7", "version": "1.1.0"},
  "save_schema_version": "3",
  "capabilities": {
    "checkpoint_restore": false,
    "migration": true,
    "action_enumeration": true,
    "state_hash": true
  },
  "profile": { ...game profile, see §5... },
  "protocol_version": 1
}
```

- `engine`: engine name/version (informational).
- `game.id`: must match the registered version's `game_id`.
- `game.version`: the build's version string (informational; recorded in runs).
- `save_schema_version`: the save format version this build writes/reads.
- `capabilities`:
  - `checkpoint_restore`: adapter can snapshot/restore full game state
    (enables fast exploration; optional).
  - `migration`: adapter implements `migrate_save`.
  - `action_enumeration`: adapter implements `enumerate_actions`.
  - `state_hash`: adapter computes its own canonical state hash (optional; the
    engine canonicalises observations regardless).
- `profile`: the game profile (§5). *Validated* against `cl-game-profile/1`.
- `protocol_version`: must be `1`.

### 3.2 `health` — liveness

Request params: `{}`. Result: any object (typically
`{"status": "ok", "loaded": true}`). Used for diagnostics.

### 3.3 `load_save` — load a save fixture

Request params:

```json
{"path": "/abs/path/to/save_copy.bin", "save_id": "save-001"}
```

The engine passes a **copy** of the fixture (originals are never touched).
The adapter loads the save into the game and brings it to a state where
semantic actions can be executed.

Result:

```json
{"state_hash": "optional-adapter-computed-hash", "migrated": false, "migration": null}
```

- `migrated`: whether the adapter performed a schema migration during load.
- `migration`: optional report object (see `migrate_save`).

Failure (e.g. unreadable save) → `ok: false` with an error payload. The engine
records this as an execution error and marks the run inconclusive.

### 3.4 `migrate_save` — explicit migration (optional)

Request params:

```json
{"path": "/abs/path/to/save.bin", "from_schema_version": "2", "to_schema_version": "3"}
```

Result:

```json
{
  "output_path": "/abs/path/to/migrated.bin",
  "migration_report": {"steps": ["rename:score→points", "default:options.volume=0.8"], "from": "2", "to": "3"},
  "to_schema_version": "3"
}
```

The engine calls this only when the fixture's declared schema version differs
from the candidate's `save_schema_version` and `capabilities.migration` is true.
The output path must be inside the session working directory.

### 3.5 `enumerate_actions` — action catalog

Request params: `{}`. Result (*validated*: `actions` array, each with
`action_id`):

```json
{"actions": [
  {"action_id": "collect_scrap", "description": "Collect scrap at the current location",
   "params": [{"name": "amount", "type": "integer", "required": false}],
   "category": "resource"}
]}
```

Param `type` ∈ `string | integer | number | boolean`.

### 3.6 `observe_state` — canonical observation snapshot

Request params: `{}`. Result (*validated*: `observations` object):

```json
{"schema": "cl-observation/1", "observations": { ...semantic game state... }}
```

The observation document must be **semantic, canonical gameplay state** — the
data a compatibility contract reasons about (quests, inventory, abilities,
world state, NPCs, resources). It must **not** contain:

- volatile/rendering data (positions updated per frame, animation state,
  particle systems),
- timestamps, random session ids, or any value that changes without a
  gameplay-relevant cause,
- data the contracts do not need (keep observations small; 16 MiB cap).

Ordering: lists whose order is not semantically meaningful should be emitted in
a stable order (the engine sorts declared *set paths*, §5). The engine
canonicalises (sorted keys, rounded floats) and hashes the result.

### 3.7 `execute_action` — one semantic action

Request params:

```json
{"action_id": "craft_coil", "params": {"amount": 1}}
```

Result:

```json
{"ok": true, "error": null, "observation": { ...post-action observation... }}
```

or on failure:

```json
{"ok": false, "error": "not enough scrap", "observation": null}
```

Notes:

- `ok: false` is a **game-level** failure (the action was legal to attempt but
  the game rejected it), not a protocol error. The engine records it and
  continues; asymmetric failures make the run inconclusive.
- `observation` is the state **after** the action (same shape as
  `observe_state`'s `observations`). It may be `null` when `ok: false`.
- For `save_game`-style actions, include `"save_path": "/abs/path"` in the
  result so the engine can verify save/reload consistency.

### 3.8 `checkpoint` / `restore_checkpoint` — optional fast state capture

Only required when `capabilities.checkpoint_restore` is true.

`checkpoint` params: `{"name": "cp-1"}` → result `{"checkpoint_id": "cp-1"}`.
`restore_checkpoint` params: `{"checkpoint_id": "cp-1"}` → result `{}`.

Semantics: capture the complete in-memory game state (including RNG state and
loaded save) so the engine can rewind without reloading from disk. Used by
bounded exploration to try many continuations cheaply.

### 3.9 `terminate` — shutdown

Request params: `{}`. Result: `{"ok": true}`. The adapter should flush logs,
close the game world and exit.

## 4. Determinism requirements

For reproducible runs (and for exploration/minimisation to be meaningful):

1. **No wall-clock dependence** in gameplay-relevant state. If the game uses
   time (cooldowns, day cycles), the adapter must expose a deterministic clock
   or freeze time during compatibility runs.
2. **No ambient randomness** outside the game's seeded RNG. If the game uses
   randomness, the adapter must seed it deterministically from the scenario
   seed (the engine passes `seed` in `load_save` params when exploration is
   used; adapters that ignore it must document why their state is
   seed-independent).
3. **Stable iteration order** in observations (dicts are canonicalised by the
   engine, but list order matters unless declared as set paths).
4. **No network, no telemetry, no external services** during runs.

## 5. Game profile (`cl-game-profile/1`)

Declared once at `hello`; used by the engine to canonicalise observations and
by contract authors to reference semantics. **Data only — never code.**

```json
{
  "schema": "cl-game-profile/1",
  "game_id": "echoes-of-outpost-7",
  "observation_schema": "outpost-observations/1",
  "queries": [
    {"name": "quest_status", "kind": "path", "path": "quests.{quest_id}.status"},
    {"name": "has_ability", "kind": "membership", "path": "abilities.unlocked"}
  ],
  "set_paths": [
    {"pattern": "abilities.unlocked", "description": "unordered ability set"},
    {"pattern": "inventory.items.*.tags", "description": "unordered item tags"}
  ],
  "actions": [ ...same shape as enumerate_actions... ]
}
```

- `queries`: declarative semantic queries contracts may reference. `kind:
  "path"` resolves a dotted path (`{param}` placeholders); `kind:
  "membership"` tests list membership.
- `set_paths`: dotted path patterns whose list values are **unordered sets**
  during canonicalisation (sorted before hashing/comparison).
- `actions`: the action catalog (same as `enumerate_actions`; the engine uses
  the profile copy for validation and the method for live enumeration).

## 6. Observation conventions (reference game)

The reference game (Echoes of Outpost 7) uses this observation shape; other
games may differ but must declare their shape in the profile:

```json
{
  "quests": {"<quest_id>": {"title": "...", "deps": ["<quest_id>"], "status": "locked|available|active|done"}},
  "inventory": {"items": {"<item_id>": {"count": 0, "tags": ["..."]}}},
  "abilities": {"unlocked": ["<ability_id>", "..."]},
  "world": {"regions": {"<region_id>": {"accessible": true, "discovered": false}}},
  "npc": {"dialogue": {"<npc_id>": {"stage": 0, "flags": {"<flag>": true}}}},
  "energy": {"current": 0, "max": 0}
}
```

Quest semantics (v0.2.0): `deps` lists prerequisite quest ids; a quest is
`available` once all deps are `done`, and the game drives `active`/`done`
through semantic actions. Legacy saves and immutable fixtures that predate the
`title`/`deps` fields load unchanged — the reference adapter projects them into
this shape at observe time (missing fields default: empty title, no deps,
status mapped from the legacy `stage`/status values). Contracts and scenarios
should treat quest status as an opaque enum declared by the profile.

## 7. Conformance checklist (adapter implementers)

- [ ] Responds to `hello` with a valid profile within the startup timeout.
- [ ] One response per request, correlated by `id`; no unsolicited responses.
- [ ] NDJSON framing; no pretty-printing; ≤ 16 MiB per message.
- [ ] `load_save` loads an arbitrary fixture copy without mutating it.
- [ ] `observe_state` returns semantic, stable, canonicalisable state.
- [ ] `execute_action` distinguishes game-level failure (`ok: false`) from
      protocol errors (never throws on the wire).
- [ ] Deterministic: no wall-clock/ambient randomness in observed state.
- [ ] `terminate` exits cleanly; stderr carries logs only.
- [ ] Passes the engine's adapter conformance test suite
      (`tests/e2e/test_adapter_conformance.py`, Milestone 4).