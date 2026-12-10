"""cl-session/1 session-log writer.

The writer owns the session file from creation: it writes the mandatory meta
record (and optionally the action-catalog record) on construction, then
appends one NDJSON action record per :meth:`SessionLogWriter.record_action`
call. Both per-record and whole-file size caps are enforced (bounded IO,
SECURITY.md §2.1); exceeding a cap raises :class:`SessionLogOversizeError`
rather than truncating silently.

Process adapters (Godot reference adapter) write their own action records
directly to the file named by ``CL_SESSION_LOG``; the engine-side writer is
used for in-process mock adapters and for the meta/catalog records in both
cases. Ordering is preserved because the engine writes meta+catalog before
the first ``execute_action`` is dispatched and adapters only append on
action invocations.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from ..core.models import utc_now_iso
from .errors import SessionLogError, SessionLogOversizeError
from .schema import (
    MAX_RECORD_BYTES,
    MAX_SESSION_FILE_BYTES,
    ActionRecord,
    CatalogRecord,
    SessionMeta,
)


class SessionLogWriter:
    """Append-only NDJSON writer for cl-session/1 session logs."""

    def __init__(
        self,
        path: Path | str,
        meta: SessionMeta,
        catalog: list[dict[str, Any]] | None = None,
        *,
        max_record_bytes: int = MAX_RECORD_BYTES,
        max_file_bytes: int = MAX_SESSION_FILE_BYTES,
    ) -> None:
        self.path = Path(path)
        self.meta = meta
        self._max_record_bytes = max_record_bytes
        self._max_file_bytes = max_file_bytes
        self._bytes = 0
        self._step = 0
        self._closed = False
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._fh = self.path.open("w", encoding="utf-8", newline="\n")
        try:
            self._write_record(meta.model_dump(by_alias=True))
            if catalog is not None:
                catalog_record = CatalogRecord(type="catalog", actions=catalog)
                self._write_record(catalog_record.model_dump(by_alias=True))
        except BaseException:
            self.close()
            raise

    # -- records ---------------------------------------------------------------

    def record_action(
        self,
        action_id: str,
        params: dict[str, Any] | None = None,
        *,
        observation_hash: str | None = None,
        ok: bool = True,
        error: str | None = None,
        timestamp: str | None = None,
    ) -> ActionRecord:
        """Append one action record; returns the validated record.

        ``step_index`` is assigned by the writer (monotonically increasing per
        successfully written record). Raises :class:`SessionLogOversizeError`
        if the serialised record exceeds the per-record cap.
        """
        if self._closed:
            raise SessionLogError("session log writer is closed")
        record = ActionRecord(
            type="action",
            step_index=self._step,
            action_id=action_id,
            params=params if params is not None else {},
            observation_hash=observation_hash,
            ok=ok,
            error=error,
            timestamp=timestamp or utc_now_iso(),
        )
        self._write_record(record.model_dump(by_alias=True))
        self._step += 1
        return record

    @property
    def step_index(self) -> int:
        """Number of action records written so far."""
        return self._step

    def close(self) -> None:
        if not self._closed:
            self._closed = True
            try:
                self._fh.flush()
                self._fh.close()
            except OSError:
                pass

    def __enter__(self) -> "SessionLogWriter":
        return self

    def __exit__(self, *exc_info) -> None:
        self.close()

    # -- internals ---------------------------------------------------------------

    def _write_record(self, record: dict[str, Any]) -> None:
        line = json.dumps(record, separators=(",", ":"), ensure_ascii=True) + "\n"
        size = len(line.encode("utf-8"))
        if size > self._max_record_bytes:
            raise SessionLogOversizeError(
                f"session record exceeds the {self._max_record_bytes} byte cap "
                f"(record type {record.get('type')!r}, {size} bytes)"
            )
        if self._bytes + size > self._max_file_bytes:
            raise SessionLogOversizeError(
                f"session log exceeds the {self._max_file_bytes} byte cap"
            )
        self._fh.write(line)
        self._bytes += size
        self._fh.flush()
