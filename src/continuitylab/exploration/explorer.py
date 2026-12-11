"""Bounded scenario exploration (ARCHITECTURE.md §7).

Breadth-first traversal of the semantic action space from a loaded save state,
with state deduplication, deterministic seeding, contract evaluation at every
newly discovered state, and *honest* outcomes:

* ``complete``          — the frontier was exhausted within the declared limits.
* ``partial_limit``     — a limit (``max_states``) was hit before exhaustion.
* ``partial_timeout``   — the wall-clock budget was exhausted.
* ``failed``            — an execution/environment error stopped exploration.
* ``non_reproducible``  — a state's hash changed between consecutive
                          observations (the game is not deterministic enough to
                          explore reliably).

**Incomplete exploration is never presented as proof that no regression
exists.** Callers must surface the outcome alongside any findings.

Reachability goals ("can quest X still be completed?") are expressed as
behavioural contracts (``value_compare`` rules over state paths) and evaluated
like any other rule — see ``docs/BEHAVIOUR_CONTRACTS.md``.

Traversal model
---------------
Each node is an action *sequence* (prefix). Because adapters may not support
checkpoint/restore, a node is evaluated by **replaying** its prefix: both
sessions are reset to the fixture via ``load_save`` and the prefix actions are
re-executed. This is O(nodes × depth) but correct and dependency-free; games
that advertise ``checkpoint_restore`` can be optimised later without changing
the semantics. Deduplication keys on the canonicalised
``(baseline_hash, candidate_hash)`` *pair*, so two sequences that reach the
same combined state are explored once.

Determinism requirements (enforced, not assumed): the game must not depend on
wall-clock time or unseeded randomness in observed state (see
``docs/ADAPTER_PROTOCOL.md`` §4). The explorer re-observes every discovered
state and reports ``non_reproducible`` if the hash moved.
"""
from __future__ import annotations

import random
import shutil
import time
from dataclasses import dataclass, field
from typing import Any, Callable

from ..contracts.evaluation import EvaluationContext, evaluate_contract
from ..contracts.schema import ContractFile
from ..core.canonical import canonicalize, state_hash
from ..core.errors import AdapterError, CancelledError, SessionError
from ..core.models import ActionSpec, ExplorationLimits, Scenario, utc_now_iso
from ..core.session import RunOrchestrator, SessionPair, _emit

# Outcome constants (stable strings for API/CLI/dashboard).
COMPLETE = "complete"
PARTIAL_LIMIT = "partial_limit"
PARTIAL_TIMEOUT = "partial_timeout"
FAILED = "failed"
NON_REPRODUCIBLE = "non_reproducible"

OUTCOMES = (COMPLETE, PARTIAL_LIMIT, PARTIAL_TIMEOUT, FAILED, NON_REPRODUCIBLE)


@dataclass
class ExplorationViolation:
    """A contract rule violated at a discovered state, with its sequence."""

    sequence: list[dict[str, Any]]
    contract_id: str
    rule_id: str
    severity: str
    details: list[str]
    baseline_hash: str
    candidate_hash: str
    depth: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "sequence": self.sequence,
            "contract_id": self.contract_id,
            "rule_id": self.rule_id,
            "severity": self.severity,
            "details": self.details,
            "baseline_hash": self.baseline_hash,
            "candidate_hash": self.candidate_hash,
            "depth": self.depth,
        }


@dataclass
class ExecutionDivergence:
    """An action that failed on exactly one side during replay."""

    sequence: list[dict[str, Any]]
    action_id: str
    baseline_error: str | None
    candidate_error: str | None
    depth: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "sequence": self.sequence,
            "action_id": self.action_id,
            "baseline_error": self.baseline_error,
            "candidate_error": self.candidate_error,
            "depth": self.depth,
        }


@dataclass
class ExplorationResult:
    outcome: str
    states_explored: int
    max_depth_reached: int
    violations: list[ExplorationViolation] = field(default_factory=list)
    execution_divergences: list[ExecutionDivergence] = field(default_factory=list)
    error: str | None = None
    started_at: str = ""
    finished_at: str = ""
    duration_seconds: float = 0.0
    limits: dict[str, Any] = field(default_factory=dict)
    seed: int = 0

    @property
    def has_regressions(self) -> bool:
        return any(v.severity == "regression" for v in self.violations)

    @property
    def is_conclusive(self) -> bool:
        """True only when exploration completed within limits (honesty rule)."""
        return self.outcome == COMPLETE

    def to_dict(self) -> dict[str, Any]:
        return {
            "outcome": self.outcome,
            "states_explored": self.states_explored,
            "max_depth_reached": self.max_depth_reached,
            "violations": [v.to_dict() for v in self.violations],
            "execution_divergences": [d.to_dict() for d in self.execution_divergences],
            "error": self.error,
            "started_at": self.started_at,
            "finished_at": self.finished_at,
            "duration_seconds": self.duration_seconds,
            "limits": self.limits,
            "seed": self.seed,
            "has_regressions": self.has_regressions,
            "is_conclusive": self.is_conclusive,
        }


