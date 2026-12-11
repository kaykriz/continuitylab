"""REST + websocket routes for the local ContinuityLab API.

All resources mirror the domain: project, versions, fixtures, contracts,
scenarios, runs, jobs, gate, reports. Long operations (runs, gate) are jobs.
Contract/scenario input is validated with the same strict schemas as the CLI —
the API never executes code from user input.
"""
from __future__ import annotations

import json
import re
import uuid
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException, Query, WebSocket, WebSocketDisconnect
from pydantic import Field

from .. import __version__
from ..config import Project
from ..contracts.schema import load_contract_file, resolve_contract_ref
from ..core.errors import (
    CancelledError,
    ContinuityLabError,
    ContractError,
    FixtureError,
    SessionError,
    UnsafePathError,
    ValidationError,
)
from ..core.models import Scenario, StrictModel, VersionRef
from ..reports.bundle import export_bundle, inspect_bundle
from ..reports.generator import generate_html, generate_markdown
from ..reports.generator import write_reports
from ..services import ProjectServices
from .jobs import Job, JobManager
from .profiles import derive_path_candidates, validate_game_id

#: Strict id pattern shared by versions/contracts (and game ids at the
#: profiles boundary). First char alphanumeric; no separators, so path
#: traversal via an id is impossible by construction.
_ID_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")

router = APIRouter(prefix="/api")

# Single-project local app: the app factory sets these once at startup.
_services_ref: ProjectServices | None = None
_jobs_ref: JobManager | None = None


def set_app_state(services: ProjectServices, jobs: JobManager) -> None:
    global _services_ref, _jobs_ref
    _services_ref = services
    _jobs_ref = jobs


def _services() -> ProjectServices:
    assert _services_ref is not None, "API state not initialised (call set_app_state)"
    return _services_ref


def _jobs() -> JobManager:
    assert _jobs_ref is not None, "API state not initialised (call set_app_state)"
    return _jobs_ref


def _http_error(exc: ContinuityLabError) -> HTTPException:
    status = 400
    if isinstance(exc, (SessionError, FixtureError)):
        status = 422
    if isinstance(exc, UnsafePathError):
        status = 400
    return HTTPException(status_code=status, detail={"code": exc.code, "message": exc.message})


def _read_json(path: Path) -> Any:
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise HTTPException(status_code=422, detail=f"cannot read {path}: {exc}")


def _list_contract_files(services: ProjectServices) -> list[Path]:
    directory = services.project.contracts_dir
    if not directory.is_dir():
        return []
    return sorted(p for p in directory.rglob("*.json") if p.is_file())


def _list_scenario_files(services: ProjectServices) -> list[Path]:
    directory = services.project.scenarios_dir
    if not directory.is_dir():
        return []
    return sorted(p for p in directory.rglob("*.json") if p.is_file())


# ---------------------------------------------------------------------------
# request models
# ---------------------------------------------------------------------------


class VersionCreate(StrictModel):
    version_id: str
    game_id: str
    label: str = ""
    adapter: str = "godot"
    command: list[str] = Field(min_length=1)
    env: dict[str, str] = Field(default_factory=dict)
    metadata: dict[str, str] = Field(default_factory=dict)
    startup_timeout_seconds: float = 60.0
    request_timeout_seconds: float = 30.0
    shutdown_timeout_seconds: float = 10.0


class FixtureImportRequest(StrictModel):
    path: str | None = None
    fixture_id: str
    game_version_id: str
    schema_version: str = ""
    description: str = ""
    tags: list[str] = Field(default_factory=list)


class ContractValidateRequest(StrictModel):
    data: dict[str, Any]


class ContractSaveRequest(StrictModel):
    data: dict[str, Any]


class ScenarioValidateRequest(StrictModel):
    data: dict[str, Any]


class RunRequest(StrictModel):
    scenario_id: str
    contract_ids: list[str] = Field(default_factory=list)
    keep_workdir: bool = False
    minimise: bool = False


# ---------------------------------------------------------------------------
# system / project
# ---------------------------------------------------------------------------


@router.get("/health")
def health() -> dict[str, Any]:
    services = _services()
    return {
        "status": "ok",
        "tool_version": __version__,
        "project_id": services.project.config.project_id,
    }


@router.get("/project")
def get_project() -> dict[str, Any]:
    services = _services()
    config = services.project.config
    return {
        "project_id": config.project_id,
        "name": config.name,
        "project_dir": str(services.project.project_dir),
        "data_dir": str(services.project.data_dir),
        "versions": [v.model_dump(mode="json") for v in services.list_versions()],
        "gate": config.gate.model_dump(mode="json"),
    }


