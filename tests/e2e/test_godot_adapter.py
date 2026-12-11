"""End-to-end tests for the Echoes of Outpost 7 game + cl_protocol:1 adapter.

These tests drive the REAL materialised Godot builds (build/game-v1.0|v1.1|v1.2)
through the engine's own :class:`ProcessAdapter` and the compatibility
orchestrator. They are skipped automatically when no Godot binary is available.

Coverage:
  * protocol conformance (hello / observe / actions / execute / save / terminate)
    against every materialised version;
  * save-schema migration: ren.flags dropped by the v1.1 1->2 migration,
    preserved by the v1.2 1->3 migration;
  * the compatibility scenario: baseline v1.0 vs candidate v1.1 must be judged a
    regression by the ``abilities-never-lost`` set_compare contract, while
    baseline v1.0 vs candidate v1.2 must pass.

Run with:  .venv/bin/python -m pytest tests/e2e/ -q
"""
from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest

from continuitylab.adapters.process import ProcessAdapter
from continuitylab.config import Project
from continuitylab.contracts.schema import load_contract_file
from continuitylab.core.models import ActionSpec, LaunchSpec, Scenario, VersionRef
from continuitylab.services import ProjectServices

REPO = Path(__file__).resolve().parents[2]
GODOT_BIN = os.environ.get("CONTINUITYLAB_GODOT_BIN") or shutil.which("godot") or ""
BUILD_DIR = REPO / "build"
FIXTURES_SRC = REPO / "examples" / "demo-project" / "fixtures"
MIDGAME_FIXTURE = FIXTURES_SRC / "outpost-v1.0-midgame.save"

GAME_ID = "echoes-of-outpost-7"
VERSIONS = {
    "outpost-1.0": ("game-v1.0", "1.0.0", "1"),
    "outpost-1.1": ("game-v1.1", "1.1.0", "2"),
    "outpost-1.2": ("game-v1.2", "1.2.0", "3"),
}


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
    """Materialise the three version snapshots into build/ (idempotent)."""
    script = REPO / "scripts" / "materialise_versions.sh"
    result = subprocess.run(
        [str(script), "--force"], cwd=str(REPO), capture_output=True, text=True
    )
    assert result.returncode == 0, f"materialise failed:\n{result.stderr}"
    paths = {}
    for version_id, (build_name, _ver, _schema) in VERSIONS.items():
        build = BUILD_DIR / build_name
        assert (build / "project.godot").is_file(), f"missing materialised build: {build}"
        paths[version_id] = build
    return paths


def _adapter_for(build: Path, workdir: Path, name: str) -> ProcessAdapter:
    workdir.mkdir(parents=True, exist_ok=True)
    return ProcessAdapter(
        [GODOT_BIN, "--headless", "--no-header", "--path", str(build), "--", "--adapter"],
        workdir=workdir,
        env={"XDG_DATA_HOME": str(workdir / "xdg")},
        name=name,
    )


@pytest.fixture(scope="session")
def services(tmp_path_factory, builds):
    """A temp ContinuityLab project with all three versions + the midgame fixture."""
    project_dir = tmp_path_factory.mktemp("cl-project")
    project = Project.init(project_dir, project_id="outpost7-e2e", name="Outpost 7 E2E", force=True)
    project.config.tools.godot_bin = GODOT_BIN
    project.save_config()
    svc = ProjectServices(project)
    for version_id, (build_name, _ver, _schema) in VERSIONS.items():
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


def _abilities_contract():
    return load_contract_file(
        {
            "schema": "cl-contract/1",
            "contract_id": "abilities-never-lost",
            "title": "Abilities are never lost",
            "description": "A candidate build must not remove any ability the baseline has.",
            "rules": [
                {
                    "rule_id": "abilities-superset",
                    "kind": "set_compare",
                    "set_op": "superset",
                    "baseline_path": "abilities.unlocked",
                    "candidate_path": "abilities.unlocked",
                    "severity": "regression",
                    "description": "candidate abilities must be a superset of baseline abilities",
                }
            ],
        }
    )


