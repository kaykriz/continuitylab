"""Observation path candidates for the contract builder's path autocomplete.

Backs ``GET /api/profiles/{game_id}/paths`` (ADR 0009, capability 3).

Honest sourcing — investigated 2026-12-10 before implementation:

* **Runtime observations ARE persisted.** Every run record stores the full
  canonicalised observation documents of every step
  (``StepRecord.baseline_observation`` / ``candidate_observation`` in
  ``core/models.py``), persisted both as JSON artifacts under
  ``runs/<run_id>/run.json`` and as a copy in the SQLite ``runs`` table
  (``museum/database.py``).
* **Adapter-declared game profiles ARE persisted.** ``RunRecord.
  baseline_profile`` / ``candidate_profile`` hold the ``cl-game-profile/1``
  payload from the adapter ``hello`` handshake (``core/session.py``),
  including declared ``queries`` and ``set_paths``.
* The museum stores fixture bytes only (no observations), and session
  working directories are scratch space removed/reused between runs —
  neither is a path source.

Candidates are therefore derived **only from persisted run records** of the
requested game:

1. Declared profile paths (curated): ``queries[].path`` (kept verbatim,
   ``{param}`` placeholders included, plus a ``*``-collapsed variant for
   placeholder paths) and ``set_paths[].pattern``.
2. Observed paths from the persisted step observations: concrete leaf
   paths, list-valued paths (``set_compare`` targets) and wildcard
   skeletons (list indices and id-like dict keys collapsed to ``*``).

Nothing is inferred at request time beyond reading persisted records, and
no path is ever fabricated: a game with no runs yet gets an empty candidate
list plus an explanatory note. (The brief's fallback — deriving candidates
from contract patterns + scenario action params — applies only if runtime
observations were not persisted; they are, so it is not needed here.)

``game_id`` is used exclusively for string matching against registered
versions and never in filesystem paths; it is still validated against the
same strict id pattern as version/contract ids so traversal attempts, null
bytes and separators are rejected at the boundary.
"""
from __future__ import annotations

import re
from typing import Any

from ..services import ProjectServices

#: Same strict id pattern as VersionRef.version_id / ContractFile.contract_id.
GAME_ID_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")

#: Bounds so a pathological observation document cannot blow up the response.
MAX_DEPTH = 8
MAX_LIST_SAMPLE = 8
MAX_RUNS_EXAMINED = 200
MAX_PATHS = 500


def validate_game_id(game_id: str) -> str | None:
    """Return an error message when *game_id* is invalid, else ``None``.

    Rejects null bytes, path separators, parent traversal and anything that
    does not match the strict id pattern. The value is never used to touch
    the filesystem (see module docstring), but boundary validation keeps the
    rejection explicit and testable.
    """
    if "\x00" in game_id:
        return "game_id contains a null byte"
    if not GAME_ID_PATTERN.match(game_id):
        return f"invalid game_id: {game_id!r}"
    return None


def _join(prefix: str, segment: str) -> str:
    return f"{prefix}.{segment}" if prefix else segment


def _collect_concrete(value: Any, prefix: str, out: set[str], depth: int) -> None:
    """Concrete dotted paths from an observation document.

    Dicts are descended; a list emits its own path (the list value itself is
    a ``set_compare`` / ``numeric_delta`` target) and is not descended —
    concrete element indices are not stable contract paths.
    """
    if depth > MAX_DEPTH:
        return
    if isinstance(value, dict):
        if not value:
            if prefix:
                out.add(prefix)
            return
        for key, child in value.items():
            _collect_concrete(child, _join(prefix, str(key)), out, depth + 1)
    elif isinstance(value, list):
        if prefix:
            out.add(prefix)
    elif prefix:
        out.add(prefix)


def _collect_skeleton(value: Any, prefix: str, out: set[str], depth: int) -> None:
    """Wildcard skeleton paths for authoring assistance.

    List indices collapse to ``*`` (bounded sample of elements). Dict keys
    whose values are containers collapse to ``*`` in addition to the literal
    key — but only below the root (top-level observation fields such as
    ``quests`` or ``inventory`` are fixed schema, not ids), and the collapsed
    variant keeps dict keys literal inside its subtree so a path never
    double-collapses (``inventory.items.*.count``, not
    ``inventory.items.*.*.count``). This yields authoring-ready patterns such
    as ``inventory.items.*.count`` or ``quests.*.status``.
    """
    if depth > MAX_DEPTH:
        return
    if isinstance(value, dict):
        for key, child in value.items():
            segment = _join(prefix, str(key))
            if isinstance(child, (dict, list)) and child:
                _collect_skeleton(child, segment, out, depth + 1)
                # Collapse id-like dicts (container values, more than one
                # key) below the root; single-key dicts are field-like.
                if depth >= 1 and len(value) > 1:
                    _collect_star(child, _join(prefix, "*"), out, depth + 1)
            else:
                _collect_skeleton(child, segment, out, depth + 1)
    elif isinstance(value, list):
        if prefix:
            out.add(prefix)
        for item in value[:MAX_LIST_SAMPLE]:
            if isinstance(item, (dict, list)) and item:
                _collect_skeleton(item, _join(prefix, "*"), out, depth + 1)
    elif prefix:
        out.add(prefix)