@router.get("/diagnostics")
def diagnostics() -> dict[str, Any]:
    services = _services()
    project = services.project
    return {
        "tool_version": __version__,
        "project_dir": str(project.project_dir),
        "paths": {
            "data": str(project.data_dir),
            "museum": str(project.museum_dir),
            "fixtures": str(services.fixtures.fixtures_dir),
            "runs": str(project.runs_dir),
            "contracts": str(project.contracts_dir),
            "scenarios": str(project.scenarios_dir),
            "sessions": str(project.sessions_dir),
        },
        "counts": {
            "versions": len(services.list_versions()),
            "fixtures": len(services.fixtures.list()),
            "runs": len(services.db.list_runs(limit=1000)),
            "contracts": len(_list_contract_files(services)),
            "scenarios": len(_list_scenario_files(services)),
        },
        "jobs": [j.to_dict() for j in _jobs().list(limit=20)],
    }


# ---------------------------------------------------------------------------
# versions
# ---------------------------------------------------------------------------


@router.get("/versions")
def list_versions() -> list[dict[str, Any]]:
    return [v.model_dump(mode="json") for v in _services().list_versions()]


@router.post("/versions", status_code=201)
def add_version(body: VersionCreate) -> dict[str, Any]:
    services = _services()
    from ..core.models import LaunchSpec

    try:
        version = VersionRef(
            version_id=body.version_id,
            game_id=body.game_id,
            label=body.label,
            adapter=body.adapter,  # type: ignore[arg-type]
            launch=LaunchSpec(
                command=body.command,
                env=body.env,
                startup_timeout_seconds=body.startup_timeout_seconds,
                request_timeout_seconds=body.request_timeout_seconds,
                shutdown_timeout_seconds=body.shutdown_timeout_seconds,
            ),
            metadata=body.metadata,
        )
        services.add_version(version)
    except (ValidationError, ContinuityLabError) as exc:
        raise _http_error(exc)
    return version.model_dump(mode="json")


@router.delete("/versions/{version_id}")
def remove_version(version_id: str) -> dict[str, Any]:
    services = _services()
    if not services.remove_version(version_id):
        raise HTTPException(status_code=404, detail=f"unknown version: {version_id}")
    return {"removed": version_id}


# ---------------------------------------------------------------------------
# fixtures
# ---------------------------------------------------------------------------


@router.get("/fixtures")
def list_fixtures() -> list[dict[str, Any]]:
    return _services().fixtures.list()


@router.get("/fixtures/{fixture_id}")
def get_fixture(fixture_id: str) -> dict[str, Any]:
    record = _services().fixtures.get(fixture_id)
    if record is None:
        raise HTTPException(status_code=404, detail=f"unknown fixture: {fixture_id}")
    return record


@router.get("/fixtures/{fixture_id}/history")
def fixture_history(fixture_id: str) -> list[dict[str, Any]]:
    services = _services()
    if services.fixtures.get(fixture_id) is None:
        raise HTTPException(status_code=404, detail=f"unknown fixture: {fixture_id}")
    return services.fixtures.history(fixture_id)


@router.post("/fixtures/import", status_code=201)
def import_fixture(body: FixtureImportRequest) -> dict[str, Any]:
    services = _services()
    if not body.path:
        raise HTTPException(status_code=400, detail="path is required")
    try:
        record = services.fixtures.import_fixture(
            Path(body.path),
            fixture_id=body.fixture_id,
            game_version_id=body.game_version_id,
            schema_version=body.schema_version,
            description=body.description,
            tags=body.tags,
        )
    except (FixtureError, ValidationError, UnsafePathError, ContinuityLabError) as exc:
        raise _http_error(exc)
    return record


# ---------------------------------------------------------------------------
# contracts
# ---------------------------------------------------------------------------


@router.get("/contracts")
def list_contracts() -> list[dict[str, Any]]:
    services = _services()
    out = []
    for path in _list_contract_files(services):
        try:
            data = _read_json(path)
            contract = load_contract_file(data)
            out.append({
                "contract_id": contract.contract_id,
                "title": contract.title,
                "path": str(path.relative_to(services.project.project_dir)),
                "rule_count": len(contract.rules),
                "waiver_count": len(contract.waivers),
                "valid": True,
            })
        except ContinuityLabError as exc:
            out.append({
                "contract_id": path.stem,
                "title": "",
                "path": str(path.relative_to(services.project.project_dir)),
                "rule_count": 0,
                "waiver_count": 0,
                "valid": False,
                "error": str(exc),
            })
    return out


@router.get("/contracts/{contract_id}/file")
def get_contract_file(contract_id: str) -> dict[str, Any]:
    """Return the stored contract file for the dashboard editor.

    Only validated project contract files are served; unknown ids 404.
    """
    services = _services()
    for path in _list_contract_files(services):
        try:
            data = _read_json(path)
            contract = load_contract_file(data)
        except ContinuityLabError:
            continue
        if contract.contract_id == contract_id:
            return data
    raise HTTPException(status_code=404, detail=f"unknown contract: {contract_id}")


@router.post("/contracts/validate")
def validate_contract(body: ContractValidateRequest) -> dict[str, Any]:
    """Live validation for the contract editor. Returns parsed structure or errors."""
    try:
        contract = load_contract_file(body.data)
    except ContinuityLabError as exc:
        return {"valid": False, "error": str(exc)}
    return {
        "valid": True,
        "contract_id": contract.contract_id,
        "rules": [r.model_dump(mode="json") for r in contract.rules],
        "waivers": [w.model_dump(mode="json") for w in contract.waivers],
    }