# Internal replay outcomes.
_REPLAY_OK = "ok"
_REPLAY_DEAD_END = "dead_end"
_REPLAY_DIVERGENCE = "divergence"
_REPLAY_ERROR = "error"


class BoundedExplorer:
    """Drives bounded exploration for one scenario."""

    def __init__(
        self,
        orchestrator: RunOrchestrator,
        *,
        on_event: Callable[[str, dict[str, Any]], None] | None = None,
        verify_determinism: bool = True,
    ) -> None:
        self.orchestrator = orchestrator
        self.on_event = on_event
        self.verify_determinism = verify_determinism

    def explore(
        self,
        scenario: Scenario,
        contracts: list[ContractFile],
        *,
        run_id: str,
        keep_workdir: bool = False,
        cancel_check: Callable[[], bool] | None = None,
    ) -> ExplorationResult:
        limits = scenario.exploration or ExplorationLimits()
        started = time.monotonic()
        deadline = started + limits.timeout_seconds
        project = self.orchestrator.project
        session_root = project.sessions_dir / f"explore-{run_id}"

        result = ExplorationResult(
            outcome=COMPLETE,
            states_explored=0,
            max_depth_reached=0,
            started_at=utc_now_iso(),
            limits=limits.model_dump(mode="json"),
            seed=limits.seed,
        )

        pair: SessionPair | None = None
        try:
            pair = self.orchestrator.bootstrap_pair(
                scenario, session_root, self.on_event, record=None
            )
        except (SessionError, AdapterError) as exc:
            result.outcome = FAILED
            result.error = str(exc)
            result.finished_at = utc_now_iso()
            result.duration_seconds = time.monotonic() - started
            return result

        try:
            self._traverse(pair, scenario, contracts, limits, deadline, result,
                           cancel_check=cancel_check)
        except CancelledError:
            # Cooperative cancellation: never presented as a failed exploration.
            if pair is not None:
                pair.baseline.close()
                pair.candidate.close()
            if not keep_workdir:
                shutil.rmtree(session_root, ignore_errors=True)
            raise
        except (SessionError, AdapterError) as exc:
            result.outcome = FAILED
            result.error = str(exc)
        finally:
            if pair is not None:
                pair.baseline.close()
                pair.candidate.close()
            if not keep_workdir:
                shutil.rmtree(session_root, ignore_errors=True)

        result.finished_at = utc_now_iso()
        result.duration_seconds = time.monotonic() - started
        _emit(self.on_event, "exploration_finished", {
            "outcome": result.outcome,
            "states_explored": result.states_explored,
            "violations": len(result.violations),
        })
        return result

    # -- traversal --------------------------------------------------------------

    def _traverse(
        self,
        pair: SessionPair,
        scenario: Scenario,
        contracts: list[ContractFile],
        limits: ExplorationLimits,
        deadline: float,
        result: ExplorationResult,
        *,
        cancel_check: Callable[[], bool] | None = None,
    ) -> None:
        catalog = self._action_catalog(pair.candidate)
        if not catalog:
            result.outcome = COMPLETE
            result.error = "action catalog is empty; nothing to explore"
            return
        # Deterministic tie-breaking: stable base order, then seeded shuffle.
        catalog = sorted(catalog)
        random.Random(limits.seed).shuffle(catalog)

        context = EvaluationContext(
            baseline_version_id=scenario.baseline_version_id,
            candidate_version_id=scenario.candidate_version_id,
            fixture_tags=list(pair.fixture.get("tags", [])),
            set_paths=pair.set_paths,
        )

        visited: set[tuple[str, str]] = set()
        frontier: list[list[ActionSpec]] = [[]]  # root = empty sequence
        states_explored = 0

        while frontier:
            if cancel_check is not None and cancel_check():
                raise CancelledError("exploration cancelled at frontier boundary")
            if time.monotonic() > deadline:
                result.outcome = PARTIAL_TIMEOUT
                break
            if states_explored >= limits.max_states:
                result.outcome = PARTIAL_LIMIT
                break

            seq = frontier.pop(0)
            replay = self._replay(pair, seq)
            if replay[0] == _REPLAY_ERROR:
                result.outcome = FAILED
                result.error = replay[1]
                break
            if replay[0] == _REPLAY_DIVERGENCE:
                result.execution_divergences.append(ExecutionDivergence(
                    sequence=[a.model_dump(mode="json") for a in seq],
                    action_id=replay[1],
                    baseline_error=replay[2],
                    candidate_error=replay[3],
                    depth=len(seq),
                ))
                _emit(self.on_event, "execution_divergence", {
                    "action_id": replay[1], "depth": len(seq),
                })
                continue
            if replay[0] == _REPLAY_DEAD_END:
                continue  # symmetric failure: consistent dead end, no finding

            _, b_obs, c_obs, b_hash, c_hash = replay
            key = (b_hash, c_hash)
            if key in visited:
                continue
            visited.add(key)
            states_explored += 1
            result.max_depth_reached = max(result.max_depth_reached, len(seq))
            _emit(self.on_event, "state_discovered", {
                "depth": len(seq), "states_explored": states_explored,
            })

            if self.verify_determinism:
                b_obs2 = canonicalize(pair.baseline.observe())
                c_obs2 = canonicalize(pair.candidate.observe())
                if (
                    state_hash(b_obs2, set_paths=pair.set_paths) != b_hash
                    or state_hash(c_obs2, set_paths=pair.set_paths) != c_hash
                ):
                    result.outcome = NON_REPRODUCIBLE
                    result.error = (
                        "state hash changed between consecutive observations; "
                        "the game is not deterministic enough to explore"
                    )
                    break

            for contract in contracts:
                evaluation = evaluate_contract(contract, b_obs, c_obs, context)
                for verdict in evaluation.verdicts:
                    if verdict.status == "violated" and verdict.severity == "regression":
                        result.violations.append(ExplorationViolation(
                            sequence=[a.model_dump(mode="json") for a in seq],
                            contract_id=contract.contract_id,
                            rule_id=verdict.rule_id,
                            severity=verdict.severity,
                            details=verdict.details,
                            baseline_hash=b_hash,
                            candidate_hash=c_hash,
                            depth=len(seq),
                        ))
                        _emit(self.on_event, "violation_found", {
                            "contract_id": contract.contract_id,
                            "rule_id": verdict.rule_id,
                            "depth": len(seq),
                        })

            if len(seq) < limits.max_depth:
                for action_id in catalog[: limits.max_actions_per_state]:
                    frontier.append(seq + [ActionSpec(action_id=action_id)])

        result.states_explored = states_explored

    # -- helpers ------------------------------------------------------------------

    def _replay(self, pair: SessionPair, seq: list[ActionSpec]):
        """Reset both sessions to the fixture and execute ``seq``.

        Returns a tuple:
        * ``("ok", b_obs, c_obs, b_hash, c_hash)``
        * ``("dead_end",)``            — an action failed identically on both sides
        * ``("divergence", action_id, b_err, c_err)`` — failed on exactly one side
        * ``("error", message)``       — an adapter/session error occurred
        """
        try:
            pair.baseline.load_save(pair.baseline_fixture_copy)
            pair.candidate.load_save(pair.candidate_fixture_copy)
        except (AdapterError, SessionError) as exc:
            return (_REPLAY_ERROR, f"fixture reset failed: {exc}")

        for action in seq:
            try:
                b_result = pair.baseline.execute(action.action_id, action.params)
                c_result = pair.candidate.execute(action.action_id, action.params)
            except (AdapterError, SessionError) as exc:
                return (_REPLAY_ERROR, f"execute {action.action_id} failed: {exc}")
            b_ok = bool(b_result.get("ok"))
            c_ok = bool(c_result.get("ok"))
            if not b_ok and not c_ok:
                # Identical failure on both sides: consistent dead end.
                # Divergent failure modes are a divergence, not a dead end.
                if b_result.get("error") == c_result.get("error"):
                    return (_REPLAY_DEAD_END,)
                return (
                    _REPLAY_DIVERGENCE,
                    action.action_id,
                    b_result.get("error"),
                    c_result.get("error"),
                )
            if b_ok != c_ok:
                return (
                    _REPLAY_DIVERGENCE,
                    action.action_id,
                    b_result.get("error") if not b_ok else None,
                    c_result.get("error") if not c_ok else None,
                )

        try:
            b_obs = canonicalize(pair.baseline.observe())
            c_obs = canonicalize(pair.candidate.observe())
        except (AdapterError, SessionError) as exc:
            return (_REPLAY_ERROR, f"observe failed: {exc}")
        b_hash = state_hash(b_obs, set_paths=pair.set_paths)
        c_hash = state_hash(c_obs, set_paths=pair.set_paths)
        return (_REPLAY_OK, b_obs, c_obs, b_hash, c_hash)

    def _action_catalog(self, candidate) -> list[str]:
        """Action ids from the candidate profile, falling back to enumeration."""
        ids = [a.action_id for a in candidate.profile.actions]
        if ids:
            return ids
        try:
            actions = candidate.enumerate_actions()
            return [a["action_id"] for a in actions if a.get("action_id")]
        except (AdapterError, SessionError):
            return []