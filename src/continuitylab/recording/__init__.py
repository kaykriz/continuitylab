"""Semantic-first gameplay recording (cl-session/1, ADR 0008).

This module implements the recording half of ContinuityLab's v0.2.0
capability 2: adapters log each ``execute_action`` invocation (action id,
params, resulting observation hash, step index, timestamp) into an NDJSON
session log alongside the existing protocol traffic, and a converter turns a
session log into a ``cl-scenario/1`` scenario with **honest coverage
reporting** — actions that map to no catalogued semantic action are reported
as uncovered and excluded, never silently dropped.

Public surface:

* :data:`SCHEMA_SESSION` — the ``cl-session/1`` schema constant;
* :class:`SessionLogWriter` / :func:`read_session_log` — bounded-IO writer
  and strict reader (malformed/oversize/truncated records are typed errors);
* :func:`convert_session_to_scenario` — converter with :class:`CoverageReport`;
* :class:`SessionRecorder` — drives a registered adapter with session logging
  enabled (used by ``continuitylab record``).

Raw-input recording and raw-input→semantic inference are deliberately out of
scope (ADR 0008 decisions 3–4); see ``docs/handoffs/v020-recorder.md``.
"""
from .converter import ConversionResult, CoverageReport, convert_session_to_scenario
from .errors import (
    SessionLogError,
    SessionLogMalformedError,
    SessionLogOversizeError,
    SessionLogTruncatedError,
)
from .reader import SessionLog, read_session_log
from .recorder import RecordingResult, SessionRecorder, new_recording_id
from .schema import (
    MAX_RECORD_BYTES,
    MAX_SESSION_FILE_BYTES,
    SESSION_LOG_ENV_VAR,
    SCHEMA_SESSION,
    ActionRecord,
    CatalogAction,
    CatalogRecord,
    SessionMeta,
)
from .writer import SessionLogWriter

__all__ = [
    "SCHEMA_SESSION",
    "SESSION_LOG_ENV_VAR",
    "MAX_RECORD_BYTES",
    "MAX_SESSION_FILE_BYTES",
    "SessionMeta",
    "CatalogAction",
    "CatalogRecord",
    "ActionRecord",
    "SessionLogWriter",
    "SessionLog",
    "read_session_log",
    "SessionLogError",
    "SessionLogMalformedError",
    "SessionLogOversizeError",
    "SessionLogTruncatedError",
    "CoverageReport",
    "ConversionResult",
    "convert_session_to_scenario",
    "SessionRecorder",
    "RecordingResult",
    "new_recording_id",
]