def _power_scenario(baseline: str, candidate: str, scenario_id: str) -> Scenario:
    return Scenario(
        schema="cl-scenario/1",
        scenario_id=scenario_id,
        title="Restore reactor power",
        fixture_id="midgame-v1",
        baseline_version_id=baseline,
        candidate_version_id=candidate,
        actions=[
            ActionSpec(action_id="explore", params={"region": "reactor_core"}),
            ActionSpec(action_id="restore_power", params={}),
        ],
    )


# ---------------------------------------------------------------------------
# protocol conformance
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("version_id", sorted(VERSIONS))
def test_hello_conformance(builds, tmp_path, version_id):
    build_name, game_version, schema = VERSIONS[version_id]
    with _adapter_for(builds[version_id], tmp_path / version_id, version_id) as adapter:
        hello = adapter.hello_result
        assert hello is not None
        assert hello.game_id == GAME_ID
        assert hello.game_version == game_version
        assert hello.save_schema_version == schema
        assert hello.protocol_version == 1
        assert hello.capabilities == {
            "checkpoint_restore": False,
            "migration": True,
            "action_enumeration": True,
            "state_hash": True,
        }
        assert hello.profile.game_id == GAME_ID
        assert hello.profile.observation_schema == "outpost-observations/1"
        assert len(hello.profile.actions) == 10
        action_ids = {a.action_id for a in hello.profile.actions}
        assert "restore_power" in action_ids and "explore" in action_ids


def test_observe_initial_shape(builds, tmp_path):
    with _adapter_for(builds["outpost-1.2"], tmp_path / "observe", "observe") as adapter:
        result = adapter.request("observe_state")
        obs = result["observations"]
        assert set(obs) == {"quests", "inventory", "abilities", "world", "npc", "energy"}
        assert set(obs["quests"]) == {"q_reactor", "q_comms", "q_medbay"}
        for quest in obs["quests"].values():
            # v0.2.0 quest progression model: {title, deps, status} with the
            # locked|available|active|done vocabulary (track-game; see
            # docs/handoffs/v020-game-polish.md).
            assert set(quest) == {"title", "deps", "status"}
            assert quest["status"] in {"locked", "available", "active", "done"}
        assert obs["quests"]["q_reactor"]["status"] == "active"
        assert obs["quests"]["q_comms"]["status"] == "locked"
        assert obs["quests"]["q_comms"]["deps"] == ["q_reactor"]
        assert set(obs["inventory"]["items"]) == {"scrap", "coil", "medkit", "fuel_cell"}
        for item in obs["inventory"]["items"].values():
            assert set(item) == {"count", "tags"}
        assert isinstance(obs["abilities"]["unlocked"], list)
        assert set(obs["world"]["regions"]) == {
            "outpost", "lab", "comms_array", "med_bay", "reactor_core",
        }
        for region in obs["world"]["regions"].values():
            assert set(region) == {"accessible", "discovered"}
        assert set(obs["npc"]["dialogue"]["ren"]) == {"stage", "flags"}
        assert set(obs["energy"]) == {"current", "max"}
        assert obs["energy"]["max"] == 100


def test_enumerate_actions(builds, tmp_path):
    with _adapter_for(builds["outpost-1.2"], tmp_path / "actions", "actions") as adapter:
        result = adapter.request("enumerate_actions")
        actions = result["actions"]
        assert isinstance(actions, list) and len(actions) == 10
        for action in actions:
            assert "action_id" in action


def test_execute_action_and_game_level_failure(builds, tmp_path):
    with _adapter_for(builds["outpost-1.2"], tmp_path / "execute", "execute") as adapter:
        ok = adapter.request("execute_action", {"action_id": "explore", "params": {"region": "outpost"}})
        assert ok["ok"] is True
        assert ok["observation"] is not None
        # restore_power without a coil is a GAME-level failure: the envelope is
        # ok (the adapter answered) but the result reports ok:false.
        fail = adapter.request("execute_action", {"action_id": "restore_power", "params": {}})
        assert fail["ok"] is False
        assert fail.get("error")
        assert fail["observation"] is None