@router.put("/contracts/{contract_id}")
def save_contract(contract_id: str, body: ContractSaveRequest) -> dict[str, Any]:
    """Persist a validated contract file for the dashboard builder.

    The payload goes through the exact same strict ``cl-contract/1`` schema as
    the CLI and the live-validation endpoint before anything is written; an
    invalid contract is rejected with 422 and no file is touched. ``contract_id``
    is validated against the strict id pattern (no separators, no traversal)
    and the write target is additionally checked for containment inside the
    project contracts directory (defence in depth, mirroring
    ``resolve_contract_ref``). Writes are atomic (tmp file + replace).
    """
    services = _services()
    if "\x00" in contract_id or not _ID_PATTERN.match(contract_id):
        raise HTTPException(
            status_code=400, detail=f"invalid contract id: {contract_id!r}"
        )
    try:
        contract = load_contract_file(body.data)
    except ContinuityLabError as exc:
        raise HTTPException(
            status_code=422, detail={"code": exc.code, "message": str(exc)}
        )
    if contract.contract_id != contract_id:
        raise HTTPException(
            status_code=422,
            detail="contract_id in the payload does not match the URL contract_id",
        )
    directory = services.project.contracts_dir
    directory.mkdir(parents=True, exist_ok=True)
    target = directory / f"{contract_id}.json"
    base = directory.resolve()
    if target.resolve().parent != base:
        # Unreachable for pattern-valid ids; kept as an explicit containment gate.
        raise HTTPException(
            status_code=400, detail="contract id escapes the contracts directory"
        )
    tmp = target.with_name(f"{target.name}.tmp")
    tmp.write_text(json.dumps(body.data, indent=2) + "\n", encoding="utf-8")
    tmp.replace(target)
    return {
        "saved": contract_id,
        "path": str(target.relative_to(services.project.project_dir)),
        "contract": contract.model_dump(mode="json"),
    }


# ---------------------------------------------------------------------------
# game profiles — observation path candidates for the contract builder
# ---------------------------------------------------------------------------


@router.get("/profiles/{game_id}/paths")
def profile_paths(game_id: str) -> dict[str, Any]:
    """Observation path autocomplete candidates for a game (ADR 0009).

    Derived from persisted run records only (adapter-declared profiles +
    stored step observations); see :mod:`.profiles` for the honest sourcing
    notes. Unknown game ids 404; malformed/traversal ids 400.
    """
    error = validate_game_id(game_id)
    if error is not None:
        raise HTTPException(status_code=400, detail=error)
    result = derive_path_candidates(_services(), game_id)
    if result is None:
        raise HTTPException(status_code=404, detail=f"unknown game: {game_id}")
    return result


# ---------------------------------------------------------------------------
# scenarios
# ---------------------------------------------------------------------------


@router.get("/scenarios")
def list_scenarios() -> list[dict[str, Any]]:
    services = _services()
    out = []
    for path in _list_scenario_files(services):
        try:
            data = _read_json(path)
            scenario = Scenario.model_validate(data)
            out.append({
                "scenario_id": scenario.scenario_id,
                "title": scenario.title,
                "path": str(path.relative_to(services.project.project_dir)),
                "action_count": len(scenario.actions),
                "valid": True,
            })
        except Exception as exc:
            out.append({
                "scenario_id": path.stem,
                "title": "",
                "path": str(path.relative_to(services.project.project_dir)),
                "action_count": 0,
                "valid": False,
                "error": str(exc),
            })
    return out


@router.get("/scenarios/{scenario_id}")
def get_scenario(scenario_id: str) -> dict[str, Any]:
    services = _services()
    for path in _list_scenario_files(services):
        try:
            data = _read_json(path)
            scenario = Scenario.model_validate(data)
            if scenario.scenario_id == scenario_id:
                return scenario.model_dump(mode="json")
        except Exception:
            continue
    raise HTTPException(status_code=404, detail=f"unknown scenario: {scenario_id}")


@router.post("/scenarios/validate")
def validate_scenario(body: ScenarioValidateRequest) -> dict[str, Any]:
    try:
        scenario = Scenario.model_validate(body.data)
    except Exception as exc:
        return {"valid": False, "error": str(exc)}
    return {"valid": True, "scenario": scenario.model_dump(mode="json")}


# ---------------------------------------------------------------------------
# runs + jobs
# ---------------------------------------------------------------------------


@router.get("/runs")
def list_runs(limit: int = Query(100, ge=1, le=1000)) -> list[dict[str, Any]]:
    runs = _services().db.list_runs(limit=limit)
    # Strip the heavy record for list views.
    return [
        {k: v for k, v in r.items() if k != "record"} for r in runs
    ]


