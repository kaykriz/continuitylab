"""Integration tests for structured waiver handling (ADR 0009, issue #2).

Covers:
- ``POST /api/contracts/validate`` accepting/returning structured waiver
  records and rejecting malformed ones at the strict schema boundary;
- ``PUT /api/contracts/{contract_id}`` persisting contracts with structured
  waivers (and rejecting invalid/mismatched/traversal ids without writing);
- ``GET /api/runs/{run_id}`` exposing structured waiver records
  (approver, timestamp, reason, expiry, scope) on waived verdicts, with
  honest degradation when the record cannot be resolved, plus 404s.
"""
import json
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from continuitylab.api import create_app
from continuitylab.config import Project

WAIVER = {
    "waiver_id": "w-scan-delayed",
    "rule_id": "abilities-superset",
    "justification": "v1.2 intentionally moves the scan ability to the reward track.",
    "approved_by": "lead@outpost.dev",
    "date": "2026-12-01",
    "expires": "2027-06-01",
    "scope": {
        "version_pairs": [["game-1.0", "game-1.1"]],
        "fixture_tags": ["quest"],
    },
}

CONTRACT_WITH_WAIVER = {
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
    "waivers": [WAIVER],
}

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
    "check_save_reload": False,
}


@pytest.fixture()
def client(tmp_path: Path):
    project_dir = tmp_path / "proj"
    project = Project.init(project_dir, project_id="waiver-test", name="Waiver Test")
    project.ensure_dirs()
    (project_dir / "scenarios").mkdir(exist_ok=True)
    (project_dir / "contracts").mkdir(exist_ok=True)
    (project_dir / "scenarios" / "reactor-quest.json").write_text(json.dumps(SCENARIO_DATA))
    (project_dir / "contracts" / "abilities.json").write_text(json.dumps(CONTRACT_WITH_WAIVER))
    save = tmp_path / "save.bin"
    save.write_bytes(b"WAIVER-TEST-SAVE")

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
        schema_version="1", description="waiver test save", tags=["quest"],
    )
    services.close()

    app = create_app(project_dir)
    with TestClient(app, base_url="http://127.0.0.1") as c:
        c.project_dir = project_dir  # type: ignore[attr-defined]
        yield c


def _wait_for_job(client: TestClient, job_id: str, timeout: float = 30.0) -> dict:
    deadline = time.time() + timeout
    while time.time() < deadline:
        data = client.get(f"/api/jobs/{job_id}").json()
        if data["status"] in ("succeeded", "failed"):
            return data
        time.sleep(0.05)
    pytest.fail(f"job {job_id} did not finish within {timeout}s")


def _run_scenario(client: TestClient) -> dict:
    resp = client.post("/api/runs", json={"scenario_id": "reactor-quest"})
    assert resp.status_code == 202
    job = _wait_for_job(client, resp.json()["job_id"])
    assert job["status"] == "succeeded", job.get("error")
    return job["result"]


# -- validate: structured records in, malformed ones rejected ---------------


def test_validate_returns_structured_waiver_record(client):
    resp = client.post("/api/contracts/validate", json={"data": CONTRACT_WITH_WAIVER})
    assert resp.status_code == 200
    data = resp.json()
    assert data["valid"] is True
    assert len(data["waivers"]) == 1
    waiver = data["waivers"][0]
    # Every audit field is returned as a structured record, not free text.
    assert waiver["waiver_id"] == "w-scan-delayed"
    assert waiver["rule_id"] == "abilities-superset"
    assert waiver["justification"] == WAIVER["justification"]
    assert waiver["approved_by"] == "lead@outpost.dev"
    assert waiver["date"] == "2026-12-01"
    assert waiver["expires"] == "2027-06-01"
    assert waiver["scope"] == {
        "version_pairs": [["game-1.0", "game-1.1"]],
        "fixture_tags": ["quest"],
    }


