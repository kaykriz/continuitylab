"""Phase 2 CLI integration tests (track-engine2).

Pins the CLI surface and exit-code contract agreed with the dashboard/docs
tracks:

* ``determinism``: 0 deterministic / 1 unstable / 2 usage / 3 execution;
* ``matrix``: aggregate 0 (all pass/waived) / 1 (any regression, takes
  precedence) / 4 (any inconclusive or non-deterministic substrate) /
  2 usage;
* ``checkpoint``: 0 captured / 2 usage / 3 execution, honest provenance;
* ``report --html``: writes a fully self-contained single-file HTML report;
* ``run --checkpoint-on-pass``: captures on pass/waived, failure never
  changes the run's exit code;
* ``gate``: ``require_no_regressions`` both ways (the correctness fix).

No Godot binary required: mock-adapter versions only.
"""
from __future__ import annotations

import json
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
    candidate_metas: tuple = ("mock_regressions=true",),
    checkpoints: dict | None = None,
) -> None:
    result = runner.invoke(cli, ["init", str(project_dir), "--project-id", "cli-p2",
                                 "--name", "CLI Phase 2"])
    assert result.exit_code == 0, result.output
    for vid, metas in (
        ("game-1.0", ("mock_regressions=false",)),
        ("game-1.1", candidate_metas),
        ("game-flaky", ("mock_regressions=false", "mock_nondeterminism=true")),
    ):
        cmd = ["version", "add", vid, "--game-id", "mock-game",
               "--adapter", "mock", "--command", "true"]
        for meta in metas:
            cmd += ["--meta", meta]
        cmd += ["--project", str(project_dir)]
        result = runner.invoke(cli, cmd)
        assert result.exit_code == 0, result.output
    save = project_dir.parent / "save.bin"
    save.write_bytes(b"CLI-P2-SAVE")
    result = runner.invoke(cli, ["fixture", "import", str(save), "--id", "save-001",
                                 "--version", "game-1.0", "--schema", "1",
                                 "--tag", "quest", "--project", str(project_dir)])
    assert result.exit_code == 0, result.output
    (project_dir / "scenarios").mkdir(exist_ok=True)
    (project_dir / "contracts").mkdir(exist_ok=True)
    (project_dir / "scenarios" / "reactor-quest.json").write_text(json.dumps(SCENARIO_DATA))
    (project_dir / "contracts" / "abilities.json").write_text(json.dumps({
        "schema": "cl-contract/1",
        "contract_id": "abilities",
        "title": "Ability preservation",
        "rules": [RULE_DATA],
        "waivers": [],
    }))
    if checkpoints is not None:
        config_path = project_dir / "continuitylab.json"
        config = json.loads(config_path.read_text())
        config["checkpoints"] = checkpoints
        config_path.write_text(json.dumps(config))


def set_gate(project_dir: Path, requirements: list[dict]) -> None:
    config_path = project_dir / "continuitylab.json"
    config = json.loads(config_path.read_text())
    config["gate"] = {"requirements": requirements}
    config_path.write_text(json.dumps(config))


# ---------------------------------------------------------------------------
# determinism command
# ---------------------------------------------------------------------------


def test_determinism_cli_exit_codes(runner, tmp_path):
    project_dir = tmp_path / "proj"
    build_lab(runner, project_dir)
    result = runner.invoke(cli, ["determinism", "--project", str(project_dir),
                                 "--version", "game-1.0", "--fixture", "save-001",
                                 "--repeats", "3"])
    assert result.exit_code == 0, result.output
    assert "deterministic" in result.output

    result = runner.invoke(cli, ["determinism", "--project", str(project_dir),
                                 "--version", "game-flaky", "--fixture", "save-001",
                                 "--repeats", "3"])
    assert result.exit_code == 1, result.output
    assert "unstable" in result.output
    assert "mock_tick" in result.output

    # usage errors -> 2
    result = runner.invoke(cli, ["determinism", "--project", str(project_dir),
                                 "--version", "nope", "--fixture", "save-001"])
    assert result.exit_code == 2
    result = runner.invoke(cli, ["determinism", "--project", str(project_dir),
                                 "--version", "game-1.0", "--fixture", "nope"])
    assert result.exit_code == 2

    # --json emits the contract shape
    result = runner.invoke(cli, ["determinism", "--project", str(project_dir),
                                 "--version", "game-1.0", "--fixture", "save-001",
                                 "--repeats", "2", "--json"])
    assert result.exit_code == 0, result.output
    data = json.loads(result.output)
    assert data["deterministic"] is True
    assert data["repeats"] == 2
    assert data["verdict"] == "deterministic"