def _find_waivers_by_contract(
    services: ProjectServices,
) -> dict[str, dict[str, dict[str, Any]]]:
    """Map contract_id → {waiver_id: waiver record dump} from current files.

    Used to enrich run detail with structured waiver records (issue #2).
    Run records persist only ``waiver_id`` per verdict; the waiver record
    itself (approver, date, justification, expiry, scope) lives in the
    contract file, so this is a read-time join. Invalid files are skipped.
    """
    index: dict[str, dict[str, dict[str, Any]]] = {}
    for path in _list_contract_files(services):
        try:
            data = _read_json(path)
            contract = load_contract_file(data)
        except (ContinuityLabError, HTTPException):
            continue
        index[contract.contract_id] = {
            w.waiver_id: w.model_dump(mode="json") for w in contract.waivers
        }
    return index


def _attach_waiver_records(stored: dict[str, Any]) -> None:
    """Attach structured waiver records to waived verdicts of a stored run.

    Additive response enrichment only — the persisted run record is not
    modified. Each verdict with a ``waiver_id`` gains a ``waiver`` key: the
    structured record from the *current* contract file, or ``null`` when the
    record cannot be resolved (contract file removed/edited since the run).
    The run-time justification always remains in ``verdict.details``.
    """
    services = _services()
    record = stored.get("record") or {}
    contract_results = record.get("contract_results") or []
    waiver_index = _find_waivers_by_contract(services)
    missing: list[str] = []
    for result in contract_results:
        if not isinstance(result, dict):
            continue
        contract_id = result.get("contract_id")
        waivers = waiver_index.get(contract_id, {}) if isinstance(contract_id, str) else {}
        for verdict in result.get("verdicts") or []:
            if not isinstance(verdict, dict):
                continue
            waiver_id = verdict.get("waiver_id")
            if not waiver_id:
                continue
            waiver = waivers.get(waiver_id)
            verdict["waiver"] = waiver
            if waiver is None:
                missing.append(f"{contract_id}/{waiver_id}")
    note = (
        "Waiver records are joined from the current contract files at read "
        "time; verdict.details preserves the run-time justification text."
    )
    if missing:
        note += f" Unresolvable waiver ids: {', '.join(sorted(missing))}."
    stored["waiver_note"] = note


@router.get("/runs/{run_id}")
def get_run(run_id: str) -> dict[str, Any]:
    record = _services().db.get_run(run_id)
    if record is None:
        raise HTTPException(status_code=404, detail=f"unknown run: {run_id}")
    _attach_waiver_records(record)
    return record


@router.post("/runs", status_code=202)
def start_run(body: RunRequest) -> dict[str, Any]:
    services = _services()
    jobs = _jobs()

    # Resolve scenario.
    scenario_path = None
    for path in _list_scenario_files(services):
        try:
            data = _read_json(path)
            scenario = Scenario.model_validate(data)
            if scenario.scenario_id == body.scenario_id:
                scenario_path = path
                break
        except Exception:
            continue
    if scenario_path is None:
        raise HTTPException(status_code=404, detail=f"unknown scenario: {body.scenario_id}")

    # Resolve contracts.
    contracts = []
    if body.contract_ids:
        wanted = set(body.contract_ids)
        for path in _list_contract_files(services):
            try:
                data = _read_json(path)
                contract = load_contract_file(data)
                if contract.contract_id in wanted:
                    contracts.append(contract)
            except ContinuityLabError:
                continue
        missing = wanted - {c.contract_id for c in contracts}
        if missing:
            raise HTTPException(status_code=404, detail=f"unknown contracts: {sorted(missing)}")
    else:
        for ref in scenario.contracts:
            try:
                cpath = resolve_contract_ref(services.project.contracts_dir, ref)
            except ContractError as exc:
                raise _http_error(exc)
            if not cpath.is_file():
                raise HTTPException(status_code=404, detail=f"contract not found: {ref}")
            try:
                contracts.append(load_contract_file(_read_json(cpath)))
            except ContinuityLabError as exc:
                raise _http_error(exc)

    run_id = services.new_run_id()

    def _work(job: Job) -> dict[str, Any]:
        cancel = lambda: jobs.is_cancelled(job)  # noqa: E731 - cooperative cancel check
        record = services.orchestrator.run_scenario(
            scenario,
            contracts,
            run_id=run_id,
            keep_workdir=body.keep_workdir,
            on_event=lambda event, data: jobs.emit(job, event, data),
            cancel_check=cancel,
        )
        if body.minimise and record.verdict == "regression" and scenario.actions:
            from ..minimisation import DdminMinimiser

            minimiser = DdminMinimiser(
                services.orchestrator, contracts, run_id_prefix=f"{run_id}-min",
                on_event=lambda event, data: jobs.emit(job, event, data),
            )
            mresult = minimiser.minimise(scenario, scenario.actions, cancel_check=cancel)
            record.reproducibility["minimisation"] = mresult.to_dict()
            services.orchestrator._persist(record)
        return record.model_dump(mode="json")

    job = jobs.submit("run", _work, {"scenario_id": body.scenario_id, "run_id": run_id})
    return {"job_id": job.job_id, "run_id": run_id}


