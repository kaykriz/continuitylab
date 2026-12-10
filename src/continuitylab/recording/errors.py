"""Typed errors for the semantic recording subsystem (cl-session/1).

All errors subclass :class:`~continuitylab.core.errors.ContinuityLabError` so
the CLI/API can react programmatically via the stable ``code`` attribute.
Session logs are untrusted data at the converter boundary (SECURITY.md §2.1):
malformed, oversize and truncated records are rejected with distinct typed
errors rather than silently skipped.
"""
from __future__ import annotations

from ..core.errors import ContinuityLabError


class SessionLogError(ContinuityLabError):
    """Base class for session-log errors."""

    code = "E_CL_SESSION_LOG"


class SessionLogMalformedError(SessionLogError):
    """A record is not valid cl-session/1 (bad JSON, wrong shape, unknown type,
    missing meta record, broken ordering or step-index invariant)."""

    code = "E_CL_SESSION_LOG_MALFORMED"


class SessionLogOversizeError(SessionLogError):
    """A record or the whole session log exceeds the bounded-IO caps
    (SECURITY.md: untrusted data is parsed under strict size limits)."""

    code = "E_CL_SESSION_LOG_OVERSIZE"


class SessionLogTruncatedError(SessionLogError):
    """The session log ends mid-record (incomplete final line, e.g. a crash
    during writing). Refused by default: a truncated log is not honest."""

    code = "E_CL_SESSION_LOG_TRUNCATED"
