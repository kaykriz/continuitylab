"""Automatic save checkpoints (capability 4, ADR 0011 §checkpoints).

Captures save snapshots at configured milestones into the Save Museum via the
existing safe-import path (:meth:`FixtureStore.import_fixture`), with honest
provenance metadata:

``{"trigger", "source_version", "source_fixture", "run_id", "captured_at",
"actions", "automatic"}``

Design notes:

* Fixtures are content-addressed: the captured fixture id embeds the SHA-256
  of the captured save, so re-capturing identical content under the same
  version is idempotent (the museum store deduplicates by hash) and identical
  content can never be stored under two ids.
* The adapter must return a ``save_path`` for the configured actions
  (ADAPTER_PROTOCOL §3.7). An adapter that cannot produce a persisted save is
  reported honestly as a :class:`CheckpointError` — nothing is fabricated.
  This is distinct from the optional ``checkpoint``/``restore_checkpoint``
  protocol methods (§3.8), which are in-memory rewind and are deliberately
  not conflated with persisted fixtures.
* The adapter-reported ``save_path`` is contained inside the session working
  directory before import (defence in depth: the import path then applies the
  museum's own validation).
* Retention is advisory only: ``max_fixtures`` emits a warning when exceeded.
  Fixtures are evidence and are never deleted automatically (ADR-0005).
"""
from __future__ import annotations

import hashlib
import shutil
import uuid
from pathlib import Path
from typing import Any, Callable

from .core.errors import CheckpointError, SessionError
from .core.models import utc_now_iso
from .services import ProjectServices

MAX_FIXTURE_ID_LEN = 64


class CheckpointService:
    """Captures version save snapshots into the museum."""

    def __init__(
        self,
        services: ProjectServices,
        *,
        on_event: Callable[[str, dict[str, Any]], None] | None = None,
    ) -> None:
        self.services = services
        self.on_event = on_event

    def capture(
        self,
        *,
        version_id: str,
        fixture_id: str,
        trigger: str = "manual",
        run_id: str | None = None,
        actions: list[str] | None = None,
        tags: list[str] | None = None,
    ) -> dict[str, Any]:
        """Capture one save snapshot and import it into the museum.

        Returns ``{"fixture_id", "sha256", "provenance", "record",
        "retention_warning"}``. Raises :class:`CheckpointError` when the
        version/fixture is unknown, the actions fail, or the adapter returns
        no usable ``save_path``.
        """
        project = self.services.project
        config = project.config.checkpoints
        version = project.get_version(version_id)
        if version is None:
            raise CheckpointError(f"unknown version: {version_id}")
        if self.services.fixtures.get(fixture_id) is None:
            raise CheckpointError(f"unknown fixture: {fixture_id}")
        actions = list(actions) if actions is not None else list(config.actions)
        if not actions:
            raise CheckpointError(
                "checkpoint capture requires at least one save action "
                "(checkpoints.actions in continuitylab.json)"
            )
        tags = list(tags) if tags is not None else list(config.tags)

        capture_id = f"ckpt-{uuid.uuid4().hex[:12]}"
        workdir = project.sessions_dir / capture_id
        session = self.services.orchestrator.start_single_session(
            version_id, workdir / "session", self.on_event
        )
        try:
            fixture_copy = self.services.fixtures.copy_to(
                fixture_id, workdir, "save_input.bin"
            )
            session.load_save(fixture_copy)
            save_path: Path | None = None
            for action_id in actions:
                result = session.execute(action_id, {})
                if not result.get("ok"):
                    raise CheckpointError(
                        f"checkpoint action {action_id!r} failed: "
                        f"{result.get('error') or 'action failed'}"
                    )
                candidate_path = result.get("save_path")
                if candidate_path:
                    save_path = Path(str(candidate_path))
            if save_path is None:
                raise CheckpointError(
                    "adapter returned no save_path for the configured checkpoint "
                    "actions; this version cannot produce a persisted save snapshot "
                    "(ADAPTER_PROTOCOL §3.7)"
                )
            save_path = save_path.resolve()
            if not save_path.is_relative_to(workdir.resolve()):
                raise CheckpointError(
                    f"adapter save_path escapes the session workdir: {save_path}"
                )
            if not save_path.is_file() or save_path.stat().st_size == 0:
                raise CheckpointError(f"checkpoint save is missing or empty: {save_path}")

            digest = hashlib.sha256(save_path.read_bytes()).hexdigest()
            captured_fixture_id = _fixture_id_for(config.fixture_prefix, version_id, digest)
            provenance: dict[str, Any] = {
                "trigger": trigger,
                "source_version": version_id,
                "source_fixture": fixture_id,
                "run_id": run_id,
                "captured_at": utc_now_iso(),
                "actions": actions,
                "automatic": trigger != "manual",
            }
            record = self.services.fixtures.import_fixture(
                save_path,
                fixture_id=captured_fixture_id,
                game_version_id=version_id,
                schema_version=session.hello.save_schema_version or "",
                description=(
                    f"checkpoint ({trigger}) of {version_id} captured from {fixture_id}"
                ),
                tags=tags,
                provenance=provenance,
            )
        finally:
            session.close()
            shutil.rmtree(workdir, ignore_errors=True)

        retention_warning = None
        if config.max_fixtures is not None:
            count = sum(
                1 for f in self.services.fixtures.list()
                if str(f.get("fixture_id", "")).startswith(f"{config.fixture_prefix}-")
            )
            if count > config.max_fixtures:
                retention_warning = (
                    f"museum holds {count} auto-checkpoint fixtures "
                    f"(advisory cap {config.max_fixtures}); fixtures are evidence "
                    "and are never deleted automatically"
                )
        self._emit("checkpoint_captured", {
            "fixture_id": captured_fixture_id, "version_id": version_id, "trigger": trigger,
        })
        return {
            "fixture_id": captured_fixture_id,
            "sha256": digest,
            "provenance": provenance,
            "record": record,
            "retention_warning": retention_warning,
        }

    def _emit(self, event: str, data: dict[str, Any]) -> None:
        if self.on_event:
            try:
                self.on_event(event, data)
            except Exception:
                pass


def _fixture_id_for(prefix: str, version_id: str, digest: str) -> str:
    """Content-addressed fixture id: ``<prefix>-<version>-<sha256[:12]>``.

    When the version id does not fit the 64-char fixture id budget, the
    version component is replaced by a stable hash of it (the full version id
    is always preserved in the fixture provenance).
    """
    suffix = digest[:12]
    available = MAX_FIXTURE_ID_LEN - len(prefix) - 2  # two '-' separators
    version_part = version_id if len(version_id) <= available else (
        hashlib.sha256(version_id.encode("utf-8")).hexdigest()[:10]
    )
    return f"{prefix}-{version_part}-{suffix}"