@router.get("/jobs")
def list_jobs(limit: int = Query(50, ge=1, le=500)) -> list[dict[str, Any]]:
    return [j.to_dict() for j in _jobs().list(limit=limit)]


@router.get("/jobs/{job_id}")
def get_job(job_id: str, include_events: bool = False) -> dict[str, Any]:
    job = _jobs().get(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail=f"unknown job: {job_id}")
    return job.to_dict(include_events=include_events)


@router.post("/jobs/{job_id}/cancel", status_code=202)
def cancel_job(job_id: str) -> dict[str, Any]:
    """Request cooperative cancellation of a job.

    * ``202 {"status": "cancelling"}`` — running job; it stops at its next
      step boundary (run scenarios check between actions, matrix runs between
      cells) and the job reaches the ``cancelled`` status.
    * ``202 {"status": "cancelled"}`` — queued job that had not started; it
      is cancelled immediately and never runs.
    * ``409`` — the job already reached a terminal status.
    * ``404`` — unknown job id.

    A cancelled job is recorded honestly: its status is ``cancelled`` and any
    persisted run carries the ``cancelled`` verdict, never a pass.
    """
    jobs = _jobs()
    outcome = jobs.request_cancel(job_id)
    if outcome is None:
        raise HTTPException(status_code=404, detail=f"unknown job: {job_id}")
    if outcome == "finished":
        job = jobs.get(job_id)
        raise HTTPException(status_code=409, detail={
            "message": f"job already finished ({job.status if job else 'unknown'})",
            "status": job.status if job else "unknown",
        })
    return {"job_id": job_id, "status": outcome}


@router.websocket("/ws")
async def websocket_events(websocket: WebSocket) -> None:
    """Streams job progress events. Clients may send 'ping' keepalives."""
    import asyncio

    await websocket.accept()
    jobs = _jobs()
    q = jobs.subscribe()
    stop = False

    async def receiver() -> None:
        nonlocal stop
        try:
            while not stop:
                message = await websocket.receive_text()
                if message == "ping":
                    await websocket.send_json({"type": "pong"})
        except Exception:
            stop = True

    recv_task = asyncio.create_task(receiver())
    loop = asyncio.get_running_loop()
    try:
        while not stop:
            try:
                payload = await loop.run_in_executor(
                    None, lambda: q.get(timeout=0.2)
                )
                await websocket.send_json(payload)
            except Exception:
                if stop:
                    break
                await asyncio.sleep(0.05)
    finally:
        stop = True
        recv_task.cancel()
        jobs.unsubscribe(q)


# ---------------------------------------------------------------------------
# gate
# ---------------------------------------------------------------------------


@router.post("/gate", status_code=202)
def start_gate() -> dict[str, Any]:
    services = _services()
    jobs = _jobs()
    config = services.project.config
    if not config.gate.requirements:
        raise HTTPException(status_code=400, detail="no gate requirements configured")

    def _work(job: Job) -> dict[str, Any]:
        cancel = lambda: jobs.is_cancelled(job)  # noqa: E731 - cooperative cancel check
        results = []
        gate_failed = False
        for requirement in config.gate.requirements:
            scenario_path = Path(requirement.scenario)
            if not scenario_path.is_absolute():
                scenario_path = services.project.scenarios_dir / f"{requirement.scenario}.json"
            if not scenario_path.is_file():
                results.append({"requirement": requirement.requirement_id, "verdict": "error",
                                "error": f"scenario not found: {requirement.scenario}"})
                gate_failed = True
                continue
            try:
                scenario = Scenario.model_validate(_read_json(scenario_path))
                contracts = []
                for ref in scenario.contracts:
                    try:
                        cpath = resolve_contract_ref(services.project.contracts_dir, ref)
                    except ContractError as exc:
                        raise _http_error(exc)
                    contracts.append(load_contract_file(_read_json(cpath)))
                record = services.orchestrator.run_scenario(
                    scenario, contracts, run_id=services.new_run_id(),
                    on_event=lambda event, data: jobs.emit(job, event, data),
                    cancel_check=cancel,
                )
                # require_no_regressions=True blocks any regression regardless
                # of allowed_verdicts; False defers entirely to allowed_verdicts.
                satisfied = requirement.is_satisfied(record.verdict)
                if not satisfied:
                    gate_failed = True
                results.append({
                    "requirement": requirement.requirement_id,
                    "description": requirement.description,
                    "scenario": scenario.scenario_id,
                    "verdict": record.verdict,
                    "satisfied": satisfied,
                    "run_id": record.run_id,
                    "summary": record.summary,
                })
            except CancelledError:
                raise  # cooperative cancellation: the job records "cancelled"
            except ContinuityLabError as exc:
                results.append({"requirement": requirement.requirement_id, "verdict": "error",
                                "error": str(exc)})
                gate_failed = True
        return {"gate_passed": not gate_failed, "results": results}

    job = jobs.submit("gate", _work, {})
    return {"job_id": job.job_id}


