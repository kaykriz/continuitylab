"""Phase 2 API integration tests (track-engine2): determinism, matrix,
history, self-contained reports, job cancellation.

Every endpoint is exercised against the live FastAPI app (TestClient) with
mock-adapter versions — no Godot binary required. Contract shapes pinned here
are the ones the dashboard track consumes.
"""
from __future__ import annotations

import json
import time
from datetime import date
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
        {"action_id": "collect_scrap"},
        {"action_id": "craft_coil", "params": {"amount": 1}},
        {"action_id": "restore_power"},
    ],
    "contracts": ["abilities.json"],
    "check_save_reload": True,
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

WAIVER_CONTRACT_DATA = {
    **CONTRACT_DATA,
    "waivers": [
        {
            "waiver_id": "w-scan-delayed",
            "rule_id": "abilities-superset",
            "justification": "v1.1 intentionally moves the scan ability; tracked in issue #42.",
            "approved_by": "qa@example.dev",
            "date": date.today().isoformat(),
            "expires": None,
        }
    ],
}


@pytest.fixture()
def client(tmp_path: Path):
    project_dir = tmp_path / "proj"
    project = Project.init(project_dir, project_id="phase2-api", name="Phase 2 API")
    project.ensure_dirs()
    (project_dir / "scenarios").mkdir(exist_ok=True)
    (project_dir / "contracts").mkdir(exist_ok=True)
    (project_dir / "scenarios" / "reactor-quest.json").write_text(json.dumps(SCENARIO_DATA))
    (project_dir / "contracts" / "abilities.json").write_text(json.dumps(CONTRACT_DATA))
    save = tmp_path / "save.bin"
    save.write_bytes(b"PHASE2-API-SAVE")

    from continuitylab.core.models import LaunchSpec, VersionRef
    from continuitylab.services import ProjectServices

    services = ProjectServices(project)
    for vid, meta in (
        ("game-1.0", {"mock_regressions": "false"}),
        ("game-1.1", {"mock_regressions": "true"}),
        # Non-deterministic candidate (unstable substrate).
        ("game-1.2", {"mock_regressions": "false", "mock_nondeterminism": "true"}),
        # Slow candidate: enough request delay to cancel mid-run.
        ("game-slow", {"mock_regressions": "false", "mock_request_delay": "0.25"}),
    ):
        services.add_version(VersionRef(
            version_id=vid, game_id="mock-game", label=vid, adapter="mock",
            launch=LaunchSpec(command=["true"]), metadata=meta,
        ))
    services.fixtures.import_fixture(
        save, fixture_id="save-001", game_version_id="game-1.0",
        schema_version="1", description="phase2 api save", tags=["quest"],
    )
    save2 = tmp_path / "save2.json"
    save2.write_text(json.dumps({
        "quests": {"q_reactor": {"status": "active", "stage": 2}},
        "marker": "second-save",
    }))
    services.fixtures.import_fixture(
        save2, fixture_id="save-002", game_version_id="game-1.0",
        schema_version="1", description="second save", tags=["quest"],
    )
    services.close()

    app = create_app(project_dir)
    with TestClient(app, base_url="http://127.0.0.1") as c:
        yield c


def _wait_for_job(client: TestClient, job_id: str, timeout: float = 60.0,
                  terminal=("succeeded", "failed", "cancelled")) -> dict:
    deadline = time.time() + timeout
    while time.time() < deadline:
        data = client.get(f"/api/jobs/{job_id}").json()
        if data["status"] in terminal:
            return data
        time.sleep(0.05)
    pytest.fail(f"job {job_id} did not finish within {timeout}s")


# ---------------------------------------------------------------------------
# determinism substrate (capability 9)
# ---------------------------------------------------------------------------


def test_determinism_run_deterministic(client):
    resp = client.post("/api/determinism/run", json={
        "version_id": "game-1.0", "fixture_id": "save-001", "repeats": 3,
    })
    assert resp.status_code == 202
    job_id = resp.json()["job_id"]
    job = _wait_for_job(client, job_id)
    assert job["status"] == "succeeded"
    result = job["result"]
    # Agreed contract shape.
    assert result["deterministic"] is True
    assert result["unstable_paths"] == []
    assert result["repeats"] == 3
    assert result["verdict"] == "deterministic"


