"""Determinism substrate probes (capability 9, ADR 0011).

Covers: per-path repeat analysis honesty (unstable paths with per-repeat
hashes, absent-path handling, truncation), the probe against mock adapters
(deterministic vs. unstable substrate), the >= 2 repeats requirement,
cancellation, and artifact persistence under ``data/determinism/``.
"""
from __future__ import annotations

import json

import pytest

from continuitylab.core.canonical import canonical_json
from continuitylab.core.errors import CancelledError, SessionError
from continuitylab.determinism import (
    MAX_REPORTED_UNSTABLE_PATHS,
    DeterminismProbe,
    analyse_repeats,
    check_determinism,
)

from ._phase2_helpers import make_project, make_scenario


# ---------------------------------------------------------------------------
# analyse_repeats (pure)
# ---------------------------------------------------------------------------


def test_identical_observations_are_deterministic():
    obs = [{"abilities": {"unlocked": ["a", "b"]}, "scrap": 3}] * 3
    analysis = analyse_repeats(obs)
    assert analysis.identical is True
    assert analysis.unstable_paths == []
    assert analysis.truncated is False


def test_unstable_path_reported_with_per_repeat_hashes():
    obs = [
        {"scrap": 1, "stable": "x"},
        {"scrap": 2, "stable": "x"},
        {"scrap": 3, "stable": "x"},
    ]
    analysis = analyse_repeats(obs)
    assert analysis.identical is False
    assert len(analysis.unstable_paths) == 1
    entry = analysis.unstable_paths[0]
    assert entry["path"] == "scrap"
    assert len(entry["hashes"]) == 3
    import hashlib

    assert entry["hashes"][0] == hashlib.sha256(
        canonical_json(1).encode()
    ).hexdigest()
    # stable path is not reported
    assert all(e["path"] != "stable" for e in analysis.unstable_paths)


def test_absent_path_gets_null_hash():
    obs = [
        {"a": 1, "b": 2},
        {"a": 1},  # b absent in repeat 2
    ]
    analysis = analyse_repeats(obs)
    assert analysis.identical is False
    entry = next(e for e in analysis.unstable_paths if e["path"] == "b")
    assert entry["hashes"][0] is not None
    assert entry["hashes"][1] is None  # absent -> null, honestly


def test_list_index_paths_are_distinct():
    obs = [
        {"items": [{"id": "x"}]},
        {"items": [{"id": "y"}]},
    ]
    analysis = analyse_repeats(obs)
    assert analysis.identical is False
    assert analysis.unstable_paths[0]["path"] == "items[0].id"


def test_truncation_flag_when_too_many_unstable_paths():
    obs_a = {f"p{i}": i for i in range(MAX_REPORTED_UNSTABLE_PATHS + 5)}
    obs_b = {f"p{i}": i + 1000 for i in range(MAX_REPORTED_UNSTABLE_PATHS + 5)}
    analysis = analyse_repeats([obs_a, obs_b])
    assert analysis.truncated is True
    assert len(analysis.unstable_paths) == MAX_REPORTED_UNSTABLE_PATHS


def test_empty_input_is_vacuously_identical():
    analysis = analyse_repeats([])
    assert analysis.identical is True


# ---------------------------------------------------------------------------
# probe against mock adapters
# ---------------------------------------------------------------------------


def test_probe_deterministic_version(tmp_path):
    project, services = make_project(
        tmp_path, versions={"game-1.0": {"mock_regressions": "false"}}
    )
    scenario = make_scenario(baseline="game-1.0", candidate="game-1.0")
    result = check_determinism(
        services.orchestrator, version_id="game-1.0", fixture_id="save-001",
        scenario=scenario, repeats=3,
    )
    assert result.deterministic is True
    assert result.verdict == "deterministic"
    assert result.unstable_paths == []
    assert len(result.repeat_hashes) == 3
    assert len(set(result.repeat_hashes)) == 1
    # contract shape
    data = result.to_dict()
    assert data["deterministic"] is True
    assert data["repeats"] == 3
    assert data["verdict"] == "deterministic"
    services.close()


def test_probe_unstable_version_reports_varied_path(tmp_path):
    project, services = make_project(
        tmp_path,
        versions={"game-1.0": {"mock_regressions": "false",
                               "mock_nondeterminism": "true"}},
    )
    result = check_determinism(
        services.orchestrator, version_id="game-1.0", fixture_id="save-001",
        repeats=3,
    )
    assert result.deterministic is False
    assert result.verdict == "unstable"
    paths = {e["path"] for e in result.unstable_paths}
    assert "mock_tick" in paths
    entry = next(e for e in result.unstable_paths if e["path"] == "mock_tick")
    assert len(entry["hashes"]) == 3
    assert len(set(entry["hashes"])) == 3  # every repeat differed
    services.close()


def test_probe_requires_at_least_two_repeats(tmp_path):
    project, services = make_project(tmp_path)
    with pytest.raises(SessionError, match="repeats must be >= 2"):
        check_determinism(
            services.orchestrator, version_id="game-1.0",
            fixture_id="save-001", repeats=1,
        )
    services.close()


def test_probe_unknown_version_and_fixture(tmp_path):
    project, services = make_project(tmp_path)
    with pytest.raises(SessionError, match="unknown version"):
        check_determinism(services.orchestrator, version_id="nope",
                          fixture_id="save-001", repeats=2)
    with pytest.raises(SessionError, match="unknown fixture"):
        check_determinism(services.orchestrator, version_id="game-1.0",
                          fixture_id="nope", repeats=2)
    services.close()


def test_probe_cancellation(tmp_path):
    project, services = make_project(tmp_path)
    with pytest.raises(CancelledError):
        check_determinism(
            services.orchestrator, version_id="game-1.0", fixture_id="save-001",
            repeats=3, cancel_check=lambda: True,
        )
    services.close()


def test_probe_persists_artifact(tmp_path):
    project, services = make_project(
        tmp_path, versions={"game-1.0": {"mock_regressions": "false"}}
    )
    result = check_determinism(
        services.orchestrator, version_id="game-1.0", fixture_id="save-001",
        repeats=2,
    )
    artifact = project.determinism_dir / f"{result.check_id}.json"
    assert artifact.is_file()
    data = json.loads(artifact.read_text(encoding="utf-8"))
    assert data["check_id"] == result.check_id
    assert data["verdict"] == "deterministic"
    services.close()


def test_probe_validation_errors_raise_not_error_verdict(tmp_path):
    """Validation failures (unknown version/fixture, repeats < 2) raise
    SessionError — they never masquerade as an 'error' verdict result."""
    project, services = make_project(tmp_path)
    probe = DeterminismProbe(services.orchestrator)
    with pytest.raises(SessionError):
        probe.check(version_id="nope", fixture_id="save-001", repeats=2)
    with pytest.raises(SessionError):
        probe.check(version_id="game-1.0", fixture_id="save-001", repeats=1)
    services.close()