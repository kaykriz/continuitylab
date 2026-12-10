"""Session-log → cl-scenario/1 converter with honest coverage reporting.

ADR 0008: a recorded session becomes a reproducible cross-version scenario —
fixture reference, baseline/candidate version ids, ordered semantic actions,
contract references. The converter validates every recorded action against
the **action catalog captured at record time** (the ``catalog`` record in the
session log, or an explicitly supplied catalog):

* actions whose ``action_id`` is catalogued are carried into the scenario in
  session order (game-level failures included — the run pipeline records
  asymmetric failures honestly);
* actions that map to **no catalogued semantic action** are reported as
  *uncovered* and excluded from the scenario — never silently dropped;
* the resulting scenario is labelled with its coverage (metadata +
  description), because a partial scenario must never masquerade as complete
  (charter honesty rule; prior-art §2.3).

If no catalog is available at all, coverage cannot be validated and the
converter refuses (typed error) rather than guessing.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from ..core.models import ActionSpec, Scenario
from .errors import SessionLogError
from .reader import SessionLog


@dataclass
class CoverageReport:
    """Honest coverage accounting for one session → scenario conversion."""

    total_actions: int
    covered: int
    uncovered: int
    catalog_size: int
    #: Uncovered actions: [{"step_index": int, "action_id": str, "ok": bool}]
    uncovered_actions: list[dict[str, Any]] = field(default_factory=list)
    #: Covered actions that failed at game level during the session (ok:false).
    failed_covered: int = 0

    def summary_line(self) -> str:
        return (
            f"coverage: {self.covered}/{self.total_actions} recorded actions "
            f"covered by the catalog ({self.catalog_size} catalogued); "
            f"{self.uncovered} uncovered"
        )

    def format(self) -> str:
        lines = [self.summary_line()]
        if self.uncovered_actions:
            lines.append(
                "uncovered actions (excluded from the scenario — no catalogued "
                "semantic action matches):"
            )
            for entry in self.uncovered_actions:
                lines.append(
                    f"  step {entry['step_index']}: {entry['action_id']!r}"
                    + (" (game-level failure during session)" if not entry["ok"] else "")
                )
        if self.failed_covered:
            lines.append(
                f"note: {self.failed_covered} covered action(s) failed at game "
                f"level during the session; they are kept in the scenario so the "
                f"run can judge them on both versions"
            )
        return "\n".join(lines)


@dataclass
class ConversionResult:
    scenario: Scenario
    coverage: CoverageReport
    session_recording_id: str


def convert_session_to_scenario(
    log: SessionLog,
    *,
    fixture_id: str,
    baseline_version_id: str,
    candidate_version_id: str,
    contracts: list[str] | None = None,
    scenario_id: str | None = None,
    title: str = "",
    description: str = "",
    catalog: list[dict[str, Any]] | None = None,
) -> ConversionResult:
    """Convert a validated session log into a cl-scenario/1 scenario.

    ``catalog`` overrides the session log's captured catalog (e.g. to validate
    against a different build's action catalog). When neither is available the
    conversion fails with :class:`SessionLogError`: coverage must be validated
    against *some* catalog, honestly.
    """
    catalogued_ids = _resolve_catalog_ids(log, catalog)
    covered: list[ActionSpec] = []
    uncovered: list[dict[str, Any]] = []
    failed_covered = 0

    for record in log.actions:
        if record.action_id in catalogued_ids:
            covered.append(
                ActionSpec(
                    action_id=record.action_id,
                    params=dict(record.params),
                    label=f"recorded step {record.step_index}",
                )
            )
            if not record.ok:
                failed_covered += 1
        else:
            uncovered.append(
                {
                    "step_index": record.step_index,
                    "action_id": record.action_id,
                    "ok": record.ok,
                }
            )

    coverage = CoverageReport(
        total_actions=len(log.actions),
        covered=len(covered),
        uncovered=len(uncovered),
        catalog_size=len(catalogued_ids),
        uncovered_actions=uncovered,
        failed_covered=failed_covered,
    )

    resolved_scenario_id = scenario_id or _derive_scenario_id(log.meta.recording_id)
    uncovered_ids = ", ".join(entry["action_id"] for entry in uncovered) or "none"
    default_description = (
        f"Converted from recorded session {log.meta.recording_id} "
        f"(game {log.meta.game_id} @ {log.meta.version_id}, fixture {fixture_id}). "
        f"{coverage.summary_line()}."
    )
    scenario = Scenario(
        schema="cl-scenario/1",
        scenario_id=resolved_scenario_id,
        title=title or f"Recorded session {log.meta.recording_id}",
        description=description or default_description,
        fixture_id=fixture_id,
        baseline_version_id=baseline_version_id,
        candidate_version_id=candidate_version_id,
        actions=covered,
        contracts=list(contracts or []),
        metadata={
            "recorded_from_session": log.meta.recording_id,
            "recorded_game_id": log.meta.game_id,
            "recorded_version_id": log.meta.version_id,
            "semantic_coverage": (
                f"{coverage.covered}/{coverage.total_actions} actions covered; "
                f"uncovered: {uncovered_ids}"
            ),
        },
    )
    return ConversionResult(
        scenario=scenario,
        coverage=coverage,
        session_recording_id=log.meta.recording_id,
    )


def _resolve_catalog_ids(log: SessionLog, catalog: list[dict[str, Any]] | None) -> set[str]:
    if catalog is not None:
        ids: set[str] = set()
        for entry in catalog:
            if not isinstance(entry, dict) or not str(entry.get("action_id", "")):
                raise SessionLogError(
                    "catalog entries must be objects with a non-empty 'action_id'"
                )
            ids.add(str(entry["action_id"]))
        return ids
    if log.catalog is not None:
        return log.catalog.action_ids()
    raise SessionLogError(
        "session log carries no action catalog and no catalog was supplied; "
        "coverage cannot be validated honestly (re-record with a catalog-capable "
        "recorder, or pass --catalog)"
    )


def _derive_scenario_id(recording_id: str) -> str:
    candidate = f"session-{recording_id}"
    # Scenario ids are pattern-constrained; recording ids already are, so this
    # is defensive only.
    if len(candidate) > 64 or not candidate[0].isalnum():
        candidate = candidate[:64]
    return candidate


__all__ = [
    "CoverageReport",
    "ConversionResult",
    "convert_session_to_scenario",
]
