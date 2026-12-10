"""End-to-end tests for the ContinuityLab Godot editor plugin (ADR 0007).

The plugin is a thin Godot 4 EditorPlugin addon (``editor-plugin/``) whose
dock is a pure HTTP client of the loopback FastAPI API started by
``continuitylab serve``. These tests drive the real headless client script
(``tests/godot/test_editor_client.gd``) against a real server:

  * pure mode — URL building + parsing of representative fake API payloads,
    plus the editor-API boundary (the pure client and the dock control load
    headlessly; plugin.gd extends EditorPlugin and is editor-only);
  * live mode — ``continuitylab serve`` against a scaffolded demo project
    (with a gate requirement added): the client parses real /api/health,
    /api/project, /api/versions, /api/runs, /api/jobs responses and completes
    a real gate job round-trip (POST /api/gate -> poll -> parse result);
  * unreachable mode — a closed port must fail gracefully (no hang, no crash);
  * packaging — plugin.cfg keys (author kaykriz, version 0.2.0) and the
    editor-API-free pure client.

Skipped automatically when no Godot binary is available: set
CONTINUITYLAB_GODOT_BIN (or put ``godot`` on PATH).

Run with:
  CONTINUITYLAB_GODOT_BIN=/path/to/godot .venv/bin/python -m pytest tests/e2e/test_editor_plugin.py -q
"""
from __future__ import annotations

import configparser
import json
import os
import shutil
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
GODOT_BIN = os.environ.get("CONTINUITYLAB_GODOT_BIN") or shutil.which("godot") or ""
PLUGIN_DIR = REPO / "editor-plugin"
CLIENT_SCRIPT = REPO / "tests" / "godot" / "test_editor_client.gd"

GODOT_ENV_BASE = {**os.environ, "LIBGL_ALWAYS_SOFTWARE": "1"}


def _godot_available() -> bool:
    return Path(GODOT_BIN).is_file()


pytestmark = pytest.mark.skipif(
    not _godot_available(), reason=f"godot binary not found at {GODOT_BIN}"
)


def _cli() -> list[str]:
    """Locate the continuitylab CLI (prefer the repo venv)."""
    venv_cli = REPO / ".venv" / "bin" / "continuitylab"
    if venv_cli.is_file():
        return [str(venv_cli)]
    sibling = Path(sys.executable).parent / "continuitylab"
    if sibling.is_file():
        return [str(sibling)]
    found = shutil.which("continuitylab")
    if found:
        return [found]
    pytest.fail("continuitylab CLI not found (expected .venv/bin/continuitylab)")


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def _run_client_script(args: list[str], env: dict | None = None,
                       timeout: int = 120) -> subprocess.CompletedProcess:
    run_env = dict(GODOT_ENV_BASE)
    if env:
        run_env.update(env)
    return subprocess.run(
        # "--" separates engine args from the script's user args
        # (OS.get_cmdline_user_args()).
        [GODOT_BIN, "--headless", "--no-header", "--script", str(CLIENT_SCRIPT),
         "--", *args],
        cwd=str(REPO), capture_output=True, text=True, timeout=timeout, env=run_env,
    )


def _assert_pass(result: subprocess.CompletedProcess, context: str) -> None:
    assert result.returncode == 0, (
        f"{context}: client script exited {result.returncode}\n"
        f"--- stdout ---\n{result.stdout}\n--- stderr ---\n{result.stderr}"
    )
    assert "PASS:" in result.stdout, (
        f"{context}: no PASS marker in stdout\n{result.stdout}"
    )


# ---------------------------------------------------------------------------
# fixtures
# ---------------------------------------------------------------------------


@pytest.fixture(scope="module")
def demo_project(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """Scaffold the mock-adapter demo project and add a gate requirement.

    The demo candidate carries a deliberate regression, so the demo command
    exits with the verdict's stable exit code 1 — that is expected, not a
    failure. The gate requirement makes POST /api/gate exercise the real
    gate path (instead of answering 400 "no gate requirements").
    """
    target = tmp_path_factory.mktemp("editor-e2e") / "demo-project"
    result = subprocess.run(
        [*_cli(), "demo", "--dir", str(target)],
        capture_output=True, text=True, timeout=300,
    )
    assert result.returncode == 1, (
        "demo scaffold/run did not produce the expected regression verdict "
        f"(rc={result.returncode}):\n{result.stdout}\n{result.stderr}"
    )
    config_path = target / "continuitylab.json"
    assert config_path.is_file(), "demo did not scaffold continuitylab.json"
    config = json.loads(config_path.read_text())
    config["gate"]["requirements"] = [{
        "requirement_id": "demo-gate",
        "description": "the demo quest must not regress",
        "scenario": "demo-quest",
    }]
    config_path.write_text(json.dumps(config, indent=2))
    return target


@pytest.fixture(scope="module")
def serve_url(demo_project: Path, tmp_path_factory: pytest.TempPathFactory):
    """Run `continuitylab serve` against the demo project on a free port."""
    port = _free_port()
    log_path = tmp_path_factory.mktemp("editor-e2e-serve") / "serve.log"
    with open(log_path, "wb") as log:
        proc = subprocess.Popen(
            [*_cli(), "serve", "--project", str(demo_project), "--port", str(port)],
            stdout=log, stderr=subprocess.STDOUT,
        )
        base = f"http://127.0.0.1:{port}"
        deadline = time.time() + 30
        try:
            while time.time() < deadline:
                if proc.poll() is not None:
                    pytest.fail(
                        f"serve exited early (rc={proc.returncode}):\n"
                        f"{log_path.read_text()}"
                    )
                try:
                    with urllib.request.urlopen(base + "/api/health", timeout=2) as resp:
                        if resp.status == 200:
                            break
                except (urllib.error.URLError, OSError, TimeoutError):
                    time.sleep(0.25)
            else:
                pytest.fail(
                    f"serve did not become healthy within 30s:\n{log_path.read_text()}"
                )
            yield base
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=5)


