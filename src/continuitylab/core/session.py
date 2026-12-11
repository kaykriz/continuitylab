"""Game sessions and the run orchestration pipeline.

A :class:`GameSession` binds one adapter process to one game version inside an
isolated session working directory. :class:`RunOrchestrator` drives the full
compatibility run: load/migrate the fixture on both versions, execute the
scenario actions, collect canonical observations, compare, evaluate contracts
and persist a reproducible run record.
"""
from __future__ import annotations

import json
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from ..adapters.base import AdapterClient
from ..adapters.process import ProcessAdapter
from ..adapters.protocol import HelloResult
from ..contracts.evaluation import (
    ContractEvaluation,
    EvaluationContext,
    RuleVerdict,
)
from ..contracts.schema import ContractFile
from ..core.canonical import canonicalize, state_hash
from ..core.comparison import diff_observations, find_first_divergence
from ..core.errors import AdapterError, CancelledError, SessionError
from ..core.models import (
    ActionSpec,
    GameProfile,
    RunRecord,
    Scenario,
    StepRecord,
    VersionRef,
    utc_now_iso,
)
from ..museum.fixtures import FixtureStore

AdapterClientFactory = Callable[[VersionRef, Path], AdapterClient]


@dataclass
class SessionPair:
    """A bootstrapped baseline+candidate session pair ready for action."""

    baseline: GameSession
    candidate: GameSession
    baseline_fixture_copy: Path
    candidate_fixture_copy: Path  # may be the migrated copy
    set_paths: tuple[str, ...]
    fixture: dict[str, Any]