def test_save_load_roundtrip(builds, tmp_path):
    with _adapter_for(builds["outpost-1.2"], tmp_path / "saveload", "saveload") as adapter:
        adapter.request("execute_action", {"action_id": "explore", "params": {"region": "med_bay"}})
        before = adapter.request("observe_state")["observations"]
        saved = adapter.request("execute_action", {"action_id": "save_game", "params": {}})
        assert saved["ok"] is True
        save_path = saved["save_path"]
        assert save_path and Path(save_path).is_file()
        reloaded = adapter.request("load_save", {"path": save_path})
        assert reloaded.get("state_hash")
        after = adapter.request("observe_state")["observations"]
        assert after == before


def test_terminate_exits_cleanly(builds, tmp_path):
    adapter = _adapter_for(builds["outpost-1.2"], tmp_path / "term", "term")
    adapter.start()
    adapter.terminate()
    assert adapter._proc is not None
    assert adapter._proc.returncode == 0


# ---------------------------------------------------------------------------
# save-schema migration
# ---------------------------------------------------------------------------


def test_migration_drops_flags_in_v11(builds, tmp_path):
    out = tmp_path / "migrated-v11.json"
    with _adapter_for(builds["outpost-1.1"], tmp_path / "mig11", "mig11") as adapter:
        result = adapter.request(
            "migrate_save",
            {
                "path": str(MIDGAME_FIXTURE),
                "from_schema_version": "1",
                "to_schema_version": "2",
                "output_path": str(out),
            },
        )
        assert result.get("output_path")
        assert result.get("migration_report")
        assert out.is_file()
        loaded = adapter.request("load_save", {"path": str(out)})
        assert loaded.get("state_hash")
        obs = adapter.request("observe_state")["observations"]
        # The v1.1 1->2 migration drops ren.flags (the real regression), while
        # tags and current_region survive the restructure round-trip.
        assert obs["npc"]["dialogue"]["ren"]["flags"] == {}
        assert obs["inventory"]["items"]["scrap"]["tags"] == ["resource", "material"]
        assert obs["world"]["current_region"] == "lab"


def test_migration_preserves_flags_in_v12(builds, tmp_path):
    out = tmp_path / "migrated-v12.json"
    with _adapter_for(builds["outpost-1.2"], tmp_path / "mig12", "mig12") as adapter:
        result = adapter.request(
            "migrate_save",
            {
                "path": str(MIDGAME_FIXTURE),
                "from_schema_version": "1",
                "to_schema_version": "3",
                "output_path": str(out),
            },
        )
        assert result.get("output_path")
        assert result.get("migration_report")
        assert out.is_file()
        loaded = adapter.request("load_save", {"path": str(out)})
        assert loaded.get("state_hash")
        obs = adapter.request("observe_state")["observations"]
        # The v1.2 1->3 migration carries flags through dialogue_flags and back.
        assert obs["npc"]["dialogue"]["ren"]["flags"] == {"warned_about_reactor": True}
        assert obs["inventory"]["items"]["scrap"]["tags"] == ["resource", "material"]
        assert obs["world"]["current_region"] == "lab"


# ---------------------------------------------------------------------------
# compatibility scenario (baseline v1.0 vs candidates)
# ---------------------------------------------------------------------------


def test_compatibility_v11_is_regression(services):
    record = services.orchestrator.run_scenario(
        _power_scenario("outpost-1.0", "outpost-1.1", "compat-v11"),
        [_abilities_contract()],
        run_id="compat-v11",
        persist=False,
    )
    assert record.verdict == "regression", record.summary
    # The scan ability unlocked by restore_power is lost in v1.1.
    baseline_abilities = set(record.steps[-1].baseline_observation["abilities"]["unlocked"])
    candidate_abilities = set(record.steps[-1].candidate_observation["abilities"]["unlocked"])
    assert "scan" in baseline_abilities
    assert "scan" not in candidate_abilities


def test_compatibility_v12_passes(services):
    record = services.orchestrator.run_scenario(
        _power_scenario("outpost-1.0", "outpost-1.2", "compat-v12"),
        [_abilities_contract()],
        run_id="compat-v12",
        persist=False,
    )
    assert record.verdict == "pass", record.summary
    baseline_abilities = set(record.steps[-1].baseline_observation["abilities"]["unlocked"])
    candidate_abilities = set(record.steps[-1].candidate_observation["abilities"]["unlocked"])
    assert baseline_abilities == candidate_abilities
    assert "scan" in candidate_abilities