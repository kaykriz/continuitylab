"""Regression tests: HTML/markdown report escaping of user-controlled strings.

Review finding R-03 (v0.2.0): the self-contained HTML report is opened from
file:// and embeds run metadata, scenario titles, contract ids, waiver
justifications and approver strings. These tests inject markup payloads into
every user-controlled field that reaches the report and assert the HTML output
escapes them (no executable script tags, no attribute breakout), and that the
markdown escape helper neutralises structural characters.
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

PAYLOAD_TITLE = '<script>alert("xss")</script>'
PAYLOAD_REASON = '"><img src=x onerror=alert(1)>'

SCENARIO_DATA = {
    "schema": "cl-scenario/1",
    "scenario_id": "escape-quest",
    "title": PAYLOAD_TITLE,
    "fixture_id": "save-001",
    "baseline_version_id": "game-1.0",
    "candidate_version_id": "game-1.1",
    "actions": [
        {"action_id": "collect_scrap"},
        {"action_id": "collect_scrap"},
        {"action_id": "craft_coil", "params": {"amount": 1}},
        {"action_id": "restore_power"},
    ],
    "contracts": ["escape.json"],
    "check_save_reload": True,
}

CONTRACT_DATA = {
    "schema": "cl-contract/1",
    "contract_id": "escape",
    "title": PAYLOAD_TITLE,
    "rules": [
        {
            "kind": "set_compare",
            "rule_id": "abilities-superset",
            "set_op": "superset",
            "baseline_path": "abilities.unlocked",
            "candidate_path": "abilities.unlocked",
        }
    ],
    "waivers": [
        {
            "waiver_id": "w-escape",
            "rule_id": "abilities-superset",
            "justification": PAYLOAD_REASON,
            "approved_by": PAYLOAD_TITLE,
            "date": date.today().isoformat(),
            "expires": None,
        }
    ],
}


@pytest.fixture()
def client(tmp_path: Path):
    project_dir = tmp_path / "proj"
    project = Project.init(project_dir, project_id="escape-lab", name="Escape Lab")
    project.ensure_dirs()
    (project_dir / "scenarios").mkdir(exist_ok=True)
    (project_dir / "contracts").mkdir(exist_ok=True)
    (project_dir / "scenarios" / "escape-quest.json").write_text(json.dumps(SCENARIO_DATA))
    (project_dir / "contracts" / "escape.json").write_text(json.dumps(CONTRACT_DATA))
    save = tmp_path / "save.bin"
    save.write_bytes(b"ESCAPE-LAB-SAVE")

    from continuitylab.core.models import LaunchSpec, VersionRef
    from continuitylab.services import ProjectServices

    services = ProjectServices(project)
    for vid, meta in (
        ("game-1.0", {"mock_regressions": "false"}),
        ("game-1.1", {"mock_regressions": "true"}),
    ):
        services.add_version(VersionRef(
            version_id=vid, game_id="mock-game", label=vid, adapter="mock",
            launch=LaunchSpec(command=["true"]), metadata=meta,
        ))
    services.fixtures.import_fixture(
        save, fixture_id="save-001", game_version_id="game-1.0",
        schema_version="1", description="escape lab save", tags=["quest"],
    )
    services.close()

    app = create_app(project_dir)
    with TestClient(app, base_url="http://127.0.0.1") as c:
        yield c


def _wait_for_job(client: TestClient, job_id: str, timeout: float = 60.0) -> dict:
    deadline = time.time() + timeout
    while time.time() < deadline:
        data = client.get(f"/api/jobs/{job_id}").json()
        if data["status"] in ("succeeded", "failed", "cancelled"):
            return data
        time.sleep(0.05)
    pytest.fail(f"job {job_id} did not finish within {timeout}s")


def _run(client: TestClient) -> str:
    resp = client.post("/api/runs", json={"scenario_id": "escape-quest", "minimise": False})
    assert resp.status_code in (200, 201, 202), resp.text
    _wait_for_job(client, resp.json()["job_id"])
    return resp.json()["run_id"]


def test_html_report_escapes_markup_payloads(client):
    run_id = _run(client)
    resp = client.get(f"/api/reports/{run_id}.html")
    assert resp.status_code == 200
    html = resp.text
    # The report embeds its own inline <script> (self-contained JS); what must
    # not survive is the *payload*: user-controlled strings appear escaped only.
    assert PAYLOAD_TITLE not in html
    assert "&lt;script&gt;" in html
    # Attribute breakout sequence must not survive raw.
    assert '"><img' not in html
    assert PAYLOAD_REASON not in html


def test_markdown_escape_neutralises_structural_characters():
    from continuitylab.reports.generator import _md_escape

    payload = "| broken | cell `code` *bold* _under_ [link] \\ back\nnewline"
    escaped = _md_escape(payload)
    assert "\\|" in escaped
    assert "\\`" in escaped
    assert "\\*" in escaped
    assert "\\_" in escaped
    assert "\\[" in escaped
    assert "\\\\" in escaped
    assert "\n" not in escaped


def test_legacy_report_endpoint_escapes_too(client):
    run_id = _run(client)
    resp = client.get(f"/api/runs/{run_id}/report.html")
    assert resp.status_code == 200
    assert PAYLOAD_TITLE not in resp.text
    assert PAYLOAD_REASON not in resp.text