class GameSession:
    """One adapter process bound to a version, with an isolated workdir."""

    def __init__(
        self,
        version: VersionRef,
        adapter: AdapterClient,
        profile: GameProfile,
        hello: HelloResult,
        workdir: Path,
    ) -> None:
        self.version = version
        self.adapter = adapter
        self.profile = profile
        self.hello = hello
        self.workdir = Path(workdir)

    # -- operations -----------------------------------------------------------

    def load_save(self, fixture_path: Path) -> dict[str, Any]:
        result = self.adapter.request(
            "load_save", {"path": str(fixture_path), "save_id": self.version.version_id}
        )
        if not isinstance(result, dict):
            raise SessionError("load_save returned a non-object result")
        return result

    def migrate_save(
        self, fixture_path: Path, from_schema: str, to_schema: str, output_path: Path
    ) -> dict[str, Any]:
        result = self.adapter.request(
            "migrate_save",
            {
                "path": str(fixture_path),
                "from_schema_version": from_schema,
                "to_schema_version": to_schema,
                "output_path": str(output_path),
            },
        )
        if not isinstance(result, dict):
            raise SessionError("migrate_save returned a non-object result")
        return result

    def observe(self) -> dict[str, Any]:
        result = self.adapter.request("observe_state")
        if not isinstance(result, dict) or not isinstance(result.get("observations"), dict):
            raise SessionError("observe_state returned an invalid result")
        return result["observations"]

    def execute(self, action_id: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        result = self.adapter.request(
            "execute_action", {"action_id": action_id, "params": params or {}}
        )
        if not isinstance(result, dict):
            raise SessionError("execute_action returned a non-object result")
        return result

    def enumerate_actions(self) -> list[dict[str, Any]]:
        from ..adapters.protocol import validate_action_list

        result = self.adapter.request("enumerate_actions")
        return validate_action_list(result)

    def health(self) -> dict[str, Any]:
        result = self.adapter.request("health")
        return result if isinstance(result, dict) else {}

    def close(self) -> None:
        try:
            self.adapter.terminate()
        except Exception:
            pass


def _default_adapter_factory(version: VersionRef, workdir: Path, project, on_event=None):
    """Build an adapter for a version (production path).

    ``adapter == "mock"`` versions run the in-process mock adapter (useful for
    pipeline demos and tests without a game binary); everything else launches a
    supervised subprocess via the project's launch configuration.
    """
    if version.adapter == "mock":
        from ..adapters.base import MockAdapter

        try:
            request_delay = float(version.metadata.get("mock_request_delay", "0") or 0)
        except ValueError:
            request_delay = 0.0
        return MockAdapter(
            regressions=version.metadata.get("mock_regressions") == "true",
            game_version=version.version_id,
            workdir=workdir,
            nondeterministic=version.metadata.get("mock_nondeterminism") == "true",
            request_delay=request_delay,
        )
    command = project.resolve_command(version.launch.command, session_dir=workdir)
    return ProcessAdapter(
        command,
        workdir=workdir,
        env=version.launch.env,
        startup_timeout=version.launch.startup_timeout_seconds,
        request_timeout=version.launch.request_timeout_seconds,
        shutdown_timeout=version.launch.shutdown_timeout_seconds,
        log_path=workdir / f"{version.version_id}.stderr.log",
        on_event=on_event,
        name=version.version_id,
    )


class RunOrchestrator:
    """Drives compatibility runs against a project."""

    def __init__(
        self,
        *,
        project,
        fixtures: FixtureStore,
        adapter_factory: AdapterClientFactory | None = None,
        tool_version: str = "0.1.0",
    ) -> None:
        self.project = project
        self.fixtures = fixtures
        self._adapter_factory = adapter_factory
        self.tool_version = tool_version

    def _make_adapter(self, version: VersionRef, workdir: Path) -> AdapterClient:
        if self._adapter_factory is not None:
            return self._adapter_factory(version, workdir)
        return _default_adapter_factory(version, workdir, self.project)

    def start_single_session(
        self,
        version_id: str,
        workdir: Path,
        on_event: Callable[[str, dict[str, Any]], None] | None = None,
    ) -> GameSession:
        """Start one session for a single-version probe.

        Used by the determinism substrate (capability 9) and automatic
        checkpoints (capability 4): both bind one adapter to one version
        without the baseline/candidate pair.
        """
        version = self.project.get_version(version_id)
        if version is None:
            raise SessionError(f"unknown version: {version_id}")
        return self._start_session(version, workdir, None, "probe", on_event)

    # -- main pipeline ----------------------------------------------------------

    def run_scenario(
        self,
        scenario: Scenario,
        contracts: list[ContractFile],
        *,
        run_id: str,
        keep_workdir: bool = False,
        persist: bool = True,
        on_event: Callable[[str, dict[str, Any]], None] | None = None,
        cancel_check: Callable[[], bool] | None = None,
    ) -> RunRecord:
        """Run one compatibility scenario.

        ``cancel_check`` (optional) is polled at step boundaries — before the
        run starts, between actions, and before the save/reload check and
        contract evaluation. When it returns True the run stops cooperatively:
        the record carries the ``cancelled`` verdict (never a pass), is
        persisted when ``persist`` is set, and :class:`CancelledError` is
        re-raised for the job executor to record.
        """
        project = self.project
        fixture = self.fixtures.get(scenario.fixture_id)
        if fixture is None:
            raise SessionError(f"scenario references unknown fixture: {scenario.fixture_id}")
        baseline_version = project.get_version(scenario.baseline_version_id)
        candidate_version = project.get_version(scenario.candidate_version_id)
        if baseline_version is None:
            raise SessionError(f"unknown baseline version: {scenario.baseline_version_id}")
        if candidate_version is None:
            raise SessionError(f"unknown candidate version: {scenario.candidate_version_id}")

        session_root = project.sessions_dir / run_id
        if session_root.exists():
            shutil.rmtree(session_root)
        session_root.mkdir(parents=True, exist_ok=True)

        record = RunRecord(
            run_id=run_id,
            scenario_id=scenario.scenario_id,
            fixture_id=scenario.fixture_id,
            fixture_hash=fixture["sha256"],
            baseline_version_id=scenario.baseline_version_id,
            candidate_version_id=scenario.candidate_version_id,
            tool_version=self.tool_version,
        )

        baseline_session: GameSession | None = None
        candidate_session: GameSession | None = None
        try:
            _check_cancel(cancel_check, run_id, "before start")
            pair = self.bootstrap_pair(scenario, session_root, on_event, record)
            baseline_session = pair.baseline
            candidate_session = pair.candidate

            # Execute the action sequence on both sides.
            set_paths = pair.set_paths
            contract_fired_at: dict[int, str] = {}
            for i, action in enumerate(scenario.actions):
                _check_cancel(cancel_check, run_id, f"before step {i}")
                step = self._run_step(
                    i, action, baseline_session, candidate_session, set_paths
                )
                record.steps.append(step)
                # Evaluate contracts at this step for first-divergence
                # attribution. Steps with execution errors are skipped: their
                # observations are incomplete and would produce spurious verdicts.
                if (
                    contracts
                    and not contract_fired_at
                    and not (step.baseline_error or step.candidate_error)
                ):
                    fired = self._first_fired_rule(contracts, step, fixture, scenario, set_paths)
                    if fired:
                        contract_fired_at[i] = fired
                _emit(on_event, "step_done", {"index": i, "action_id": action.action_id})

            # Save/reload consistency check (per version) when requested.
            if scenario.check_save_reload:
                _check_cancel(cancel_check, run_id, "before save/reload check")
                record.reproducibility["save_reload"] = self._save_reload_check(
                    baseline_session, candidate_session, set_paths
                )

            # Final comparison + contract evaluation.
            baseline_final = record.steps[-1].baseline_observation if record.steps else {}
            candidate_final = record.steps[-1].candidate_observation if record.steps else {}
            if not record.steps:
                baseline_final = baseline_session.observe()
                candidate_final = candidate_session.observe()

            comparison = diff_observations(baseline_final, candidate_final, set_paths=set_paths)
            record.reproducibility["final_comparison"] = {
                "identical": comparison.identical,
                "changes": [
                    {"path": n.path, "kind": n.kind} for n in comparison.changes[:200]
                ],
            }

            context = EvaluationContext(
                baseline_version_id=scenario.baseline_version_id,
                candidate_version_id=scenario.candidate_version_id,
                fixture_tags=list(fixture.get("tags", [])),
                set_paths=set_paths,
            )
            _check_cancel(cancel_check, run_id, "before contract evaluation")
            evaluations: list[ContractEvaluation] = []
            # Contract evaluation observations: prefer the final step's
            # observations when the last step completed cleanly on both sides;
            # otherwise fall back to the last clean step's observations; when no
            # clean step exists (or the scenario is empty), evaluate against the
            # root observations. Contracts are never silently skipped: a run
            # must not report `pass` without evaluating them.
            last_step = record.steps[-1] if record.steps else None
            last_step_clean = last_step is not None and not (
                last_step.baseline_error or last_step.candidate_error
            )
            if last_step_clean:
                eval_baseline, eval_candidate = baseline_final, candidate_final
            else:
                clean_steps = [
                    s
                    for s in record.steps
                    if not (s.baseline_error or s.candidate_error)
                ]
                if clean_steps:
                    last_clean = clean_steps[-1]
                    eval_baseline = last_clean.baseline_observation
                    eval_candidate = last_clean.candidate_observation
                else:
                    eval_baseline = baseline_session.observe()
                    eval_candidate = candidate_session.observe()
            for contract in contracts:
                evaluation = evaluate_pair(contract, eval_baseline, eval_candidate, context)
                evaluations.append(evaluation)
            record.contract_results = [
                {
                    "contract_id": e.contract_id,
                    "overall": e.overall,
                    "verdicts": [
                        {
                            "rule_id": v.rule_id,
                            "kind": v.kind,
                            "severity": v.severity,
                            "status": v.status,
                            "details": v.details,
                            "binding": v.binding,
                            "waiver_id": v.waiver_id,
                        }
                        for v in e.verdicts
                    ],
                }
                for e in evaluations
            ]

            divergence = find_first_divergence(
                [
                    {
                        "index": s.index,
                        "action_id": s.action.action_id,
                        "baseline_state_hash": s.baseline_state_hash,
                        "candidate_state_hash": s.candidate_state_hash,
                        "baseline_error": s.baseline_error,
                        "candidate_error": s.candidate_error,
                    }
                    for s in record.steps
                ],
                contract_fired_at=contract_fired_at,
            )
            if divergence:
                record.first_divergence = {
                    "step_index": divergence.step_index,
                    "action_id": divergence.action_id,
                    "reason": divergence.reason,
                    "detail": divergence.detail,
                    "baseline_state_hash": divergence.baseline_state_hash,
                    "candidate_state_hash": divergence.candidate_state_hash,
                }

            record.verdict = self._overall_verdict(record, evaluations)
            record.summary = self._summarise(record, evaluations)
            record.reproducibility.update(
                {
                    "seed": 0,
                    "set_paths": list(set_paths),
                    "created_at": record.created_at,
                }
            )
        except CancelledError as exc:
            # Cooperative cancellation: record honestly and re-raise. A
            # cancelled run is never counted as a pass.
            record.verdict = "cancelled"
            record.summary = f"cancelled by request: {exc}"
            record.reproducibility["cancelled"] = True
            record.reproducibility["cancel_reason"] = str(exc)
            if persist:
                self._persist(record)
            raise
        except AdapterError as exc:
            record.verdict = "error"
            record.summary = f"adapter error: {exc}"
            record.reproducibility["error"] = str(exc)
            raise SessionError(str(exc), details={"run_id": run_id}) from exc
        finally:
            for session in (baseline_session, candidate_session):
                if session is not None:
                    session.close()
            if not keep_workdir:
                shutil.rmtree(session_root, ignore_errors=True)
            else:
                record.reproducibility["workdir_retained"] = str(session_root)

        # Persist.
        if persist:
            self._persist(record)
        return record

    # -- helpers ------------------------------------------------------------------

    def _start_session(
        self,
        version: VersionRef,
        workdir: Path,
        record: RunRecord | None,
        side: str,
        on_event,
    ) -> GameSession:
        workdir.mkdir(parents=True, exist_ok=True)
        adapter = self._make_adapter(version, workdir)
        if isinstance(adapter, ProcessAdapter):
            hello = adapter.start()  # launches process + hello handshake
        else:
            hello = adapter.hello()
        if hello.game_id and version.metadata.get("game_id") and hello.game_id != version.metadata["game_id"]:
            raise SessionError(
                f"{side} adapter game id {hello.game_id!r} != registered "
                f"{version.metadata['game_id']!r}"
            )
        profile = hello.profile
        hello_payload = {
            "engine": hello.engine,
            "game": hello.game,
            "save_schema_version": hello.save_schema_version,
            "capabilities": hello.capabilities,
            "protocol_version": hello.protocol_version,
        }
        if record is not None:
            if side == "baseline":
                record.baseline_hello = hello_payload
                record.baseline_profile = profile.model_dump(by_alias=True)
            else:
                record.candidate_hello = hello_payload
                record.candidate_profile = profile.model_dump(by_alias=True)
        return GameSession(version, adapter, profile, hello, workdir)

    def bootstrap_pair(
        self,
        scenario: Scenario,
        session_root: Path,
        on_event,
        record: RunRecord | None = None,
    ) -> SessionPair:
        """Start both sessions, copy the fixture, load (and migrate) it.

        Shared by :meth:`run_scenario` and the bounded explorer so the
        load/migrate semantics stay in one place.
        """
        project = self.project
        fixture = self.fixtures.get(scenario.fixture_id)
        if fixture is None:
            raise SessionError(f"scenario references unknown fixture: {scenario.fixture_id}")
        baseline_version = project.get_version(scenario.baseline_version_id)
        candidate_version = project.get_version(scenario.candidate_version_id)
        if baseline_version is None:
            raise SessionError(f"unknown baseline version: {scenario.baseline_version_id}")
        if candidate_version is None:
            raise SessionError(f"unknown candidate version: {scenario.candidate_version_id}")

        if session_root.exists():
            shutil.rmtree(session_root)
        session_root.mkdir(parents=True, exist_ok=True)

        started: list[GameSession] = []
        try:
            baseline_session = self._start_session(
                baseline_version, session_root / "baseline", record, "baseline", on_event
            )
            started.append(baseline_session)
            candidate_session = self._start_session(
                candidate_version, session_root / "candidate", record, "candidate", on_event
            )
            started.append(candidate_session)

            baseline_fixture_copy = self.fixtures.copy_to(
                scenario.fixture_id, session_root / "baseline", "save_input.bin"
            )
            candidate_fixture_copy = self.fixtures.copy_to(
                scenario.fixture_id, session_root / "candidate", "save_input.bin"
            )

            baseline_session.load_save(baseline_fixture_copy)
            _emit(on_event, "baseline_loaded", {"version": baseline_version.version_id})

            # Candidate: migrate if schema versions differ, then load.
            fixture_schema = fixture.get("schema_version", "")
            candidate_schema = candidate_session.hello.save_schema_version
            migrated_path = candidate_fixture_copy
            if fixture_schema and candidate_schema and fixture_schema != candidate_schema:
                migrated_path = session_root / "candidate" / "save_migrated.bin"
                migration = candidate_session.migrate_save(
                    candidate_fixture_copy, fixture_schema, candidate_schema, migrated_path
                )
                if record is not None:
                    record.reproducibility["migration"] = migration
                _emit(on_event, "candidate_migrated", {"version": candidate_version.version_id})
            candidate_session.load_save(migrated_path)
            _emit(on_event, "candidate_loaded", {"version": candidate_version.version_id})
        except Exception:
            for session in started:
                session.close()
            raise

        set_paths = candidate_session.profile.set_path_patterns()
        return SessionPair(
            baseline=baseline_session,
            candidate=candidate_session,
            baseline_fixture_copy=baseline_fixture_copy,
            candidate_fixture_copy=migrated_path,
            set_paths=set_paths,
            fixture=fixture,
        )

    def _run_step(
        self,
        index: int,
        action: ActionSpec,
        baseline: GameSession,
        candidate: GameSession,
        set_paths: tuple[str, ...],
    ) -> StepRecord:
        baseline_error: str | None = None
        candidate_error: str | None = None
        baseline_obs: dict[str, Any] = {}
        candidate_obs: dict[str, Any] = {}
        try:
            result = baseline.execute(action.action_id, action.params)
            if result.get("ok"):
                baseline_obs = result.get("observation") or baseline.observe()
            else:
                baseline_error = result.get("error") or "action failed"
        except AdapterError as exc:
            baseline_error = str(exc)
        try:
            result = candidate.execute(action.action_id, action.params)
            if result.get("ok"):
                candidate_obs = result.get("observation") or candidate.observe()
            else:
                candidate_error = result.get("error") or "action failed"
        except AdapterError as exc:
            candidate_error = str(exc)

        baseline_obs = canonicalize(baseline_obs) if baseline_obs else {}
        candidate_obs = canonicalize(candidate_obs) if candidate_obs else {}
        if baseline_error or candidate_error:
            # Diverged iff the two sides failed differently (or one failed).
            diverged = baseline_error != candidate_error
        else:
            diverged = state_hash(baseline_obs, set_paths=set_paths) != state_hash(
                candidate_obs, set_paths=set_paths
            )
        return StepRecord(
            index=index,
            action=action,
            baseline_state_hash=state_hash(baseline_obs, set_paths=set_paths) if baseline_obs else "",
            candidate_state_hash=state_hash(candidate_obs, set_paths=set_paths) if candidate_obs else "",
            baseline_observation=baseline_obs,
            candidate_observation=candidate_obs,
            baseline_error=baseline_error,
            candidate_error=candidate_error,
            diverged=diverged,
        )

    def _first_fired_rule(
        self,
        contracts: list[ContractFile],
        step: StepRecord,
        fixture: dict[str, Any],
        scenario: Scenario,
        set_paths: tuple[str, ...] = (),
    ) -> str | None:
        context = EvaluationContext(
            baseline_version_id=scenario.baseline_version_id,
            candidate_version_id=scenario.candidate_version_id,
            fixture_tags=list(fixture.get("tags", [])),
            set_paths=set_paths,
        )
        for contract in contracts:
            evaluation = evaluate_pair(contract, step.baseline_observation, step.candidate_observation, context)
            for verdict in evaluation.verdicts:
                if verdict.status == "violated" and verdict.severity == "regression":
                    return f"{contract.contract_id}/{verdict.rule_id}: {verdict.details[0] if verdict.details else 'violated'}"
        return None

    def _save_reload_check(
        self, baseline: GameSession, candidate: GameSession, set_paths: tuple[str, ...]
    ) -> dict[str, Any]:
        """Save then reload on each version; compare observations across reload."""
        outcome: dict[str, Any] = {}
        for name, session in (("baseline", baseline), ("candidate", candidate)):
            try:
                before = canonicalize(session.observe())
                save_result = session.execute("save_game", {})
                if not save_result.get("ok"):
                    outcome[name] = {"status": "failed", "error": save_result.get("error")}
                    continue
                save_path = save_result.get("save_path")
                if not save_path:
                    outcome[name] = {"status": "unsupported", "error": "adapter returned no save_path"}
                    continue
                session.load_save(Path(save_path))
                after = canonicalize(session.observe())
                outcome[name] = {
                    "status": "preserved" if state_hash(before, set_paths=set_paths)
                    == state_hash(after, set_paths=set_paths) else "drifted",
                    "before_hash": state_hash(before, set_paths=set_paths),
                    "after_hash": state_hash(after, set_paths=set_paths),
                }
            except (AdapterError, SessionError) as exc:
                outcome[name] = {"status": "error", "error": str(exc)}
        return outcome

    def _overall_verdict(
        self, record: RunRecord, evaluations: list[ContractEvaluation]
    ) -> str:
        if record.reproducibility.get("error"):
            return "error"
        # An action failing on exactly one side makes the comparison
        # inconclusive: the two versions cannot be judged on that step.
        asymmetric_error = any(
            bool(s.baseline_error) != bool(s.candidate_error) for s in record.steps
        )
        if asymmetric_error:
            return "inconclusive"
        regression = any(e.regression_violations for e in evaluations)
        if regression:
            return "regression"
        waived = any(e.waived for e in evaluations)
        if waived:
            return "waived"
        return "pass"

    def _summarise(self, record: RunRecord, evaluations: list[ContractEvaluation]) -> str:
        parts = [f"verdict={record.verdict}"]
        total_rules = sum(len(e.verdicts) for e in evaluations)
        violated = sum(len(e.violations) for e in evaluations)
        waived = sum(len(e.waived) for e in evaluations)
        parts.append(f"rules={total_rules} violated={violated} waived={waived}")
        if record.first_divergence:
            parts.append(
                f"first_divergence=step {record.first_divergence['step_index']} "
                f"({record.first_divergence['reason']})"
            )
        return "; ".join(parts)

    def _persist(self, record: RunRecord) -> None:
        project = self.project
        project.runs_dir.mkdir(parents=True, exist_ok=True)
        run_dir = project.runs_dir / record.run_id
        run_dir.mkdir(parents=True, exist_ok=True)
        run_file = run_dir / "run.json"
        tmp = run_file.with_suffix(".tmp")
        tmp.write_text(record.model_dump_json(indent=2), encoding="utf-8")
        tmp.replace(run_file)  # atomic on POSIX
        try:
            from ..museum.database import Database

            db = Database(project.data_dir / "continuitylab.sqlite3")
            db.insert_run(
                {
                    "run_id": record.run_id,
                    "scenario_id": record.scenario_id,
                    "created_at": record.created_at,
                    "fixture_id": record.fixture_id,
                    "baseline_version_id": record.baseline_version_id,
                    "candidate_version_id": record.candidate_version_id,
                    "verdict": record.verdict,
                    "summary": record.summary,
                    "reproducibility_hash": record.reproducibility_hash(),
                    "record": record.model_dump(mode="json"),
                }
            )
            db.close()
        except Exception:
            pass  # DB persistence is best-effort; the JSON artifact is authoritative


def evaluate_pair(
    contract: ContractFile,
    baseline: Any,
    candidate: Any,
    context: EvaluationContext,
) -> ContractEvaluation:
    from ..contracts.evaluation import evaluate_contract

    return evaluate_contract(contract, baseline, candidate, context)


def _emit(callback, event: str, data: dict[str, Any]) -> None:
    if callback:
        try:
            callback(event, data)
        except Exception:
            pass


def _check_cancel(cancel_check: Callable[[], bool] | None, run_id: str, where: str) -> None:
    """Raise :class:`CancelledError` when cooperative cancellation is requested."""
    if cancel_check is not None and cancel_check():
        raise CancelledError(f"run {run_id} cancelled ({where})")