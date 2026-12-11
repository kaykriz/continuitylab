"""ddmin-style regression minimisation (ARCHITECTURE.md §8).

Given a failing action sequence and a contract-based failure predicate, reduce
the sequence to a **locally minimal** reproduction. Each candidate subsequence
is validated in a **fresh isolated run** (fixture reloaded on both versions,
sequence re-executed, contracts re-evaluated), so reduction never trusts cached
state.

Dependency awareness
--------------------
Removing an action can invalidate a later one (a precondition that removal
broke — e.g. crafting a coil before spending it). Such candidates are reported
``invalid`` and **skipped**, never counted as passes: an invalid candidate does
not prove the regression is gone, and reducing to one would produce a
reproduction that no longer exercises the fault.

Honesty
-------
The result is labelled ``locally minimised (ddmin); not proven globally
shortest``. ddmin finds a local minimum with respect to the candidate
generations it tries; global minimality is not claimed.

The minimised reproduction is returned for storage with the run record (under
``reproducibility["minimisation"]``) and export in bundles.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable

from ..contracts.schema import ContractFile
from ..core.errors import AdapterError, CancelledError, SessionError
from ..core.models import ActionSpec, Scenario, utc_now_iso

# Predicate outcomes.
FAIL = "fail"  # regression reproduces
PASS = "pass"  # regression does not reproduce (all actions succeeded)
INVALID = "invalid"  # a removal broke a precondition (dependency-aware skip)
ERROR = "error"  # execution/environment error (inconclusive)

LABEL = "locally minimised (ddmin); not proven globally shortest"

# Safety bound on reduction rounds (ddmin is O(log n) rounds; this is generous).
_MAX_ROUNDS = 64


@dataclass
class MinimisationResult:
    original_sequence: list[dict[str, Any]]
    minimised_sequence: list[dict[str, Any]]
    reproduced: bool  # the minimised sequence still triggers the regression
    rounds: int
    runs_performed: int
    invalid_candidates: int
    label: str = LABEL
    started_at: str = ""
    finished_at: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "original_sequence": self.original_sequence,
            "minimised_sequence": self.minimised_sequence,
            "reproduced": self.reproduced,
            "rounds": self.rounds,
            "runs_performed": self.runs_performed,
            "invalid_candidates": self.invalid_candidates,
            "label": self.label,
            "started_at": self.started_at,
            "finished_at": self.finished_at,
        }


def _action_dicts(sequence: list[ActionSpec]) -> list[dict[str, Any]]:
    return [a.model_dump(mode="json") for a in sequence]


def _split(seq: list[Any], n: int) -> list[tuple[int, int]]:
    """Split ``seq`` into ``n`` roughly equal non-empty (start, end) chunks."""
    n = max(1, min(n, len(seq)))
    base, rem = divmod(len(seq), n)
    chunks: list[tuple[int, int]] = []
    start = 0
    for i in range(n):
        size = base + (1 if i < rem else 0)
        chunks.append((start, start + size))
        start += size
    return chunks


class DdminMinimiser:
    """Reduces a failing action sequence with fresh-run validation."""

    def __init__(
        self,
        orchestrator,
        contracts: list[ContractFile],
        *,
        run_id_prefix: str = "min",
        on_event: Callable[[str, dict[str, Any]], None] | None = None,
    ) -> None:
        self.orchestrator = orchestrator
        self.contracts = contracts
        self.run_id_prefix = run_id_prefix
        self.on_event = on_event
        self._counter = 0

    # -- predicate ---------------------------------------------------------------

    def _make_predicate(self, scenario: Scenario, cancel_check=None):
        """Build a fresh-run failure predicate for ``scenario``'s version pair."""

        def predicate(seq: list[ActionSpec]) -> str:
            self._counter += 1
            run_id = f"{self.run_id_prefix}-{self._counter}"
            # Minimisation targets the contract regression; disable the
            # save/reload check so the predicate stays focused.
            sub = scenario.model_copy(
                update={"actions": list(seq), "check_save_reload": False}
            )
            try:
                record = self.orchestrator.run_scenario(
                    sub, self.contracts, run_id=run_id, persist=False,
                    cancel_check=cancel_check,
                )
            except CancelledError:
                raise
            except (SessionError, AdapterError):
                return ERROR
            # A reproduced contract regression is a reproducing sequence even
            # if a later action fails symmetrically: the fault was exercised.
            if record.verdict == "regression":
                return FAIL
            # Dependency awareness: a symmetric action failure means a removal
            # broke a precondition — the candidate no longer exercises the fault.
            if any(s.baseline_error and s.candidate_error for s in record.steps):
                return INVALID
            if record.verdict in ("pass", "waived"):
                return PASS
            return ERROR  # inconclusive / error

        return predicate

    # -- reduction -----------------------------------------------------------------

    def minimise(
        self, scenario: Scenario, sequence: list[ActionSpec],
        *, cancel_check=None,
    ) -> MinimisationResult:
        started = utc_now_iso()
        predicate = self._make_predicate(scenario, cancel_check=cancel_check)
        current = list(sequence)
        result = MinimisationResult(
            original_sequence=_action_dicts(sequence),
            minimised_sequence=_action_dicts(sequence),
            reproduced=False,
            rounds=0,
            runs_performed=0,
            invalid_candidates=0,
            started_at=started,
        )

        # Confirm the starting sequence actually fails (sanity).
        start_status = predicate(current)
        result.runs_performed += 1
        if start_status != FAIL:
            # Not a reproducible failure; nothing to minimise.
            result.reproduced = False
            result.finished_at = utc_now_iso()
            return result

        n = 2
        rounds = 0
        while len(current) >= 2 and rounds < _MAX_ROUNDS:
            if cancel_check is not None and cancel_check():
                raise CancelledError("minimisation cancelled at reduction boundary")
            rounds += 1
            chunks = _split(current, n)
            found = False
            for (start, end) in chunks:
                candidate = current[:start] + current[end:]
                if not candidate:
                    continue  # never reduce to empty
                status = predicate(candidate)
                result.runs_performed += 1
                if status == INVALID:
                    result.invalid_candidates += 1
                    self._emit("minimise_invalid", {"candidate": _action_dicts(candidate)})
                    continue
                if status == FAIL:
                    current = candidate
                    n = 2
                    found = True
                    self._emit("minimise_reduce", {
                        "length": len(current), "actions": _action_dicts(current),
                    })
                    break
                # PASS / ERROR: this reduction does not reproduce; try another.
            if not found:
                if n >= len(current):
                    break  # locally minimal w.r.t. single removals
                n = min(2 * n, len(current))

        result.rounds = rounds
        result.minimised_sequence = _action_dicts(current)
        # Final fresh-run confirmation that the minimised sequence reproduces.
        final_status = predicate(current)
        result.runs_performed += 1
        result.reproduced = final_status == FAIL
        result.finished_at = utc_now_iso()
        self._emit("minimise_done", {
            "minimised": _action_dicts(current), "reproduced": result.reproduced,
            "runs": result.runs_performed,
        })
        return result

    def _emit(self, event: str, data: dict[str, Any]) -> None:
        if self.on_event:
            try:
                self.on_event(event, data)
            except Exception:
                pass