# ---------------------------------------------------------------------------
# exploration
# ---------------------------------------------------------------------------


class ExploreRequest(StrictModel):
    scenario_id: str
    keep_workdir: bool = False


@router.post("/explore", status_code=202)
def start_explore(body: ExploreRequest) -> dict[str, Any]:
    """Submit a bounded exploration as a job."""
    services = _services()
    jobs = _jobs()

    scenario_path = None
    for path in _list_scenario_files(services):
        try:
            scenario = Scenario.model_validate(_read_json(path))
            if scenario.scenario_id == body.scenario_id:
                scenario_path = path
                break
        except Exception:
            continue
    if scenario_path is None:
        raise HTTPException(status_code=404, detail=f"unknown scenario: {body.scenario_id}")

    scenario = Scenario.model_validate(_read_json(scenario_path))
    contracts = []
    for ref in scenario.contracts:
        try:
            cpath = resolve_contract_ref(services.project.contracts_dir, ref)
        except ContractError as exc:
            raise _http_error(exc)
        if not cpath.is_file():
            raise HTTPException(status_code=404, detail=f"contract not found: {ref}")
        try:
            contracts.append(load_contract_file(_read_json(cpath)))
        except ContinuityLabError as exc:
            raise _http_error(exc)

    run_id = services.new_run_id()

    def _work(job: Job) -> dict[str, Any]:
        from ..exploration import BoundedExplorer

        explorer = BoundedExplorer(
            services.orchestrator,
            on_event=lambda event, data: jobs.emit(job, event, data),
        )
        result = explorer.explore(
            scenario, contracts, run_id=run_id, keep_workdir=body.keep_workdir,
            cancel_check=lambda: jobs.is_cancelled(job),
        )
        return {"run_id": run_id, **result.to_dict()}

    job = jobs.submit("explore", _work, {"scenario_id": body.scenario_id, "run_id": run_id})
    return {"job_id": job.job_id, "run_id": run_id}


# ---------------------------------------------------------------------------
# reports / bundles
# ---------------------------------------------------------------------------


@router.get("/runs/{run_id}/report.{fmt}")
def get_report(run_id: str, fmt: str) -> Any:
    from fastapi.responses import HTMLResponse, PlainTextResponse

    services = _services()
    stored = services.db.get_run(run_id)
    if stored is None:
        raise HTTPException(status_code=404, detail=f"unknown run: {run_id}")
    from ..core.models import RunRecord

    record = RunRecord.model_validate(stored["record"])
    if fmt == "json":
        return record.model_dump(mode="json")
    if fmt == "md":
        return PlainTextResponse(
            generate_markdown(record, project_name=services.project.config.name)
        )
    if fmt == "html":
        return HTMLResponse(
            generate_html(record, project_name=services.project.config.name)
        )
    raise HTTPException(status_code=400, detail=f"unknown report format: {fmt}")


@router.post("/runs/{run_id}/bundle")
def make_bundle(run_id: str) -> dict[str, Any]:
    services = _services()
    stored = services.db.get_run(run_id)
    if stored is None:
        raise HTTPException(status_code=404, detail=f"unknown run: {run_id}")
    from ..core.models import RunRecord

    record = RunRecord.model_validate(stored["record"])
    scenario_path = services.project.scenarios_dir / f"{stored['scenario_id']}.json"
    scenario_data = _read_json(scenario_path) if scenario_path.is_file() else None
    contract_data = []
    for result in stored["record"].get("contract_results", []):
        cid = result.get("contract_id")
        if not cid:
            continue
        for candidate in services.project.contracts_dir.rglob("*.json"):
            try:
                data = _read_json(candidate)
                if data.get("contract_id") == cid:
                    contract_data.append(data)
                    break
            except (ContinuityLabError, HTTPException):
                continue
    fixture_record = services.fixtures.get(stored["fixture_id"])
    fixture_metadata = None
    if fixture_record:
        fixture_metadata = {
            "fixture_id": fixture_record["fixture_id"],
            "sha256": fixture_record["sha256"],
            "game_version_id": fixture_record["game_version_id"],
            "schema_version": fixture_record["schema_version"],
            "tags": fixture_record["tags"],
        }
    out_dir = services.project.data_dir / "exports" / run_id
    report_paths = write_reports(record, out_dir, project_name=services.project.config.name)
    bundle_path = export_bundle(
        record,
        output_path=services.project.data_dir / "exports" / f"{run_id}.bundle.zip",
        scenario_data=scenario_data,
        contract_data=contract_data,
        fixture_metadata=fixture_metadata,
        report_paths=report_paths,
        project_name=services.project.config.name,
    )
    return {"bundle_path": str(bundle_path)}