def test_determinism_run_unstable_substrate(client):
    resp = client.post("/api/determinism/run", json={
        "version_id": "game-1.2", "fixture_id": "save-001", "repeats": 3,
    })
    job = _wait_for_job(client, resp.json()["job_id"])
    result = job["result"]
    assert result["deterministic"] is False
    assert result["verdict"] == "unstable"
    paths = {e["path"] for e in result["unstable_paths"]}
    assert "mock_tick" in paths
    entry = next(e for e in result["unstable_paths"] if e["path"] == "mock_tick")
    assert len(entry["hashes"]) == 3


def test_determinism_run_with_scenario(client):
    resp = client.post("/api/determinism/run", json={
        "version_id": "game-1.0", "fixture_id": "save-001",
        "scenario_id": "reactor-quest", "repeats": 2,
    })
    job = _wait_for_job(client, resp.json()["job_id"])
    assert job["result"]["deterministic"] is True
    assert job["result"]["scenario_id"] == "reactor-quest"


def test_determinism_validation_errors(client):
    # repeats < 2 -> 422 (pydantic)
    resp = client.post("/api/determinism/run", json={
        "version_id": "game-1.0", "fixture_id": "save-001", "repeats": 1,
    })
    assert resp.status_code == 422
    # traversal-safe ids -> 400
    resp = client.post("/api/determinism/run", json={
        "version_id": "../../etc/passwd", "fixture_id": "save-001",
    })
    assert resp.status_code == 400
    resp = client.post("/api/determinism/run", json={
        "version_id": "game-1.0", "fixture_id": "a\x00b",
    })
    assert resp.status_code == 400
    # unknown version / fixture -> 404
    resp = client.post("/api/determinism/run", json={
        "version_id": "nope", "fixture_id": "save-001",
    })
    assert resp.status_code == 404
    resp = client.post("/api/determinism/run", json={
        "version_id": "game-1.0", "fixture_id": "nope",
    })
    assert resp.status_code == 404
    # unknown scenario -> 404
    resp = client.post("/api/determinism/run", json={
        "version_id": "game-1.0", "fixture_id": "save-001",
        "scenario_id": "nope",
    })
    assert resp.status_code == 404
    # project mismatch -> 422
    resp = client.post("/api/determinism/run", json={
        "project": "some-other-project", "version_id": "game-1.0",
        "fixture_id": "save-001",
    })
    assert resp.status_code == 422


# ---------------------------------------------------------------------------
# matrix runs (capability 7)
# ---------------------------------------------------------------------------


def test_matrix_run_end_to_end(client):
    resp = client.post("/api/matrix/runs", json={
        "scenario_id": "reactor-quest",
        "fixture_ids": ["save-001", "save-002"],
        "baseline_version": "game-1.0",
        "candidate_version": "game-1.1",
    })
    assert resp.status_code == 202
    matrix_id = resp.json()["matrix_id"]
    job = _wait_for_job(client, resp.json()["job_id"])
    assert job["status"] == "succeeded"
    detail = client.get(f"/api/matrix/runs/{matrix_id}").json()
    # Agreed contract shape.
    assert len(detail["cells"]) == 2
    for cell in detail["cells"]:
        assert cell["verdict"] in ("pass", "waived", "regression", "inconclusive")
    summary = detail["summary"]
    assert set(summary) == {"passed", "waived", "regressed", "inconclusive"}
    assert summary["passed"] + summary["waived"] + summary["regressed"] \
        + summary["inconclusive"] == 2
    assert detail["deterministic_substrate"] is True
    # The regressing candidate must produce at least one regression cell.
    assert summary["regressed"] >= 1
    regressed = [c for c in detail["cells"] if c["verdict"] == "regression"]
    assert all(c.get("regression_paths") for c in regressed)
    # List endpoint includes the run.
    listing = client.get("/api/matrix/runs").json()
    assert any(r["matrix_id"] == matrix_id for r in listing)


