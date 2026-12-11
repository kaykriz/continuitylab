"""Phase 2 engine e2e tests (track-engine2).

Two independent suites:

1. **Godot substrate e2e** (skipped without a Godot binary): the determinism
   probe and the matrix runner against the REAL materialised Outpost 7
   builds — the substrate gate and per-cell verdicts must hold on a real
   engine, not just the mock adapter.

2. **Self-contained report e2e** (skipped without Playwright): the generated
   single-file HTML report is opened from ``file://`` with every non-file
   request blocked; zero external requests may be observed and the page must
   render (verdict banner, waiver record, determinism section, working
   embedded JS).

Run with:  CONTINUITYLAB_GODOT_BIN=/home/ry/AI/tools/godot-4.7.2/godot \
           LIBGL_ALWAYS_SOFTWARE=1 .venv/bin/python -m pytest tests/e2e/ -q
"""
from __future__ import annotations

import json
import os
import shutil
from datetime import date
from pathlib import Path

import pytest

from .test_godot_adapter import builds, services  # noqa: F401  (session fixtures re-used)

REPO = Path(__file__).resolve().parents[2]
GODOT_BIN = os.environ.get("CONTINUITYLAB_GODOT_BIN") or shutil.which("godot") or ""


def _godot_available() -> bool:
    return Path(GODOT_BIN).is_file()


godot_only = pytest.mark.skipif(
    not _godot_available(), reason=f"godot binary not found at {GODOT_BIN}"
)


def _playwright_available() -> bool:
    try:
        import playwright.sync_api  # noqa: F401
    except Exception:
        return False
    return True


playwright_only = pytest.mark.skipif(
    not _playwright_available(), reason="playwright not available"
)


# ---------------------------------------------------------------------------
# Godot substrate e2e
# ---------------------------------------------------------------------------


@godot_only
def test_determinism_e2e_real_build(services):
    """The determinism probe on a real build: repeated fixture replays of the
    same version must produce identical canonical observations."""
    from continuitylab.core.models import ActionSpec, Scenario
    from continuitylab.determinism import check_determinism

    scenario = Scenario(
        schema="cl-scenario/1",
        scenario_id="e2e-det-probe",
        title="Determinism probe scenario",
        fixture_id="midgame-v1",
        baseline_version_id="outpost-1.0",
        candidate_version_id="outpost-1.0",
        actions=[
            ActionSpec(action_id="explore", params={"region": "reactor_core"}),
            ActionSpec(action_id="restore_power", params={}),
        ],
    )
    result = check_determinism(
        services.orchestrator, version_id="outpost-1.0", fixture_id="midgame-v1",
        scenario=scenario, repeats=3,
    )
    assert result.verdict == "deterministic", (
        f"real build not reproducible: {result.unstable_paths} / {result.error}"
    )
    assert result.deterministic is True
    assert len(set(result.repeat_hashes)) == 1
    # The artifact was persisted under data/determinism/.
    artifact = services.project.determinism_dir / f"{result.check_id}.json"
    assert artifact.is_file()


@godot_only
def test_matrix_e2e_real_builds(services, tmp_path):
    """Matrix on real builds: deterministic substrate gate + honest per-cell
    verdicts. v1.0 → v1.1 must regress (scan ability lost); the substrate
    check must establish reproducibility on both versions first."""
    from continuitylab.contracts.schema import load_contract_file
    from continuitylab.core.models import ActionSpec, Scenario
    from continuitylab.matrix import MatrixRunner, MatrixRunStore, new_matrix_id

    contract = load_contract_file({
        "schema": "cl-contract/1",
        "contract_id": "abilities-never-lost",
        "title": "Abilities are never lost",
        "rules": [{
            "rule_id": "abilities-superset",
            "kind": "set_compare",
            "set_op": "superset",
            "baseline_path": "abilities.unlocked",
            "candidate_path": "abilities.unlocked",
            "severity": "regression",
        }],
    })
    scenario = Scenario(
        schema="cl-scenario/1",
        scenario_id="e2e-matrix",
        title="Matrix scenario",
        fixture_id="midgame-v1",
        baseline_version_id="outpost-1.0",
        candidate_version_id="outpost-1.1",
        actions=[
            ActionSpec(action_id="explore", params={"region": "reactor_core"}),
            ActionSpec(action_id="restore_power", params={}),
        ],
    )
    store = MatrixRunStore(services.project.matrix_dir)
    runner = MatrixRunner(services.orchestrator, concurrency=2, substrate_repeats=2)
    record = runner.run(
        scenario=scenario, contracts=[contract], fixture_ids=["midgame-v1"],
        baseline_version_id="outpost-1.0", candidate_version_id="outpost-1.1",
        matrix_id=new_matrix_id(), store=store,
    )
    assert record["status"] == "completed"
    # The real engine's substrate must be reproducible under the probe.
    assert record["deterministic_substrate"] is True, record["substrate"]
    assert record["summary"]["regressed"] == 1
    cell = record["cells"][0]
    assert cell["verdict"] == "regression"
    assert cell["regression_paths"], "regression cell must report honest paths"
    # Persisted record is retrievable through the store.
    fetched = store.get(record["matrix_id"])
    assert fetched is not None and fetched["summary"] == record["summary"]


# ---------------------------------------------------------------------------
# Self-contained report e2e (Playwright, file://, network blocked)
# ---------------------------------------------------------------------------