# ---------------------------------------------------------------------------
# tests
# ---------------------------------------------------------------------------


def test_headless_pure_mode():
    """Fake-payload parsing + editor-API boundary, no network needed.

    The script loads editor_client.gd and editor_dock.gd headlessly (the
    dock must instantiate as a Control without editor APIs) and asserts
    plugin.gd is editor-only by design.
    """
    result = _run_client_script([])
    _assert_pass(result, "pure mode")


def test_headless_live_parsing(serve_url: str):
    """Parse REAL API responses from a running `continuitylab serve`."""
    result = _run_client_script([], env={"CONTINUITYLAB_EDITOR_LIVE_URL": serve_url})
    _assert_pass(result, "live mode")
    for marker in (
        "live: health ok",
        "live: project ok",
        "live: versions ok",
        "live: runs ok",
        "live: jobs ok",
    ):
        assert marker in result.stdout, f"missing live marker {marker!r}:\n{result.stdout}"
    # The demo project's gate must report the deliberate regression.
    assert "live: gate ok gate_passed=false" in result.stdout, (
        f"gate did not fail as expected:\n{result.stdout}"
    )
    assert "live: gate verdict=regression requirement=demo-gate" in result.stdout, (
        f"gate verdict missing:\n{result.stdout}"
    )


def test_headless_unreachable_graceful():
    """A closed port must degrade to a clean failure — no hang, no crash."""
    port = _free_port()
    result = _run_client_script(
        [f"--base-url=http://127.0.0.1:{port}", "--expect-unreachable"],
        timeout=60,
    )
    _assert_pass(result, "unreachable mode")
    assert "unreachable: graceful failure confirmed" in result.stdout, (
        f"graceful-failure marker missing:\n{result.stdout}"
    )


def test_addon_packaging():
    """plugin.cfg metadata + the pure client stays editor-API-free."""
    cfg_path = PLUGIN_DIR / "plugin.cfg"
    assert cfg_path.is_file(), "editor-plugin/plugin.cfg is missing"
    parser = configparser.ConfigParser()
    parser.read(cfg_path)
    assert "plugin" in parser.sections(), "plugin.cfg lacks a [plugin] section"
    section = parser["plugin"]
    # Godot's ConfigFile strips surrounding quotes from values; configparser
    # does not, so normalise before comparing.
    def value(key: str) -> str:
        return (section.get(key) or "").strip().strip("\"'")

    assert value("name"), "plugin.cfg missing name"
    assert value("description"), "plugin.cfg missing description"
    assert value("author") == "kaykriz", "plugin.cfg author must be kaykriz"
    assert value("version") == "0.2.0", "plugin.cfg version must be 0.2.0"
    script_name = value("script")
    assert script_name, "plugin.cfg missing script"
    assert (PLUGIN_DIR / script_name).is_file(), f"{script_name} is missing"

    for name in ("editor_client.gd", "editor_dock.gd", "plugin.gd"):
        assert (PLUGIN_DIR / name).is_file(), f"editor-plugin/{name} is missing"

    # The pure client must not reference editor-only APIs (ADR 0007: the
    # parsing/formatting logic stays headlessly testable). Comments/docstrings
    # may mention editor concepts, so check code only (GDScript comments are
    # '#' lines; this file has no '#' inside string literals).
    client_src = (PLUGIN_DIR / "editor_client.gd").read_text()
    code_lines = [
        line.split("#", 1)[0] for line in client_src.splitlines()
        if not line.lstrip().startswith("#")
    ]
    code_only = "\n".join(code_lines)
    for forbidden in ("EditorPlugin", "EditorInterface", "add_control_to_dock",
                      "get_editor_interface", "EditorNode"):
        assert forbidden not in code_only, (
            f"editor_client.gd must stay editor-API-free (found {forbidden!r})"
        )