@pytest.mark.parametrize("mutate,expect_fragment", [
    (lambda w: w.update(justification="too short"), "justification"),
    (lambda w: w.pop("approved_by"), "approved_by"),
    (lambda w: w.update(date="not-a-date"), "date"),
    (lambda w: w.update(expires="31-02-2027"), "expires"),
    (lambda w: w.update(rule_id="no-such-rule"), "unknown rule_id"),
    (lambda w: w.update(waiver_id="not valid"), "waiver_id"),
    (lambda w: w.update(extra_field=1), "extra"),
])
def test_validate_rejects_malformed_waivers(client, mutate, expect_fragment):
    contract = json.loads(json.dumps(CONTRACT_WITH_WAIVER))
    mutate(contract["waivers"][0])
    resp = client.post("/api/contracts/validate", json={"data": contract})
    assert resp.status_code == 200
    data = resp.json()
    assert data["valid"] is False
    assert expect_fragment in data["error"].lower()


# -- save: structured waivers persist; invalid input never writes ------------


def test_save_contract_persists_structured_waivers(client):
    contract = json.loads(json.dumps(CONTRACT_WITH_WAIVER))
    contract["contract_id"] = "saved-waivers"
    resp = client.put("/api/contracts/saved-waivers", json={"data": contract})
    assert resp.status_code == 200
    body = resp.json()
    assert body["saved"] == "saved-waivers"
    assert body["path"] == "contracts/saved-waivers.json"
    assert body["contract"]["waivers"][0]["approved_by"] == "lead@outpost.dev"

    stored = client.get("/api/contracts/saved-waivers/file").json()
    assert stored["waivers"][0]["justification"] == WAIVER["justification"]
    assert stored["waivers"][0]["expires"] == "2027-06-01"

    listing = {c["contract_id"]: c for c in client.get("/api/contracts").json()}
    assert listing["saved-waivers"]["waiver_count"] == 1
    assert listing["saved-waivers"]["valid"] is True


def test_save_contract_rejects_invalid_waiver_without_writing(client):
    contract = json.loads(json.dumps(CONTRACT_WITH_WAIVER))
    contract["contract_id"] = "bad-save"
    contract["waivers"][0]["justification"] = "short"  # < 10 chars
    resp = client.put("/api/contracts/bad-save", json={"data": contract})
    assert resp.status_code == 422
    assert "justification" in resp.json()["detail"]["message"].lower()
    # Nothing was written.
    assert client.get("/api/contracts/bad-save/file").status_code == 404
    assert not (client.project_dir / "contracts" / "bad-save.json").exists()


def test_save_contract_rejects_id_mismatch(client):
    contract = json.loads(json.dumps(CONTRACT_WITH_WAIVER))
    resp = client.put("/api/contracts/other-id", json={"data": contract})
    assert resp.status_code == 422
    assert "does not match" in resp.json()["detail"]


@pytest.mark.parametrize("bad_id", [
    "abc%00evil",
    "with space",
    "-leading-dash",
    "a" * 65,
])
def test_save_contract_malformed_id_rejected(client, bad_id):
    """Single-segment ids outside the strict pattern are rejected by the
    handler with 400 before anything is written."""
    contract = json.loads(json.dumps(CONTRACT_WITH_WAIVER))
    resp = client.put(f"/api/contracts/{bad_id}", json={"data": contract})
    assert resp.status_code == 400, bad_id
    assert "invalid contract id" in resp.json()["detail"]
    assert sorted(p.name for p in (client.project_dir / "contracts").iterdir()) == [
        "abilities.json"
    ]


@pytest.mark.parametrize("bad_id", [
    "..%2Fevil",
    "%2E%2E%2Fevil",
    "sub%2Fdir%2Fevil",
])
def test_save_contract_encoded_traversal_rejected(client, bad_id):
    """Encoded-slash ids decode to multi-segment paths that never reach the
    handler: the routing boundary rejects them (400/404/405 depending on the
    framework's partial-match machinery) and nothing is written anywhere."""
    contract = json.loads(json.dumps(CONTRACT_WITH_WAIVER))
    resp = client.put(f"/api/contracts/{bad_id}", json={"data": contract})
    assert resp.status_code in (400, 404, 405), bad_id
    contracts_dir = client.project_dir / "contracts"
    assert sorted(p.name for p in contracts_dir.iterdir()) == ["abilities.json"]
    # No stray files anywhere else in the project tree either.
    stray = [
        p for p in client.project_dir.rglob("*.json")
        if p.name not in ("abilities.json", "reactor-quest.json", "project.json")
        and p.parent.name not in ("versions",)
    ]
    assert not [p for p in stray if "evil" in p.name or "dir" in p.name]