def test_determinism_cli_with_scenario(runner, tmp_path):
    project_dir = tmp_path / "proj"
    build_lab(runner, project_dir)
    result = runner.invoke(cli, [
        "determinism", "--project", str(project_dir),
        "--version", "game-1.0", "--fixture", "save-001",
        "--scenario", str(project_dir / "scenarios" / "reactor-quest.json"),
        "--repeats", "2",
    ])
    assert result.exit_code == 0, result.output


# ---------------------------------------------------------------------------
# matrix command
# ---------------------------------------------------------------------------


def test_matrix_cli_regression_exit_1(runner, tmp_path):
    project_dir = tmp_path / "proj"
    build_lab(runner, project_dir)  # game-1.1 regresses
    result = runner.invoke(cli, [
        "matrix", "--project", str(project_dir),
        "--scenario", str(project_dir / "scenarios" / "reactor-quest.json"),
        "--baseline", "game-1.0", "--candidate", "game-1.1",
        "--fixtures", "save-001",
    ])
    assert result.exit_code == 1, result.output  # regression takes precedence
    assert "regressed: 1" in result.output


def test_matrix_cli_all_pass_exit_0(runner, tmp_path):
    project_dir = tmp_path / "proj"
    build_lab(runner, project_dir, candidate_metas=("mock_regressions=false",))
    result = runner.invoke(cli, [
        "matrix", "--project", str(project_dir),
        "--scenario", str(project_dir / "scenarios" / "reactor-quest.json"),
        "--baseline", "game-1.0", "--candidate", "game-1.1",
        "--all-fixtures", "--json",
    ])
    assert result.exit_code == 0, result.output
    record = json.loads(result.output)
    assert record["deterministic_substrate"] is True
    assert record["summary"]["passed"] == 1
    assert record["summary"]["regressed"] == 0


def test_matrix_cli_unstable_substrate_exit_4(runner, tmp_path):
    project_dir = tmp_path / "proj"
    build_lab(runner, project_dir, candidate_metas=("mock_regressions=false",))
    result = runner.invoke(cli, [
        "matrix", "--project", str(project_dir),
        "--scenario", str(project_dir / "scenarios" / "reactor-quest.json"),
        "--baseline", "game-1.0", "--candidate", "game-flaky",
        "--fixtures", "save-001",
    ])
    assert result.exit_code == 4, result.output
    assert "substrate deterministic: False" in result.output


def test_matrix_cli_usage_errors(runner, tmp_path):
    project_dir = tmp_path / "proj"
    build_lab(runner, project_dir)
    scenario = str(project_dir / "scenarios" / "reactor-quest.json")
    # no fixture selection -> 2
    result = runner.invoke(cli, ["matrix", "--project", str(project_dir),
                                 "--scenario", scenario,
                                 "--baseline", "game-1.0", "--candidate", "game-1.1"])
    assert result.exit_code == 2
    # unknown version -> 2
    result = runner.invoke(cli, ["matrix", "--project", str(project_dir),
                                 "--scenario", scenario,
                                 "--baseline", "nope", "--candidate", "game-1.1",
                                 "--fixtures", "save-001"])
    assert result.exit_code == 2
    # unknown fixture -> 2
    result = runner.invoke(cli, ["matrix", "--project", str(project_dir),
                                 "--scenario", scenario,
                                 "--baseline", "game-1.0", "--candidate", "game-1.1",
                                 "--fixtures", "nope"])
    assert result.exit_code == 2


# ---------------------------------------------------------------------------
# checkpoint command
# ---------------------------------------------------------------------------


def test_checkpoint_cli(runner, tmp_path):
    project_dir = tmp_path / "proj"
    build_lab(runner, project_dir)
    result = runner.invoke(cli, ["checkpoint", "--project", str(project_dir),
                                 "--version", "game-1.0", "--fixture", "save-001",
                                 "--json"])
    assert result.exit_code == 0, result.output
    data = json.loads(result.output)
    assert data["fixture_id"].startswith("checkpoint-game-1.0-")
    assert data["provenance"]["trigger"] == "manual"
    assert data["provenance"]["source_version"] == "game-1.0"

    # usage errors -> 2
    result = runner.invoke(cli, ["checkpoint", "--project", str(project_dir),
                                 "--version", "nope", "--fixture", "save-001"])
    assert result.exit_code == 2
    result = runner.invoke(cli, ["checkpoint", "--project", str(project_dir),
                                 "--version", "game-1.0", "--fixture", "nope"])
    assert result.exit_code == 2


# ---------------------------------------------------------------------------
# report --html and run --checkpoint-on-pass
# ---------------------------------------------------------------------------


