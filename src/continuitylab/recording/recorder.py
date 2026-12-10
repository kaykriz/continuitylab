"""Session recorder: drives a registered adapter with session logging enabled.

The recorder (ADR 0008, semantic-first recording):

1. starts the adapter for a registered version inside an isolated session
   working directory (process adapters get ``CL_SESSION_LOG`` in their
   environment so the game-side adapter appends action records itself);
2. performs the ``hello`` handshake and writes the cl-session/1 **meta** and
   **catalog** records (catalog captured from the game profile — the coverage
   baseline for the converter);
3. loads a copy of the museum fixture;
4. executes the requested semantic actions in order (the adapter logs each
   ``execute_action`` invocation — mock adapters log engine-side through the
   injected writer, process adapters log game-side through the env var);
5. terminates the adapter, then **reads the session log back** through the
   strict reader so a corrupt or incomplete session is caught at the boundary,
   and reports how many requested actions actually made it into the log
   (honesty: an adapter that does not log cannot record).
"""
from __future__ import annotations

import shutil
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from ..adapters.process import ProcessAdapter
from ..core.errors import ConfigError, FixtureError, SessionError
from ..core.models import ActionSpec, utc_now_iso
from ..museum.fixtures import FixtureStore
from .reader import read_session_log
from .schema import SESSION_LOG_ENV_VAR, SessionMeta
from .writer import SessionLogWriter


def new_recording_id() -> str:
    return f"rec-{uuid.uuid4().hex[:12]}"


@dataclass
class RecordingResult:
    session_path: Path
    recording_id: str
    project_id: str
    game_id: str
    version_id: str
    fixture_id: str
    adapter_id: str
    requested_actions: int
    recorded_actions: int
    catalog_size: int
    workdir: Path


class SessionRecorder:
    """Records one semantic session against one registered version."""

    def __init__(
        self,
        *,
        project,
        fixtures: FixtureStore,
        on_event: Callable[[str, dict[str, Any]], None] | None = None,
    ) -> None:
        self.project = project
        self.fixtures = fixtures
        self._on_event = on_event

    def record(
        self,
        *,
        version_id: str,
        fixture_id: str,
        out_path: Path | str,
        actions: list[ActionSpec] | None = None,
        recording_id: str | None = None,
        keep_workdir: bool = False,
    ) -> RecordingResult:
        actions = actions or []
        project = self.project
        version = project.get_version(version_id)
        if version is None:
            raise ConfigError(f"unknown version: {version_id}")
        fixture = self.fixtures.get(fixture_id)
        if fixture is None:
            raise FixtureError(f"unknown fixture: {fixture_id}")

        recording_id = recording_id or new_recording_id()
        out_path = Path(out_path)
        session_dir = project.sessions_dir / recording_id
        if session_dir.exists():
            shutil.rmtree(session_dir)
        session_dir.mkdir(parents=True, exist_ok=True)

        fixture_copy = self.fixtures.copy_to(fixture_id, session_dir, "save_input.bin")
        adapter = self._make_adapter(version, session_dir, out_path)

        writer: SessionLogWriter | None = None
        try:
            if isinstance(adapter, ProcessAdapter):
                hello = adapter.start()  # launches process + hello handshake
            else:
                hello = adapter.hello()
            if (
                hello.game_id
                and version.metadata.get("game_id")
                and hello.game_id != version.metadata["game_id"]
            ):
                raise SessionError(
                    f"adapter game id {hello.game_id!r} != registered "
                    f"{version.metadata['game_id']!r}"
                )
            meta = SessionMeta(
                type="meta",
                schema="cl-session/1",
                recording_id=recording_id,
                project_id=project.config.project_id,
                game_id=hello.game_id or version.game_id,
                version_id=version_id,
                fixture_id=fixture_id,
                adapter_id=version.adapter,
                created_at=utc_now_iso(),
            )
            catalog = [action.model_dump() for action in hello.profile.actions]
            writer = SessionLogWriter(out_path, meta, catalog)
            # In-process adapters log engine-side through the writer; process
            # adapters log game-side via CL_SESSION_LOG (set at launch).
            if not isinstance(adapter, ProcessAdapter):
                adapter.session_log = writer

            adapter.request(
                "load_save", {"path": str(fixture_copy), "save_id": version_id}
            )
            self._emit("session_loaded", {"version_id": version_id, "fixture_id": fixture_id})

            for spec in actions:
                result = adapter.request(
                    "execute_action",
                    {"action_id": spec.action_id, "params": dict(spec.params)},
                )
                if not isinstance(result, dict):
                    raise SessionError(
                        f"execute_action({spec.action_id!r}) returned a non-object result"
                    )
                self._emit(
                    "action_done",
                    {"action_id": spec.action_id, "ok": bool(result.get("ok"))},
                )
        finally:
            try:
                adapter.terminate()
            except Exception:
                pass
            if writer is not None:
                writer.close()

        # Boundary validation: read the session log back through the strict
        # reader. A requested-vs-recorded mismatch is surfaced via
        # RecordingResult (the CLI warns): an adapter that does not log
        # sessions cannot record, and that must never be silent.
        log = read_session_log(out_path)
        recorded = len(log.actions)

        if not keep_workdir:
            shutil.rmtree(session_dir, ignore_errors=True)

        return RecordingResult(
            session_path=out_path,
            recording_id=recording_id,
            project_id=project.config.project_id,
            game_id=log.meta.game_id,
            version_id=version_id,
            fixture_id=fixture_id,
            adapter_id=version.adapter,
            requested_actions=len(actions),
            recorded_actions=recorded,
            catalog_size=len(log.catalogued_action_ids() or ()),
            workdir=session_dir,
        )

    # -- internals ---------------------------------------------------------------

    def _make_adapter(self, version, workdir: Path, session_log_path: Path):
        """Build the adapter for a version with session logging enabled.

        Mirrors the run pipeline's adapter factory, with one addition: process
        adapters receive ``CL_SESSION_LOG`` in their environment so the
        game-side adapter appends action records to the session file.
        """
        if version.adapter == "mock":
            from ..adapters.base import MockAdapter

            return MockAdapter(
                regressions=version.metadata.get("mock_regressions") == "true",
                game_version=version.version_id,
                workdir=workdir,
            )
        command = self.project.resolve_command(version.launch.command, session_dir=workdir)
        env = dict(version.launch.env)
        env[SESSION_LOG_ENV_VAR] = str(session_log_path)
        return ProcessAdapter(
            command,
            workdir=workdir,
            env=env,
            startup_timeout=version.launch.startup_timeout_seconds,
            request_timeout=version.launch.request_timeout_seconds,
            shutdown_timeout=version.launch.shutdown_timeout_seconds,
            log_path=workdir / f"{version.version_id}.stderr.log",
            name=version.version_id,
        )

    def _emit(self, event: str, data: dict[str, Any]) -> None:
        if self._on_event:
            try:
                self._on_event(event, data)
            except Exception:
                pass