# -- run detail: structured waiver records on waived verdicts (issue #2) -----


def test_run_detail_exposes_waiver_records(client):
    result = _run_scenario(client)
    assert result["verdict"] == "waived"  # mock regression is waived by the record
    run_id = result["run_id"]

    resp = client.get(f"/api/runs/{run_id}")
    assert resp.status_code == 200
    data = resp.json()
    verdicts = data["record"]["contract_results"][0]["verdicts"]
    waived = [v for v in verdicts if v["status"] == "waived"]
    assert waived, "expected a waived verdict"
    v = waived[0]
    waiver = v["waiver"]
    assert waiver is not None, "run detail must expose the structured waiver record"
    assert waiver["waiver_id"] == "w-scan-delayed"
    assert waiver["approved_by"] == "lead@outpost.dev"  # approver (issue #2)
    assert waiver["date"] == "2026-12-01"  # timestamp (issue #2)
    assert waiver["justification"] == WAIVER["justification"]  # reason (issue #2)
    assert waiver["expires"] == "2027-06-01"
    assert waiver["scope"]["fixture_tags"] == ["quest"]
    assert "waiver_note" in data  # honest source labelling


def test_run_detail_waiver_unresolvable_degrades_honestly(client):
    """If the contract file loses the waiver after the run, the verdict keeps
    its run-time details text and ``waiver`` is null — never fabricated."""
    result = _run_scenario(client)
    run_id = result["run_id"]

    contract_path = client.project_dir / "contracts" / "abilities.json"
    contract = json.loads(contract_path.read_text())
    contract["waivers"] = []
    contract_path.write_text(json.dumps(contract))

    data = client.get(f"/api/runs/{run_id}").json()
    v = data["record"]["contract_results"][0]["verdicts"][0]
    assert v["status"] == "waived"  # persisted run outcome is unchanged
    assert v["waiver"] is None
    assert "Unresolvable" in data["waiver_note"]
    # The run-time justification remains in the persisted details text.
    assert any("approved by lead@outpost.dev" in d for d in v["details"])


def test_run_detail_unknown_run_404(client):
    resp = client.get("/api/runs/does-not-exist")
    assert resp.status_code == 404


def test_expired_waiver_is_not_applied(client):
    """An expired waiver must not waive: the violation resurfaces (schema
    boundary + evaluator behaviour surfaced through the API)."""
    contract = json.loads(json.dumps(CONTRACT_WITH_WAIVER))
    contract["contract_id"] = "expired-waiver"
    contract["waivers"][0]["expires"] = "2020-01-01"
    resp = client.put("/api/contracts/expired-waiver", json={"data": contract})
    assert resp.status_code == 200

    scenario = json.loads(json.dumps(SCENARIO_DATA))
    scenario["scenario_id"] = "expired-waiver-run"
    scenario["contracts"] = ["expired-waiver.json"]
    (client.project_dir / "scenarios" / "expired-waiver-run.json").write_text(
        json.dumps(scenario)
    )

    resp = client.post("/api/runs", json={"scenario_id": "expired-waiver-run"})
    assert resp.status_code == 202
    job = _wait_for_job(client, resp.json()["job_id"])
    assert job["status"] == "succeeded", job.get("error")
    result = job["result"]
    assert result["verdict"] == "regression"  # waiver expired → violation resurfaces
    verdicts = result["contract_results"][0]["verdicts"]
    assert all(v["status"] == "violated" for v in verdicts)
    assert all(v["waiver_id"] is None for v in verdicts)