def test_matrix_unstable_substrate_refuses_verdicts(client):
    resp = client.post("/api/matrix/runs", json={
        "scenario_id": "reactor-quest",
        "fixture_ids": ["save-001"],
        "baseline_version": "game-1.0",
        "candidate_version": "game-1.2",  # non-deterministic
    })
    job = _wait_for_job(client, resp.json()["job_id"])
    detail = client.get(f"/api/matrix/runs/{resp.json()['matrix_id']}").json()
    assert detail["deterministic_substrate"] is False
    assert detail["summary"] == {"passed": 0, "waived": 0, "regressed": 0,
                                 "inconclusive": 1}
    assert detail["cells"][0]["verdict"] == "inconclusive"
    assert detail["cells"][0].get("reason")


def test_matrix_validation_errors(client):
    base = {
        "scenario_id": "reactor-quest",
        "fixture_ids": ["save-001"],
        "baseline_version": "game-1.0",
        "candidate_version": "game-1.1",
    }
    resp = client.post("/api/matrix/runs", json={**base, "fixture_ids": []})
    assert resp.status_code == 422
    resp = client.post("/api/matrix/runs", json={**base, "fixture_ids": ["../x"]})
    assert resp.status_code == 400
    resp = client.post("/api/matrix/runs", json={**base, "fixture_ids": ["nope"]})
    assert resp.status_code == 404
    resp = client.post("/api/matrix/runs", json={**base, "baseline_version": "nope"})
    assert resp.status_code == 404
    resp = client.post("/api/matrix/runs", json={**base, "scenario_id": "nope"})
    assert resp.status_code == 404
    resp = client.get("/api/matrix/runs/..%2F..%2Fsecret")
    assert resp.status_code in (400, 404)


def test_matrix_unknown_id_404(client):
    resp = client.get("/api/matrix/runs/matrix-doesnotexist")
    assert resp.status_code == 404


# ---------------------------------------------------------------------------
# compatibility history (capability 8)
# ---------------------------------------------------------------------------


def test_history_endpoint(client):
    # Produce a run so the history table has a row.
    resp = client.post("/api/runs", json={
        "scenario_id": "reactor-quest", "minimise": False,
    })
    _wait_for_job(client, resp.json()["job_id"])
    rows = client.get("/api/history", params={"game_id": "mock-game"}).json()
    assert isinstance(rows, list) and rows
    row = rows[0]
    assert set(row) == {"version_id", "fixture_id", "verdict", "run_id", "created_at"}
    # Unknown game -> 404; missing param -> 422; malformed id -> 400.
    assert client.get("/api/history", params={"game_id": "no-such-game"}).status_code == 404
    assert client.get("/api/history").status_code == 422
    assert client.get("/api/history", params={"game_id": "../x"}).status_code == 400


# ---------------------------------------------------------------------------
# self-contained HTML reports (capability 10)
# ---------------------------------------------------------------------------


def _run_and_get(client: TestClient, contract_data: dict | None = None) -> str:
    if contract_data is not None:
        client.post("/api/contracts", json={"data": contract_data}) \
            if False else None  # contracts are file-based; write via project dir
    resp = client.post("/api/runs", json={
        "scenario_id": "reactor-quest", "minimise": False,
    })
    run_id = resp.json()["run_id"]
    _wait_for_job(client, resp.json()["job_id"])
    return run_id


def test_self_contained_report_html(client):
    run_id = _run_and_get(client)
    resp = client.get(f"/api/reports/{run_id}.html")
    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("text/html")
    body = resp.text
    # Self-contained: no external resource references of any kind.
    for marker in ("<script src", "<link ", "href=\"http", "src=\"http",
                   "url(http", "fetch(", "XMLHttpRequest", "import("):
        assert marker not in body, f"external reference found: {marker}"
    # Content present: run metadata, verdict banner, contract results.
    assert run_id in body
    assert "REGRESSION DETECTED" in body or "PASS" in body
    assert "Contract results" in body
    # The legacy route still works.
    legacy = client.get(f"/api/runs/{run_id}/report.html")
    assert legacy.status_code == 200


