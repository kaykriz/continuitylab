"""Shared setup helpers for phase 2 engine tests (track-engine2).

Not collected by pytest (leading underscore); imported by the phase 2 test
modules. Builds a project with mock-adapter versions and one save fixture,
mirroring the conventions of tests/integration/test_api.py.
"""
from __future__ import annotations

import json
from pathlib import Path

from continuitylab.config import Project
from continuitylab.core.models import ActionSpec, LaunchSpec, Scenario, VersionRef
from continuitylab.services import ProjectServices

QUEST_ACTIONS = [
    ActionSpec(action_id="collect_scrap"),
    ActionSpec(action_id="collect_scrap"),
    ActionSpec(action_id="craft_coil", params={"amount": 1}),
    ActionSpec(action_id="restore_power"),
]

ABILITIES_CONTRACT = {
    "schema": "cl-contract/1",
    "contract_id": "abilities",
    "title": "Ability preservation",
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


def make_project(
    tmp_path: Path,
    *,
    versions: dict[str, dict] | None = None,
    fixture_id: str = "save-001",
    fixture_version: str | None = None,
) -> tuple[Project, ProjectServices]:
    """Initialise a project with mock versions and one save fixture.

    ``versions`` maps version_id -> version metadata dict (e.g.
    ``{"mock_regressions": "true"}``). Defaults to a deterministic baseline
    and a regressing candidate.
    """
    versions = versions if versions is not None else {
        "game-1.0": {"mock_regressions": "false"},
        "game-1.1": {"mock_regressions": "true"},
    }
    project_dir = tmp_path / "proj"
    project = Project.init(project_dir, project_id="phase2-test", name="Phase 2 Test")
    project.ensure_dirs()
    (project_dir / "scenarios").mkdir(exist_ok=True)
    (project_dir / "contracts").mkdir(exist_ok=True)
    (project_dir / "contracts" / "abilities.json").write_text(
        json.dumps(ABILITIES_CONTRACT)
    )
    services = ProjectServices(project)
    for vid, meta in versions.items():
        services.add_version(VersionRef(
            version_id=vid, game_id="mock-game", label=vid, adapter="mock",
            launch=LaunchSpec(command=["true"]), metadata=meta,
        ))
    save = tmp_path / "save.bin"
    save.write_bytes(b"PHASE2-TEST-SAVE")
    services.fixtures.import_fixture(
        save,
        fixture_id=fixture_id,
        game_version_id=fixture_version or next(iter(versions)),
        schema_version="1",
        description="phase2 test save",
        tags=["quest"],
    )
    return project, services


def make_scenario(
    *,
    fixture_id: str = "save-001",
    baseline: str = "game-1.0",
    candidate: str = "game-1.1",
    scenario_id: str = "quest",
    actions: list[ActionSpec] | None = None,
    contracts: list[str] | None = None,
) -> Scenario:
    return Scenario(
        schema="cl-scenario/1",
        scenario_id=scenario_id,
        title="Quest continuation",
        fixture_id=fixture_id,
        baseline_version_id=baseline,
        candidate_version_id=candidate,
        actions=list(actions) if actions is not None else list(QUEST_ACTIONS),
        contracts=list(contracts) if contracts is not None else ["abilities.json"],
        check_save_reload=False,
    )