@router.get("/bundles/{run_id}/download")
def download_bundle(run_id: str) -> Any:
    from fastapi.responses import FileResponse

    _validate_id(run_id, "run_id")
    services = _services()
    bundle_path = services.project.data_dir / "exports" / f"{run_id}.bundle.zip"
    if not bundle_path.is_file():
        raise HTTPException(status_code=404, detail=f"no bundle for run: {run_id}")
    return FileResponse(bundle_path, filename=f"{run_id}.bundle.zip",
                        media_type="application/zip")


# ---------------------------------------------------------------------------
# shared validation helpers (phase 2 endpoints)
# ---------------------------------------------------------------------------


def _validate_id(value: str, field_name: str) -> None:
    """Reject malformed/traversal ids with 400 before any filesystem access."""
    if "\x00" in value or not _ID_PATTERN.match(value):
        raise HTTPException(status_code=400, detail=f"invalid {field_name}: {value!r}")


def _check_project_field(project: str | None) -> None:
    """Validate the optional ``project`` body field against the served project.

    The served app is single-project; a mismatched ``project`` value is a
    client error (422), never silently ignored.
    """
    if project is None:
        return
    served = _services().project.config.project_id
    if project != served:
        raise HTTPException(status_code=422, detail={
            "code": "E_CL_PROJECT_MISMATCH",
            "message": f"project {project!r} does not match the served project {served!r}",
        })


def _resolve_scenario(services: ProjectServices, scenario_id: str) -> Scenario:
    _validate_id(scenario_id, "scenario_id")
    for path in _list_scenario_files(services):
        try:
            scenario = Scenario.model_validate(_read_json(path))
            if scenario.scenario_id == scenario_id:
                return scenario
        except Exception:
            continue
    raise HTTPException(status_code=404, detail=f"unknown scenario: {scenario_id}")


def _resolve_scenario_contracts(
    services: ProjectServices, scenario: Scenario
) -> list:
    contracts = []
    for ref in scenario.contracts:
        try:
            cpath = resolve_contract_ref(services.project.contracts_dir, ref)
        except ContractError as exc:
            raise _http_error(exc)
        if not cpath.is_file():
            raise HTTPException(status_code=404, detail=f"contract not found: {ref}")
        try:
            contracts.append(load_contract_file(_read_json(cpath)))
        except ContinuityLabError as exc:
            raise _http_error(exc)
    return contracts


# ---------------------------------------------------------------------------
# determinism substrate (capability 9)
# ---------------------------------------------------------------------------


class DeterminismRequest(StrictModel):
    project: str | None = None
    version_id: str
    fixture_id: str
    scenario_id: str | None = None
    repeats: int = Field(default=3, ge=2, le=10)


@router.post("/determinism/run", status_code=202)
def start_determinism_run(body: DeterminismRequest) -> dict[str, Any]:
    """Submit a determinism substrate check as a job.

    The job result carries the agreed contract shape
    ``{deterministic, unstable_paths, repeats, verdict}`` plus honest
    diagnostics (per-repeat hashes, per-repeat action errors, truncation).
    """
    services = _services()
    jobs = _jobs()
    _check_project_field(body.project)
    _validate_id(body.version_id, "version_id")
    _validate_id(body.fixture_id, "fixture_id")
    if services.project.get_version(body.version_id) is None:
        raise HTTPException(status_code=404, detail=f"unknown version: {body.version_id}")
    if services.fixtures.get(body.fixture_id) is None:
        raise HTTPException(status_code=404, detail=f"unknown fixture: {body.fixture_id}")
    scenario = None
    if body.scenario_id:
        scenario = _resolve_scenario(services, body.scenario_id)

    def _work(job: Job) -> dict[str, Any]:
        from ..determinism import check_determinism

        result = check_determinism(
            services.orchestrator,
            version_id=body.version_id,
            fixture_id=body.fixture_id,
            scenario=scenario,
            repeats=body.repeats,
            on_event=lambda event, data: jobs.emit(job, event, data),
            cancel_check=lambda: jobs.is_cancelled(job),
        )
        return result.to_dict()

    job = jobs.submit(
        "determinism", _work,
        {"version_id": body.version_id, "fixture_id": body.fixture_id,
         "scenario_id": body.scenario_id, "repeats": body.repeats},
    )
    return {"job_id": job.job_id}


# ---------------------------------------------------------------------------
# matrix runs (capability 7)
# ---------------------------------------------------------------------------


class MatrixRunRequest(StrictModel):
    project: str | None = None
    scenario_id: str
    fixture_ids: list[str] = Field(min_length=1, max_length=256)
    baseline_version: str
    candidate_version: str


def _matrix_store(services: ProjectServices):
    from ..matrix import MatrixRunStore

    return MatrixRunStore(services.project.matrix_dir)


