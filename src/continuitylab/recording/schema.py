"""cl-session/1 schema: record models and bounded-IO caps (ADR 0008).

A session log is a newline-delimited JSON (NDJSON) file with strict ordering:

1. exactly one **meta** record (first line) — session metadata: project, game
   id, version id, fixture id, adapter id, recording id;
2. optionally one **catalog** record (second line) — the action catalog
   (``cl-game-profile/1`` ``actions`` shape) captured at record time, used by
   the converter for honest coverage validation;
3. zero or more **action** records — one per ``execute_action`` invocation:
   action id, params, resulting observation hash, step index, timestamp.

Session logs contain **no save content beyond hashes and params** (ADR 0008
security consequence). Every record is validated strictly at the reader
boundary; unknown fields are rejected.

Bounded IO (SECURITY.md §2.1): each record is capped at
:data:`MAX_RECORD_BYTES` and the whole file at :data:`MAX_SESSION_FILE_BYTES`;
the reader enforces both while streaming line-by-line.
"""
from __future__ import annotations

from typing import Any, Literal

from pydantic import ConfigDict, Field

from ..core.models import StrictModel, utc_now_iso

SCHEMA_SESSION = "cl-session/1"

#: Per-record size cap (1 MiB). Action records carry params + a hash only, so
#: this is generous; oversized records are rejected, never truncated silently.
MAX_RECORD_BYTES = 1 * 1024 * 1024

#: Whole-file cap (64 MiB) for the reader/writer bounded-IO discipline.
MAX_SESSION_FILE_BYTES = 64 * 1024 * 1024

#: Environment variable read by process adapters to enable session logging.
SESSION_LOG_ENV_VAR = "CL_SESSION_LOG"


class SessionMeta(StrictModel):
    """The mandatory first record of a cl-session/1 log."""

    type_: Literal["meta"] = Field(alias="type")
    schema_: Literal[SCHEMA_SESSION] = Field(alias="schema")
    recording_id: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
    project_id: str = Field(min_length=1)
    game_id: str = Field(min_length=1)
    version_id: str = Field(min_length=1)
    fixture_id: str = Field(min_length=1)
    adapter_id: str = Field(min_length=1)
    created_at: str = Field(min_length=1)
    protocol_version: int = 1

    model_config = ConfigDict(extra="forbid", populate_by_name=True)


class CatalogAction(StrictModel):
    """One catalogued semantic action (``enumerate_actions`` / profile shape).

    Only ``action_id`` is semantically load-bearing for coverage validation;
    unknown extra fields are tolerated (``extra="allow"``) so catalog entries
    from adapters that declare more metadata survive the boundary.
    """

    action_id: str = Field(min_length=1)
    description: str = ""
    params: list[dict[str, Any]] = Field(default_factory=list)
    category: str = ""

    model_config = ConfigDict(extra="allow")


class CatalogRecord(StrictModel):
    """The optional second record: the action catalog captured at record time."""

    type_: Literal["catalog"] = Field(alias="type")
    actions: list[CatalogAction] = Field(default_factory=list)

    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    def action_ids(self) -> set[str]:
        return {a.action_id for a in self.actions}


class ActionRecord(StrictModel):
    """One ``execute_action`` invocation recorded during the session."""

    type_: Literal["action"] = Field(alias="type")
    step_index: int = Field(ge=0)
    action_id: str = Field(min_length=1)
    params: dict[str, Any] = Field(default_factory=dict)
    #: Hash of the post-action observation (informational; the engine
    #: canonicalises observations itself). Null when the action failed or the
    #: adapter does not compute hashes.
    observation_hash: str | None = None
    ok: bool
    error: str | None = None
    timestamp: str = Field(min_length=1)

    model_config = ConfigDict(extra="forbid", populate_by_name=True)


def new_action_record(
    *,
    step_index: int,
    action_id: str,
    params: dict[str, Any] | None = None,
    observation_hash: str | None = None,
    ok: bool = True,
    error: str | None = None,
    timestamp: str | None = None,
) -> ActionRecord:
    """Build and validate an action record (used by writers and tests)."""
    return ActionRecord(
        type="action",
        step_index=step_index,
        action_id=action_id,
        params=params or {},
        observation_hash=observation_hash,
        ok=ok,
        error=error,
        timestamp=timestamp or utc_now_iso(),
    )


__all__ = [
    "SCHEMA_SESSION",
    "MAX_RECORD_BYTES",
    "MAX_SESSION_FILE_BYTES",
    "SESSION_LOG_ENV_VAR",
    "SessionMeta",
    "CatalogAction",
    "CatalogRecord",
    "ActionRecord",
    "new_action_record",
]
