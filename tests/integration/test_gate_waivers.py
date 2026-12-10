"""Integration tests for gate behaviour with waived violations (issue #3).

Scope
-----
These tests pin the documented waiver lifecycle end-to-end through the CLI:

* a violation covered by a **valid** waiver produces the ``waived`` run
  verdict (exit 0), and the gate honours ``allowed_verdicts`` — including
  ``"waived"`` — for waived-pass vs waived-blocked outcomes;
* **expired** waivers do not waive, and **malformed** waivers never reach the
  evaluator (the schema boundary rejects them), so neither can ever suppress a
  violation;
* waiver **scope** (version pairs, fixture tags) is enforced;
* gate exit codes: 0 when every requirement is satisfied, 1 when any is not,
  2 for configuration errors (e.g. no requirements).

Waiver recording
----------------
There is currently **no structured waiver API/CLI** — waivers are recorded by
editing the contract file's ``waivers[]`` array (docs/BEHAVIOUR_CONTRACTS.md
§4). The structured waiver API/CLI is Phase-1 work (issue #4's approval
workflow depends on it). These tests therefore pin the *current*
contract-file-recorded behaviour so that later waiver-API work cannot silently
change gate semantics.

No Godot binary is required: every version here uses the in-process mock
adapter, whose ``mock_regressions=true`` candidate silently loses the ``scan``
ability on ``restore_power`` — a violation a ``set_compare superset`` rule on
``abilities.unlocked`` detects deterministically.
"""
import json
from datetime import date, timedelta
from pathlib import Path

import pytest
from click.testing import CliRunner

from continuitylab.cli.main import cli

SCENARIO_DATA = {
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
        {"action_id": "restore_power"},
    ],
    "contracts": ["abilities.json"],
    "check_save_reload": True,
}

RULE_DATA = {
    "kind": "set_compare",
    "rule_id": "abilities-superset",
    "description": "Abilities unlocked in the baseline must never be lost.",
    "set_op": "superset",
    "baseline_path": "abilities.unlocked",
    "candidate_path": "abilities.unlocked",
}


@pytest.fixture()
def runner():
    return CliRunner()


def build_lab(
    runner: CliRunner,
    project_dir: Path,
    *,
    waivers: list[dict] | None = None,
) -> None:
    """Scaffold a mock-adapter lab: clean baseline, regressed candidate
    (``mock_regressions=true`` loses the ``scan`` ability), one fixture tagged
    ``quest``, one scenario and one contract."""
    result = runner.invoke(cli, ["init", str(project_dir), "--project-id", "gate-waiver-test",
                                 "--name", "Gate Waiver Test"])
    assert result.exit_code == 0, result.output
    result = runner.invoke(cli, ["version", "add", "game-1.0", "--game-id", "mock-game",
                                 "--adapter", "mock", "--command", "true",
                                 "--meta", "mock_regressions=false",
                                 "--project", str(project_dir)])
    assert result.exit_code == 0, result.output
    result = runner.invoke(cli, ["version", "add", "game-1.1", "--game-id", "mock-game",
                                 "--adapter", "mock", "--command", "true",
                                 "--meta", "mock_regressions=true",
                                 "--project", str(project_dir)])
    assert result.exit_code == 0, result.output
    save = project_dir.parent / "save.bin"
    save.write_bytes(b"GATE-WAIVER-SAVE")
    result = runner.invoke(cli, ["fixture", "import", str(save), "--id", "save-001",
                                 "--version", "game-1.0", "--schema", "1",
                                 "--tag", "quest", "--project", str(project_dir)])
    assert result.exit_code == 0, result.output
    (project_dir / "scenarios").mkdir(exist_ok=True)
    (project_dir / "contracts").mkdir(exist_ok=True)
    (project_dir / "scenarios" / "reactor-quest.json").write_text(json.dumps(SCENARIO_DATA))
    contract = {
        "schema": "cl-contract/1",
        "contract_id": "abilities",
        "title": "Ability preservation",
        "rules": [RULE_DATA],
        "waivers": waivers if waivers is not None else [],
    }
    (project_dir / "contracts" / "abilities.json").write_text(json.dumps(contract))


def set_gate(project_dir: Path, requirements: list[dict]) -> None:
    config_path = project_dir / "continuitylab.json"
    config = json.loads(config_path.read_text())
    config["gate"] = {"requirements": requirements}
    config_path.write_text(json.dumps(config))


def valid_waiver(**overrides) -> dict:
    waiver = {
        "waiver_id": "w-scan-delayed",
        "rule_id": "abilities-superset",
        "justification": ("v1.1 intentionally moves the scan ability to the v1.2 "
                          "reward track; players keep it via the backup terminal."),
        "approved_by": "qa@example.dev",
        "date": date.today().isoformat(),
        "expires": None,
    }
    waiver.update(overrides)
    return waiver


def run_scenario(runner: CliRunner, project_dir: Path):
    return runner.invoke(cli, ["run",
                               "--scenario", str(project_dir / "scenarios" / "reactor-quest.json"),
                               "--project", str(project_dir)])


