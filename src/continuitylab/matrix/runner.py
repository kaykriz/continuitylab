"""Matrix run orchestration (capability 7, ADR 0011).

One scenario × a fixture set × a version pair, driven through the existing
run orchestration with bounded local concurrency. The concurrency bound is
supplied by the caller (the API passes the job executor's worker bound —
"the existing job executor's limits are reused"); there is no distributed
execution.

Honesty invariants:

* every cell is counted exactly once in the summary;
* a cell that fails to run becomes an ``inconclusive`` cell whose failure is
  preserved in ``error`` and in the record's ``errors`` list — partial
  failures are never aggregated away;
* when the determinism substrate is unstable (or the substrate check itself
  fails), the matrix refuses to present pass/fail: every cell is
  ``inconclusive`` and ``deterministic_substrate`` is False;
* cancellation marks unstarted cells ``cancelled`` (never a pass), persists
  the record with status ``cancelled`` (never left ``running``) and stops
  the run cooperatively.
"""
from __future__ import annotations

import uuid
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from typing import Any, Callable

from ..core.errors import CancelledError, SessionError
from ..core.models import utc_now_iso
from ..determinism import check_determinism

#: Cap on regression paths reported per cell (bounded response size).
MAX_REGRESSION_PATHS = 50


@dataclass
class MatrixCell:
    """One fixture cell of a matrix run.

    ``verdict`` is one of ``pass | waived | regression | inconclusive |
    cancelled``. A cell whose execution failed is ``inconclusive`` with the
    failure preserved in ``error`` (never silently dropped, never a pass).
    """

    fixture_id: str
    verdict: str
    run_id: str | None = None
    regression_paths: list[str] | None = None
    error: str | None = None
    reason: str | None = None

    def to_dict(self) -> dict[str, Any]:
        data: dict[str, Any] = {
            "fixture_id": self.fixture_id,
            "verdict": self.verdict,
            "run_id": self.run_id,
        }
        if self.regression_paths is not None:
            data["regression_paths"] = self.regression_paths
        if self.error is not None:
            data["error"] = self.error
        if self.reason is not None:
            data["reason"] = self.reason
        return data


@dataclass
class MatrixSummary:
    """Aggregated cell counts. ``inconclusive`` also absorbs ``error`` and
    ``cancelled`` cells — the record preserves those separately so nothing is
    aggregated away."""

    passed: int = 0
    waived: int = 0
    regressed: int = 0
    inconclusive: int = 0

    def to_dict(self) -> dict[str, int]:
        return {
            "passed": self.passed,
            "waived": self.waived,
            "regressed": self.regressed,
            "inconclusive": self.inconclusive,
        }


def aggregate_cells(cells: list[MatrixCell]) -> MatrixSummary:
    """Count every cell exactly once into the four summary buckets."""
    summary = MatrixSummary()
    for cell in cells:
        if cell.verdict == "pass":
            summary.passed += 1
        elif cell.verdict == "waived":
            summary.waived += 1
        elif cell.verdict == "regression":
            summary.regressed += 1
        else:  # inconclusive | error | cancelled — all "could not judge"
            summary.inconclusive += 1
    return summary


def new_matrix_id() -> str:
    return f"matrix-{uuid.uuid4().hex[:12]}"


