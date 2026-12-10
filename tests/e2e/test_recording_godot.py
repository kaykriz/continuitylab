"""End-to-end tests for semantic session recording with the Godot reference adapter.

Records a REAL session from the demo game (build/game-v1.2, whose adapter
carries the cl-session/1 logging), converts it to cl-scenario/1 with honest
coverage, and runs the converted scenario across versions. Skipped
automatically when no Godot binary is available.

Run with:
  CONTINUITYLAB_GODOT_BIN=/path/to/godot LIBGL_ALWAYS_SOFTWARE=1 \
    .venv/bin/python -m pytest tests/e2e/test_recording_godot.py -q
"""
from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest

from continuitylab.config import Project
from continuitylab.contracts.schema import load_contract_file
from continuitylab.core.models import ActionSpec, LaunchSpec, Scenario, VersionRef
from continuitylab.recording import (
    SessionRecorder,
    convert_session_to_scenario,
    read_session_log,
)
from continuitylab.services import ProjectServices

REPO = Path(__file__).resolve().parents[2]
GODOT_BIN = os.environ.get("CONTINUITYLAB_GODOT_BIN") or shutil.which("godot") or ""
BUILD_DIR = REPO / "build"
FIXTURES_SRC = REPO / "examples" / "demo-project" / "fixtures"
MIDGAME_FIXTURE = FIXTURES_SRC / "outpost-v1.0-midgame.save"

GAME_ID = "echoes-of-outpost-7"

# Actions that all succeed from the v1.0 midgame fixture state (lab region,
# scrap 4, coil 1, energy 87), plus one action id absent from the game's
# catalog so the converter's honest coverage is exercised end-to-end.
RECORD_ACTIONS = [
    ActionSpec(action_id="collect_scrap"),
    ActionSpec(action_id="explore", params={"region": "reactor_core"}),
    ActionSpec(action_id="craft_coil", params={"amount": 1}),
    ActionSpec(action_id="craft_medkit"),
    ActionSpec(action_id="talk_ren"),
    ActionSpec(action_id="rest"),
    ActionSpec(action_id="fly"),  # not catalogued → uncovered, excluded
]


def _godot_available() -> bool:
    return Path(GODOT_BIN).is_file()


pytestmark = pytest.mark.skipif(
    not _godot_available(), reason=f"godot binary not found at {GODOT_BIN}"
)


# ---------------------------------------------------------------------------
# fixtures
# ---------------------------------------------------------------------------


@pytest.fixture(scope="session")
def builds():
    """Materialise the version snapshots into build/ (idempotent)."""
    script = REPO / "scripts" / "materialise_versions.sh"
    result = subprocess.run(
        [str(script), "--force"], cwd=str(REPO), capture_output=True, text=True
    )
    assert result.returncode == 0, f"materialise failed:\n{result.stderr}"
    paths = {}
    for version_id, build_name in [("outpost-1.0", "game-v1.0"), ("outpost-1.2", "game-v1.2")]:
        build = BUILD_DIR / build_name
        assert (build / "project.godot").is_file(), f"missing materialised build: {build}"
        paths[version_id] = build
    return paths


@pytest.fixture(scope="session")
def services(tmp_path_factory, builds):
    """A temp project with outpost-1.0/1.2 registered + the midgame fixture."""
    project_dir = tmp_path_factory.mktemp("cl-rec-project")
    project = Project.init(
        project_dir, project_id="outpost7-rec-e2e", name="Outpost 7 Recording E2E", force=True
    )
    project.config.tools.godot_bin = GODOT_BIN
    project.save_config()
    svc = ProjectServices(project)
    for version_id in ("outpost-1.0", "outpost-1.2"):
        svc.add_version(
            VersionRef(
                version_id=version_id,
                game_id=GAME_ID,
                label=version_id,
                adapter="godot",
                launch=LaunchSpec(
                    command=[
                        "{godot_bin}", "--headless", "--no-header",
                        "--path", str(builds[version_id]), "--", "--adapter",
                    ],
                    env={"XDG_DATA_HOME": str(project_dir / "xdg" / version_id)},
                ),
                metadata={"game_id": GAME_ID},
            )
        )
    svc.fixtures.import_fixture(
        MIDGAME_FIXTURE,
        fixture_id="midgame-v1",
        game_version_id="outpost-1.0",
        schema_version="1",
        description="v1.0 midgame save (schema 1)",
        tags=["midgame"],
    )
    yield svc
    svc.close()


