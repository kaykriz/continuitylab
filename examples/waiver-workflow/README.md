# Waiver Workflow Example

> **Complete (v0.2.0-alpha).** The full waiver loop below was verified
> end-to-end on the mock adapter (outputs pasted in each step). Issue #4.

## Purpose

Issue #4 asks for an example covering the **full waiver loop**:

1. **Detect** the regression — `run` reports `REGRESSION` (exit 1).
2. **Record a waiver with a reason** — who approved, when, why, scoped to what,
   expiring when.
3. **Gate passes with the waiver** — a gate requirement with
   `allowed_verdicts: ["pass", "waived"]` accepts the waived run (exit 0).
4. **Report shows the waived status** — the audit trail (waiver id,
   justification, approver) survives into reports and run records.

## What the scaffold contains (verified)

Everything here runs on the **mock adapter** — no Godot required.

| Path | Contents |
|---|---|
| `continuitylab.json` | Project config: `waiver-1.0` (baseline) and `waiver-1.1-regressed` (candidate carrying the injected regression: `restore_power` forgets to unlock the `scan` ability), plus the gate requirement `quest-continuity` (`allowed_verdicts: ["pass", "waived"]`). |
| `contracts/intended-change.json` | The waiver target: `set_compare superset` rule `abilities-superset` on `abilities.unlocked`. `waivers[]` is **empty** — Phase 2 records waivers through the structured API/CLI. |
| `scenarios/quest.json` | Full quest chain (`collect_scrap` ×2, `craft_coil`, `restore_power`) against the regressed candidate. |
| `fixtures/quest-save.bin` + `manifest.json` | The historical fixture with its sha256 manifest; import is hash-verified (write-once museum, ADR 0005). |

Verified scaffold checks (from this directory, venv activated):

```bash
continuitylab validate contract contracts/intended-change.json
# → OK   contracts/intended-change.json (intended-change, 1 rules, 0 waivers)
continuitylab validate scenario scenarios/quest.json
# → OK   scenarios/quest.json (quest, 4 actions)
continuitylab version list
# → waiver-1.0 / waiver-1.1-regressed listed
```

## The walkthrough (target shape)

**Step 0 — import the fixture** (required before any run or gate):

```bash
continuitylab fixture import fixtures/quest-save.bin \
  --id save-001 --version waiver-1.0 --schema 1 --tag quest
```

**Step 1 — detect the regression:**

```bash
continuitylab run --scenario scenarios/quest.json
echo "exit=$?"
```

Expected (verified equivalent on the mock adapter — see
`docs/BEHAVIOUR_CONTRACTS.md` §8.6):

```text
verdict: REGRESSION — verdict=regression; rules=1 violated=1 waived=0; ...
first divergence: step 3 (restore_power) — contract: intended-change/abilities-superset: candidate set missing baseline elements: ['scan']
exit=1
```

**Step 2 — record the waiver with a reason:**

- **Structured path (recommended):** open the dashboard (`continuitylab
  serve`), go to **Contracts**, select `intended-change` and use the
  **Waiver editor**: approver, timestamp, justification, scope (version pairs /
  fixture tags) and optional expiry are validated at the boundary and written
  into the contract's `waivers[]`; the run detail then shows the approval
  record (issue #2). The builder flow is pinned by
  `tests/e2e/test_dashboard.py::test_contract_builder_flow`.
- **File path (CLI/scripting):** add the waiver object to
  `contracts/intended-change.json`'s `waivers[]`:

  ```json
  {
    "waiver_id": "w-scan-delayed",
    "rule_id": "abilities-superset",
    "justification": "v1.1 intentionally moves the scan ability to the v1.2 reward track; players keep it via the backup terminal.",
    "approved_by": "lead@example.dev",
    "date": "2026-12-01",
    "expires": "2027-06-01",
    "scope": {
      "version_pairs": [["waiver-1.0", "waiver-1.1-regressed"]],
      "fixture_tags": ["quest"]
    }
  }
  ```

  This is exactly what `tests/integration/test_gate_waivers.py` pins; the
  structured editor above produces the same record shape with validation.

**Step 3 — gate passes with the waiver:**

```bash
continuitylab gate
echo "exit=$?"
# → [PASS] quest-continuity: waived — ...  /  gate PASSED  /  exit=0
```

(The gate requirement in `continuitylab.json` already allows `["pass",
"waived"]`. Flip it to `["pass"]` to see the waived-blocked outcome, exit 1.)

**Step 4 — report shows the waived status:**

```bash
continuitylab report <run-id>
```

The markdown/HTML/JSON reports render the rule as `waived` with the waiver id
and justification inline; the run record keeps `status: waived`,
`waiver_id` and the full audit details.

## Verified loop (v0.2.0-alpha, mock adapter)

Steps 0–4 were executed end-to-end from this directory; representative
outputs:

```text
$ continuitylab run --scenario scenarios/quest.json ; echo exit=$?
verdict: REGRESSION — verdict=regression; rules=1 violated=1 waived=0; first_divergence=step 3 (contract)
first divergence: step 3 (restore_power) — contract: intended-change/abilities-superset:
  candidate set missing baseline elements: ['scan']
exit=1

# (record waiver via dashboard Waiver editor or the file path above)

$ continuitylab run --scenario scenarios/quest.json ; echo exit=$?
verdict: WAIVED — verdict=waived; rules=1 violated=0 waived=1; first_divergence=step 3 (state_hash)
exit=0

$ continuitylab gate ; echo exit=$?
[PASS] quest-continuity: waived — verdict=waived; rules=1 violated=0 waived=1; ...
gate PASSED
exit=0
```

The generated report renders `# Compatibility report — PASS (WAIVED CHANGES)`
with the waived summary and waiver id inline.

## Optional extension (not required for the example)

Re-run the walkthrough against the real Godot demo project
(`examples/demo-project/`, `outpost-1.0` → `outpost-1.1` carries the same
scan-ability regression class) so the example uses real builds; its
`fixtures/` are hash-verified via manifest.

## Related

- `docs/BEHAVIOUR_CONTRACTS.md` — §4 waiver semantics; §8.6 runnable
  waiver/gate walkthrough on the mock adapter.
- `tests/integration/test_gate_waivers.py` — pinned gate/waiver matrix
  (waived-pass vs waived-blocked, expired/malformed/scope-mismatch waivers).
- `examples/demo-project/` — Godot-based demo carrying the same regression
  class.