@router.post("/matrix/runs", status_code=202)
def start_matrix_run(body: MatrixRunRequest) -> dict[str, Any]:
    """Submit a matrix run (scenario × fixture set × version pair) as a job.

    ``GET /api/matrix/runs/{matrix_id}`` returns the record while it is
    running and after it finishes:
    ``{cells: [{fixture_id, verdict, regression_paths?}], summary: {passed,
    waived, regressed, inconclusive}, deterministic_substrate}``.
    """
    services = _services()
    jobs = _jobs()
    _check_project_field(body.project)
    _validate_id(body.baseline_version, "baseline_version")
    _validate_id(body.candidate_version, "candidate_version")
    for fid in body.fixture_ids:
        _validate_id(fid, "fixture_id")
    if services.project.get_version(body.baseline_version) is None:
        raise HTTPException(status_code=404,
                            detail=f"unknown baseline version: {body.baseline_version}")
    if services.project.get_version(body.candidate_version) is None:
        raise HTTPException(status_code=404,
                            detail=f"unknown candidate version: {body.candidate_version}")
    for fid in body.fixture_ids:
        if services.fixtures.get(fid) is None:
            raise HTTPException(status_code=404, detail=f"unknown fixture: {fid}")
    scenario = _resolve_scenario(services, body.scenario_id)
    contracts = _resolve_scenario_contracts(services, scenario)

    from ..matrix import new_matrix_id

    matrix_id = new_matrix_id()
    store = _matrix_store(services)
    # Bounded local concurrency: reuse the job executor's worker bound
    # (ADR 0011). Cells run on the matrix runner's own pool — never submitted
    # back to the job executor, which would deadlock at max_workers=2.
    concurrency = jobs.max_workers

    def _work(job: Job) -> dict[str, Any]:
        from ..matrix import MatrixRunner

        runner = MatrixRunner(
            services.orchestrator,
            concurrency=concurrency,
            on_event=lambda event, data: jobs.emit(job, event, data),
        )
        return runner.run(
            scenario=scenario,
            contracts=contracts,
            fixture_ids=list(body.fixture_ids),
            baseline_version_id=body.baseline_version,
            candidate_version_id=body.candidate_version,
            matrix_id=matrix_id,
            store=store,
            cancel_check=lambda: jobs.is_cancelled(job),
            job_id=job.job_id,
        )

    job = jobs.submit(
        "matrix", _work,
        {"matrix_id": matrix_id, "scenario_id": body.scenario_id,
         "fixture_ids": list(body.fixture_ids),
         "baseline_version": body.baseline_version,
         "candidate_version": body.candidate_version},
    )
    return {"job_id": job.job_id, "matrix_id": matrix_id}


@router.get("/matrix/runs")
def list_matrix_runs(limit: int = Query(50, ge=1, le=500)) -> list[dict[str, Any]]:
    return _matrix_store(_services()).list(limit=limit)


@router.get("/matrix/runs/{matrix_id}")
def get_matrix_run(matrix_id: str) -> dict[str, Any]:
    _validate_id(matrix_id, "matrix_id")
    record = _matrix_store(_services()).get(matrix_id)
    if record is None:
        raise HTTPException(status_code=404, detail=f"unknown matrix run: {matrix_id}")
    return record


# ---------------------------------------------------------------------------
# compatibility history (capability 8)
# ---------------------------------------------------------------------------


@router.get("/history")
def compatibility_history(game_id: str = Query(..., min_length=1, max_length=64)) -> list[dict[str, Any]]:
    """Compatibility history for one game, newest first.

    ``game_id`` is required. Rows are joined through the candidate version
    (``compatibility_history`` carries no game_id column); rows whose
    candidate version is no longer registered are skipped — their game
    provenance cannot be established honestly. Unknown game: 404; malformed
    id: 400.
    """
    error = validate_game_id(game_id)
    if error is not None:
        raise HTTPException(status_code=400, detail=error)
    services = _services()
    known = any(v.game_id == game_id for v in services.list_versions())
    if not known:
        raise HTTPException(status_code=404, detail=f"unknown game: {game_id}")
    return [
        {
            "version_id": row["candidate_version_id"],
            "fixture_id": row["fixture_id"],
            "verdict": row["verdict"],
            "run_id": row["run_id"],
            "created_at": row["created_at"],
        }
        for row in services.db.history_for_game(game_id)
    ]


# ---------------------------------------------------------------------------
# self-contained HTML report (capability 10)
# ---------------------------------------------------------------------------


@router.get("/reports/{run_id}.html")
def get_self_contained_report(run_id: str) -> Any:
    """Single-file self-contained HTML report for a run.

    Distinct from ``GET /api/runs/{run_id}/report.html`` (both work): this
    route joins structured waiver records from the current contract files and
    renders the determinism substrate verdict when the run recorded one. The
    document embeds everything — no CDN, no external fetches — so it renders
    identically offline and from ``file://``.
    """
    from fastapi.responses import HTMLResponse

    from ..core.models import RunRecord

    services = _services()
    _validate_id(run_id, "run_id")
    stored = services.db.get_run(run_id)
    if stored is None:
        raise HTTPException(status_code=404, detail=f"unknown run: {run_id}")
    record = RunRecord.model_validate(stored["record"])
    waiver_index = _find_waivers_by_contract(services)
    return HTMLResponse(
        generate_html(
            record,
            project_name=services.project.config.name,
            waiver_records=waiver_index,
        )
    )