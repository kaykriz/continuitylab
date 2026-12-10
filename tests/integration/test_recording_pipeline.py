"""Integration tests for the semantic recording pipeline (ADR 0008).

Mock-adapter end-to-end: record a session → convert to cl-scenario/1 with
honest coverage → validate the scenario → run it through the run pipeline
(pass and regression verdicts), plus CLI-level usage/error exit codes.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest
from click.testing import CliRunner

from continuitylab.cli.main import cli
from continuitylab.config import Project
from continuitylab.core.models import ActionSpec, LaunchSpec, Scenario, VersionRef
from continuitylab.recording import (
    SessionLogMalformedError,
    SessionRecorder,
    convert_session_to_scenario,
    read_session_log,
)
from continuitylab.services import ProjectServices

CONTRACT_DATA = {
    "schema": "cl-contract/1",
    "contract_id": "abilities-never-lost",
    "title": "Unlocked abilities must never be lost",
    "rules": [
        {
            "kind": "set_compare",
            "rule_id": "abilities-superset",
            "set_op": "superset",
            "baseline_path": "abilities.unlocked",
            "candidate_path": "abilities.unlocked",
        }
    ],
    "waivers": [],
}

# The recording source: four valid mock actions plus one action id that is
# NOT in the mock action catalog (the converter must report it uncovered).
RECORD_ACTIONS = [
    {"action_id": "collect_scrap"},
    {"action_id": "collect_scrap"},
    {"action_id": "craft_coil", "params": {"amount": 1}},
    {"action_id": "restore_power"},
    {"action_id": "fly", "params": {}},
]


def make_services(tmp_path: Path, *, candidate_regressions: bool = False) -> ProjectServices:
    project = Project.init(tmp_path / "proj", project_id="rec-test", name="Recording Test")
    project.ensure_dirs()
    services = ProjectServices(project, tool_version="test-0.1")
    services.add_version(VersionRef(
        version_id="game-1.0",
        game_id="mock-game",
        label="v1.0",
        adapter="mock",
        launch=LaunchSpec(command=["true"]),
        metadata={},
    ))
    services.add_version(VersionRef(
        version_id="game-1.1",
        game_id="mock-game",
        label="v1.1",
        adapter="mock",
        launch=LaunchSpec(command=["true"]),
        metadata={"mock_regressions": "true" if candidate_regressions else "false"},
    ))
    src = tmp_path / "save.bin"
    src.write_bytes(b"MOCKSAVE-rec")
    services.fixtures.import_fixture(
        src,
        fixture_id="save-001",
        game_version_id="game-1.0",
        schema_version="1",
        description="recording fixture",
    )
    project.contracts_dir.mkdir(parents=True, exist_ok=True)
    (project.contracts_dir / "abilities.json").write_text(json.dumps(CONTRACT_DATA))
    return services


def record_session(services: ProjectServices, tmp_path: Path, out_name: str = "session.ndjson"):
    recorder = SessionRecorder(project=services.project, fixtures=services.fixtures)
    actions = [ActionSpec(**a) for a in RECORD_ACTIONS]
    return recorder.record(
        version_id="game-1.0",
        fixture_id="save-001",
        out_path=tmp_path / out_name,
        actions=actions,
    )


# ---------------------------------------------------------------------------
# recorder + session log (mock adapter)
# ---------------------------------------------------------------------------


def test_record_session_logs_every_action(tmp_path):
    services = make_services(tmp_path)
    result = record_session(services, tmp_path)

    assert result.requested_actions == 5
    assert result.recorded_actions == 5
    assert result.game_id == "mock-game"
    assert result.version_id == "game-1.0"
    assert result.fixture_id == "save-001"
    assert result.adapter_id == "mock"
    assert result.catalog_size == 6  # MOCK_PROFILE catalogues six actions

    log = read_session_log(result.session_path)
    assert log.meta.recording_id == result.recording_id
    assert log.meta.project_id == "rec-test"
    assert log.catalogued_action_ids() == {
        "explore", "collect_scrap", "craft_coil", "talk_ren", "restore_power", "save_game",
    }
    assert [a.step_index for a in log.actions] == [0, 1, 2, 3, 4]
    assert [a.action_id for a in log.actions] == [
        "collect_scrap", "collect_scrap", "craft_coil", "restore_power", "fly",
    ]
    # Successful actions carry an observation hash; the unknown action failed
    # at game level and is recorded honestly with its error.
    assert all(a.observation_hash for a in log.actions[:4])
    assert log.actions[4].ok is False
    assert "unknown action" in log.actions[4].error
    assert log.actions[2].params == {"amount": 1}
    services.close()


def test_record_unknown_version_or_fixture_raises(tmp_path):
    services = make_services(tmp_path)
    recorder = SessionRecorder(project=services.project, fixtures=services.fixtures)
    from continuitylab.core.errors import ConfigError, FixtureError

    with pytest.raises(ConfigError):
        recorder.record(version_id="nope", fixture_id="save-001",
                        out_path=tmp_path / "s.ndjson")
    with pytest.raises(FixtureError):
        recorder.record(version_id="game-1.0", fixture_id="nope",
                        out_path=tmp_path / "s.ndjson")
    services.close()


# ---------------------------------------------------------------------------
# converter → scenario → run pipeline
# ---------------------------------------------------------------------------


def test_convert_then_run_passes(tmp_path):
    services = make_services(tmp_path, candidate_regressions=False)
    result = record_session(services, tmp_path)
    log = read_session_log(result.session_path)

    conversion = convert_session_to_scenario(
        log,
        fixture_id="save-001",
        baseline_version_id="game-1.0",
        candidate_version_id="game-1.1",
        contracts=["abilities.json"],
    )
    # Honest coverage: 4 of 5 recorded actions are catalogued; 'fly' is not.
    assert conversion.coverage.covered == 4
    assert conversion.coverage.uncovered == 1
    assert conversion.coverage.uncovered_actions == [
        {"step_index": 4, "action_id": "fly", "ok": False}
    ]
    scenario = conversion.scenario
    Scenario.model_validate(scenario.model_dump(by_alias=True))

    from continuitylab.contracts.schema import load_contract_file

    contracts = [load_contract_file(CONTRACT_DATA)]
    run_record = services.orchestrator.run_scenario(
        scenario, contracts, run_id=services.new_run_id()
    )
    assert run_record.verdict == "pass"
    services.close()


def test_convert_then_run_detects_regression(tmp_path):
    services = make_services(tmp_path, candidate_regressions=True)
    result = record_session(services, tmp_path)
    log = read_session_log(result.session_path)
    conversion = convert_session_to_scenario(
        log,
        fixture_id="save-001",
        baseline_version_id="game-1.0",
        candidate_version_id="game-1.1",
        contracts=["abilities.json"],
    )
    from continuitylab.contracts.schema import load_contract_file

    contracts = [load_contract_file(CONTRACT_DATA)]
    run_record = services.orchestrator.run_scenario(
        conversion.scenario, contracts, run_id=services.new_run_id()
    )
    assert run_record.verdict == "regression"
    services.close()


# ---------------------------------------------------------------------------
# CLI: record → scenario-from-session → validate → run
# ---------------------------------------------------------------------------


@pytest.fixture()
def runner():
    return CliRunner()


def _write_scenario_file(tmp_path: Path) -> Path:
    path = tmp_path / "record-source.json"
    path.write_text(json.dumps({
        "schema": "cl-scenario/1",
        "scenario_id": "record-source",
        "title": "Recording source sequence",
        "fixture_id": "save-001",
        "baseline_version_id": "game-1.0",
        "candidate_version_id": "game-1.1",
        "actions": RECORD_ACTIONS,
    }))
    return path


def test_cli_record_convert_validate_run(tmp_path, runner):
    services = make_services(tmp_path)
    project_dir = tmp_path / "proj"
    scenario_file = _write_scenario_file(tmp_path)
    session_file = tmp_path / "session.ndjson"
    out_scenario = tmp_path / "converted.json"

    # record
    res = runner.invoke(cli, [
        "record", "--project", str(project_dir),
        "--version", "game-1.0", "--fixture", "save-001",
        "--out", str(session_file), "--scenario", str(scenario_file),
    ])
    assert res.exit_code == 0, res.output
    assert session_file.is_file()
    assert "session recorded" in res.output

    # scenario-from-session (honest coverage report on stdout)
    res = runner.invoke(cli, [
        "scenario-from-session", str(session_file),
        "--out", str(out_scenario),
        "--contract", "abilities.json",
        "--baseline", "game-1.0", "--candidate", "game-1.1",
        "--project", str(project_dir),
    ])
    assert res.exit_code == 0, res.output
    assert "coverage: 4/5" in res.output
    assert "fly" in res.output  # uncovered action reported by id
    assert "partial" in res.output  # labelled as partial
    assert out_scenario.is_file()

    # validate scenario
    res = runner.invoke(cli, ["validate", "scenario", str(out_scenario)])
    assert res.exit_code == 0, res.output

    # run through the run pipeline (pass verdict → exit 0)
    res = runner.invoke(cli, ["run", "--scenario", str(out_scenario),
                              "--project", str(project_dir)])
    assert res.exit_code == 0, res.output
    assert "PASS" in res.output
    services.close()


def test_cli_record_usage_errors(tmp_path, runner):
    services = make_services(tmp_path)
    project_dir = tmp_path / "proj"

    res = runner.invoke(cli, [
        "record", "--project", str(project_dir),
        "--version", "nope", "--fixture", "save-001",
        "--out", str(tmp_path / "s.ndjson"),
    ])
    assert res.exit_code == 2
    assert "unknown version" in res.output

    res = runner.invoke(cli, [
        "record", "--project", str(project_dir),
        "--version", "game-1.0", "--fixture", "nope",
        "--out", str(tmp_path / "s.ndjson"),
    ])
    assert res.exit_code == 2
    assert "unknown fixture" in res.output

    # No actions: an action-less session is recorded with a warning.
    res = runner.invoke(cli, [
        "record", "--project", str(project_dir),
        "--version", "game-1.0", "--fixture", "save-001",
        "--out", str(tmp_path / "empty.ndjson"),
    ])
    assert res.exit_code == 0, res.output
    assert "action-less" in res.output
    log = read_session_log(tmp_path / "empty.ndjson")
    assert log.action_count == 0
    services.close()


def test_cli_record_action_option(tmp_path, runner):
    services = make_services(tmp_path)
    project_dir = tmp_path / "proj"
    session_file = tmp_path / "session.ndjson"

    res = runner.invoke(cli, [
        "record", "--project", str(project_dir),
        "--version", "game-1.0", "--fixture", "save-001",
        "--out", str(session_file),
        "--action", "collect_scrap", "--action", "restore_power",
    ])
    assert res.exit_code == 0, res.output
    log = read_session_log(session_file)
    assert [a.action_id for a in log.actions] == ["collect_scrap", "restore_power"]
    # restore_power fails at game level (no coil) but is still recorded.
    assert log.actions[1].ok is False
    services.close()


def test_cli_scenario_from_session_errors(tmp_path, runner):
    services = make_services(tmp_path)
    project_dir = tmp_path / "proj"

    # Malformed session log → usage error (exit 2).
    bad = tmp_path / "bad.ndjson"
    bad.write_text("not a session log\n")
    res = runner.invoke(cli, ["scenario-from-session", str(bad),
                              "--out", str(tmp_path / "out.json")])
    assert res.exit_code == 2
    assert "E_CL_SESSION_LOG" in res.output

    # Valid session but unknown baseline against the project → exit 2.
    result = record_session(services, tmp_path)
    res = runner.invoke(cli, [
        "scenario-from-session", str(result.session_path),
        "--out", str(tmp_path / "out.json"),
        "--baseline", "nope", "--project", str(project_dir),
    ])
    assert res.exit_code == 2
    assert "unknown baseline version" in res.output
    services.close()


def test_cli_scenario_from_session_defaults_to_recorded_version(tmp_path, runner):
    services = make_services(tmp_path)
    result = record_session(services, tmp_path)
    out_scenario = tmp_path / "converted.json"

    res = runner.invoke(cli, [
        "scenario-from-session", str(result.session_path),
        "--out", str(out_scenario),
    ])
    assert res.exit_code == 0, res.output
    assert "baseline=game-1.0 candidate=game-1.0" in res.output
    data = json.loads(out_scenario.read_text())
    assert data["baseline_version_id"] == "game-1.0"
    assert data["candidate_version_id"] == "game-1.0"
    assert data["fixture_id"] == "save-001"
    assert len(data["actions"]) == 4  # 'fly' excluded
    services.close()