@pytest.fixture(scope="session")
def recorded_session(builds, services, tmp_path_factory):
    """Record ONE real session from the demo game (outpost-1.2), once."""
    tmp = tmp_path_factory.mktemp("recording")
    session_file = tmp / "session.ndjson"
    recorder = SessionRecorder(project=services.project, fixtures=services.fixtures)
    result = recorder.record(
        version_id="outpost-1.2",
        fixture_id="midgame-v1",
        out_path=session_file,
        actions=RECORD_ACTIONS,
    )
    return result, session_file


def _abilities_contract():
    return load_contract_file(
        {
            "schema": "cl-contract/1",
            "contract_id": "abilities-never-lost",
            "title": "Abilities are never lost",
            "rules": [
                {
                    "rule_id": "abilities-superset",
                    "kind": "set_compare",
                    "set_op": "superset",
                    "baseline_path": "abilities.unlocked",
                    "candidate_path": "abilities.unlocked",
                }
            ],
        }
    )


# ---------------------------------------------------------------------------
# tests
# ---------------------------------------------------------------------------


def test_record_real_session_and_convert(recorded_session):
    result, session_file = recorded_session

    # The reference adapter logged every requested action (CL_SESSION_LOG).
    assert result.requested_actions == len(RECORD_ACTIONS)
    assert result.recorded_actions == len(RECORD_ACTIONS)
    assert result.game_id == GAME_ID
    assert result.version_id == "outpost-1.2"
    assert result.fixture_id == "midgame-v1"
    assert result.adapter_id == "godot"
    assert result.catalog_size == 10  # the game's action catalog

    log = read_session_log(session_file)
    assert log.meta.recording_id == result.recording_id
    assert log.meta.project_id == "outpost7-rec-e2e"
    assert log.meta.version_id == "outpost-1.2"
    assert log.meta.fixture_id == "midgame-v1"
    assert log.meta.adapter_id == "godot"
    assert log.catalogued_action_ids() == {
        "explore", "collect_scrap", "craft_coil", "craft_medkit", "talk_ren",
        "restore_power", "restore_comms", "scan_area", "rest", "save_game",
    }

    # Session order preserved; the six catalogued actions succeeded from the
    # midgame state; 'fly' failed at game level and is recorded honestly.
    assert [a.action_id for a in log.actions] == [a.action_id for a in RECORD_ACTIONS]
    assert [a.step_index for a in log.actions] == list(range(len(RECORD_ACTIONS)))
    assert all(a.ok for a in log.actions[:6])
    assert log.actions[6].ok is False
    assert "unknown action" in log.actions[6].error
    # Game-side observation hashes (SHA-256 hex) for successful actions.
    assert all(
        a.observation_hash and len(a.observation_hash) == 64 for a in log.actions[:6]
    )
    assert log.actions[6].observation_hash is None

    # Convert with honest coverage.
    conversion = convert_session_to_scenario(
        log,
        fixture_id="midgame-v1",
        baseline_version_id="outpost-1.0",
        candidate_version_id="outpost-1.2",
        contracts=["abilities-never-lost"],
    )
    assert conversion.coverage.total_actions == 7
    assert conversion.coverage.covered == 6
    assert conversion.coverage.uncovered == 1
    assert conversion.coverage.uncovered_actions == [
        {"step_index": 6, "action_id": "fly", "ok": False}
    ]
    scenario = conversion.scenario
    # The scenario re-validates as cl-scenario/1 and excludes the uncovered action.
    Scenario.model_validate(scenario.model_dump(by_alias=True))
    assert len(scenario.actions) == 6
    assert [a.action_id for a in scenario.actions] == [
        "collect_scrap", "explore", "craft_coil", "craft_medkit", "talk_ren", "rest",
    ]
    assert scenario.actions[1].params == {"region": "reactor_core"}
    assert "6/7" in scenario.metadata["semantic_coverage"]
    assert "fly" in scenario.metadata["semantic_coverage"]


def test_converted_scenario_runs_across_versions(recorded_session, services):
    _result, session_file = recorded_session
    log = read_session_log(session_file)
    conversion = convert_session_to_scenario(
        log,
        fixture_id="midgame-v1",
        baseline_version_id="outpost-1.0",
        candidate_version_id="outpost-1.2",
        contracts=["abilities-never-lost"],
    )
    contracts = [_abilities_contract()]
    run_record = services.orchestrator.run_scenario(
        conversion.scenario, contracts, run_id=services.new_run_id()
    )
    # Same semantic actions on both versions from the same fixture: no
    # ability regression → pass.
    assert run_record.verdict == "pass", run_record.summary
