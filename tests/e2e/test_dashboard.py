"""End-to-end dashboard test: serve a real project and verify the built SPA
renders with live backend data (no placeholders), with no console/page errors.

Covers the visual contract builder + structured waiver editor (ADR 0009,
capability 3) and the waiver approver/timestamp/reason disclosure on run
detail (issue #2).

Skipped automatically when Playwright or a Chromium build is unavailable.

Run with:  .venv/bin/python -m pytest tests/e2e/test_dashboard.py -q
"""
from __future__ import annotations

import json
import pathlib
import re
import threading
import time

import pytest

from continuitylab.api import create_app
from continuitylab.config import Project
from continuitylab.core.models import LaunchSpec, VersionRef

REPO = pathlib.Path(__file__).resolve().parents[2]
DIST = REPO / "dashboard" / "dist"

CONTRACT = {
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

# A second contract whose single rule is covered by a *structured* waiver:
# approver, approval timestamp, reason, expiry and scope are all first-class
# fields (issue #2). The mock regressions build loses the "scan" ability on
# restore_power, so the superset rule is violated and the waiver applies.
WAIVED_CONTRACT = {
    "schema": "cl-contract/1",
    "contract_id": "abilities-waived",
    "title": "Ability preservation (waived)",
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
            "waiver_id": "w-scan-delayed",
            "rule_id": "abilities-superset",
            "justification": "v1.2 intentionally moves the scan ability to the reward track.",
            "approved_by": "waiver-lead@example.test",
            "date": "2026-12-01",
            "expires": "2027-06-01",
            "scope": {
                "version_pairs": [["game-1.0", "game-1.1"]],
                "fixture_tags": ["e2e"],
            },
        }
    ],
}