def test_report_html_joins_waiver_records(tmp_path: Path):
    """A waived run's report embeds the structured waiver record (approver,
    date, justification) joined from the current contract file."""
    project_dir = tmp_path / "proj-waiver"
    project = Project.init(project_dir, project_id="waiver-report", name="Waiver Report")
    project.ensure_dirs()
    (project_dir / "scenarios").mkdir(exist_ok=True)
    (project_dir / "contracts").mkdir(exist_ok=True)
    (project_dir / "scenarios" / "reactor-quest.json").write_text(json.dumps(SCENARIO_DATA))
    (project_dir / "contracts" / "abilities.json").write_text(
        json.dumps(WAIVER_CONTRACT_DATA)
    )
    save = tmp_path / "save.bin"
    save.write_bytes(b"WAIVER-REPORT-SAVE")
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
        schema_version="1", description="waiver save", tags=["quest"],
    )
    services.close()

    app = create_app(project_dir)
    with TestClient(app, base_url="http://127.0.0.1") as c:
        resp = c.post("/api/runs", json={"scenario_id": "reactor-quest",
                                         "minimise": False})
        run_id = resp.json()["run_id"]
        _wait_for_job(c, resp.json()["job_id"])
        body = c.get(f"/api/reports/{run_id}.html").text
        assert "Waiver records" in body
        assert "w-scan-delayed" in body
        assert "qa@example.dev" in body  # approver joined from the contract file
        assert "WAIVER DETECTED" in body or "PASS (WAIVED CHANGES)" in body


def test_report_html_unknown_run_404(client):
    assert client.get("/api/reports/run-nope.html").status_code == 404
    # Traversal-safe ids: encoded slashes never reach the filesystem — the
    # request is rejected (400) or never matches the route (404). Either way
    # it is not a 2xx and no path outside the museum is touched.
    assert client.get("/api/reports/..%2F..%2Fx.html").status_code in (400, 404)


# ---------------------------------------------------------------------------
# job cancellation (audit §3 item 8)
# ---------------------------------------------------------------------------


def test_cancel_running_job(client):
    # game-slow has a 0.25s request delay: the run takes long enough to cancel.
    resp = client.post("/api/runs", json={
        "scenario_id": "reactor-quest", "minimise": False,
    })
    # The scenario pins candidate game-1.1 (fast); submit a matrix on game-slow
    # instead to get a cancellable long-running job.
    resp = client.post("/api/matrix/runs", json={
        "scenario_id": "reactor-quest",
        "fixture_ids": ["save-001", "save-002"],
        "baseline_version": "game-1.0",
        "candidate_version": "game-slow",
    })
    job_id = resp.json()["job_id"]
    # Wait until the job is actually running.
    deadline = time.time() + 10
    while time.time() < deadline:
        status = client.get(f"/api/jobs/{job_id}").json()["status"]
        if status in ("running", "cancelling", "cancelled"):
            break
        time.sleep(0.05)
    cancel_resp = client.post(f"/api/jobs/{job_id}/cancel")
    assert cancel_resp.status_code == 202
    assert cancel_resp.json()["status"] in ("cancelling", "cancelled")
    job = _wait_for_job(client, job_id)
    assert job["status"] == "cancelled"
    # The matrix record is persisted honestly: cancelled, not completed.
    matrix_id = resp.json()["matrix_id"]
    record = client.get(f"/api/matrix/runs/{matrix_id}").json()
    assert record["status"] == "cancelled"
    assert any(c["verdict"] == "cancelled" for c in record["cells"]) \
        or record["cancelled_fixtures"]


def test_cancel_unknown_job_404(client):
    assert client.post("/api/jobs/nope/cancel").status_code == 404


def test_cancel_finished_job_409(client):
    resp = client.post("/api/determinism/run", json={
        "version_id": "game-1.0", "fixture_id": "save-001", "repeats": 2,
    })
    job_id = resp.json()["job_id"]
    _wait_for_job(client, job_id)
    resp = client.post(f"/api/jobs/{job_id}/cancel")
    assert resp.status_code == 409
    assert resp.json()["detail"]["status"] == "succeeded"


def test_oversize_body_413(client):
    big = "x" * (5 * 1024 * 1024)
    resp = client.post("/api/matrix/runs", json={
        "scenario_id": "reactor-quest", "fixture_ids": ["save-001"],
        "baseline_version": "game-1.0", "candidate_version": "game-1.1",
        "padding": big,
    })
    assert resp.status_code == 413