# Behavioural Compatibility Contracts — authoring guide

**Status:** normative for contract authors. Schema: `cl-contract/1`.
Evaluator: `src/continuitylab/contracts/` (closed set of rule kinds, ADR-0003).

Contracts are how ContinuityLab distinguishes **intended behaviour changes**
from **unintended regressions**. They are declarative JSON — they never contain
executable code, and the evaluator is a closed first-party implementation.

---

## 1. Model

A contract file declares:

- a set of **rules**, each asserting one compatibility property over a pair of
  canonicalised observation documents (baseline vs candidate);
- optional **waivers**, each explicitly approving one rule's violation as an
  intended change, with justification, approver, date, optional expiry and
  optional scope.

Evaluation happens at two points in a run:

1. **Per step** — after every action, to attribute the *first meaningful
   divergence* to a rule (steps with execution errors are skipped).
2. **At the end** — against the final observations of both versions.

Per-rule statuses: `pass`, `violated`, `waived`, `not_applicable` (vacuous).
Per-contract overall: `pass`, `pass_with_warnings`, `waived_only`, `violations`.
Run verdicts combine contract results with execution outcomes (see
`docs/ADAPTER_PROTOCOL.md` §3.7 and the CLI exit codes).

## 2. File schema

```json
{
  "schema": "cl-contract/1",
  "contract_id": "quest-continuity",
  "title": "Quest progression must survive the 1.1 update",
  "description": "Optional long-form description.",
  "rules": [ ... ],
  "waivers": [ ... ]
}
```

- `schema`: must be `cl-contract/1`.
- `contract_id`: unique, `[A-Za-z0-9][A-Za-z0-9._-]{0,63}`.
- `rules`: 1..N rules; `rule_id` unique within the file.
- `waivers`: 0..N; each must reference an existing `rule_id`.

Unknown fields are rejected (strict).

### 2.1 Common rule fields

| Field | Type | Notes |
|---|---|---|
| `rule_id` | string | Unique within the contract. |
| `kind` | string | One of the four rule kinds below. |
| `severity` | `regression \| warning \| info` | Default `regression`. Only `regression` violations fail the gate. |
| `description` | string | Human-readable. |
| `rationale` | string | Why this property matters (shown in reports). |

### 2.2 Paths