MOCK_SCENARIO = {
    "schema": "cl-scenario/1",
    "scenario_id": "report-e2e-quest",
    "title": "Report e2e quest",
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

WAIVER_CONTRACT = {
    "schema": "cl-contract/1",
    "contract_id": "abilities",
    "title": "Ability preservation",
    "rules": [{
        "kind": "set_compare",
        "rule_id": "abilities-superset",
        "set_op": "superset",
        "baseline_path": "abilities.unlocked",
        "candidate_path": "abilities.unlocked",
    }],
    "waivers": [{
        "waiver_id": "w-scan-delayed",
        "rule_id": "abilities-superset",
        "justification": "v1.1 intentionally moves the scan ability; tracked in issue #42.",
        "approved_by": "qa@example.dev",
        "date": date.today().isoformat(),
        "expires": None,
    }],
}


@pytest.fixture(scope="module")
def report_html(tmp_path_factory):
    """Build a waived run on mock adapters, attach a real determinism result,
    and generate the self-contained HTML report. Returns the file path."""
    from continuitylab.config import Project
    from continuitylab.core.models import LaunchSpec, VersionRef
    from continuitylab.determinism import check_determinism
    from continuitylab.reports.generator import generate_html
    from continuitylab.services import ProjectServices

    project_dir = tmp_path_factory.mktemp("report-e2e")
    project = Project.init(project_dir, project_id="report-e2e", name="Report E2E")
    project.ensure_dirs()
    (project_dir / "scenarios").mkdir(exist_ok=True)
    (project_dir / "contracts").mkdir(exist_ok=True)
    (project_dir / "scenarios" / "report-e2e-quest.json").write_text(
        json.dumps(MOCK_SCENARIO)
    )
    (project_dir / "contracts" / "abilities.json").write_text(
        json.dumps(WAIVER_CONTRACT)
    )
    save = project_dir.parent / "report-save.bin"
    save.write_bytes(b"REPORT-E2E-SAVE")
    svc = ProjectServices(project)
    for vid, reg in (("game-1.0", "false"), ("game-1.1", "true")):
        svc.add_version(VersionRef(
            version_id=vid, game_id="mock-game", label=vid, adapter="mock",
            launch=LaunchSpec(command=["true"]),
            metadata={"mock_regressions": reg},
        ))
    svc.fixtures.import_fixture(
        save, fixture_id="save-001", game_version_id="game-1.0",
        schema_version="1", description="report e2e save", tags=["quest"],
    )
    from continuitylab.contracts.schema import load_contract_file
    from continuitylab.core.models import Scenario

    scenario = Scenario.model_validate(MOCK_SCENARIO)
    contract = load_contract_file(WAIVER_CONTRACT)
    record = svc.orchestrator.run_scenario(scenario, [contract], run_id=svc.new_run_id())
    assert record.verdict == "waived", f"expected waived, got {record.verdict}"

    # Attach a real determinism result (the run's substrate was probed).
    det = check_determinism(
        svc.orchestrator, version_id="game-1.1", fixture_id="save-001", repeats=2,
    )
    record.reproducibility["determinism"] = det.to_dict()

    waiver_index = {
        "abilities": {
            w["waiver_id"]: w for w in WAIVER_CONTRACT["waivers"]
        }
    }
    matrix_summary = {
        "matrix_id": "matrix-e2e-demo",
        "scenario_id": "report-e2e-quest",
        "baseline_version_id": "game-1.0",
        "candidate_version_id": "game-1.1",
        "deterministic_substrate": True,
        "summary": {"passed": 1, "waived": 1, "regressed": 0, "inconclusive": 0},
    }
    html = generate_html(
        record, project_name="Report E2E",
        waiver_records=waiver_index, matrix_summary=matrix_summary,
    )
    out = tmp_path_factory.mktemp("report-out") / "report.html"
    out.write_text(html, encoding="utf-8")
    svc.close()
    return out


@playwright_only
def test_report_renders_offline_from_file(report_html):
    """Open the report from file:// with every non-file request blocked:
    zero external requests, full render, working embedded JS."""
    from playwright.sync_api import sync_playwright

    external_requests: list[str] = []
    console_errors: list[str] = []

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": 1280, "height": 900})
        page.on("console",
                lambda m: console_errors.append(m.text) if m.type == "error" else None)

        def route_handler(route):
            url = route.request.url
            if url.startswith(("file://", "data:", "about:", "blob:")):
                route.continue_()
            else:
                external_requests.append(url)
                route.abort()

        page.route("**/*", route_handler)
        page.goto(report_html.as_uri(), wait_until="load")
        page.wait_for_timeout(300)

        # Zero external requests: the report is fully self-contained.
        assert external_requests == [], f"external requests observed: {external_requests}"
        # No JS errors from the embedded script.
        assert console_errors == [], f"console errors: {console_errors}"
        # Content rendered: verdict banner, waiver record, determinism, matrix.
        body = page.text_content("body")
        assert "WAIVED" in body or "PASS (WAIVED CHANGES)" in body
        assert "Waiver records" in body
        assert "w-scan-delayed" in body
        assert "Determinism substrate" in body
        assert "Matrix summary" in body
        # Embedded JS works: Expand all opens every <details>.
        page.click("text=Expand all")
        open_count = page.evaluate(
            "document.querySelectorAll('details[open]').length"
        )
        total = page.evaluate("document.querySelectorAll('details').length")
        assert total > 0 and open_count == total
        browser.close()


@playwright_only
def test_report_html_has_no_external_references(report_html):
    """Static guarantee (independent of the browser): no external resource
    markers anywhere in the file."""
    body = report_html.read_text(encoding="utf-8")
    for marker in ("<script src", "<link ", "href=\"http", "src=\"http",
                   "url(http", "fetch(", "XMLHttpRequest", "import(",
                   "@import", "cdn.", "googleapis", "unpkg", "jsdelivr"):
        assert marker not in body, f"external reference found: {marker}"