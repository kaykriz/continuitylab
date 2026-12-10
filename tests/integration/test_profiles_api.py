"""Integration tests for GET /api/profiles/{game_id}/paths (ADR 0009).

The endpoint derives observation-path autocomplete candidates from persisted
run records only (adapter-declared profiles + stored step observations).
These tests exercise the honest sources end to end: run a real mock scenario,
then verify declared and observed paths appear; verify 404s, traversal-safe
game ids and the empty (no-runs-yet) case.
"""
import json
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from continuitylab.api import create_app
from continuitylab.config import Project

SCENARIO_DATA = {
    "schema": "cl-scenario/1",
    "scenario_id": "reactor-quest",
    "title": "Reactor quest continuation",
    "fixture_id": "save-001",
    "baseline_version_id": "game-1.0",
    "candidate_version_id": "game-1.1",
    "actions": [
        {"action_id": "collect_scrap"},
        {"action_id": "explore"},
        {"action_id": "talk_ren"},
        {"action_id": "craft_coil", "params": {"amount": 1}},
        {"action_id": "restore_power"},
    ],
    "contracts": ["abilities.json"],
    "check_save_reload": False,
}

CONTRACT_DATA = {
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


@pytest.fixture()
def client(tmp_path: Path):
    project_dir = tmp_path / "proj"
    project = Project.init(project_dir, project_id="profiles-test", name="Profiles Test")
    project.ensure_dirs()
    (project_dir / "scenarios").mkdir(exist_ok=True)
    (project_dir / "contracts").mkdir(exist_ok=True)
    (project_dir / "scenarios" / "reactor-quest.json").write_text(json.dumps(SCENARIO_DATA))
    (project_dir / "contracts" / "abilities.json").write_text(json.dumps(CONTRACT_DATA))
    save = tmp_path / "save.bin"
    save.write_bytes(b"PROFILES-TEST-SAVE")

    from continuitylab.core.models import LaunchSpec, VersionRef
    from continuitylab.services import ProjectServices

    services = ProjectServices(project)
    for vid, reg in (("game-1.0", "false"), ("game-1.1", "true")):
        services.add_version(VersionRef(
            version_id=vid, game_id="mock-game", label=vid, adapter="mock",
            launch=LaunchSpec(command=["true"]),
            metadata={"mock_regressions": reg},
        ))
    services.fixtures.import_fixture(
        save, fixture_id="save-001", game_version_id="game-1.0",
        schema_version="1", description="profiles test save", tags=["quest"],
    )
    services.close()

    app = create_app(project_dir)
    with TestClient(app, base_url="http://127.0.0.1") as c:
        yield c


def _wait_for_job(client: TestClient, job_id: str, timeout: float = 30.0) -> dict:
    deadline = time.time() + timeout
    while time.time() < deadline:
        data = client.get(f"/api/jobs/{job_id}").json()
        if data["status"] in ("succeeded", "failed"):
            return data
        time.sleep(0.05)
    pytest.fail(f"job {job_id} did not finish within {timeout}s")


def _run_scenario(client: TestClient, scenario_id: str = "reactor-quest") -> str:
    resp = client.post("/api/runs", json={"scenario_id": scenario_id})
    assert resp.status_code == 202
    job = _wait_for_job(client, resp.json()["job_id"])
    assert job["status"] == "succeeded", job.get("error")
    return job["result"]["run_id"]


def test_paths_before_any_run_is_empty_but_valid(client):
    """No runs yet: 200 with zero candidates and an explanatory note."""
    resp = client.get("/api/profiles/mock-game/paths")
    assert resp.status_code == 200
    data = resp.json()
    assert data["game_id"] == "mock-game"
    assert data["versions"] == ["game-1.0", "game-1.1"]
    assert data["runs_examined"] == 0
    assert data["paths"] == []
    assert data["truncated"] is False
    assert any("No runs recorded" in note for note in data["notes"])


def test_paths_derived_from_persisted_runs(client):
    """After a real run, candidates come from persisted profiles + observations."""
    _run_scenario(client)
    resp = client.get("/api/profiles/mock-game/paths")
    assert resp.status_code == 200
    data = resp.json()
    assert data["runs_examined"] >= 1
    paths = {p["path"]: p for p in data["paths"]}
    assert paths, "expected path candidates after a run"

    # Declared profile paths (mock adapter MOCK_PROFILE) are curated first.
    assert "abilities.unlocked" in paths  # set_paths + membership query
    assert paths["abilities.unlocked"]["source"] == "profile"
    assert "quests.{quest_id}.status" in paths  # query kept verbatim
    assert "quests.*.status" in paths  # wildcard-collapsed query variant
    assert "inventory.items.{item_id}.count" in paths
    assert "inventory.items.*.count" in paths

    # Observed concrete paths from the persisted step observations.
    assert "energy.max" in paths
    assert paths["energy.max"]["source"] == "observation"
    assert paths["energy.max"]["kind"] == "path"
    assert "quests.q_reactor.status" in paths
    assert "inventory.items.scrap.count" in paths

    # Wildcard skeletons for id-like dicts / list elements.
    skeletons = {p["path"] for p in data["paths"] if p["kind"] == "skeleton"}
    assert "quests.*.stage" in skeletons or "world.regions.*.accessible" in skeletons

    # Shape + invariants: unique, non-empty, valid sources/kinds.
    all_paths = [p["path"] for p in data["paths"]]
    assert len(all_paths) == len(set(all_paths)), "duplicate path candidates"
    for p in data["paths"]:
        assert isinstance(p["path"], str) and p["path"]
        assert p["source"] in ("profile", "observation")
        assert p["kind"] in ("query", "query_wildcard", "set_path", "path", "skeleton")
    assert isinstance(data["notes"], list) and data["notes"]


def test_paths_unknown_game_404(client):
    resp = client.get("/api/profiles/no-such-game/paths")
    assert resp.status_code == 404


@pytest.mark.parametrize("game_id", [
    "%2E%2E",          # encoded ".." (httpx would normalise a literal one)
    "...",
    "-leading-dash",
    "with%20space",
    "a" * 65,
    "slash\\in",
])
def test_paths_malformed_game_id_rejected(client, game_id):
    """Boundary validation: ids outside the strict pattern are 400, never 5xx."""
    resp = client.get(f"/api/profiles/{game_id}/paths")
    assert resp.status_code == 400
    assert "game_id" in resp.json()["detail"]


def test_paths_traversal_game_id_rejected(client):
    """Encoded traversal attempts are rejected at the boundary (never a
    filesystem touch, never a 5xx). game_id is only string-matched against
    registered versions; the routing layer or boundary validation rejects."""
    for raw in ("..%2F..%2Fetc", "%2E%2E%2Fetc", "abc%00def"):
        resp = client.get(f"/api/profiles/{raw}/paths")
        assert resp.status_code in (400, 404, 405), raw
    # A well-formed but unknown id 404s; nothing was created or read outside.
    assert client.get("/api/profiles/definitely-not-a-game/paths").status_code == 404


def test_paths_not_confused_across_games(client):
    """Runs of mock-game must not leak candidates into another game's list."""
    _run_scenario(client)
    resp = client.post("/api/versions", json={
        "version_id": "other-1.0", "game_id": "other-game", "label": "other",
        "adapter": "mock", "command": ["true"],
    })
    assert resp.status_code == 201
    data = client.get("/api/profiles/other-game/paths").json()
    assert data["runs_examined"] == 0
    assert data["paths"] == []
    # ...while mock-game still has its candidates.
    assert client.get("/api/profiles/mock-game/paths").json()["runs_examined"] >= 1