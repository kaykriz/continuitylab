"""Automatic save checkpoints (capability 4).

Covers: honest provenance metadata, content-addressed idempotent capture,
save_path containment enforcement, adapters that cannot produce a persisted
save (honest CheckpointError, nothing fabricated), advisory retention
warnings (fixtures are never deleted), and validation errors.
"""
from __future__ import annotations

import json

import pytest

from continuitylab.adapters.base import MockAdapter
from continuitylab.checkpoints import CheckpointService, _fixture_id_for
from continuitylab.core.errors import CheckpointError
from continuitylab.services import ProjectServices

from ._phase2_helpers import make_project


def _services_with_checkpoint_actions(tmp_path, **config_overrides):
    """Project whose checkpoint config uses the mock adapter's save_game."""
    project, services = make_project(tmp_path)
    cfg = project.config.checkpoints
    cfg.actions = ["save_game"]
    cfg.enabled = True
    return project, services


def test_capture_provenance_and_idempotency(tmp_path):
    project, services = _services_with_checkpoint_actions(tmp_path)
    svc = CheckpointService(services)
    outcome = svc.capture(
        version_id="game-1.0", fixture_id="save-001", trigger="manual",
        run_id="run-abc",
    )
    fixture_id = outcome["fixture_id"]
    assert fixture_id.startswith("checkpoint-game-1.0-")
    assert len(fixture_id) <= 64
    provenance = outcome["provenance"]
    assert provenance["trigger"] == "manual"
    assert provenance["source_version"] == "game-1.0"
    assert provenance["source_fixture"] == "save-001"
    assert provenance["run_id"] == "run-abc"
    assert provenance["captured_at"]
    assert provenance["actions"] == ["save_game"]
    assert provenance["automatic"] is False

    record = services.fixtures.get(fixture_id)
    assert record is not None
    assert record["provenance"]["trigger"] == "manual"
    assert record["tags"] == ["auto-checkpoint"]

    # Re-capture identical content: idempotent (same id, existing record).
    outcome2 = svc.capture(version_id="game-1.0", fixture_id="save-001",
                           trigger="manual")
    assert outcome2["fixture_id"] == fixture_id
    assert outcome2["sha256"] == outcome["sha256"]
    services.close()


def test_capture_different_content_different_id(tmp_path):
    project, services = _services_with_checkpoint_actions(tmp_path)
    svc = CheckpointService(services)
    first = svc.capture(version_id="game-1.0", fixture_id="save-001")
    # A second fixture whose bytes load as a *different* game state (the mock
    # adapter adopts JSON saves carrying "quests") yields different save
    # content and therefore a different content-addressed fixture id.
    save2 = tmp_path / "save2.json"
    save2.write_text(json.dumps({
        "quests": {"q_reactor": {"status": "active", "stage": 2}},
        "marker": "second-save",
    }))
    services.fixtures.import_fixture(
        save2, fixture_id="save-002", game_version_id="game-1.0",
        schema_version="1", description="second", tags=[],
    )
    second = svc.capture(version_id="game-1.0", fixture_id="save-002")
    assert first["fixture_id"] != second["fixture_id"]
    services.close()


def test_capture_requires_save_path(tmp_path):
    """An adapter whose actions return no save_path yields an honest
    CheckpointError — nothing is fabricated."""
    project, services = make_project(tmp_path)

    class NoSaveAdapter(MockAdapter):
        def request(self, method, params=None, timeout=None):
            result = super().request(method, params, timeout)
            if method == "execute_action" and isinstance(result, dict):
                result.pop("save_path", None)
            return result

    services.orchestrator._adapter_factory = (
        lambda version, workdir, on_event=None: NoSaveAdapter(
            workdir=workdir, game_version=version.version_id
        )
    )
    svc = CheckpointService(services)
    with pytest.raises(CheckpointError, match="no save_path"):
        svc.capture(version_id="game-1.0", fixture_id="save-001")
    services.close()


def test_capture_rejects_escaping_save_path(tmp_path):
    """save_path outside the session workdir is rejected (defence in depth)."""
    project, services = make_project(tmp_path)
    outside = tmp_path / "outside-save.bin"
    outside.write_bytes(b"ESCAPED")

    class EscapingAdapter(MockAdapter):
        def request(self, method, params=None, timeout=None):
            result = super().request(method, params, timeout)
            if method == "execute_action" and isinstance(result, dict) and result.get("ok"):
                result["save_path"] = str(outside)
            return result

    services.orchestrator._adapter_factory = (
        lambda version, workdir, on_event=None: EscapingAdapter(
            workdir=workdir, game_version=version.version_id
        )
    )
    svc = CheckpointService(services)
    with pytest.raises(CheckpointError, match="escapes"):
        svc.capture(version_id="game-1.0", fixture_id="save-001")
    services.close()


def test_capture_unknown_version_or_fixture(tmp_path):
    project, services = _services_with_checkpoint_actions(tmp_path)
    svc = CheckpointService(services)
    with pytest.raises(CheckpointError, match="unknown version"):
        svc.capture(version_id="nope", fixture_id="save-001")
    with pytest.raises(CheckpointError, match="unknown fixture"):
        svc.capture(version_id="game-1.0", fixture_id="nope")
    services.close()


def test_capture_requires_actions(tmp_path):
    project, services = make_project(tmp_path)
    project.config.checkpoints.actions = []
    svc = CheckpointService(services)
    with pytest.raises(CheckpointError, match="at least one save action"):
        svc.capture(version_id="game-1.0", fixture_id="save-001")
    services.close()


def test_retention_warning_is_advisory_only(tmp_path):
    project, services = _services_with_checkpoint_actions(tmp_path)
    project.config.checkpoints.max_fixtures = 1
    svc = CheckpointService(services)
    svc.capture(version_id="game-1.0", fixture_id="save-001")
    # Capture a second distinct checkpoint to exceed the advisory cap.
    save2 = tmp_path / "save2.json"
    save2.write_text(json.dumps({
        "quests": {"q_reactor": {"status": "active", "stage": 2}},
        "marker": "second-save",
    }))
    services.fixtures.import_fixture(
        save2, fixture_id="save-002", game_version_id="game-1.0",
        schema_version="1", description="second", tags=[],
    )
    outcome = svc.capture(version_id="game-1.0", fixture_id="save-002")
    # Warning emitted, but nothing is deleted (museum immutability).
    assert outcome["retention_warning"] is not None
    checkpoint_fixtures = [
        f for f in services.fixtures.list()
        if str(f["fixture_id"]).startswith("checkpoint-")
    ]
    assert len(checkpoint_fixtures) == 2
    services.close()


def test_fixture_id_for_long_version_ids():
    # Short version: embedded directly.
    fid = _fixture_id_for("checkpoint", "game-1.0", "a" * 64)
    assert fid == f"checkpoint-game-1.0-{'a' * 12}"
    assert len(fid) <= 64
    # Very long version id: hashed, still pattern-safe and <= 64 chars.
    long_version = "v" * 100
    fid2 = _fixture_id_for("checkpoint", long_version, "b" * 64)
    assert len(fid2) <= 64
    assert fid2.startswith("checkpoint-")
    import re

    assert re.match(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$", fid2)