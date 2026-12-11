"""Repeat-observation determinism probes (capability 9, ADR 0011).

A determinism check replays the same fixture + action sequence N times
against a single build and compares the canonicalised observations per
path. Honest diagnostics:

* ``unstable_paths`` — the observation paths whose canonical value differed
  across repeats, each with the per-repeat SHA-256 of that path's canonical
  value (``null`` when the path was absent in a repeat);
* ``repeat_hashes`` — the full-state hash of every repeat;
* ``repeat_errors`` — per-repeat action errors (an action failing on some
  repeats but not others is itself substrate instability).

The check is a *substrate* gate, not a proof: N identical repeats establish
reproducibility under the observed conditions, nothing more. Cause diagnosis
(RNG / timing / float heuristics) is deliberately out of scope here and would
be clearly labelled heuristic if added (prior art §9).
"""
from __future__ import annotations

import hashlib
import json
import shutil
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from ..core.canonical import canonical_json, canonicalize, state_hash
from ..core.errors import CancelledError, SessionError
from ..core.models import Scenario, utc_now_iso
from ..core.session import RunOrchestrator

#: Cap on reported unstable paths (bounded response size; ``truncated`` flags it).
MAX_REPORTED_UNSTABLE_PATHS = 200
#: Cap on flattened observation paths per repeat (memory bound).
MAX_FLATTENED_PATHS = 5000

_MISSING = object()


@dataclass
class DeterminismResult:
    """Outcome of one determinism check.

    ``verdict`` is ``"deterministic"``, ``"unstable"`` or ``"error"``.
    ``to_dict()`` carries the agreed API contract shape
    (``deterministic``, ``unstable_paths``, ``repeats``, ``verdict``) plus
    honest diagnostics.
    """

    check_id: str
    version_id: str
    fixture_id: str
    scenario_id: str | None
    repeats: int
    deterministic: bool
    verdict: str
    unstable_paths: list[dict[str, Any]] = field(default_factory=list)
    repeat_hashes: list[str] = field(default_factory=list)
    repeat_errors: list[list[str]] = field(default_factory=list)
    truncated: bool = False
    error: str | None = None
    created_at: str = field(default_factory=utc_now_iso)
    duration_seconds: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "check_id": self.check_id,
            "version_id": self.version_id,
            "fixture_id": self.fixture_id,
            "scenario_id": self.scenario_id,
            "repeats": self.repeats,
            "deterministic": self.deterministic,
            "verdict": self.verdict,
            "unstable_paths": self.unstable_paths,
            "repeat_hashes": self.repeat_hashes,
            "repeat_errors": self.repeat_errors,
            "truncated": self.truncated,
            "error": self.error,
            "created_at": self.created_at,
            "duration_seconds": round(self.duration_seconds, 3),
        }


class DeterminismProbe:
    """Replays one version's fixture + actions N times and compares observations.

    A single adapter session is bound to the probed version; each repeat is an
    independent load → actions → observe cycle (the fixture is re-copied from
    the museum per repeat so a mutated save file cannot leak between repeats).
    """

    def __init__(
        self,
        orchestrator: RunOrchestrator,
        *,
        on_event: Callable[[str, dict[str, Any]], None] | None = None,
    ) -> None:
        self.orchestrator = orchestrator
        self.on_event = on_event

    def check(
        self,
        *,
        version_id: str,
        fixture_id: str,
        scenario: Scenario | None = None,
        repeats: int = 3,
        cancel_check: Callable[[], bool] | None = None,
    ) -> DeterminismResult:
        project = self.orchestrator.project
        if project.get_version(version_id) is None:
            raise SessionError(f"unknown version: {version_id}")
        if self.orchestrator.fixtures.get(fixture_id) is None:
            raise SessionError(f"unknown fixture: {fixture_id}")
        if repeats < 2:
            raise SessionError(
                "repeats must be >= 2: a single observation cannot establish determinism"
            )

        check_id = f"det-{uuid.uuid4().hex[:12]}"
        started = time.monotonic()
        session_root = project.sessions_dir / check_id
        session = None
        repeat_observations: list[dict[str, Any]] = []
        repeat_hashes: list[str] = []
        repeat_errors: list[list[str]] = []
        error: str | None = None
        try:
            session = self.orchestrator.start_single_session(
                version_id, session_root / "probe", self.on_event
            )
            set_paths = session.profile.set_path_patterns()
            for r in range(repeats):
                if cancel_check is not None and cancel_check():
                    raise CancelledError(
                        f"determinism check {check_id} cancelled (repeat {r})"
                    )
                errors: list[str] = []
                # Fresh copy per repeat: museum evidence is never mutated and
                # a save file written by an action cannot leak into the next
                # repeat's load.
                fixture_copy = self.orchestrator.fixtures.copy_to(
                    fixture_id, session_root / "probe" / f"repeat-{r}", "save_input.bin"
                )
                session.load_save(fixture_copy)
                if scenario is not None:
                    for action in scenario.actions:
                        result = session.execute(action.action_id, action.params)
                        if not result.get("ok"):
                            errors.append(
                                f"{action.action_id}: {result.get('error') or 'action failed'}"
                            )
                observation = canonicalize(session.observe(), set_paths=set_paths)
                repeat_observations.append(observation)
                repeat_hashes.append(state_hash(observation, set_paths=set_paths))
                repeat_errors.append(errors)
                _emit(self.on_event, "determinism_repeat",
                      {"check_id": check_id, "repeat": r, "state_hash": repeat_hashes[-1]})
        except Exception as exc:
            error = f"{type(exc).__name__}: {exc}"
            if isinstance(exc, (CancelledError, SessionError)):
                raise
        finally:
            if session is not None:
                session.close()
            shutil.rmtree(session_root, ignore_errors=True)

        if error is not None:
            result = DeterminismResult(
                check_id=check_id,
                version_id=version_id,
                fixture_id=fixture_id,
                scenario_id=scenario.scenario_id if scenario else None,
                repeats=repeats,
                deterministic=False,
                verdict="error",
                repeat_hashes=repeat_hashes,
                repeat_errors=repeat_errors,
                error=error,
                duration_seconds=time.monotonic() - started,
            )
            self._persist(result)
            return result

        analysis = analyse_repeats(repeat_observations)
        errors_unstable = len({json.dumps(e, sort_keys=True) for e in repeat_errors}) > 1
        deterministic = (
            len(set(repeat_hashes)) == 1
            and analysis.identical
            and not errors_unstable
        )
        result = DeterminismResult(
            check_id=check_id,
            version_id=version_id,
            fixture_id=fixture_id,
            scenario_id=scenario.scenario_id if scenario else None,
            repeats=repeats,
            deterministic=deterministic,
            verdict="deterministic" if deterministic else "unstable",
            unstable_paths=analysis.unstable_paths,
            repeat_hashes=repeat_hashes,
            repeat_errors=repeat_errors,
            truncated=analysis.truncated,
            duration_seconds=time.monotonic() - started,
        )
        self._persist(result)
        return result

    def _persist(self, result: DeterminismResult) -> None:
        """Write the check artifact under ``data/determinism/`` (atomic)."""
        directory = self.orchestrator.project.determinism_dir
        directory.mkdir(parents=True, exist_ok=True)
        target = directory / f"{result.check_id}.json"
        tmp = target.with_suffix(".tmp")
        tmp.write_text(json.dumps(result.to_dict(), indent=2) + "\n", encoding="utf-8")
        tmp.replace(target)