def latest_run_record(project_dir: Path) -> dict:
    runs = sorted((project_dir / "data" / "runs").iterdir())
    assert runs, "no run records persisted"
    return json.loads((runs[-1] / "run.json").read_text())


# ---------------------------------------------------------------------------
# (a) valid waiver → waived verdict; gate honours allowed_verdicts
# ---------------------------------------------------------------------------

def test_valid_waiver_produces_waived_verdict(runner, tmp_path):
    project = tmp_path / "proj"
    build_lab(runner, project, waivers=[valid_waiver()])
    result = run_scenario(runner, project)
    assert result.exit_code == 0, result.output
    assert "WAIVED" in result.output

    record = latest_run_record(project)
    assert record["verdict"] == "waived"
    assert "waived=1" in record["summary"]
    contract_result = record["contract_results"][0]
    assert contract_result["contract_id"] == "abilities"
    assert contract_result["overall"] == "waived_only"
    verdict = contract_result["verdicts"][0]
    assert verdict["rule_id"] == "abilities-superset"
    assert verdict["status"] == "waived"
    assert verdict["waiver_id"] == "w-scan-delayed"
    # The audit trail keeps both the violation detail and the waiver reason.
    details = " ".join(verdict["details"])
    assert "candidate set missing baseline elements" in details
    assert "waived by w-scan-delayed" in details


def test_waived_run_report_shows_waiver(runner, tmp_path):
    project = tmp_path / "proj"
    build_lab(runner, project, waivers=[valid_waiver()])
    result = run_scenario(runner, project)
    assert result.exit_code == 0, result.output
    reports = list((project / "data" / "exports").rglob("*.report.md"))
    assert reports, "no markdown report exported"
    text = reports[-1].read_text()
    assert "waived" in text
    assert "w-scan-delayed" in text


def test_gate_passes_waived_when_waived_allowed(runner, tmp_path):
    project = tmp_path / "proj"
    build_lab(runner, project, waivers=[valid_waiver()])
    set_gate(project, [{
        "requirement_id": "quest-continuity",
        "description": "Reactor quest continuity in the candidate build",
        "scenario": "reactor-quest",
        "allowed_verdicts": ["pass", "waived"],
    }])
    result = runner.invoke(cli, ["gate", "--project", str(project)])
    assert result.exit_code == 0, result.output
    assert "PASSED" in result.output
    assert "waived" in result.output

    result = runner.invoke(cli, ["gate", "--project", str(project), "--json"])
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    assert payload["gate_passed"] is True
    assert payload["results"][0]["verdict"] == "waived"
    assert payload["results"][0]["satisfied"] is True


def test_gate_default_allowed_verdicts_include_waived(runner, tmp_path):
    # Omitting allowed_verdicts must default to ["pass", "waived"] (config.py),
    # so a waived run satisfies the requirement.
    project = tmp_path / "proj"
    build_lab(runner, project, waivers=[valid_waiver()])
    set_gate(project, [{
        "requirement_id": "quest-continuity",
        "scenario": "reactor-quest",
    }])
    result = runner.invoke(cli, ["gate", "--project", str(project)])
    assert result.exit_code == 0, result.output
    assert "PASSED" in result.output


def test_gate_blocks_waived_when_not_allowed(runner, tmp_path):
    # waived-blocked: the requirement only allows "pass".
    project = tmp_path / "proj"
    build_lab(runner, project, waivers=[valid_waiver()])
    set_gate(project, [{
        "requirement_id": "quest-continuity",
        "scenario": "reactor-quest",
        "allowed_verdicts": ["pass"],
    }])
    result = runner.invoke(cli, ["gate", "--project", str(project)])
    assert result.exit_code == 1, result.output
    assert "FAILED" in result.output

    result = runner.invoke(cli, ["gate", "--project", str(project), "--json"])
    assert result.exit_code == 1, result.output
    payload = json.loads(result.output)
    assert payload["gate_passed"] is False
    assert payload["results"][0]["verdict"] == "waived"
    assert payload["results"][0]["satisfied"] is False


def test_gate_blocks_unwaived_violation(runner, tmp_path):
    # No waiver at all: the same violation blocks the gate regardless of
    # allowed_verdicts (a regression verdict is never in the allowed set).
    project = tmp_path / "proj"
    build_lab(runner, project, waivers=[])
    set_gate(project, [{
        "requirement_id": "quest-continuity",
        "scenario": "reactor-quest",
        "allowed_verdicts": ["pass", "waived"],
    }])
    run_result = run_scenario(runner, project)
    assert run_result.exit_code == 1, run_result.output
    assert "REGRESSION" in run_result.output
    result = runner.invoke(cli, ["gate", "--project", str(project)])
    assert result.exit_code == 1, result.output
    assert "FAILED" in result.output


