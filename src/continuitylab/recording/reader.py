"""cl-session/1 session-log reader with strict boundary validation.

Session logs are untrusted data (SECURITY.md §2.1): the reader streams the
file line-by-line under bounded IO (per-record cap, whole-file cap), rejects
malformed / oversize / truncated records with typed errors, and enforces the
record-ordering and step-index invariants:

* the first record must be the meta record (``cl-session/1``);
* the catalog record (if present) must be the second record;
* action records follow, with strictly increasing ``step_index``;
* the file must end with a newline — a final partial line means the log was
  truncated (e.g. a crash mid-write) and is refused by default.

Nothing is silently dropped: any violation raises a typed
:class:`~continuitylab.recording.errors.SessionLogError`.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .errors import (
    SessionLogError,
    SessionLogMalformedError,
    SessionLogOversizeError,
    SessionLogTruncatedError,
)
from .schema import (
    MAX_RECORD_BYTES,
    MAX_SESSION_FILE_BYTES,
    ActionRecord,
    CatalogRecord,
    SessionMeta,
)


@dataclass
class SessionLog:
    """A validated cl-session/1 log: meta + optional catalog + action records."""

    path: Path
    meta: SessionMeta
    catalog: CatalogRecord | None = None
    actions: list[ActionRecord] = field(default_factory=list)

    @property
    def action_count(self) -> int:
        return len(self.actions)

    def catalogued_action_ids(self) -> set[str] | None:
        """Catalogued action ids, or None when the log carries no catalog."""
        if self.catalog is None:
            return None
        return self.catalog.action_ids()


def read_session_log(
    path: Path | str,
    *,
    max_record_bytes: int = MAX_RECORD_BYTES,
    max_file_bytes: int = MAX_SESSION_FILE_BYTES,
) -> SessionLog:
    """Read and validate a cl-session/1 session log.

    Raises a typed :class:`SessionLogError` subclass on any violation; never
    returns a partially validated log.
    """
    p = Path(path)
    if not p.is_file():
        raise SessionLogError(f"session log not found: {p}")

    meta: SessionMeta | None = None
    catalog: CatalogRecord | None = None
    actions: list[ActionRecord] = []
    last_step = -1
    total_bytes = 0
    line_no = 0

    with p.open("rb") as fh:
        while True:
            raw = fh.readline(max_record_bytes + 1)
            if not raw:
                break
            line_no += 1
            total_bytes += len(raw)
            if len(raw) > max_record_bytes:
                raise SessionLogOversizeError(
                    f"session log line {line_no} exceeds the {max_record_bytes} "
                    f"byte per-record cap"
                )
            if total_bytes > max_file_bytes:
                raise SessionLogOversizeError(
                    f"session log exceeds the {max_file_bytes} byte file cap"
                )
            if not raw.endswith(b"\n"):
                raise SessionLogTruncatedError(
                    f"session log line {line_no} is incomplete (no trailing "
                    f"newline); the log was truncated"
                )
            try:
                line = raw.decode("utf-8")
            except UnicodeDecodeError as exc:
                raise SessionLogMalformedError(
                    f"session log line {line_no} is not valid UTF-8: {exc}"
                ) from exc
            if not line.strip():
                continue  # tolerate blank lines (NDJSON convention)
            try:
                data = json.loads(line)
            except json.JSONDecodeError as exc:
                raise SessionLogMalformedError(
                    f"session log line {line_no} is not valid JSON: {exc}"
                ) from exc
            if not isinstance(data, dict):
                raise SessionLogMalformedError(
                    f"session log line {line_no} must be a JSON object"
                )
            record_type = data.get("type")
            try:
                if record_type == "meta":
                    if meta is not None:
                        raise SessionLogMalformedError(
                            f"session log line {line_no}: duplicate meta record "
                            f"(meta must be the first record)"
                        )
                    if actions or catalog is not None:
                        raise SessionLogMalformedError(
                            f"session log line {line_no}: meta record must be first"
                        )
                    meta = _validate(SessionMeta, data, line_no)
                elif record_type == "catalog":
                    if meta is None:
                        raise SessionLogMalformedError(
                            f"session log line {line_no}: catalog record before "
                            f"meta record"
                        )
                    if catalog is not None or actions:
                        raise SessionLogMalformedError(
                            f"session log line {line_no}: catalog record must "
                            f"directly follow the meta record"
                        )
                    catalog = _validate(CatalogRecord, data, line_no)
                elif record_type == "action":
                    if meta is None:
                        raise SessionLogMalformedError(
                            f"session log line {line_no}: action record before "
                            f"meta record"
                        )
                    record = _validate(ActionRecord, data, line_no)
                    if record.step_index <= last_step:
                        raise SessionLogMalformedError(
                            f"session log line {line_no}: step_index "
                            f"{record.step_index} is not strictly increasing "
                            f"(previous {last_step})"
                        )
                    last_step = record.step_index
                    actions.append(record)
                else:
                    raise SessionLogMalformedError(
                        f"session log line {line_no}: unknown record type "
                        f"{record_type!r} (expected meta/catalog/action)"
                    )
            except SessionLogMalformedError:
                raise
            except SessionLogError:
                raise
            except Exception as exc:  # pydantic ValidationError et al.
                raise SessionLogMalformedError(
                    f"session log line {line_no}: invalid {record_type!r} record: {exc}"
                ) from exc

    if meta is None:
        raise SessionLogMalformedError(
            f"session log {p} contains no meta record "
            f"(empty or action-only logs are not valid cl-session/1)"
        )
    return SessionLog(path=p, meta=meta, catalog=catalog, actions=actions)


def _validate(model: type, data: dict[str, Any], line_no: int) -> Any:
    try:
        return model.model_validate(data)
    except Exception as exc:
        raise SessionLogMalformedError(
            f"session log line {line_no}: invalid {model.__name__}: {exc}"
        ) from exc