SCENARIO = {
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

WAIVED_SCENARIO = {
    **SCENARIO,
    "scenario_id": "reactor-quest-waived",
    "title": "Reactor quest continuation (waived)",
    "contracts": ["abilities-waived.json"],
    "check_save_reload": False,
}


def _playwright_available() -> bool:
    try:
        import playwright.sync_api  # noqa: F401
    except Exception:
        return False
    return DIST.joinpath("index.html").is_file()


pytestmark = pytest.mark.skipif(
    not _playwright_available(),
    reason="playwright + dashboard/dist not available",
)


@pytest.fixture(scope="module")
def served_project(tmp_path_factory):
    """Set up a project with real data and serve it.

    Yields a dict with the base URL and the ids of the regression run and the
    waived run. Note: the runs list orders by created_at at second granularity
    with a run_id tiebreak, so tests must not rely on row order.
    """
    import uvicorn
    from fastapi.testclient import TestClient

    proj_dir = tmp_path_factory.mktemp("dashproj") / "proj"
    project = Project.init(proj_dir, project_id="dash-e2e", name="Dashboard E2E")
    project.ensure_dirs()
    project.add_version(VersionRef(
        version_id="game-1.0", game_id="mock-game", label="v1.0", adapter="mock",
        launch=LaunchSpec(command=["true"]), metadata={"mock_regressions": "false"}))
    project.add_version(VersionRef(
        version_id="game-1.1", game_id="mock-game", label="v1.1", adapter="mock",
        launch=LaunchSpec(command=["true"]), metadata={"mock_regressions": "true"}))
    project.save_config()

    save = proj_dir.parent / "save.bin"
    save.write_bytes(b"DASH-E2E-SAVE")

    app = create_app(proj_dir)
    client = TestClient(app, base_url="http://127.0.0.1")
    client.post("/api/fixtures/import", json={
        "path": str(save), "fixture_id": "save-001", "game_version_id": "game-1.0",
        "schema_version": "1", "description": "e2e save", "tags": ["e2e"]})
    (proj_dir / "contracts").mkdir(exist_ok=True)
    (proj_dir / "contracts" / "abilities.json").write_text(json.dumps(CONTRACT))
    (proj_dir / "contracts" / "abilities-waived.json").write_text(json.dumps(WAIVED_CONTRACT))
    (proj_dir / "scenarios").mkdir(exist_ok=True)
    (proj_dir / "scenarios" / "reactor-quest.json").write_text(json.dumps(SCENARIO))
    (proj_dir / "scenarios" / "reactor-quest-waived.json").write_text(json.dumps(WAIVED_SCENARIO))

    def wait_job(job_id: str) -> dict:
        for _ in range(300):
            j = client.get(f"/api/jobs/{job_id}?include_events=true").json()
            if j["status"] in ("succeeded", "failed", "cancelled"):
                return j
            time.sleep(0.1)
        raise RuntimeError(f"job {job_id} did not finish")

    # Waived run first, regression run second (order does not matter; tests
    # locate rows by scenario id or navigate by run id).
    waived_job = wait_job(
        client.post("/api/runs", json={"scenario_id": "reactor-quest-waived"}).json()["job_id"])
    assert waived_job["status"] == "succeeded", waived_job.get("error")
    waived_result = waived_job["result"]
    assert waived_result["verdict"] == "waived", (
        f"expected the waiver to apply, got {waived_result['verdict']!r}"
    )
    waived_run_id = waived_result["run_id"]

    regression_job = wait_job(
        client.post("/api/runs", json={"scenario_id": "reactor-quest", "minimise": True}).json()["job_id"])
    assert regression_job["status"] == "succeeded", regression_job.get("error")
    regression_run_id = regression_job["result"]["run_id"]

    wait_job(client.post("/api/explore", json={"scenario_id": "reactor-quest"}).json()["job_id"])

    config = uvicorn.Config(app, host="127.0.0.1", port=8899, log_level="warning")
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    for _ in range(100):
        try:
            import httpx
            httpx.get("http://127.0.0.1:8899/api/health", timeout=1.0)
            break
        except Exception:
            time.sleep(0.1)
    yield {
        "base": "http://127.0.0.1:8899",
        "regression_run_id": regression_run_id,
        "waived_run_id": waived_run_id,
        "proj_dir": str(proj_dir),
    }
    server.should_exit = True
    thread.join(timeout=5)


def test_dashboard_renders_with_real_data(served_project):
    from playwright.sync_api import sync_playwright

    base = served_project["base"]
    console_errors: list[str] = []
    page_errors: list[str] = []

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": 1280, "height": 900})
        page.on("console", lambda m: console_errors.append(m.text) if m.type == "error" else None)
        page.on("pageerror", lambda e: page_errors.append(str(e)))

        page.goto(base + "/#/overview", wait_until="networkidle")
        page.wait_for_selector(".brand-name", timeout=10000)
        assert page.text_content(".brand-name") == "ContinuityLab"
        assert page.locator(".nav-item").count() >= 8
        assert page.locator(".stat").count() >= 5

        page.goto(base + "/#/runs", wait_until="networkidle")
        page.wait_for_timeout(500)
        assert page.locator(".table tbody tr").count() >= 1

        # The runs list orders by created_at (second granularity) with a
        # run_id tiebreak, so row order is not deterministic once a waived run
        # exists; target the regression run's row explicitly.
        regression_row = page.locator(".table tbody tr").filter(
            has_text=re.compile(r"reactor-quest(?!-waived)")
        ).first
        regression_row.click()
        page.wait_for_timeout(700)
        assert "regression" in (page.text_content("h1") or "").lower()
        assert page.locator("text=Minimised reproduction").count() >= 1
        assert page.locator("text=craft_coil").count() >= 1

        page.goto(base + "/#/fixtures", wait_until="networkidle")
        page.wait_for_timeout(400)
        assert page.locator(".table tbody tr").count() >= 1

        page.goto(base + "/#/contracts", wait_until="networkidle")
        page.wait_for_timeout(900)
        # Strict: the success banner reads "✓ Valid contract"; a substring match
        # on "Valid contract" would also hit "invalid contract file" errors.
        result_text = page.locator(".validate-result").inner_text()
        assert "Valid contract" in result_text and "invalid" not in result_text.lower()

        page.goto(base + "/#/settings", wait_until="networkidle")
        page.wait_for_timeout(400)
        assert page.locator("text=Storage paths").count() >= 1

        browser.close()

    assert not page_errors, f"page errors: {page_errors}"
    assert not console_errors, f"console errors: {console_errors}"


def test_contract_builder_flow(served_project):
    """Build + validate + waive + save a contract entirely through the UI."""
    from playwright.sync_api import sync_playwright

    base = served_project["base"]
    console_errors: list[str] = []
    page_errors: list[str] = []

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": 1400, "height": 1000})
        page.on("console", lambda m: console_errors.append(m.text) if m.type == "error" else None)
        page.on("pageerror", lambda e: page_errors.append(str(e)))

        page.goto(base + "/#/contracts", wait_until="networkidle")
        page.wait_for_timeout(900)

        # The builder starts from a valid template; live validation confirms it.
        page.wait_for_function(
            "() => document.querySelector('.validate-result')?.textContent?.includes('Valid contract')",
            timeout=10000,
        )

        # Path autocomplete is fed by the persisted-runs endpoint.
        page.get_by_label("Game used for path autocomplete candidates").select_option("mock-game")
        page.locator(".field-hint", has_text="from persisted runs").first.wait_for(timeout=10000)

        # Identity: give the new contract its own id.
        page.get_by_label("Contract id", exact=True).fill("e2e-built")

        # Rule 1: rename it and drive the path combobox with the keyboard/mouse.
        page.get_by_label("Rule id", exact=True).fill("e2e-rule")
        baseline = page.get_by_label("Baseline path (list)", exact=True)
        baseline.fill("abilities")
        options = page.locator(".path-suggestions li")
        options.first.wait_for(timeout=10000)
        assert options.count() >= 1
        assert "abilities.unlocked" in options.first.inner_text()
        options.first.click()
        assert baseline.input_value() == "abilities.unlocked"
        candidate = page.get_by_label("Candidate path (list)", exact=True)
        candidate.fill("abilities.unlocked")

        # The JSON escape hatch reflects the form and round-trips.
        page.get_by_role("tab", name="JSON").click()
        json_text = page.locator("#builder-json").input_value()
        assert "e2e-built" in json_text and "e2e-rule" in json_text
        page.get_by_role("tab", name="Form").click()

        # Structured waiver: approver + timestamp + reason (+ expiry/scope).
        page.get_by_role("button", name="+ Add waiver").click()
        page.get_by_label("Waiver id", exact=True).fill("w-e2e-scan")
        page.get_by_label("Rule", exact=True).select_option("e2e-rule")
        page.get_by_label("Approved by (approver)", exact=True).fill("e2e-approver@example.test")
        page.get_by_label("Approval date (timestamp)", exact=True).fill("2026-12-05")
        page.get_by_label("Reason (justification)", exact=True).fill(
            "E2E: scan moves to the reward track in v1.2."
        )

        # Wait for the debounced live validation to accept the waiver.
        page.wait_for_function(
            "() => document.querySelector('.validate-result')?.textContent?.includes('Valid contract')",
            timeout=10000,
        )

        # Save through the API-backed button.
        page.get_by_role("button", name="Save", exact=True).click()
        page.locator(".save-result", has_text="Saved to contracts/e2e-built.json").wait_for(timeout=10000)

        # The registered list refreshes and shows the new contract.
        page.locator(".table tbody tr", has_text="e2e-built").first.wait_for(timeout=10000)

        # The saved file is retrievable and carries the structured waiver.
        import httpx
        stored = httpx.get(base + "/api/contracts/e2e-built/file", timeout=5.0).json()
        assert stored["contract_id"] == "e2e-built"
        waiver = stored["waivers"][0]
        assert waiver["approved_by"] == "e2e-approver@example.test"
        assert waiver["date"] == "2026-12-05"
        assert waiver["justification"].startswith("E2E: scan moves")

        browser.close()

    assert not page_errors, f"page errors: {page_errors}"
    assert not console_errors, f"console errors: {console_errors}"


def test_waiver_disclosure_on_run_detail(served_project):
    """Issue #2: run detail shows approver, timestamp and reason for waived
    verdicts, sourced from the structured waiver record."""
    from playwright.sync_api import sync_playwright

    base = served_project["base"]
    run_id = served_project["waived_run_id"]
    console_errors: list[str] = []
    page_errors: list[str] = []

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": 1280, "height": 900})
        page.on("console", lambda m: console_errors.append(m.text) if m.type == "error" else None)
        page.on("pageerror", lambda e: page_errors.append(str(e)))

        page.goto(f"{base}/#/runs/{run_id}", wait_until="networkidle")
        page.wait_for_timeout(700)

        # The run itself is waived (the violation was explicitly approved).
        assert "waived" in (page.text_content("h1") or "").lower()

        # Open the waiver disclosure on the waived verdict row.
        summary = page.locator("details.waiver-details summary").first
        summary.wait_for(timeout=10000)
        assert "w-scan-delayed" in summary.inner_text()
        summary.click()

        details = page.locator("details.waiver-details[open]").first
        text = details.inner_text()
        # Approver, approval timestamp and reason are all visible.
        assert "waiver-lead@example.test" in text
        assert "2026-12-01" in text
        assert "v1.2 intentionally moves the scan ability to the reward track." in text
        assert "2027-06-01" in text  # expiry
        assert "game-1.0→game-1.1" in text  # scope version pair
        assert "e2e" in text  # scope fixture tag

        # The honest source note for the read-time join is shown.
        assert page.locator("text=waiver record").count() >= 1

        browser.close()

    assert not page_errors, f"page errors: {page_errors}"
    assert not console_errors, f"console errors: {console_errors}"