def _collect_star(value: Any, prefix: str, out: set[str], depth: int) -> None:
    """Subtree below a collapsed (``*``) dict key.

    Dict keys stay literal here (the level above already collapsed) while
    list indices still collapse to ``*``.
    """
    if depth > MAX_DEPTH:
        return
    if isinstance(value, dict):
        for key, child in value.items():
            _collect_star(child, _join(prefix, str(key)), out, depth + 1)
    elif isinstance(value, list):
        if prefix:
            out.add(prefix)
        for item in value[:MAX_LIST_SAMPLE]:
            if isinstance(item, (dict, list)) and item:
                _collect_star(item, _join(prefix, "*"), out, depth + 1)
    elif prefix:
        out.add(prefix)


def _profile_candidates(profile: dict[str, Any]) -> list[dict[str, str]]:
    """Declared paths from a persisted ``cl-game-profile/1`` payload."""
    out: list[dict[str, str]] = []
    for query in profile.get("queries") or []:
        if not isinstance(query, dict):
            continue
        path = query.get("path")
        if isinstance(path, str) and path:
            out.append({"path": path, "source": "profile", "kind": "query"})
            if "{" in path:
                # Offer the wildcard-collapsed variant too: contract rule
                # paths do not substitute {param} placeholders.
                collapsed = re.sub(r"\{[^{}]*\}", "*", path)
                if collapsed != path:
                    out.append({
                        "path": collapsed,
                        "source": "profile",
                        "kind": "query_wildcard",
                    })
    for set_path in profile.get("set_paths") or []:
        if not isinstance(set_path, dict):
            continue
        pattern = set_path.get("pattern")
        if isinstance(pattern, str) and pattern:
            out.append({"path": pattern, "source": "profile", "kind": "set_path"})
    return out


def derive_path_candidates(
    services: ProjectServices,
    game_id: str,
    *,
    max_runs: int = MAX_RUNS_EXAMINED,
    max_paths: int = MAX_PATHS,
) -> dict[str, Any] | None:
    """Path candidates for *game_id*, or ``None`` when no registered version
    declares that game id (the route maps this to 404)."""
    versions = [v for v in services.list_versions() if v.game_id == game_id]
    if not versions:
        return None
    version_ids = {v.version_id for v in versions}

    profile_candidates: dict[str, dict[str, str]] = {}
    concrete: set[str] = set()
    skeletons: set[str] = set()
    runs_examined = 0

    for stored in services.db.list_runs(limit=max_runs):
        if (
            stored.get("baseline_version_id") not in version_ids
            and stored.get("candidate_version_id") not in version_ids
        ):
            continue
        runs_examined += 1
        record = stored.get("record") or {}
        for profile_key in ("baseline_profile", "candidate_profile"):
            profile = record.get(profile_key)
            if isinstance(profile, dict):
                for candidate in _profile_candidates(profile):
                    profile_candidates.setdefault(candidate["path"], candidate)
        for step in record.get("steps") or []:
            if not isinstance(step, dict):
                continue
            for obs_key in ("baseline_observation", "candidate_observation"):
                observation = step.get(obs_key)
                if isinstance(observation, dict):
                    _collect_concrete(observation, "", concrete, 0)
                    _collect_skeleton(observation, "", skeletons, 0)

    paths: list[dict[str, str]] = []
    seen: set[str] = set()

    def _add(candidate: dict[str, str]) -> None:
        # First source wins: declared profile paths outrank observed ones.
        if candidate["path"] not in seen:
            seen.add(candidate["path"])
            paths.append(candidate)

    for candidate in sorted(profile_candidates.values(), key=lambda c: c["path"]):
        _add(candidate)
    for p in sorted(concrete):
        _add({"path": p, "source": "observation", "kind": "path"})
    for p in sorted(skeletons - concrete):
        _add({"path": p, "source": "observation", "kind": "skeleton"})
    truncated = len(paths) > max_paths
    paths = paths[:max_paths]

    notes = [
        "Candidates are derived from persisted run records only: "
        "adapter-declared profiles (queries, set_paths) and the step "
        "observations stored in each run. No runtime inference is performed "
        "at request time and no path is fabricated.",
    ]
    if runs_examined == 0:
        notes.append(
            "No runs recorded for this game yet. Profiles and observations "
            "are captured per run (hello handshake + step observations), so "
            "candidates appear after the first run; paths can be typed "
            "freely in the meantime."
        )
    if truncated:
        notes.append(f"Candidate list truncated to {max_paths} paths.")

    return {
        "game_id": game_id,
        "versions": sorted(version_ids),
        "runs_examined": runs_examined,
        "paths": paths,
        "truncated": truncated,
        "notes": notes,
    }