class MatrixRunner:
    """Drives one matrix run; persists its record through a :class:`MatrixRunStore`."""

    def __init__(
        self,
        orchestrator,
        *,
        concurrency: int = 2,
        substrate_repeats: int = 3,
        on_event: Callable[[str, dict[str, Any]], None] | None = None,
    ) -> None:
        if concurrency < 1:
            raise ValueError("matrix concurrency must be >= 1")
        self.orchestrator = orchestrator
        self.concurrency = concurrency
        self.substrate_repeats = substrate_repeats
        self.on_event = on_event

    def run(
        self,
        *,
        scenario,
        contracts: list,
        fixture_ids: list[str],
        baseline_version_id: str,
        candidate_version_id: str,
        matrix_id: str,
        store,
        cancel_check: Callable[[], bool] | None = None,
        check_substrate: bool = True,
        job_id: str | None = None,
    ) -> dict[str, Any]:
        project = self.orchestrator.project
        if project.get_version(baseline_version_id) is None:
            raise SessionError(f"unknown baseline version: {baseline_version_id}")
        if project.get_version(candidate_version_id) is None:
            raise SessionError(f"unknown candidate version: {candidate_version_id}")
        if not fixture_ids:
            raise SessionError("matrix requires at least one fixture")
        for fid in fixture_ids:
            if self.orchestrator.fixtures.get(fid) is None:
                raise SessionError(f"unknown fixture: {fid}")
        if cancel_check is not None and cancel_check():
            raise CancelledError(f"matrix {matrix_id} cancelled before start")

        record: dict[str, Any] = {
            "matrix_id": matrix_id,
            "status": "running",
            "scenario_id": scenario.scenario_id,
            "baseline_version_id": baseline_version_id,
            "candidate_version_id": candidate_version_id,
            "fixture_ids": list(fixture_ids),
            "created_at": utc_now_iso(),
            "finished_at": None,
            "concurrency": self.concurrency,
            "substrate_repeats": self.substrate_repeats,
            "deterministic_substrate": None,
            "substrate": {"baseline": None, "candidate": None, "error": None},
            "cells": [],
            "summary": MatrixSummary().to_dict(),
            "errors": [],
            "cancelled_fixtures": [],
            "job_id": job_id,
        }
        store.save(record)
        self._emit("matrix_started", {"matrix_id": matrix_id, "fixtures": len(fixture_ids)})

        cells: list[MatrixCell] = []
        errors: list[dict[str, Any]] = []
        cancelled_fixtures: list[str] = []
        cancelled_midway = False

        def _finalize(status: str) -> None:
            record["cells"] = [c.to_dict() for c in cells]
            record["summary"] = aggregate_cells(cells).to_dict()
            record["errors"] = errors
            record["cancelled_fixtures"] = cancelled_fixtures
            record["status"] = status
            record["finished_at"] = utc_now_iso()
            store.save(record)
            self._emit("matrix_finished", {
                "matrix_id": matrix_id, "status": status,
                "summary": record["summary"],
            })

        try:
            # -- substrate gate (capability 9) ----------------------------------
            deterministic_substrate = True
            if check_substrate:
                for side, version_id in (
                    ("baseline", baseline_version_id),
                    ("candidate", candidate_version_id),
                ):
                    if cancel_check is not None and cancel_check():
                        raise CancelledError(
                            f"matrix {matrix_id} cancelled (substrate check: {side})"
                        )
                    try:
                        result = check_determinism(
                            self.orchestrator,
                            version_id=version_id,
                            fixture_id=scenario.fixture_id,
                            scenario=scenario,
                            repeats=self.substrate_repeats,
                            on_event=self.on_event,
                            cancel_check=cancel_check,
                        )
                        record["substrate"][side] = result.to_dict()
                        if not result.deterministic:
                            deterministic_substrate = False
                    except CancelledError:
                        raise
                    except Exception as exc:  # noqa: BLE001 - honest substrate failure
                        record["substrate"]["error"] = (
                            f"{side} substrate check failed: {type(exc).__name__}: {exc}"
                        )
                        deterministic_substrate = False
                record["deterministic_substrate"] = deterministic_substrate
                store.save(record)
                self._emit("matrix_substrate", {
                    "matrix_id": matrix_id,
                    "deterministic_substrate": deterministic_substrate,
                })

            # -- cells -----------------------------------------------------------
            if not deterministic_substrate:
                # Refuse to present pass/fail on an unstable substrate.
                reason = record["substrate"].get("error") or "non-deterministic substrate"
                for fid in fixture_ids:
                    cells.append(MatrixCell(fixture_id=fid, verdict="inconclusive",
                                            reason=reason))
            else:
                results_by_fixture: dict[str, MatrixCell] = {}
                with ThreadPoolExecutor(max_workers=self.concurrency) as pool:
                    futures = {}
                    for fid in fixture_ids:
                        if cancel_check is not None and cancel_check():
                            cancelled_midway = True
                            break
                        futures[fid] = pool.submit(
                            self._run_cell, fid, scenario, contracts,
                            baseline_version_id, candidate_version_id, matrix_id,
                            cancel_check,
                        )
                    for fid, future in futures.items():
                        try:
                            results_by_fixture[fid] = future.result()
                        except CancelledError:
                            cancelled_midway = True
                for fid in fixture_ids:
                    cell = results_by_fixture.get(fid)
                    if cell is None:
                        cancelled_midway = True
                        cells.append(MatrixCell(
                            fixture_id=fid, verdict="cancelled",
                            reason="job cancelled before cell completion",
                        ))
                        cancelled_fixtures.append(fid)
                    else:
                        cells.append(cell)
                        if cell.error:
                            errors.append({"fixture_id": fid, "error": cell.error})
                        self._emit("matrix_cell_done", {
                            "matrix_id": matrix_id, "fixture_id": fid,
                            "verdict": cell.verdict,
                        })
                if cancelled_midway:
                    # Any fixture without a completed cell is cancelled —
                    # never a pass, never silently dropped.
                    judged = {c.fixture_id for c in cells}
                    for fid in fixture_ids:
                        if fid not in judged:
                            cells.append(MatrixCell(
                                fixture_id=fid, verdict="cancelled",
                                reason="job cancelled before cell completion",
                            ))
                            cancelled_fixtures.append(fid)
        except CancelledError:
            # Cooperative cancellation: persist an honest cancelled record
            # (never left "running", never a pass) before re-raising.
            judged = {c.fixture_id for c in cells}
            for fid in fixture_ids:
                if fid not in judged:
                    cells.append(MatrixCell(
                        fixture_id=fid, verdict="cancelled",
                        reason="job cancelled before cell completion",
                    ))
                    cancelled_fixtures.append(fid)
            _finalize("cancelled")
            raise

        if cancelled_midway:
            # Cancellation observed at a boundary without an exception
            # escaping (e.g. detected between cell submissions): the job
            # still ends cancelled, never succeeded.
            _finalize("cancelled")
            raise CancelledError(f"matrix {matrix_id} cancelled")
        _finalize("completed")
        return record

    def _run_cell(
        self,
        fixture_id: str,
        scenario,
        contracts: list,
        baseline_version_id: str,
        candidate_version_id: str,
        matrix_id: str,
        cancel_check: Callable[[], bool] | None,
    ) -> MatrixCell:
        sub = scenario.model_copy(update={
            "fixture_id": fixture_id,
            "baseline_version_id": baseline_version_id,
            "candidate_version_id": candidate_version_id,
        })
        run_id = f"{matrix_id}-{fixture_id}"
        try:
            record = self.orchestrator.run_scenario(
                sub, contracts, run_id=run_id,
                on_event=lambda event, data: self._emit(
                    f"cell:{fixture_id}", {"event": event, "data": data}
                ),
                cancel_check=cancel_check,
            )
        except CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001 - honest per-cell error
            # A failed cell is inconclusive with its failure preserved —
            # never a pass, never silently dropped.
            return MatrixCell(
                fixture_id=fixture_id, verdict="inconclusive",
                error=f"{type(exc).__name__}: {exc}",
                reason="cell execution failed; counted as inconclusive",
            )
        regression_paths = None
        if record.verdict == "regression":
            changes = (record.reproducibility.get("final_comparison") or {}).get("changes") or []
            regression_paths = [
                c.get("path") for c in changes
                if isinstance(c, dict) and c.get("path")
            ][:MAX_REGRESSION_PATHS]
        return MatrixCell(
            fixture_id=fixture_id, verdict=record.verdict, run_id=record.run_id,
            regression_paths=regression_paths,
        )

    def _emit(self, event: str, data: dict[str, Any]) -> None:
        if self.on_event:
            try:
                self.on_event(event, data)
            except Exception:
                pass