def test_gate_aggregates_multiple_requirements(runner, tmp_path):
    # One satisfied (waived allowed) + one unsatisfied (pass only) → gate fails.
    project = tmp_path / "proj"
    build_lab(runner, project, waivers=[valid_waiver()])
    set_gate(project, [
        {"requirement_id": "lenient", "scenario": "reactor-quest",
         "allowed_verdicts": ["pass", "waived"]},
        {"requirement_id": "strict", "scenario": "reactor-quest",
         "allowed_verdicts": ["pass"]},
    ])
    result = runner.invoke(cli, ["gate", "--project", str(project)])
    assert result.exit_code == 1, result.output
    assert "FAILED" in result.output
    result = runner.invoke(cli, ["gate", "--project", str(project), "--json"])
    payload = json.loads(result.output)
    by_id = {r["requirement"]: r for r in payload["results"]}
    assert by_id["lenient"]["satisfied"] is True
    assert by_id["strict"]["satisfied"] is False


def test_gate_without_requirements_is_config_error(runner, tmp_path):
    project = tmp_path / "proj"
    build_lab(runner, project, waivers=[valid_waiver()])
    set_gate(project, [])
    result = runner.invoke(cli, ["gate", "--project", str(project)])
    assert result.exit_code == 2, result.output
    assert "no gate requirements" in result.output.lower()


# ---------------------------------------------------------------------------
# (b) expired / malformed waivers do not waive
# ---------------------------------------------------------------------------

def test_expired_waiver_does_not_waive(runner, tmp_path):
    project = tmp_path / "proj"
    expired = (date.today() - timedelta(days=1)).isoformat()
    build_lab(runner, project, waivers=[valid_waiver(expires=expired)])
    result = run_scenario(runner, project)
    assert result.exit_code == 1, result.output
    assert "REGRESSION" in result.output
    record = latest_run_record(project)
    assert record["verdict"] == "regression"
    verdict = record["contract_results"][0]["verdicts"][0]
    assert verdict["status"] == "violated"
    assert verdict["waiver_id"] is None

    set_gate(project, [{
        "requirement_id": "quest-continuity",
        "scenario": "reactor-quest",
        "allowed_verdicts": ["pass", "waived"],
    }])
    result = runner.invoke(cli, ["gate", "--project", str(project)])
    assert result.exit_code == 1, result.output


def test_waiver_expiring_today_still_applies(runner, tmp_path):
    # Boundary: expiry is compared against the run date; a waiver expiring
    # today has not expired yet (expires_at < run_at is the skip condition).
    project = tmp_path / "proj"
    build_lab(runner, project, waivers=[valid_waiver(expires=date.today().isoformat())])
    result = run_scenario(runner, project)
    assert result.exit_code == 0, result.output
    assert "WAIVED" in result.output


@pytest.mark.parametrize("field", ["date", "expires"])
def test_malformed_waiver_date_rejected_at_schema_boundary(runner, tmp_path, field):
    # Malformed dates never reach the evaluator: the contract file itself is
    # rejected, so a malformed waiver can never suppress a violation.
    project = tmp_path / "proj"
    build_lab(runner, project, waivers=[valid_waiver(**{field: "not-a-date"})])
    contract_path = project / "contracts" / "abilities.json"
    result = runner.invoke(cli, ["validate", "contract", str(contract_path)])
    assert result.exit_code == 2, result.output
    assert "waivers.0" in result.output

    result = run_scenario(runner, project)
    assert result.exit_code == 2, result.output


def test_waiver_for_unknown_rule_rejected(runner, tmp_path):
    project = tmp_path / "proj"
    build_lab(runner, project, waivers=[valid_waiver(rule_id="no-such-rule")])
    result = runner.invoke(cli, ["validate", "contract",
                                 str(project / "contracts" / "abilities.json")])
    assert result.exit_code == 2, result.output
    assert "no-such-rule" in result.output


# ---------------------------------------------------------------------------
# Waiver scope enforcement (recorded → applied only within scope)
# ---------------------------------------------------------------------------

def test_waiver_scope_version_pair_must_match(runner, tmp_path):
    project = tmp_path / "proj"
    build_lab(runner, project, waivers=[valid_waiver(
        scope={"version_pairs": [["game-1.0", "game-9.9"]], "fixture_tags": ["quest"]})])
    result = run_scenario(runner, project)
    assert result.exit_code == 1, result.output
    assert "REGRESSION" in result.output


def test_waiver_scope_fixture_tags_must_match(runner, tmp_path):
    project = tmp_path / "proj"
    build_lab(runner, project, waivers=[valid_waiver(
        scope={"version_pairs": [["game-1.0", "game-1.1"]], "fixture_tags": ["endgame"]})])
    result = run_scenario(runner, project)
    assert result.exit_code == 1, result.output
    assert "REGRESSION" in result.output


def test_waiver_scope_matching_both_dimensions_applies(runner, tmp_path):
    project = tmp_path / "proj"
    build_lab(runner, project, waivers=[valid_waiver(
        scope={"version_pairs": [["game-1.0", "game-1.1"]], "fixture_tags": ["quest"]})])
    result = run_scenario(runner, project)
    assert result.exit_code == 0, result.output
    assert "WAIVED" in result.output