Paths are dotted (`quests.q_reactor.status`). Wildcard `*` matches one list
element or dict key; its use is rule-kind specific (below). Paths resolve
against **canonicalised** observations: dict keys sorted, finite floats rounded
to 9 decimals, declared set paths sorted (see the game profile's `set_paths`).

## 3. Rule kinds

### 3.1 `pattern_preservation` — structural invariants

> "Whatever shape the baseline exhibits, the candidate must exhibit the same
> shape with the same bindings."

```json
{
  "kind": "pattern_preservation",
  "rule_id": "completed-stays-completed",
  "when": {"quests": {"$qid": {"status": "completed"}}},
  "then": {"quests": {"$qid": {"status": "completed"}}}
}
```

- `when` is matched against the **baseline**; every match produces a *binding*
  (e.g. `{"qid": "q_reactor"}`).
- `then` is matched against the **candidate** with those bindings fixed.
- If `when` matches nothing → `not_applicable` (vacuously satisfied).
- If any binding fails `then` → `violated`, with the failing binding recorded.

Pattern syntax:

- `"$name"` as a dict **key** captures that key's value into binding `name`.
- `"$name"` as a dict **value** asserts the value equals a previously captured
  binding (conjunction semantics: all parts of one pattern object must match
  together; bindings accumulate across sibling keys and list elements).
- `"$any"` matches any single value (key or value position).
- Literal keys/values match exactly.
- Lists: a pattern list matches element-wise — same length, same order (a
  one-element pattern does **not** broadcast across a longer list; bindings
  accumulate across elements).
- Key-capture keys must not be mixed with literal/`$any` keys in the same
  object (validated at load time).

Typical uses: "completed quests stay completed", "unlocked abilities keep
their flags", "region accessibility implies discoverability".

### 3.2 `value_compare` — point comparisons

Two forms (mutually exclusive, validated):

**Cross form** — compare baseline vs candidate at concrete paths:

```json
{"kind": "value_compare", "rule_id": "energy-cap-stable",
 "op": "eq", "baseline_path": "energy.max", "candidate_path": "energy.max"}
```

**Literal form** — compare one side against a literal:

```json
{"kind": "value_compare", "rule_id": "no-negative-energy",
 "op": "gte", "side": "candidate", "path": "energy.current", "value": 0}
```

Ops: `eq`, `ne`, `lt`, `lte`, `gt`, `gte` (numeric, both sides), `exists`,
`missing` (literal form only). Paths must be concrete (no `*`) — use
`numeric_delta` for per-item wildcard checks.

### 3.3 `set_compare` — unordered list properties

```json
{"kind": "set_compare", "rule_id": "abilities-never-lost",
 "set_op": "superset",
 "baseline_path": "abilities.unlocked",
 "candidate_path": "abilities.unlocked"}
```

`set_op`: `superset` (candidate ⊇ baseline), `subset` (candidate ⊆ baseline),
`equal`, `disjoint`. Both paths concrete; values must be lists. Elements are
compared as canonicalised JSON (order-insensitive).

Typical uses: "unlocked abilities are never lost", "known recipes never
disappear", "reachable regions never become unreachable".

### 3.4 `numeric_delta` — bounded numeric drift

```json
{"kind": "numeric_delta", "rule_id": "item-counts-stable",
 "baseline_path": "inventory.items.*.count",
 "candidate_path": "inventory.items.*.count",
 "tolerance": 0,
 "exclude_skeletons": ["inventory.items.quest_item.count"]}
```

- Concrete paths: `|candidate − baseline| ≤ tolerance` (default 0).
- Wildcard paths: matches are **paired by concrete path** (same skeleton), so
  `inventory.items.*.count` checks every item quantity individually. A
  baseline match with no candidate counterpart → violated (item lost).
- `exclude_skeletons`: path patterns (concrete or wildcard) excluded from the
  check — e.g. quantities the update intentionally rebalances.
- Non-numeric values at matched paths → violated.

## 4. Waivers — intended changes, explicitly approved

```json
{
  "waivers": [{
    "waiver_id": "w-scan-delayed",
    "rule_id": "abilities-never-lost",
    "justification": "v1.1 intentionally moves the scan ability to the v1.2 reward track; players keep it via the backup terminal.",
    "approved_by": "lead@outpost.dev",
    "date": "2026-12-01",
    "expires": "2027-06-01",
    "scope": {
      "version_pairs": [["game-1.0", "game-1.1"]],
      "fixture_tags": ["quest"]
    }
  }]
}
```

- A waiver applies only to violations of its `rule_id`.
- `justification` (≥ 10 chars), `approved_by` and `date` are mandatory —
  waivers are audit artefacts, shown in every report.
- `expires`: ISO date; expired waivers are ignored (the violation resurfaces).
  The expiry date is **inclusive**: a waiver is valid *through* its `expires`
  date and ignored from the following day (implementation:
  `contracts/evaluation.py` compares `today > expires`).
- `scope.version_pairs`: restrict to specific (baseline, candidate) pairs.
- `scope.fixture_tags`: fixture must carry at least one listed tag.
- Waived violations produce status `waived` and contract overall `waived_only`;
  the run verdict becomes `waived` (exit code 0) — the change is *known and
  approved*, not silently ignored.

## 5. Evaluation context

Rules are evaluated with:

- `baseline_version_id` / `candidate_version_id` (waiver scope matching),
- fixture tags (waiver scope matching),
- run date (waiver expiry).

## 6. Authoring guidance

1. **Declare invariants, not implementation.** "Abilities are never lost"
   survives refactors; "ability X is at list index 2" does not.
2. **Prefer `set_compare` over order-sensitive checks** for collections;
   declare set paths in the game profile so canonicalisation sorts them.
3. **Use `severity: warning`** for properties you want reported but not
   gate-failing (e.g. cosmetic ordering).
4. **One property per rule.** Reports attribute violations per rule; compound
   rules hide which property broke.
5. **Waive deliberately.** A waiver is a public statement that a behaviour
   change is intended. Never waive to make CI green without recording why.
6. **Test contracts against the mock game** (`continuitylab validate contract`
   plus a mock run) before trusting them on real versions.
7. **Keep observations small.** Contracts reason over observation documents;
   volatile or huge observations cause noise and hit the 16 MiB protocol cap.

## 7. Worked example (Echoes of Outpost 7)

```json
{
  "schema": "cl-contract/1",
  "contract_id": "outpost-continuity",
  "title": "Outpost 7 progression continuity",
  "rules": [
    {"kind": "pattern_preservation", "rule_id": "completed-stays-completed",
     "severity": "regression",
     "when": {"quests": {"$qid": {"status": "completed"}}},
     "then": {"quests": {"$qid": {"status": "completed"}}}},
    {"kind": "set_compare", "rule_id": "abilities-never-lost",
     "set_op": "superset",
     "baseline_path": "abilities.unlocked", "candidate_path": "abilities.unlocked"},
    {"kind": "set_compare", "rule_id": "regions-never-lost",
     "set_op": "superset",
     "baseline_path": "world.accessible_regions", "candidate_path": "world.accessible_regions"},
    {"kind": "numeric_delta", "rule_id": "item-counts-stable",
     "baseline_path": "inventory.items.*.count",
     "candidate_path": "inventory.items.*.count", "tolerance": 0},
    {"kind": "value_compare", "rule_id": "energy-cap-stable",
     "op": "eq", "baseline_path": "energy.max", "candidate_path": "energy.max"}
  ],
  "waivers": []
}
```

For **runnable, verified** examples of every rule kind — including passing and
failing runs with real command output — see §8.

## 8. Runnable worked examples — all four rule kinds

Every example in this section was executed and verified against the **mock
adapter** (no Godot, no network): the commands below are copy-paste runnable
from a ContinuityLab checkout, and the outputs shown are real (run ids and
timestamps vary per machine). Wheel-installed users: replace
`$CL="$PWD/.venv/bin/continuitylab"` with `CL=continuitylab` (venv activated).

The mock adapter models a tiny quest game. Registering a version with
`--meta mock_regressions=true` injects one deliberate regression: `restore_power`
completes the reactor quest but **forgets to unlock the `scan` ability** — the
same regression class as the demo game's v1.1. That single difference drives
every failing example below.

### 8.1 Harness: a lab project with clean and regressed candidates

```bash
# From the repository root of a ContinuityLab checkout:
CL="$PWD/.venv/bin/continuitylab"
LAB="${TMPDIR:-/tmp}/cl-worked-examples/lab"     # any writable location
SAVE="${TMPDIR:-/tmp}/cl-worked-examples/save.bin"

$CL init "$LAB" --project-id worked-examples --name "Worked Examples Lab"

# Baseline + two candidates: one clean, one carrying the injected regression.
$CL version add mock-1.0           --project "$LAB" --game-id mock-game \
  --adapter mock --command true --meta mock_regressions=false
$CL version add mock-1.1-clean     --project "$LAB" --game-id mock-game \
  --adapter mock --command true --meta mock_regressions=false
$CL version add mock-1.1-regressed --project "$LAB" --game-id mock-game \
  --adapter mock --command true --meta mock_regressions=true

# A save fixture for the museum (any file works with the mock adapter).
mkdir -p "$(dirname "$SAVE")" && printf 'WORKED-EXAMPLE-SAVE' > "$SAVE"
$CL fixture import "$SAVE" --project "$LAB" --id save-001 \
  --version mock-1.0 --schema 1 --tag quest
```

Verified output (abridged):

```text
initialised project 'worked-examples' at /tmp/cl-worked-examples/lab
registered version 'mock-1.0'
registered version 'mock-1.1-clean'
registered version 'mock-1.1-regressed'
imported fixture 'save-001' sha256=c868e4821d085f73… (19 bytes)
```

Three scenarios drive the examples (write them into `$LAB/scenarios/`):

- `full-clean.json` — full quest chain (`collect_scrap` ×2, `craft_coil`,
  `restore_power`) against `mock-1.1-clean`.
- `full-regressed.json` — the same chain against `mock-1.1-regressed`.
- `short-clean.json` — the chain **without** `restore_power`, against
  `mock-1.1-clean`.

```json
{
  "schema": "cl-scenario/1",
  "scenario_id": "full-clean",
  "title": "Full quest chain against a clean candidate",
  "fixture_id": "save-001",
  "baseline_version_id": "mock-1.0",
  "candidate_version_id": "mock-1.1-clean",
  "actions": [
    {"action_id": "collect_scrap"},
    {"action_id": "collect_scrap"},
    {"action_id": "craft_coil", "params": {"amount": 1}},
    {"action_id": "restore_power"}
  ],
  "contracts": ["set-compare.json"],
  "check_save_reload": true
}
```

(`full-regressed.json` is identical except `scenario_id: "full-regressed"` and
`candidate_version_id: "mock-1.1-regressed"`; `short-clean.json` drops the
`restore_power` action and sets `check_save_reload: false`.)

The final observations both versions converge on (clean candidate) look like
this — the fragments the rules below check:

```json
{
  "quests": {"q_reactor": {"status": "completed", "stage": 3},
             "q_comms": {"status": "locked"}},
  "abilities": {"unlocked": ["override", "scan"]},
  "inventory": {"items": {"scrap": {"count": 6}, "coil": {"count": 0}}}
}
```

The regressed candidate is identical **except** `"unlocked": ["override"]` —
the `scan` ability is silently lost.

### 8.2 `pattern_preservation` — structural invariants

**Contract** (`$LAB/contracts/pattern-preservation.json`). Two rules: the
classic quest rule from §3.1 (key capture), plus a list-preservation rule that
captures the whole baseline ability list as a value binding:

```json
{
  "schema": "cl-contract/1",
  "contract_id": "pattern-preservation-demo",
  "title": "Structural invariants survive the update",
  "rules": [
    {
      "kind": "pattern_preservation",
      "rule_id": "completed-stays-completed",
      "description": "A quest completed in the baseline stays completed in the candidate.",
      "when": {"quests": {"$qid": {"status": "completed"}}},
      "then": {"quests": {"$qid": {"status": "completed"}}}
    },
    {
      "kind": "pattern_preservation",
      "rule_id": "ability-list-preserved",
      "description": "The exact unlocked-ability list the baseline exhibits must be preserved.",
      "when": {"abilities": {"unlocked": "$snapshot"}},
      "then": {"abilities": {"unlocked": "$snapshot"}}
    }
  ],
  "waivers": []
}
```

**Observation shape checked:** `quests.<qid>.status` (key capture binds each
completed quest id) and `abilities.unlocked` (value capture binds the list).

**Validate and run — passing example** (clean candidate):

```bash
$CL validate contract "$LAB/contracts/pattern-preservation.json"
$CL run --project "$LAB" --scenario "$LAB/scenarios/full-clean.json" \
  --contract "$LAB/contracts/pattern-preservation.json"
```

```text
OK   /tmp/cl-worked-examples/lab/contracts/pattern-preservation.json (pattern-preservation-demo, 2 rules, 0 waivers)

verdict: PASS — verdict=pass; rules=2 violated=0 waived=0
run id: run-7b32300cdff0
```

Both rules pass: `q_reactor` is completed on both sides (binding preserved),
and the candidate's ability list equals the captured baseline list.

**Failing example** (regressed candidate — the `scan` ability is lost):

```bash
$CL run --project "$LAB" --scenario "$LAB/scenarios/full-regressed.json" \
  --contract "$LAB/contracts/pattern-preservation.json"
echo "exit=$?"
```

```text
verdict: REGRESSION — verdict=regression; rules=2 violated=1 waived=0; first_divergence=step 3 (contract)
first divergence: step 3 (restore_power) — contract: pattern-preservation-demo/ability-list-preserved: abilities: abilities.unlocked: abilities.unlocked: capture $snapshot inconsistent: bound=['override', 'scan'] vs ['override']
exit=1
```

The failing binding is recorded (`ability-list-preserved`, bound
`['override', 'scan']` vs candidate `['override']`). Note that
`completed-stays-completed` still passes — the mock regression never un-completes
a quest; only the list-preservation rule observes the difference.

### 8.3 `value_compare` — point comparisons

**Contract** (`$LAB/contracts/value-compare.json`). Literal form: an absolute
property of the candidate's final state:

```json
{
  "schema": "cl-contract/1",
  "contract_id": "value-compare-demo",
  "title": "Point comparisons",
  "rules": [
    {
      "kind": "value_compare",
      "rule_id": "reactor-quest-completed",
      "description": "After the quest scenario the candidate must have completed q_reactor.",
      "op": "eq",
      "side": "candidate",
      "path": "quests.q_reactor.status",
      "value": "completed"
    }
  ],
  "waivers": []
}
```

The cross form compares the two versions at concrete paths instead, e.g.
`{"op": "eq", "baseline_path": "energy.max", "candidate_path": "energy.max"}`
— on the mock adapter both versions keep `energy.max` at 100, so a cross-form
rule passes on every run (a stable-invariant demo). The literal form below can
actually fail, which is what the examples show.

**Observation shape checked:** `quests.q_reactor.status` on the candidate side
(`"active"` mid-run, `"completed"` after `restore_power`).

**Passing example** (full chain — the quest completes):

```bash
$CL run --project "$LAB" --scenario "$LAB/scenarios/full-clean.json" \
  --contract "$LAB/contracts/value-compare.json"
echo "exit=$?"
```

```text
verdict: PASS — verdict=pass; rules=1 violated=0 waived=0; first_divergence=step 0 (contract)
first divergence: step 0 (collect_scrap) — contract: value-compare-demo/reactor-quest-completed: values differ: 'active' vs 'completed'
exit=0
```

Why does a **passing** run show a first divergence? Contracts are evaluated
after *every* step (§1) to attribute where a rule first fires. This
absolute-state rule fires mid-run — at step 0 the quest is still `"active"` —
but the **verdict** is computed from the final evaluation, where the quest is
`"completed"`. The attribution line is evidence, not the verdict.

**Failing example** (scenario stops before `restore_power`):

```bash
$CL run --project "$LAB" --scenario "$LAB/scenarios/short-clean.json" \
  --contract "$LAB/contracts/value-compare.json"
echo "exit=$?"
```

```text
verdict: REGRESSION — verdict=regression; rules=1 violated=1 waived=0; first_divergence=step 0 (contract)
first divergence: step 0 (collect_scrap) — contract: value-compare-demo/reactor-quest-completed: values differ: 'active' vs 'completed'
exit=1
```

The rule fires because the scenario never reaches the invariant — a reminder
that contracts judge the observations a scenario actually produces.

### 8.4 `set_compare` — unordered list properties

**Contract** (`$LAB/contracts/set-compare.json`) — the canonical
"abilities are never lost" rule:

```json
{
  "schema": "cl-contract/1",
  "contract_id": "set-compare-demo",
  "title": "Unordered list properties",
  "rules": [
    {
      "kind": "set_compare",
      "rule_id": "abilities-never-lost",
      "description": "Abilities unlocked in the baseline must never be lost in the candidate.",
      "set_op": "superset",
      "baseline_path": "abilities.unlocked",
      "candidate_path": "abilities.unlocked"
    }
  ],
  "waivers": []
}
```

**Observation shape checked:** `abilities.unlocked` — list values compared as
unordered sets (the mock profile declares this path a `set_path`, so
canonicalisation sorts it; element order never matters).

**Passing example** (clean candidate — both sides unlock `override` + `scan`):

```bash
$CL run --project "$LAB" --scenario "$LAB/scenarios/full-clean.json" \
  --contract "$LAB/contracts/set-compare.json"
echo "exit=$?"
```

```text
verdict: PASS — verdict=pass; rules=1 violated=0 waived=0
exit=0
```

**Failing example** (regressed candidate — `scan` missing from the candidate
set):

```bash
$CL run --project "$LAB" --scenario "$LAB/scenarios/full-regressed.json" \
  --contract "$LAB/contracts/set-compare.json"
echo "exit=$?"
```

```text
verdict: REGRESSION — verdict=regression; rules=1 violated=1 waived=0; first_divergence=step 3 (contract)
first divergence: step 3 (restore_power) — contract: set-compare-demo/abilities-never-lost: candidate set missing baseline elements: ['scan']
exit=1
```

This is exactly the regression class the demo game's v1.1 carries
(`examples/demo-project/README.md`).

### 8.5 `numeric_delta` — bounded numeric drift

**Contract** (`$LAB/contracts/numeric-delta.json`) — wildcard paths pair
matches by concrete path, so every item quantity is checked individually:

```json
{
  "schema": "cl-contract/1",
  "contract_id": "numeric-delta-demo",
  "title": "Bounded numeric drift",
  "rules": [
    {
      "kind": "numeric_delta",
      "rule_id": "item-counts-stable",
      "description": "Every inventory item's count must not drift beyond tolerance.",
      "baseline_path": "inventory.items.*.count",
      "candidate_path": "inventory.items.*.count",
      "tolerance": 0
    }
  ],
  "waivers": []
}
```

**Observation shape checked:** `inventory.items.<item>.count` — paired by
concrete path (`inventory.items.scrap.count` vs itself, etc.). The mock
regression does not touch inventory, so counts are stable on both sides.

**Passing example:**

```bash
$CL run --project "$LAB" --scenario "$LAB/scenarios/full-clean.json" \
  --contract "$LAB/contracts/numeric-delta.json"
echo "exit=$?"
```

```text
verdict: PASS — verdict=pass; rules=1 violated=0 waived=0
exit=0
```

**Failing example — the type guard.** The mock adapter injects no numeric
drift, so the reproducible failure mode here is the evaluator's documented
guard (§3.4: *"Non-numeric values at matched paths → violated"*): point
`numeric_delta` at string data and it violates loudly instead of passing
silently. A common authoring mistake is reaching for `numeric_delta` on an
ability list that belongs to `set_compare`:

```json
{
  "schema": "cl-contract/1",
  "contract_id": "numeric-delta-type-guard",
  "title": "numeric_delta pointed at non-numeric data (authoring mistake demo)",
  "rules": [
    {
      "kind": "numeric_delta",
      "rule_id": "ability-counts-stable",
      "description": "Wrong kind for a list of strings: the evaluator's type guard must violate, not pass.",
      "baseline_path": "abilities.unlocked.*",
      "candidate_path": "abilities.unlocked.*",
      "tolerance": 0
    }
  ],
  "waivers": []
}
```

```bash
$CL run --project "$LAB" --scenario "$LAB/scenarios/full-clean.json" \
  --contract "$LAB/contracts/numeric-delta-type-guard.json"
echo "exit=$?"
```

```text
verdict: REGRESSION — verdict=regression; rules=1 violated=1 waived=0; first_divergence=step 2 (contract)
first divergence: step 2 (craft_coil) — contract: numeric-delta-type-guard/ability-counts-stable: baseline value at abilities.unlocked.0 is not numeric: 'override'
exit=1
```

(The rule is vacuously `not_applicable` while the list is empty — steps 0–1 —
and fires as soon as `craft_coil` unlocks the first ability.)

### 8.6 Waivers end-to-end: waived run, gate outcomes

The §4 waiver mechanism, exercised end-to-end. **Contract**
(`$LAB/contracts/waiver-demo.json`) — the same `abilities-never-lost` rule,
plus a waiver approving the intended change, scoped to this version pair and
fixture tag:

```json
{
  "schema": "cl-contract/1",
  "contract_id": "waiver-demo",
  "title": "An intended change, explicitly approved",
  "rules": [
    {
      "kind": "set_compare",
      "rule_id": "abilities-never-lost",
      "description": "Abilities unlocked in the baseline must never be lost in the candidate.",
      "set_op": "superset",
      "baseline_path": "abilities.unlocked",
      "candidate_path": "abilities.unlocked"
    }
  ],
  "waivers": [
    {
      "waiver_id": "w-scan-delayed",
      "rule_id": "abilities-never-lost",
      "justification": "v1.1 intentionally moves the scan ability to the v1.2 reward track; players keep it via the backup terminal.",
      "approved_by": "lead@example.dev",
      "date": "2026-12-01",
      "expires": "2027-06-01",
      "scope": {
        "version_pairs": [["mock-1.0", "mock-1.1-regressed"]],
        "fixture_tags": ["quest"]
      }
    }
  ]
}
```

**Scenario** (`$LAB/scenarios/waiver-quest.json`): like `full-regressed.json`
but `"scenario_id": "waiver-quest"` and `"contracts": ["waiver-demo.json"]`.

**The waived run** — the violation is still detected, then waived:

```bash
$CL run --project "$LAB" --scenario "$LAB/scenarios/waiver-quest.json"
echo "exit=$?"
```

```text
verdict: WAIVED — verdict=waived; rules=1 violated=0 waived=1; first_divergence=step 3 (state_hash)
first divergence: step 3 (restore_power) — state_hash: canonical state hashes differ after action
exit=0
```

The run record and reports keep the full audit trail (`--json` excerpt):

```text
contract: waiver-demo overall: waived_only
rule: abilities-never-lost status: waived waiver_id: w-scan-delayed
details: ["candidate set missing baseline elements: ['scan']",
          "waived by w-scan-delayed: v1.1 intentionally moves the scan ability to the v1.2 reward track; players keep it via the backup terminal. (approved by lead@example.dev on 2026-12-01)"]
```

and the markdown report renders `**waived** — waived by \`w-scan-delayed\``
with the justification inline.

**Gate outcomes.** Declare requirements in `$LAB/continuitylab.json` under
`"gate"` (here via a one-liner; any editor works):

```bash
.venv/bin/python - "$LAB/continuitylab.json" <<'EOF'
import json, sys
p = sys.argv[1]
cfg = json.load(open(p))
cfg["gate"] = {"requirements": [
    {"requirement_id": "quest-continuity",
     "description": "Reactor quest continuity in the candidate build",
     "scenario": "waiver-quest",
     "allowed_verdicts": ["pass", "waived"]}
]}
json.dump(cfg, open(p, "w"), indent=2)
EOF

$CL gate --project "$LAB"; echo "exit=$?"
```

```text
[PASS] quest-continuity: waived — verdict=waived; rules=1 violated=0 waived=1; first_divergence=step 3 (state_hash)
gate PASSED
exit=0
```

A waived violation **blocks** when the requirement does not allow it — set
`"allowed_verdicts": ["pass"]` and re-run:

```text
[FAIL] quest-continuity: waived — verdict=waived; rules=1 violated=0 waived=1; ...
gate FAILED
exit=1
```

And an **unwaived** violation always blocks (point the requirement at
`full-regressed`, whose scenario references the waiver-free `set-compare.json`):

```text
[FAIL] quest-continuity-unwaived: regression — verdict=regression; rules=1 violated=1 waived=0; ...
gate FAILED
exit=1
```

With no requirements configured at all, the gate is a configuration error:

```text
error: no gate requirements configured in continuitylab.json
exit=2
```

**Requirement fields.** Each gate requirement accepts:

| Field | Default | Meaning |
|---|---|---|
| `requirement_id` | — | Stable identifier used in gate output and reports. |
| `description` | — | Human-readable purpose of the requirement. |
| `scenario` | — | Scenario id (relative to the project) the requirement runs. |
| `allowed_verdicts` | `["pass", "waived"]` | Run verdicts that satisfy the requirement. |
| `require_no_regressions` | `true` | When `true`, any `regression` verdict blocks the requirement **regardless of `allowed_verdicts`**; when `false`, the gate defers entirely to `allowed_verdicts` (a regression verdict satisfies the requirement only if `"regression"` is explicitly listed). |

`require_no_regressions` exists so a project can state the invariant
"regressions are never acceptable here" independently of which verdicts the
requirement tolerates; the default keeps the conservative behaviour. Both
directions are pinned by `tests/unit/test_gate_semantics.py`.

**Waivers that do not waive.** Verified behaviours (each also covered by
`tests/integration/test_gate_waivers.py`):

| Waiver condition | Effect |
|---|---|
| `expires` in the past | Ignored — the violation resurfaces (`verdict: REGRESSION`, exit 1). |
| Malformed `date`/`expires` (not ISO) | Rejected at the schema boundary — `validate contract` and `run` both exit 2; a malformed waiver can never apply. |
| `scope.version_pairs` not matching the run | Ignored — `verdict: REGRESSION`, exit 1. |
| `scope.fixture_tags` disjoint from the fixture's tags | Ignored — `verdict: REGRESSION`, exit 1. |
| `rule_id` not present in the contract | Rejected at load — `waiver … references unknown rule_id …`, exit 2. |

### 8.7 Reproduction notes

- Run ids, timestamps and sha prefixes vary per machine; verdicts, exit codes
  and detail strings are deterministic for a given mock version pair.
- Re-running the harness from scratch: delete `$LAB` and `$SAVE`, then repeat
  §8.1. `continuitylab demo` (§8 of the README quick start) is the
  one-command version of the same story.
- The gate/waiver matrix in §8.6 is pinned by integration tests:
  `tests/integration/test_gate_waivers.py` (no Godot required).