@dataclass
class RepeatAnalysis:
    identical: bool
    unstable_paths: list[dict[str, Any]]
    truncated: bool


def analyse_repeats(repeat_observations: list[dict[str, Any]]) -> RepeatAnalysis:
    """Compare canonicalised observations per path across repeats.

    Returns the unstable paths (each with per-repeat value hashes; ``None``
    where the path was absent) and whether reporting was truncated.
    """
    if not repeat_observations:
        return RepeatAnalysis(identical=True, unstable_paths=[], truncated=False)
    flattened = [_flatten(obs) for obs in repeat_observations]
    # Ordered union of paths (first-seen order keeps diagnostics readable).
    all_paths: list[str] = []
    seen: set[str] = set()
    for flat in flattened:
        for path in flat:
            if path not in seen:
                seen.add(path)
                all_paths.append(path)

    unstable: list[dict[str, Any]] = []
    truncated = False
    for path in all_paths:
        values = [flat.get(path, _MISSING) for flat in flattened]
        distinct = {
            canonical_json(v) if v is not _MISSING else None for v in values
        }
        if len(distinct) > 1:
            if len(unstable) >= MAX_REPORTED_UNSTABLE_PATHS:
                truncated = True
                break
            unstable.append({
                "path": path,
                "hashes": [
                    hashlib.sha256(canonical_json(v).encode("utf-8")).hexdigest()
                    if v is not _MISSING
                    else None
                    for v in values
                ],
            })
    return RepeatAnalysis(identical=not unstable, unstable_paths=unstable, truncated=truncated)


def _flatten(value: Any) -> dict[str, Any]:
    """Flatten a canonicalised observation into ``dotted.path -> value``.

    Lists are indexed (``items[0]``); canonicalisation has already sorted
    declared set paths, so remaining order differences are genuine.
    Bounded by :data:`MAX_FLATTENED_PATHS`.
    """
    out: dict[str, Any] = {}

    def walk(v: Any, path: str) -> None:
        if len(out) >= MAX_FLATTENED_PATHS:
            return
        if isinstance(v, dict):
            if not v and path:
                out[path] = {}
            for key, child in v.items():
                walk(child, f"{path}.{key}" if path else str(key))
        elif isinstance(v, list):
            if not v and path:
                out[path] = []
            for index, item in enumerate(v):
                walk(item, f"{path}[{index}]")
        else:
            out[path] = v

    walk(value, "")
    return out


def check_determinism(
    orchestrator: RunOrchestrator,
    *,
    version_id: str,
    fixture_id: str,
    scenario: Scenario | None = None,
    repeats: int = 3,
    on_event: Callable[[str, dict[str, Any]], None] | None = None,
    cancel_check: Callable[[], bool] | None = None,
) -> DeterminismResult:
    """Convenience wrapper: build a probe and run one check (persisting the artifact)."""
    probe = DeterminismProbe(orchestrator, on_event=on_event)
    return probe.check(
        version_id=version_id,
        fixture_id=fixture_id,
        scenario=scenario,
        repeats=repeats,
        cancel_check=cancel_check,
    )


def _emit(callback, event: str, data: dict[str, Any]) -> None:
    if callback:
        try:
            callback(event, data)
        except Exception:
            pass