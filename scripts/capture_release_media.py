#!/usr/bin/env python3
"""Capture genuine dashboard screenshots + demo.gif frames for release media.

Serves a real project (mock adapter versions, one regressed candidate) through
the built dashboard SPA and captures each view with live data:

    overview, run-detail, contracts (builder), fixtures, matrix, quest-graph,
    history

Outputs land in media/screenshots/ (PNG) and media/frames/ (PNG sequence for
the demo.gif slideshow, assembled separately with ffmpeg). Every capture is a
real render of the shipped dashboard against the live API — no placeholders.

Run:  .venv/bin/python scripts/capture_release_media.py
Requires: playwright + chromium in the venv; dashboard/dist built.
"""
from __future__ import annotations

import json
import pathlib
import shutil
import subprocess
import sys
import threading
import time

REPO = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "src"))

from continuitylab.api import create_app  # noqa: E402
from continuitylab.config import Project  # noqa: E402
from continuitylab.core.models import LaunchSpec, VersionRef  # noqa: E402
from continuitylab.services import ProjectServices  # noqa: E402

CONTRACT = {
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
    "waivers": [],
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

VIEWS = [
    ("overview", "#/"),
    ("run-detail", "#/runs"),
    ("contracts", "#/contracts"),
    ("fixtures", "#/fixtures"),
    ("matrix", "#/matrix"),
    ("quest-graph", "#/quests"),
    ("history", "#/history"),
]


def _serve(tmp: pathlib.Path):
    import uvicorn

    project = Project.init(tmp / "proj", project_id="release-media", name="Release Media Lab")
    project.ensure_dirs()
    (tmp / "proj" / "scenarios").mkdir(exist_ok=True)
    (tmp / "proj" / "contracts").mkdir(exist_ok=True)
    (tmp / "proj" / "scenarios" / "reactor-quest.json").write_text(json.dumps(SCENARIO))
    (tmp / "proj" / "contracts" / "abilities.json").write_text(json.dumps(CONTRACT))
    save = tmp / "save.bin"
    save.write_bytes(b"RELEASE-MEDIA-SAVE")
    services = ProjectServices(project)
    for vid, meta in (
        ("game-1.0", {"mock_regressions": "false"}),
        ("game-1.1", {"mock_regressions": "true"}),
    ):
        services.add_version(VersionRef(
            version_id=vid, game_id="mock-game", label=vid, adapter="mock",
            launch=LaunchSpec(command=["true"]), metadata=meta))
    services.fixtures.import_fixture(
        save, fixture_id="save-001", game_version_id="game-1.0",
        schema_version="1", description="release media save", tags=["quest"])
    services.close()
    app = create_app(tmp / "proj")
    config = uvicorn.Config(app, host="127.0.0.1", port=8797, log_level="warning")
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    for _ in range(100):
        time.sleep(0.05)
        if server.started:
            break
    else:
        raise SystemExit("server did not start")
    return server


def _wait_job(base: str, job_id: str, timeout: float = 60.0) -> None:
    import urllib.request

    deadline = time.time() + timeout
    while time.time() < deadline:
        with urllib.request.urlopen(f"{base}/api/jobs/{job_id}") as resp:
            data = json.loads(resp.read())
        if data["status"] in ("succeeded", "failed", "cancelled"):
            return
        time.sleep(0.1)
    raise SystemExit(f"job {job_id} did not finish")


def main() -> int:
    from playwright.sync_api import sync_playwright

    tmp = REPO / ".audit-scratch" / "release-media"
    if tmp.exists():
        shutil.rmtree(tmp)
    tmp.mkdir(parents=True)
    _serve(tmp)
    base = "http://127.0.0.1:8797"

    # Produce a run so run-detail/history/matrix have live data.
    import urllib.request

    req = urllib.request.Request(
        f"{base}/api/runs",
        data=json.dumps({"scenario_id": "reactor-quest", "minimise": False}).encode(),
        headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req) as resp:
        run_resp = json.loads(resp.read())
    _wait_job(base, run_resp["job_id"])

    # Launch a matrix run so the matrix view shows a completed run with
    # per-cell verdicts and the honest substrate banner.
    mreq = urllib.request.Request(
        f"{base}/api/matrix/runs",
        data=json.dumps({
            "scenario_id": "reactor-quest",
            "fixture_ids": ["save-001"],
            "baseline_version": "game-1.0",
            "candidate_version": "game-1.1",
        }).encode(),
        headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(mreq) as resp:
        matrix_resp = json.loads(resp.read())
    _wait_job(base, matrix_resp["job_id"])

    shots = REPO / "media" / "screenshots"
    frames = REPO / "media" / "frames"
    shots.mkdir(parents=True, exist_ok=True)
    shutil.rmtree(frames, ignore_errors=True)
    frames.mkdir(parents=True)

    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=["--no-sandbox"])
        page = browser.new_page(viewport={"width": 1280, "height": 800})
        errors: list[str] = []
        page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
        page.on("pageerror", lambda e: errors.append(str(e)))
        for name, route in VIEWS:
            page.goto(f"{base}/{route}")
            page.wait_for_timeout(1200)
            if name == "matrix":
                # Select the completed run so the detail grid is visible.
                try:
                    page.get_by_role("button", name="View").first.click(timeout=3000)
                    page.wait_for_timeout(800)
                except Exception:
                    pass
            page.screenshot(path=str(shots / f"{name}.png"))
            page.screenshot(path=str(frames / f"{len(list(frames.glob('*.png'))) + 1:02d}-{name}.png"))
        browser.close()

    if errors:
        print("console/page errors captured:", errors[:5])
        return 1
    print(f"captured {len(VIEWS)} screenshots into {shots}")
    print("frames for demo.gif in", frames)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())