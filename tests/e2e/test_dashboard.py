"""End-to-end dashboard test: serve a real project and verify the built SPA
renders with live backend data (no placeholders), with no console/page errors.

Covers the visual contract builder + structured waiver editor (ADR 0009,
capability 3), the waiver approver/timestamp/reason disclosure on run detail
(issue #2), and the Phase-2 views (capabilities 6, 7, 8, 10 + cancellation):
compatibility history, matrix runs with the honest determinism-substrate
banner, the quest dependency graph (React Flow + keyboard-accessible list),
the run-detail report download link, and the cancel control on running jobs.

Phase-2 backend endpoints (history / matrix / reports / cancel) are owned by
the engine track. Every Phase-2 test probes the served app's OpenAPI schema
and branches: when an endpoint is present the full behaviour is asserted
against live data; when it is absent the view's honest "not available in this
server build" state is asserted instead. Nothing is ever claimed that the
server did not confirm.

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

# ---------------------------------------------------------------------------
# Phase 2 (v0.2.0-alpha): capabilities 6, 7, 8, 10 + cancellation control.
#
# The Phase-2 backend endpoints are owned by the engine track. Each test
# probes the served app's OpenAPI schema first and branches:
#   * endpoint present  -> assert the full behaviour against live data;
#   * endpoint absent   -> assert the view's honest "not available" state.
# ---------------------------------------------------------------------------


def _openapi_paths(base: str) -> set[str]:
    """The set of path templates the served app actually exposes."""
    import httpx

    spec = httpx.get(base + "/openapi.json", timeout=10.0).json()
    return set(spec.get("paths", {}).keys())


def _has_cancel_endpoint(paths: set[str]) -> bool:
    return any("/api/jobs/" in p and p.endswith("/cancel") for p in paths)


def _quest_observations(base: str) -> dict[str, dict]:
    """Quest observations from the most recent runs (same derivation the
    quest-graph view uses): the "quests" key inside run step observations."""
    import httpx

    runs = httpx.get(base + "/api/runs?limit=10", timeout=10.0).json()
    for run in runs[:10]:
        detail = httpx.get(base + f"/api/runs/{run['run_id']}", timeout=10.0).json()
        quests: dict[str, dict] = {}
        for step in detail.get("record", {}).get("steps", []):
            for side in ("candidate_observation", "baseline_observation"):
                q = (step.get(side) or {}).get("quests")
                if isinstance(q, dict):
                    for qid, val in q.items():
                        if isinstance(val, dict):
                            quests[qid] = val
        if quests:
            return quests
    return {}


def test_history_view(served_project):
    """Capability 8: compatibility history renders per-game verdict rows
    from /api/history, with links to runs — or an honest unavailable state."""
    from playwright.sync_api import sync_playwright

    base = served_project["base"]
    paths = _openapi_paths(base)
    history_available = "/api/history" in paths
    console_errors: list[str] = []
    page_errors: list[str] = []

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": 1280, "height": 900})
        page.on("console", lambda m: console_errors.append(m.text) if m.type == "error" else None)
        page.on("pageerror", lambda e: page_errors.append(str(e)))

        page.goto(base + "/#/history", wait_until="networkidle")
        page.wait_for_timeout(800)
        assert "compatibility history" in (page.text_content("h1") or "").lower()

        if history_available:
            # Live data: the fixture's completed runs wrote ledger rows.
            page.wait_for_selector(".history-table tbody tr", timeout=15000)
            assert page.locator(".history-table tbody tr").count() >= 1
            # Rows carry recognisable data: at least one verdict badge or run
            # link (the row shape is engine-defined; missing fields render as
            # "—" rather than being invented).
            badges = page.locator(".history-table .badge").count()
            run_links = page.locator(".history-table a[href^='#/runs/']").count()
            assert badges + run_links >= 1, "history rows carried no verdict/run data"
        else:
            # Honest unavailability — not a fake empty ledger.
            page.wait_for_selector(
                "text=not available in this server build", timeout=15000
            )

        browser.close()

    assert not page_errors, f"page errors: {page_errors}"
    assert not console_errors, f"console errors: {console_errors}"


def test_matrix_view(served_project):
    """Capability 7 (ADR 0011): launch a matrix run through the UI, verify
    the job progress, the per-cell verdict grid and the honest substrate
    banner — or the honest unavailable state when the endpoint is absent."""
    from playwright.sync_api import sync_playwright

    base = served_project["base"]
    paths = _openapi_paths(base)
    matrix_available = "/api/matrix/runs" in paths
    console_errors: list[str] = []
    page_errors: list[str] = []

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": 1280, "height": 900})
        page.on("console", lambda m: console_errors.append(m.text) if m.type == "error" else None)
        page.on("pageerror", lambda e: page_errors.append(str(e)))

        page.goto(base + "/#/matrix", wait_until="networkidle")
        page.wait_for_timeout(700)
        assert "matrix runs" in (page.text_content("h1") or "").lower()

        if not matrix_available:
            # Honest unavailability: launching must surface the missing
            # endpoint, and the previous-runs list must not fake data.
            page.get_by_label("Matrix scenario").select_option("reactor-quest")
            page.get_by_label("Fixture save-001").check()
            page.get_by_label("Baseline version").select_option("game-1.0")
            page.get_by_label("Candidate version").select_option("game-1.1")
            page.get_by_role("button", name="Launch matrix run").click()
            page.wait_for_selector(".error-box", timeout=15000)
            assert "not available in this server build" in page.locator(".error-box").inner_text()
            page.locator("text=Previous matrix runs").wait_for(timeout=10000)
            browser.close()
            assert not page_errors, f"page errors: {page_errors}"
            assert not console_errors, f"console errors: {console_errors}"
            return

        # -- endpoint present: full flow ------------------------------------
        page.get_by_label("Matrix scenario").select_option("reactor-quest")
        page.get_by_label("Fixture save-001").check()
        page.get_by_label("Baseline version").select_option("game-1.0")
        page.get_by_label("Candidate version").select_option("game-1.1")
        page.get_by_role("button", name="Launch matrix run").click()

        # The launch must either start a job or fail honestly.
        page.wait_for_selector(".job-head, .error-box", timeout=20000)
        if page.locator(".job-head").count() == 0:
            pytest.fail(f"matrix launch failed: {page.locator('.error-box').inner_text()}")

        # Job progress is visible; wait for a terminal status. (textContent,
        # not inner_text: the .badge CSS applies text-transform: capitalize,
        # which inner_text would render as "Succeeded".)
        page.wait_for_function(
            """() => {
                const b = document.querySelector('.job-head .badge');
                return b && ['succeeded', 'failed', 'cancelled'].includes(b.textContent.trim());
            }""",
            timeout=180000,
        )
        job_status = page.locator(".job-head .badge").evaluate("el => el.textContent.trim()")
        assert job_status == "succeeded", (
            f"matrix job ended as {job_status!r}: {page.locator('.red').first.inner_text() if page.locator('.red').count() else 'no error shown'}"
        )

        # The detail panel renders with exactly one honest substrate banner.
        page.wait_for_selector(
            ".banner-inconclusive, .banner-substrate-ok, .banner-substrate-unknown",
            timeout=20000,
        )
        banner_count = page.locator(
            ".banner-inconclusive, .banner-substrate-ok, .banner-substrate-unknown"
        ).count()
        assert banner_count == 1

        # Per-cell verdict grid with colour-coded verdicts.
        page.wait_for_selector(".matrix-grid tbody tr", timeout=20000)
        assert page.locator(".matrix-grid tbody tr").count() >= 1
        assert page.locator(".matrix-grid .badge").count() >= 1

        # Banner honesty: compare the rendered banner against the substrate
        # value the server actually reported (job result or matrix detail).
        import httpx

        jobs = httpx.get(base + "/api/jobs?limit=50", timeout=10.0).json()
        # The matrix job is the newest job of kind "matrix" (or the newest
        # job overall if the kind label differs in this build).
        matrix_jobs = [j for j in jobs if j.get("kind") == "matrix"] or jobs[:1]
        assert matrix_jobs, "no matrix job found in /api/jobs"
        job_id = matrix_jobs[0]["job_id"]
        job_detail = httpx.get(base + f"/api/jobs/{job_id}", timeout=10.0).json()
        result = job_detail.get("result") or {}
        substrate: object = None
        if isinstance(result, dict) and (
            "cells" in result or "summary" in result or "deterministic_substrate" in result
        ):
            substrate = result.get("deterministic_substrate")
        else:
            mid = None
            if isinstance(result, dict):
                for key in ("run_id", "matrix_run_id", "id"):
                    if isinstance(result.get(key), str):
                        mid = result[key]
                        break
            assert mid, f"matrix job result did not identify a matrix run: {result!r}"
            detail = httpx.get(base + f"/api/matrix/runs/{mid}", timeout=15.0).json()
            substrate = detail.get("deterministic_substrate")

        if substrate is False:
            assert page.locator(".banner-inconclusive").count() == 1
            banner_text = page.locator(".banner-inconclusive").inner_text()
            assert "inconclusive" in banner_text.lower()
        else:
            # true or unreported: the inconclusive banner must NOT be shown.
            assert page.locator(".banner-inconclusive").count() == 0

        browser.close()

    assert not page_errors, f"page errors: {page_errors}"
    assert not console_errors, f"console errors: {console_errors}"


def test_quest_graph_view(served_project):
    """Capability 6: the quest dependency graph renders nodes (and edges when
    dependency data exists) from live run observations, with the
    keyboard-accessible WAI-ARIA list alongside — or an honest empty state."""
    from playwright.sync_api import sync_playwright

    base = served_project["base"]
    quests = _quest_observations(base)
    has_deps = any(
        isinstance(v.get("deps"), list) and len(v["deps"]) > 0 for v in quests.values()
    )
    console_errors: list[str] = []
    page_errors: list[str] = []

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": 1280, "height": 900})
        page.on("console", lambda m: console_errors.append(m.text) if m.type == "error" else None)
        page.on("pageerror", lambda e: page_errors.append(str(e)))

        page.goto(base + "/#/quests", wait_until="networkidle")
        # The view is lazy-loaded (React Flow chunk); give it time to settle.
        page.wait_for_timeout(2000)

        if not quests:
            # Honest empty state: no quest observations in recent runs.
            page.wait_for_selector(
                "text=No quest observations found", timeout=20000
            )
        else:
            # Graph nodes render — one per observed quest.
            page.wait_for_function(
                f"() => document.querySelectorAll('.react-flow__node').length === {len(quests)}",
                timeout=20000,
            )
            if has_deps:
                assert page.locator(".react-flow__edge").count() >= 1
            else:
                # No dependency data recorded: the honest note is shown and
                # no edges are invented.
                page.wait_for_selector("text=No dependency data", timeout=10000)
                assert page.locator(".react-flow__edge").count() == 0

            # Keyboard-accessible fallback list (WAI-ARIA): one focusable
            # item per quest, each describing its status and dependencies.
            assert page.locator("ul.quest-list[role='list']").count() == 1
            items = page.locator("ul.quest-list li[tabindex='0']")
            assert items.count() == len(quests)
            first_label = items.first.get_attribute("aria-label") or ""
            assert "status" in first_label.lower()
            for qid in quests:
                assert items.filter(has_text=qid).count() == 1

        browser.close()

    assert not page_errors, f"page errors: {page_errors}"
    assert not console_errors, f"console errors: {console_errors}"


def test_report_download_link(served_project):
    """Capability 10: run detail offers a Download report button pointing at
    /api/reports/{run_id}.html; when the endpoint exists it serves a
    self-contained HTML document."""
    from playwright.sync_api import sync_playwright

    base = served_project["base"]
    run_id = served_project["regression_run_id"]
    paths = _openapi_paths(base)
    reports_available = any(p.startswith("/api/reports/") for p in paths)
    console_errors: list[str] = []
    page_errors: list[str] = []

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": 1280, "height": 900})
        page.on("console", lambda m: console_errors.append(m.text) if m.type == "error" else None)
        page.on("pageerror", lambda e: page_errors.append(str(e)))

        page.goto(f"{base}/#/runs/{run_id}", wait_until="networkidle")
        page.wait_for_timeout(700)

        link = page.locator("a[download]", has_text="Download report")
        assert link.count() == 1
        assert link.get_attribute("href") == f"/api/reports/{run_id}.html"

        if reports_available:
            import httpx

            resp = httpx.get(base + f"/api/reports/{run_id}.html", timeout=20.0)
            assert resp.status_code == 200, resp.text[:300]
            assert "text/html" in resp.headers.get("content-type", "")
            assert "<html" in resp.text[:2000].lower()

        browser.close()

    assert not page_errors, f"page errors: {page_errors}"
    assert not console_errors, f"console errors: {console_errors}"


def test_cancel_button_on_running_jobs(served_project):
    """Cancellation control: a running job shows a Cancel button (Overview
    jobs panel). When the cancel endpoint exists, cancelling is reflected
    honestly (cancelling → cancelled); when it does not, the button surfaces
    the honest unavailability instead of claiming success."""
    from playwright.sync_api import sync_playwright

    base = served_project["base"]
    proj_dir = pathlib.Path(served_project["proj_dir"])
    paths = _openapi_paths(base)
    cancel_available = _has_cancel_endpoint(paths)

    import httpx

    # A slow candidate version: every adapter request sleeps 1.2 s. A run
    # makes one load_save + one execute_action per action on the candidate
    # side, so this scenario keeps the job "running" for ~6 s — long enough
    # to inspect and exercise the cancel control deterministically
    # (mock_request_delay is an engine test-support knob).
    resp = httpx.post(base + "/api/versions", json={
        "version_id": "slow-1.0",
        "game_id": "mock-game",
        "label": "slow v1.0 (e2e cancel)",
        "adapter": "mock",
        "command": ["true"],
        "env": {},
        "metadata": {"mock_request_delay": "1.2", "mock_regressions": "false"},
    }, timeout=10.0)
    assert resp.status_code == 201, resp.text

    scenario = {
        **SCENARIO,
        "scenario_id": "cancel-probe",
        "title": "Cancel probe (slow candidate)",
        "candidate_version_id": "slow-1.0",
        "actions": [
            {"action_id": "collect_scrap"},
            {"action_id": "collect_scrap"},
            {"action_id": "collect_scrap"},
            {"action_id": "collect_scrap"},
        ],
        "check_save_reload": False,
    }
    (proj_dir / "scenarios" / "cancel-probe.json").write_text(json.dumps(scenario))

    job = httpx.post(
        base + "/api/runs", json={"scenario_id": "cancel-probe"}, timeout=10.0
    ).json()
    job_id = job["job_id"]

    console_errors: list[str] = []
    page_errors: list[str] = []

    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            page = browser.new_page(viewport={"width": 1280, "height": 900})
            page.on("console", lambda m: console_errors.append(m.text) if m.type == "error" else None)
            page.on("pageerror", lambda e: page_errors.append(str(e)))

            page.goto(base + "/#/overview", wait_until="networkidle")
            # The jobs panel polls; the running job's row must show Cancel.
            row = page.locator(".table tbody tr").filter(has_text=job_id).first
            row.wait_for(timeout=30000)
            cancel_btn = row.locator(".btn-danger")
            cancel_btn.wait_for(timeout=30000)
            assert cancel_btn.is_visible()

            if cancel_available:
                cancel_btn.click()
                # The button reports the server's actual outcome honestly.
                # (Read atomically: a fast cancellation may unmount the button
                # shortly after the message renders.)
                msg = page.wait_for_function(
                    """() => {
                        const el = document.querySelector('.cancel-msg');
                        return el ? el.textContent : null;
                    }""",
                    timeout=15000,
                ).json_value()
                if "can no longer be cancelled" in msg:
                    pytest.fail(
                        "cancel raced with job completion (409) — the probe job "
                        "finished before the click; check mock_request_delay wiring"
                    )
                assert msg.startswith("Cancellation"), f"unexpected cancel feedback: {msg!r}"
                # 202 → the job's badge moves to "cancelling" (or straight to
                # "cancelled"); the UI must reflect it without a manual refresh.
                page.wait_for_function(
                    f"""() => {{
                        const rows = [...document.querySelectorAll('.table tbody tr')];
                        const row = rows.find(r => r.textContent.includes({json.dumps(job_id)}));
                        if (!row) return false;
                        const badge = row.querySelector('.badge');
                        return badge && ['cancelling', 'cancelled'].includes(badge.textContent.trim());
                    }}""",
                    timeout=60000,
                )
                # The row's badge must honestly read cancelling/cancelled.
                badge = row.locator(".badge").evaluate("el => el.textContent.trim()")
                assert badge in ("cancelling", "cancelled"), f"unexpected job badge: {badge!r}"
            else:
                # Endpoint absent: the button must surface honest
                # unavailability, never a fake "cancelled" claim.
                cancel_btn.click()
                page.wait_for_selector(
                    ".cancel-msg:has-text('not available in this server build')",
                    timeout=15000,
                )

            browser.close()
    finally:
        # Leave the shared fixture project clean: wait for the job to reach a
        # terminal state (cancelled, or completed naturally).
        for _ in range(600):
            state = httpx.get(base + f"/api/jobs/{job_id}", timeout=10.0).json()
            if state["status"] in ("succeeded", "failed", "cancelled"):
                break
            time.sleep(0.2)

    assert not page_errors, f"page errors: {page_errors}"
    assert not console_errors, f"console errors: {console_errors}"