def test_report_html_option(runner, tmp_path):
    project_dir = tmp_path / "proj"
    build_lab(runner, project_dir)
    run_result = runner.invoke(cli, [
        "run", "--project", str(project_dir),
        "--scenario", str(project_dir / "scenarios" / "reactor-quest.json"),
        "--json",
    ])
    assert run_result.exit_code == 1, run_result.output  # regression
    run_id = json.loads(run_result.output)["run_id"]
    out = tmp_path / "report.html"
    result = runner.invoke(cli, ["report", run_id, "--project", str(project_dir),
                                 "--html", str(out)])
    assert result.exit_code == 0, result.output
    body = out.read_text(encoding="utf-8")
    assert run_id in body
    for marker in ("<script src", "<link ", "href=\"http", "src=\"http",
                   "url(http", "fetch(", "XMLHttpRequest"):
        assert marker not in body


def test_run_checkpoint_on_pass(runner, tmp_path):
    project_dir = tmp_path / "proj"
    build_lab(runner, project_dir, candidate_metas=("mock_regressions=false",))
    result = runner.invoke(cli, [
        "run", "--project", str(project_dir),
        "--scenario", str(project_dir / "scenarios" / "reactor-quest.json"),
        "--checkpoint-on-pass",
    ])
    assert result.exit_code == 0, result.output
    assert "checkpoint captured" in result.output
    fixtures = runner.invoke(cli, ["fixture", "list", "--project", str(project_dir)])
    assert "checkpoint-game-1.1-" in fixtures.output


def test_run_checkpoint_on_pass_failure_does_not_change_exit_code(runner, tmp_path):
    """A failing capture warns but never flips the run's verdict/exit code."""
    project_dir = tmp_path / "proj"
    build_lab(runner, project_dir, candidate_metas=("mock_regressions=false",))
    # Checkpoint config with an action the mock adapter cannot satisfy:
    # "checkpoint" raises AdapterError in the mock adapter.
    config_path = project_dir / "continuitylab.json"
    config = json.loads(config_path.read_text())
    config["checkpoints"] = {"enabled": True, "on_pass": True,
                             "actions": ["checkpoint"], "tags": ["auto-checkpoint"],
                             "fixture_prefix": "checkpoint"}
    config_path.write_text(json.dumps(config))
    result = runner.invoke(cli, [
        "run", "--project", str(project_dir),
        "--scenario", str(project_dir / "scenarios" / "reactor-quest.json"),
        "--checkpoint-on-pass",
    ])
    # The run itself passes; the capture fails honestly with a warning.
    assert result.exit_code == 0, result.output
    assert "checkpoint capture failed" in result.output


# ---------------------------------------------------------------------------
# gate: require_no_regressions both ways (correctness fix)
# ---------------------------------------------------------------------------


def test_gate_require_no_regressions_blocks_by_default(runner, tmp_path):
    project_dir = tmp_path / "proj"
    build_lab(runner, project_dir)  # candidate regresses
    set_gate(project_dir, [{
        "requirement_id": "quest-gate",
        "scenario": "reactor-quest",
        "require_no_regressions": True,
        "allowed_verdicts": ["pass", "waived", "regression"],
    }])
    result = runner.invoke(cli, ["gate", "--project", str(project_dir)])
    assert result.exit_code == 1, result.output  # regression blocks despite being allowed


def test_gate_require_no_regressions_false_defers(runner, tmp_path):
    project_dir = tmp_path / "proj"
    build_lab(runner, project_dir)  # candidate regresses
    set_gate(project_dir, [{
        "requirement_id": "quest-gate",
        "scenario": "reactor-quest",
        "require_no_regressions": False,
        "allowed_verdicts": ["pass", "waived", "regression"],
    }])
    result = runner.invoke(cli, ["gate", "--project", str(project_dir)])
    assert result.exit_code == 0, result.output  # explicit tolerance honoured


def test_gate_config_checkpoint_capture_on_pass(runner, tmp_path):
    """Config-driven automatic capture (capability 4) fires on a passing gate
    requirement and records the checkpoint in the run entry."""
    project_dir = tmp_path / "proj"
    build_lab(runner, project_dir, candidate_metas=("mock_regressions=false",),
              checkpoints={"enabled": True, "on_pass": True,
                           "actions": ["save_game"], "tags": ["auto-checkpoint"],
                           "fixture_prefix": "checkpoint"})
    set_gate(project_dir, [{
        "requirement_id": "quest-gate",
        "scenario": "reactor-quest",
    }])
    result = runner.invoke(cli, ["gate", "--project", str(project_dir), "--json"])
    assert result.exit_code == 0, result.output
    data = json.loads(result.output)
    entry = data["results"][0]
    assert entry["verdict"] == "pass"
    assert entry.get("checkpoint", {}).get("status") == "captured"
    fixtures = runner.invoke(cli, ["fixture", "list", "--project", str(project_dir)])
    assert "checkpoint-game-1.1-" in fixtures.output