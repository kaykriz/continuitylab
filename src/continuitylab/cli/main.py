"""ContinuityLab command-line interface.

Stable exit codes (see ``continuitylab.core.errors.EXIT_CODES``):

* ``0`` — success / all required contracts pass
* ``1`` — regression detected (gate failure)
* ``2`` — usage or input validation error
* ``3`` — execution or environment error
* ``4`` — inconclusive (bounded exploration did not conclude)
"""
from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path
from typing import Any

import click

from ..config import Project
from ..contracts.schema import load_contract_file, resolve_contract_ref
from ..core.errors import (
    AdapterError,
    CancelledError,
    CheckpointError,
    ConfigError,
    ContinuityLabError,
    FixtureError,
    GateFailure,
    SessionError,
    ValidationError,
)
from ..core.models import ActionSpec, LaunchSpec, Scenario, VersionRef
from ..recording import (
    SessionLogError,
    SessionRecorder,
    convert_session_to_scenario,
    read_session_log,
)
from ..reports.bundle import export_bundle, inspect_bundle
from ..reports.generator import generate_html, write_reports
from ..services import ProjectServices

VERDICT_EXIT = {
    "pass": 0,
    "waived": 0,
    "regression": 1,
    "inconclusive": 4,
    "error": 3,
    "cancelled": 3,  # a cancelled run is never a pass
}

VALIDATION_ERRORS = (ConfigError, ValidationError, FixtureError)


def _fail(message: str, code: int = 2) -> None:
    click.secho(f"error: {message}", fg="red", err=True)
    sys.exit(code)


def _load_services(project_dir: Path, adapter_factory=None) -> ProjectServices:
    try:
        project = Project(project_dir)
    except ConfigError as exc:
        _fail(str(exc))
        raise  # unreachable
    return ProjectServices(project, adapter_factory=adapter_factory)


def _read_json_file(path: Path) -> Any:
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except OSError as exc:
        _fail(f"cannot read {path}: {exc}")
    except json.JSONDecodeError as exc:
        _fail(f"invalid JSON in {path}: {exc}")
    raise AssertionError("unreachable")


def _waiver_index(services: ProjectServices) -> dict[str, dict[str, dict[str, Any]]]:
    """contract_id → {waiver_id: waiver record dump} from current contract files.

    Read-time join for report generation; invalid files are skipped (the
    report then says "record unavailable" honestly rather than inventing one).
    """
    index: dict[str, dict[str, dict[str, Any]]] = {}
    contracts_dir = services.project.contracts_dir
    if not contracts_dir.is_dir():
        return index
    for path in sorted(contracts_dir.rglob("*.json")):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            contract = load_contract_file(data)
        except (ContinuityLabError, OSError, json.JSONDecodeError):
            continue
        index[contract.contract_id] = {
            w.waiver_id: w.model_dump(mode="json") for w in contract.waivers
        }
    return index


@click.group()
@click.version_option(package_name="continuitylab")
def cli() -> None:
    """ContinuityLab — detect behavioural regressions across game versions."""


@cli.command()
def hello() -> None:
    """Verify the CLI is installed and operational."""
    click.echo("continuitylab CLI operational")


# ---------------------------------------------------------------------------
# init
# ---------------------------------------------------------------------------


@cli.command()
@click.argument("project_dir", type=click.Path(path_type=Path), default=".")
@click.option("--project-id", required=True, help="Stable project identifier (lowercase).")
@click.option("--name", default="", help="Human-readable project name.")
@click.option("--force", is_flag=True, help="Re-initialise an existing project directory.")
def init(project_dir: Path, project_id: str, name: str, force: bool) -> None:
    """Initialise a ContinuityLab project directory."""
    try:
        project = Project.init(project_dir, project_id=project_id, name=name, force=force)
    except ConfigError as exc:
        _fail(str(exc))
        raise
    project.ensure_dirs()
    click.secho(f"initialised project '{project.config.project_id}' at {project.project_dir}", fg="green")
    click.echo("next: continuitylab version add <id> --game-id <gid> --command <launch cmd>")


# ---------------------------------------------------------------------------
# version
# ---------------------------------------------------------------------------


@cli.group()
def version() -> None:
    """Register and inspect game version builds."""


@version.command("add")
@click.argument("version_id")
@click.option("--game-id", required=True, help="Game identifier this version belongs to.")
@click.option("--label", default="", help="Human-readable label (e.g. 'v1.1 candidate').")
@click.option("--adapter", type=click.Choice(["godot", "mock", "custom"]), default="godot")
@click.option("--command", "commands", multiple=True, required=True,
              help="Launch command elements (repeatable). Placeholders: {project_dir}, "
                   "{data_dir}, {session_dir}, {godot_bin}.")
@click.option("--env", "envs", multiple=True, help="Environment variable KEY=VALUE (repeatable).")
@click.option("--meta", "metas", multiple=True, help="Metadata KEY=VALUE (repeatable).")
@click.option("--startup-timeout", type=float, default=60.0)
@click.option("--request-timeout", type=float, default=30.0)
@click.option("--shutdown-timeout", type=float, default=10.0)
@click.option("--project", type=click.Path(path_type=Path), default=Path("."))
def version_add(version_id: str, game_id: str, label: str, adapter: str, commands: tuple,
                envs: tuple, metas: tuple, startup_timeout: float, request_timeout: float,
                shutdown_timeout: float, project: Path) -> None:
    """Register a game version build."""
    services = _load_services(project)
    env = {}
    for item in envs:
        if "=" not in item:
            _fail(f"--env expects KEY=VALUE, got {item!r}")
        k, v = item.split("=", 1)
        env[k] = v
    metadata = {}
    for item in metas:
        if "=" not in item:
            _fail(f"--meta expects KEY=VALUE, got {item!r}")
        k, v = item.split("=", 1)
        metadata[k] = v
    try:
        services.add_version(VersionRef(
            version_id=version_id,
            game_id=game_id,
            label=label,
            adapter=adapter,  # type: ignore[arg-type]
            launch=LaunchSpec(
                command=list(commands),
                env=env,
                startup_timeout_seconds=startup_timeout,
                request_timeout_seconds=request_timeout,
                shutdown_timeout_seconds=shutdown_timeout,
            ),
            metadata=metadata,
        ))
    except (ConfigError, ValidationError) as exc:
        _fail(str(exc))
        raise
    click.secho(f"registered version '{version_id}'", fg="green")
    services.close()


@version.command("list")
@click.option("--project", type=click.Path(path_type=Path), default=Path("."))
def version_list(project: Path) -> None:
    """List registered versions."""
    services = _load_services(project)
    versions = services.list_versions()
    if not versions:
        click.echo("no versions registered")
    for v in versions:
        click.echo(f"{v.version_id:24} game={v.game_id:20} adapter={v.adapter:6} {v.label}")
    services.close()


@version.command("remove")
@click.argument("version_id")
@click.option("--project", type=click.Path(path_type=Path), default=Path("."))
def version_remove(version_id: str, project: Path) -> None:
    """Remove a registered version (fixtures referencing it are kept)."""
    services = _load_services(project)
    if services.remove_version(version_id):
        click.secho(f"removed version '{version_id}'", fg="green")
    else:
        _fail(f"unknown version: {version_id}")
    services.close()


# ---------------------------------------------------------------------------
# fixture
# ---------------------------------------------------------------------------


@cli.group()
def fixture() -> None:
    """Import and inspect save fixtures (the Save Museum)."""


@fixture.command("import")
@click.argument("file", type=click.Path(exists=True, path_type=Path))
@click.option("--id", "fixture_id", required=True, help="Fixture identifier (immutable once imported).")
@click.option("--version", "game_version_id", required=True, help="Version the save was captured from.")
@click.option("--schema", "schema_version", default="", help="Save schema version declared by the game.")
@click.option("--description", default="")
@click.option("--tag", "tags", multiple=True)
@click.option("--project", type=click.Path(path_type=Path), default=Path("."))
def fixture_import(file: Path, fixture_id: str, game_version_id: str, schema_version: str,
                   description: str, tags: tuple, project: Path) -> None:
    """Import a save file into the museum (write-once, hash-verified)."""
    services = _load_services(project)
    try:
        record = services.fixtures.import_fixture(
            file,
            fixture_id=fixture_id,
            game_version_id=game_version_id,
            schema_version=schema_version,
            description=description,
            tags=list(tags),
        )
    except (FixtureError, ValidationError, ConfigError) as exc:
        _fail(str(exc), 2 if isinstance(exc, ValidationError) else 3)
        raise
    click.secho(f"imported fixture '{fixture_id}' sha256={record['sha256'][:16]}… "
                f"({record['size_bytes']} bytes)", fg="green")
    services.close()


@fixture.command("list")
@click.option("--project", type=click.Path(path_type=Path), default=Path("."))
def fixture_list(project: Path) -> None:
    """List museum fixtures."""
    services = _load_services(project)
    fixtures = services.fixtures.list()
    if not fixtures:
        click.echo("no fixtures imported")
    for f in fixtures:
        click.echo(
            f"{f['fixture_id']:24} version={f['game_version_id']:16} "
            f"schema={f['schema_version'] or '-':4} sha256={f['sha256'][:12]}… "
            f"validation={f['validation_status']} tags={','.join(f['tags']) or '-'}"
        )
    services.close()


@fixture.command("show")
@click.argument("fixture_id")
@click.option("--project", type=click.Path(path_type=Path), default=Path("."))
def fixture_show(fixture_id: str, project: Path) -> None:
    """Show fixture metadata and compatibility history."""
    services = _load_services(project)
    record = services.fixtures.get(fixture_id)
    if record is None:
        _fail(f"unknown fixture: {fixture_id}")
    click.echo(json.dumps(record, indent=2))
    history = services.fixtures.history(fixture_id)
    if history:
        click.echo("compatibility history:")
        for h in history:
            click.echo(f"  {h['created_at']}  {h['candidate_version_id']:20} {h['verdict']:12} run={h['run_id']}")
    services.close()


# ---------------------------------------------------------------------------
# validate
# ---------------------------------------------------------------------------


@cli.group()
def validate() -> None:
    """Validate scenario and contract definition files."""


@validate.command("contract")
@click.argument("files", nargs=-1, required=True, type=click.Path(exists=True, path_type=Path))
def validate_contract(files: tuple) -> None:
    """Validate behavioural contract files (cl-contract/1)."""
    failed = False
    for path in files:
        try:
            contract = load_contract_file(_read_json_file(path))
            click.secho(f"OK   {path} ({contract.contract_id}, {len(contract.rules)} rules, "
                        f"{len(contract.waivers)} waivers)", fg="green")
        except ContinuityLabError as exc:
            failed = True
            click.secho(f"FAIL {path}: {exc}", fg="red")
    if failed:
        sys.exit(2)


@validate.command("scenario")
@click.argument("files", nargs=-1, required=True, type=click.Path(exists=True, path_type=Path))
def validate_scenario(files: tuple) -> None:
    """Validate scenario files (cl-scenario/1)."""
    failed = False
    for path in files:
        try:
            scenario = Scenario.model_validate(_read_json_file(path))
            click.secho(f"OK   {path} ({scenario.scenario_id}, {len(scenario.actions)} actions)",
                        fg="green")
        except (ValidationError, ContinuityLabError) as exc:
            failed = True
            click.secho(f"FAIL {path}: {exc}", fg="red")
        except Exception as exc:  # pydantic ValidationError
            failed = True
            click.secho(f"FAIL {path}: {exc}", fg="red")
    if failed:
        sys.exit(2)


# ---------------------------------------------------------------------------
# record / scenario-from-session (ADR 0008, cl-session/1)
# ---------------------------------------------------------------------------


@cli.command()
@click.option("--project", type=click.Path(path_type=Path), default=Path("."),
              help="ContinuityLab project directory.")
@click.option("--version", "version_id", required=True,
              help="Registered version id to record against.")
@click.option("--fixture", "fixture_id", required=True,
              help="Museum fixture id loaded before recording.")
@click.option("--out", "out_path", required=True, type=click.Path(path_type=Path),
              help="Session log output path (cl-session/1 NDJSON).")
@click.option("--scenario", "scenario_file", type=click.Path(exists=True, path_type=Path),
              default=None, help="Execute this scenario's actions during the session.")
@click.option("--action", "action_ids", multiple=True,
              help="Semantic action id to execute (repeatable, no params; "
                   "use --scenario for actions with parameters).")
@click.option("--keep-workdir", is_flag=True,
              help="Retain the session working directory (fixture copy, adapter logs).")
def record(project: Path, version_id: str, fixture_id: str, out_path: Path,
           scenario_file: Path | None, action_ids: tuple, keep_workdir: bool) -> None:
    """Record a semantic gameplay session (cl-session/1, ADR 0008).

    Drives the registered adapter for --version with session logging enabled:
    the adapter logs every execute_action invocation (action id, params,
    resulting observation hash, step index, timestamp) to --out. Actions come
    from --scenario (a cl-scenario/1 file) or repeatable --action ids; with
    neither, an action-less session (metadata + catalog only) is recorded.
    """
    services = _load_services(project)
    try:
        if services.project.get_version(version_id) is None:
            _fail(f"unknown version: {version_id} "
                  f"(continuitylab version list --project {project})")
        if services.fixtures.get(fixture_id) is None:
            _fail(f"unknown fixture: {fixture_id} "
                  f"(continuitylab fixture list --project {project})")

        actions: list[ActionSpec] = []
        if scenario_file is not None:
            try:
                scenario = Scenario.model_validate(_read_json_file(scenario_file))
            except Exception as exc:
                _fail(f"invalid scenario {scenario_file}: {exc}")
                raise
            actions = list(scenario.actions)
        elif action_ids:
            actions = [ActionSpec(action_id=a) for a in action_ids]
        else:
            click.secho(
                "warning: no actions specified; recording an action-less session "
                "(use --scenario FILE or --action ID)",
                fg="yellow",
            )

        recorder = SessionRecorder(project=services.project, fixtures=services.fixtures)
        result = recorder.record(
            version_id=version_id,
            fixture_id=fixture_id,
            out_path=out_path,
            actions=actions,
            keep_workdir=keep_workdir,
        )
    except SessionLogError as exc:
        _fail(str(exc), 3)
        raise
    except AdapterError as exc:
        _fail(str(exc), 3)
        raise
    except (ConfigError, FixtureError, ValidationError, SessionError) as exc:
        _fail(str(exc))
        raise
    finally:
        services.close()

    click.secho(f"session recorded: {result.session_path}", fg="green")
    click.echo(f"recording id:  {result.recording_id}")
    click.echo(f"game/version:  {result.game_id} @ {result.version_id} "
               f"(adapter: {result.adapter_id})")
    click.echo(f"fixture:       {result.fixture_id}")
    click.echo(f"actions:       {result.recorded_actions} recorded of "
               f"{result.requested_actions} requested "
               f"(catalog: {result.catalog_size} actions)")
    if result.recorded_actions != result.requested_actions:
        click.secho(
            "warning: the adapter did not log every requested action; the "
            "session log is incomplete (does the adapter support CL_SESSION_LOG?)",
            fg="yellow",
        )
    click.echo(f"convert with:  continuitylab scenario-from-session "
               f"{result.session_path} --out SCENARIO.json")


@cli.command("scenario-from-session")
@click.argument("session_file", type=click.Path(exists=True, path_type=Path))
@click.option("--out", "out_path", required=True, type=click.Path(path_type=Path),
              help="Scenario JSON output path (cl-scenario/1).")
@click.option("--contract", "--contracts", "contracts", multiple=True,
              help="Contract reference for the scenario (repeatable).")
@click.option("--baseline", "baseline_version_id", default=None,
              help="Baseline version id (default: the session's recorded version).")
@click.option("--candidate", "candidate_version_id", default=None,
              help="Candidate version id (default: --baseline).")
@click.option("--scenario-id", default=None,
              help="Scenario id (default: derived from the recording id).")
@click.option("--title", default="", help="Scenario title.")
@click.option("--project", type=click.Path(path_type=Path), default=None,
              help="Validate against this project (versions + fixture must exist).")
def scenario_from_session(session_file: Path, out_path: Path, contracts: tuple,
                          baseline_version_id: str | None,
                          candidate_version_id: str | None,
                          scenario_id: str | None, title: str,
                          project: Path | None) -> None:
    """Convert a cl-session/1 session log into a cl-scenario/1 scenario.

    Prints an honest coverage report: actions that map to no catalogued
    semantic action are reported as uncovered and excluded from the scenario —
    never silently dropped. A partial scenario is labelled as such.
    """
    try:
        log = read_session_log(session_file)
    except SessionLogError as exc:
        _fail(str(exc))
        raise

    baseline = baseline_version_id or log.meta.version_id
    candidate = candidate_version_id or baseline

    if project is not None:
        services = _load_services(project)
        try:
            if services.project.get_version(baseline) is None:
                _fail(f"unknown baseline version: {baseline}")
            if services.project.get_version(candidate) is None:
                _fail(f"unknown candidate version: {candidate}")
            if services.fixtures.get(log.meta.fixture_id) is None:
                _fail(f"session fixture not found in the project museum: "
                      f"{log.meta.fixture_id}")
        finally:
            services.close()

    try:
        result = convert_session_to_scenario(
            log,
            fixture_id=log.meta.fixture_id,
            baseline_version_id=baseline,
            candidate_version_id=candidate,
            contracts=list(contracts),
            scenario_id=scenario_id,
            title=title,
        )
    except SessionLogError as exc:
        _fail(str(exc))
        raise

    # Boundary validation: the emitted scenario must re-validate as cl-scenario/1.
    try:
        Scenario.model_validate(result.scenario.model_dump(by_alias=True))
    except Exception as exc:
        _fail(f"converted scenario failed validation: {exc}", 3)
        raise

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(
        json.dumps(result.scenario.model_dump(by_alias=True), indent=2) + "\n",
        encoding="utf-8",
    )

    click.secho(f"scenario written: {out_path} ({result.scenario.scenario_id})",
                fg="green")
    click.echo(f"session:   {session_file} ({result.session_recording_id})")
    click.echo(f"versions:  baseline={baseline} candidate={candidate}")
    click.echo(result.coverage.format())
    if result.coverage.uncovered:
        click.secho(
            "note: the scenario is partial — uncovered actions were excluded; "
            "see the coverage report above",
            fg="yellow",
        )


# ---------------------------------------------------------------------------
# run
# ---------------------------------------------------------------------------


@cli.command()
@click.option("--scenario", "scenario_file", required=True,
              type=click.Path(exists=True, path_type=Path), help="Scenario JSON file.")
@click.option("--contract", "contract_files", multiple=True,
              type=click.Path(exists=True, path_type=Path),
              help="Contract file (repeatable). Defaults to the scenario's contract references.")
@click.option("--project", type=click.Path(path_type=Path), default=Path("."))
@click.option("--keep-workdir", is_flag=True, help="Retain the session working directory.")
@click.option("--bundle", "make_bundle", is_flag=True, help="Write a reproduction bundle.")
@click.option("--minimise", "do_minimise", is_flag=True,
              help="On regression, ddmin-reduce the failing action sequence "
                   "(fresh-run validated; result stored with the run).")
@click.option("--output", type=click.Path(path_type=Path), default=None,
              help="Report output directory (default: <project>/data/exports/<run_id>).")
@click.option("--json", "as_json", is_flag=True, help="Emit the run record as JSON on stdout.")
@click.option("--checkpoint-on-pass", "checkpoint_on_pass", is_flag=True,
              help="Capture an automatic save checkpoint into the museum when the "
                   "run passes (verdict pass or waived). Capture failure is warned "
                   "about and never changes the run's exit code.")
def run(scenario_file: Path, contract_files: tuple, project: Path, keep_workdir: bool,
        make_bundle: bool, do_minimise: bool, output: Path | None, as_json: bool,
        checkpoint_on_pass: bool) -> None:
    """Run a compatibility scenario against baseline and candidate versions."""
    services = _load_services(project)
    try:
        scenario_data = _read_json_file(scenario_file)
        scenario = Scenario.model_validate(scenario_data)
    except Exception as exc:
        _fail(f"invalid scenario {scenario_file}: {exc}")
        raise

    # Resolve contracts: explicit files, else scenario references.
    contracts = []
    contract_data = []
    try:
        if contract_files:
            for path in contract_files:
                data = _read_json_file(path)
                contracts.append(load_contract_file(data))
                contract_data.append(data)
        else:
            for ref in scenario.contracts:
                path = resolve_contract_ref(project / "contracts", ref)
                if not path.is_file():
                    _fail(f"contract not found: {ref}")
                data = _read_json_file(path)
                contracts.append(load_contract_file(data))
                contract_data.append(data)
    except ContinuityLabError as exc:
        _fail(str(exc))
        raise

    run_id = services.new_run_id()
    try:
        record = services.orchestrator.run_scenario(
            scenario, contracts, run_id=run_id, keep_workdir=keep_workdir
        )
    except SessionError as exc:
        _fail(str(exc), 3)
        raise
    except AdapterError as exc:
        _fail(str(exc), 3)
        raise

    # Optional ddmin minimisation of the failing sequence (fresh-run validated).
    if do_minimise and record.verdict == "regression" and scenario.actions:
        from ..minimisation import DdminMinimiser

        minimiser = DdminMinimiser(
            services.orchestrator, contracts, run_id_prefix=f"{run_id}-min"
        )
        mresult = minimiser.minimise(scenario, scenario.actions)
        record.reproducibility["minimisation"] = mresult.to_dict()
        services.orchestrator._persist(record)  # re-persist with minimisation data

    # Explicit automatic checkpoint on a passing run (capability 4).
    if checkpoint_on_pass and record.verdict in ("pass", "waived"):
        from ..checkpoints import CheckpointService

        try:
            outcome = CheckpointService(services).capture(
                version_id=record.candidate_version_id,
                fixture_id=record.fixture_id,
                trigger="run-pass",
                run_id=record.run_id,
            )
            if not as_json:
                click.echo(f"checkpoint captured: {outcome['fixture_id']}")
            if outcome.get("retention_warning"):
                click.secho(f"warning: {outcome['retention_warning']}",
                            fg="yellow", err=True)
        except ContinuityLabError as exc:
            click.secho(f"warning: checkpoint capture failed: {exc}",
                        fg="yellow", err=True)

    # Reports.
    report_dir = Path(output) if output else services.project.data_dir / "exports" / run_id
    paths = write_reports(record, report_dir, project_name=services.project.config.name)
    bundle_path = None
    if make_bundle:
        fixture_record = services.fixtures.get(scenario.fixture_id)
        fixture_metadata = None
        if fixture_record:
            fixture_metadata = {
                "fixture_id": fixture_record["fixture_id"],
                "sha256": fixture_record["sha256"],
                "game_version_id": fixture_record["game_version_id"],
                "schema_version": fixture_record["schema_version"],
                "tags": fixture_record["tags"],
            }
        bundle_path = export_bundle(
            record,
            output_path=report_dir / f"{run_id}.bundle.zip",
            scenario_data=scenario_data,
            contract_data=contract_data,
            fixture_metadata=fixture_metadata,
            report_paths=paths,
            project_name=services.project.config.name,
        )

    if as_json:
        click.echo(json.dumps(record.model_dump(mode="json"), default=str))
    else:
        _print_run_summary(record, paths, bundle_path)

    exit_code = VERDICT_EXIT.get(record.verdict, 3)
    services.close()
    sys.exit(exit_code)


def _print_run_summary(record, paths, bundle_path) -> None:
    colors = {"pass": "green", "waived": "yellow", "regression": "red",
              "inconclusive": "white", "error": "red", "cancelled": "white"}
    click.secho(f"\nverdict: {record.verdict.upper()} — {record.summary}",
                fg=colors.get(record.verdict, "white"), bold=True)
    if record.first_divergence:
        d = record.first_divergence
        click.echo(f"first divergence: step {d['step_index']} ({d['action_id']}) — {d['reason']}: {d.get('detail', '')}")
    minimisation = record.reproducibility.get("minimisation")
    if minimisation:
        ids = " → ".join(a["action_id"] for a in minimisation.get("minimised_sequence", []))
        click.echo(f"minimised reproduction: {ids}")
        click.echo(f"  ({minimisation.get('label', '')}; reproduced="
                   f"{'yes' if minimisation.get('reproduced') else 'no'}, "
                   f"runs={minimisation.get('runs_performed', '?')})")
    click.echo(f"run id: {record.run_id}")
    click.echo(f"reports: {paths['markdown']}")
    click.echo(f"         {paths['html']}")
    click.echo(f"         {paths['json']}")
    if bundle_path:
        click.echo(f"bundle:  {bundle_path}")


# ---------------------------------------------------------------------------
# demo
# ---------------------------------------------------------------------------


@cli.command()
@click.option("--dir", "target", type=click.Path(path_type=Path), default=Path("demo-project"),
              help="Directory to scaffold the demo project in.")
@click.option("--force", is_flag=True, help="Re-scaffold if the directory is not empty.")
@click.option("--keep-workdir", is_flag=True, help="Keep per-run session workdirs.")
def demo(target: Path, force: bool, keep_workdir: bool) -> None:
    """Scaffold and run a self-contained compatibility demo (mock adapter).

    Registers a baseline and a candidate version (the candidate carries a
    deliberate regression), imports a save fixture, declares an abilities
    contract, runs the scenario, minimises the failure and exits with the
    verdict's stable exit code (regression -> 1). No Godot or network needed.
    """
    if target.exists() and any(target.iterdir()):
        if not force:
            _fail(f"{target} is not empty; pass --force to re-scaffold", 2)
            raise
        shutil.rmtree(target)
    target.mkdir(parents=True, exist_ok=True)

    project = Project.init(target, project_id="continuitylab-demo",
                           name="ContinuityLab Demo")
    project.ensure_dirs()
    services = ProjectServices(project)

    services.add_version(VersionRef(
        version_id="demo-1.0", game_id="demo-game", label="v1.0 baseline",
        adapter="mock", launch=LaunchSpec(command=["true"]),
        metadata={"mock_regressions": "false"}))
    services.add_version(VersionRef(
        version_id="demo-1.1", game_id="demo-game", label="v1.1 candidate (regression)",
        adapter="mock", launch=LaunchSpec(command=["true"]),
        metadata={"mock_regressions": "true"}))

    save = target / "demo-save.bin"
    save.write_bytes(b"CONTINUITYLAB-DEMO-SAVE-v1")
    services.fixtures.import_fixture(
        save, fixture_id="demo-save-001", game_version_id="demo-1.0",
        schema_version="1", description="demo save", tags=["demo"])

    contract = {
        "schema": "cl-contract/1",
        "contract_id": "abilities",
        "title": "Abilities are never lost",
        "rules": [{
            "kind": "set_compare", "rule_id": "abilities-superset", "set_op": "superset",
            "baseline_path": "abilities.unlocked", "candidate_path": "abilities.unlocked",
        }],
        "waivers": [],
    }
    (project.contracts_dir / "abilities.json").write_text(json.dumps(contract, indent=2))

    scenario = {
        "schema": "cl-scenario/1",
        "scenario_id": "demo-quest",
        "title": "Demo quest continuation",
        "fixture_id": "demo-save-001",
        "baseline_version_id": "demo-1.0",
        "candidate_version_id": "demo-1.1",
        "actions": [
            {"action_id": "collect_scrap"}, {"action_id": "collect_scrap"},
            {"action_id": "craft_coil", "params": {"amount": 1}},
            {"action_id": "restore_power"},
        ],
        "contracts": ["abilities.json"],
        "check_save_reload": True,
    }
    (project.scenarios_dir / "demo-quest.json").write_text(json.dumps(scenario, indent=2))

    click.secho("ContinuityLab demo: baseline demo-1.0 vs candidate demo-1.1", bold=True)
    scenario_model = Scenario.model_validate(scenario)
    contracts = [load_contract_file(contract)]
    run_id = services.new_run_id()
    try:
        record = services.orchestrator.run_scenario(
            scenario_model, contracts, run_id=run_id, keep_workdir=keep_workdir)
    except (SessionError, AdapterError, ContinuityLabError) as exc:
        _fail(str(exc), 3)
        raise

    if record.verdict == "regression" and scenario_model.actions:
        from ..minimisation import DdminMinimiser

        minimiser = DdminMinimiser(services.orchestrator, contracts,
                                   run_id_prefix=f"{run_id}-min")
        mresult = minimiser.minimise(scenario_model, scenario_model.actions)
        record.reproducibility["minimisation"] = mresult.to_dict()
        services.orchestrator._persist(record)

    paths = write_reports(record, services.project.data_dir / "exports" / run_id,
                          project_name=project.config.name)
    _print_run_summary(record, paths, None)
    click.secho(
        f"\nNext: inspect in the dashboard with `continuitylab serve --project {target}`",
        fg="green")
    services.close()
    sys.exit(VERDICT_EXIT.get(record.verdict, 3))


# ---------------------------------------------------------------------------
# gate
# ---------------------------------------------------------------------------


@cli.command()
@click.option("--project", type=click.Path(path_type=Path), default=Path("."))
@click.option("--json", "as_json", is_flag=True)
def gate(project: Path, as_json: bool) -> None:
    """Run the release compatibility gate and exit non-zero on failure.

    Exit codes: 0 = all requirements satisfied, 1 = gate failure,
    2 = configuration error, 3 = execution error, 4 = inconclusive.
    """
    services = _load_services(project)
    config = services.project.config
    if not config.gate.requirements:
        _fail("no gate requirements configured in continuitylab.json", 2)
        raise
    results = []
    gate_failed = False
    worst_exit = 0
    for requirement in config.gate.requirements:
        scenario_path = Path(requirement.scenario)
        if not scenario_path.is_absolute():
            scenario_path = services.project.scenarios_dir / f"{requirement.scenario}.json"
        if not scenario_path.is_file():
            _fail(f"gate requirement {requirement.requirement_id}: scenario not found: "
                  f"{requirement.scenario}", 2)
        try:
            scenario_data = _read_json_file(scenario_path)
            scenario = Scenario.model_validate(scenario_data)
            contracts = []
            for ref in scenario.contracts:
                cpath = resolve_contract_ref(services.project.contracts_dir, ref)
                contracts.append(load_contract_file(_read_json_file(cpath)))
            record = services.orchestrator.run_scenario(
                scenario, contracts, run_id=services.new_run_id()
            )
        except CancelledError:
            raise  # cooperative cancellation propagates (no CLI cancel source today)
        except (SessionError, AdapterError, ContinuityLabError) as exc:
            results.append({"requirement": requirement.requirement_id, "verdict": "error",
                            "error": str(exc)})
            gate_failed = True
            worst_exit = max(worst_exit, 3)
            continue
        # require_no_regressions=True blocks any regression regardless of
        # allowed_verdicts; False defers entirely to allowed_verdicts.
        satisfied = requirement.is_satisfied(record.verdict)
        if not satisfied:
            gate_failed = True
            worst_exit = max(worst_exit, VERDICT_EXIT.get(record.verdict, 3))
        entry = {
            "requirement": requirement.requirement_id,
            "description": requirement.description,
            "scenario": scenario.scenario_id,
            "verdict": record.verdict,
            "satisfied": satisfied,
            "run_id": record.run_id,
            "summary": record.summary,
        }
        # Config-driven automatic checkpoint on gate-passing runs (capability 4).
        # Capture failure is warned about prominently but never flips the gate:
        # the gate verdict is about compatibility, not checkpoints.
        ckpt_config = services.project.config.checkpoints
        if ckpt_config.enabled and ckpt_config.on_pass and satisfied \
                and record.verdict in ("pass", "waived"):
            from ..checkpoints import CheckpointService

            try:
                outcome = CheckpointService(services).capture(
                    version_id=record.candidate_version_id,
                    fixture_id=record.fixture_id,
                    trigger=f"gate:{requirement.requirement_id}",
                    run_id=record.run_id,
                )
                entry["checkpoint"] = {"status": "captured",
                                       "fixture_id": outcome["fixture_id"]}
                if outcome.get("retention_warning"):
                    click.secho(f"warning: {outcome['retention_warning']}",
                                fg="yellow", err=True)
            except ContinuityLabError as exc:
                entry["checkpoint"] = {"status": "failed", "error": str(exc)}
                click.secho(f"warning: checkpoint capture failed: {exc}",
                            fg="yellow", err=True)
        results.append(entry)
    if as_json:
        click.echo(json.dumps({"gate_passed": not gate_failed, "results": results}, indent=2))
    else:
        for r in results:
            status = click.style("PASS", fg="green") if r.get("satisfied") else click.style("FAIL", fg="red")
            click.echo(f"[{status}] {r['requirement']}: {r.get('verdict', '?')} — {r.get('summary', r.get('error', ''))}")
        if gate_failed:
            click.secho("gate FAILED", fg="red", bold=True)
        else:
            click.secho("gate PASSED", fg="green", bold=True)
    services.close()
    sys.exit(1 if gate_failed else worst_exit if worst_exit else 0)


# ---------------------------------------------------------------------------
# explore
# ---------------------------------------------------------------------------


@cli.command()
@click.option("--scenario", "scenario_file", required=True,
              type=click.Path(exists=True, path_type=Path), help="Scenario JSON file.")
@click.option("--contract", "contract_files", multiple=True,
              type=click.Path(exists=True, path_type=Path),
              help="Contract file (repeatable). Defaults to the scenario's contract references.")
@click.option("--project", type=click.Path(path_type=Path), default=Path("."))
@click.option("--keep-workdir", is_flag=True, help="Retain the session working directory.")
@click.option("--json", "as_json", is_flag=True, help="Emit the exploration result as JSON.")
def explore(scenario_file: Path, contract_files: tuple, project: Path, keep_workdir: bool,
            as_json: bool) -> None:
    """Run bounded exploration over a scenario's action space.

    Exit codes: 0 = complete with no regressions, 1 = regressions found,
    2 = usage/validation error, 3 = execution error, 4 = inconclusive
    (a limit, timeout or non-reproducibility stopped exploration short of
    completion — absence of findings is NOT proof of absence of regressions).
    """
    from ..exploration import BoundedExplorer

    services = _load_services(project)
    try:
        scenario = Scenario.model_validate(_read_json_file(scenario_file))
    except Exception as exc:
        _fail(f"invalid scenario {scenario_file}: {exc}")
        raise

    contracts = []
    try:
        if contract_files:
            for path in contract_files:
                contracts.append(load_contract_file(_read_json_file(path)))
        else:
            for ref in scenario.contracts:
                path = resolve_contract_ref(project / "contracts", ref)
                if not path.is_file():
                    _fail(f"contract not found: {ref}")
                contracts.append(load_contract_file(_read_json_file(path)))
    except ContinuityLabError as exc:
        _fail(str(exc))
        raise

    explorer = BoundedExplorer(services.orchestrator)
    result = explorer.explore(
        scenario, contracts, run_id=services.new_run_id(), keep_workdir=keep_workdir
    )

    if as_json:
        click.echo(json.dumps(result.to_dict(), indent=2))
    else:
        _print_exploration_summary(result)

    if result.outcome == "failed":
        code = 3
    elif result.has_regressions:
        code = 1
    elif not result.is_conclusive:
        code = 4
    else:
        code = 0
    services.close()
    sys.exit(code)


def _print_exploration_summary(result) -> None:
    colors = {"complete": "green", "partial_limit": "yellow", "partial_timeout": "yellow",
              "failed": "red", "non_reproducible": "red"}
    click.secho(f"\nexploration: {result.outcome}", fg=colors.get(result.outcome, "white"), bold=True)
    click.echo(f"states explored: {result.states_explored} (max depth {result.max_depth_reached})")
    click.echo(f"duration: {result.duration_seconds:.2f}s, seed: {result.seed}")
    if result.error:
        click.echo(f"note: {result.error}")
    if result.violations:
        click.secho(f"violations: {len(result.violations)}", fg="red")
        for v in result.violations[:10]:
            seq = " → ".join(a["action_id"] for a in v.sequence)
            click.echo(f"  [{v.contract_id}/{v.rule_id}] after: {seq}")
    if result.execution_divergences:
        click.secho(f"execution divergences: {len(result.execution_divergences)}", fg="yellow")
    if not result.is_conclusive:
        click.secho(
            "WARNING: exploration did not complete; absence of findings is not "
            "proof of absence of regressions.", fg="yellow")


# ---------------------------------------------------------------------------
# determinism (capability 9)
# ---------------------------------------------------------------------------


@cli.command()
@click.option("--project", type=click.Path(path_type=Path), default=Path("."))
@click.option("--version", "version_id", required=True, help="Version to probe.")
@click.option("--fixture", "fixture_id", required=True, help="Save fixture to replay.")
@click.option("--repeats", default=3, type=click.IntRange(2, 10), show_default=True,
              help="Number of repeat observations (>= 2).")
@click.option("--scenario", "scenario_file", default=None,
              type=click.Path(exists=True, path_type=Path),
              help="Optional scenario JSON; its action sequence is replayed each repeat.")
@click.option("--json", "as_json", is_flag=True, help="Emit the result as JSON.")
def determinism(version_id: str, fixture_id: str, repeats: int, scenario_file: Path | None,
                project: Path, as_json: bool) -> None:
    """Check whether one build's observations are reproducible (determinism substrate).

    Replays the fixture (+ optional scenario actions) ``repeats`` times against
    a single build and compares canonicalised observations per path. Honest
    diagnostics: unstable paths carry per-repeat value hashes.

    Exit codes: 0 = deterministic, 1 = unstable substrate, 2 = usage error,
    3 = execution error. A deterministic result establishes reproducibility
    under the observed conditions — it is not a proof of determinism.
    """
    from ..determinism import check_determinism

    services = _load_services(project)
    if services.project.get_version(version_id) is None:
        _fail(f"unknown version: {version_id}")
        raise
    if services.fixtures.get(fixture_id) is None:
        _fail(f"unknown fixture: {fixture_id}")
        raise
    scenario = None
    if scenario_file:
        try:
            scenario = Scenario.model_validate(_read_json_file(scenario_file))
        except Exception as exc:
            _fail(f"invalid scenario {scenario_file}: {exc}")
            raise
    try:
        result = check_determinism(
            services.orchestrator, version_id=version_id, fixture_id=fixture_id,
            scenario=scenario, repeats=repeats,
        )
    except (SessionError, AdapterError, ContinuityLabError) as exc:
        _fail(str(exc), 3)
        raise
    if as_json:
        click.echo(json.dumps(result.to_dict(), indent=2))
    else:
        verdict_color = {"deterministic": "green", "unstable": "red"}.get(result.verdict, "white")
        click.secho(f"\ndeterminism: {result.verdict} ({result.repeats} repeats of "
                    f"{version_id} on {fixture_id})", fg=verdict_color, bold=True)
        if result.unstable_paths:
            click.secho(f"unstable observation paths: {len(result.unstable_paths)}"
                        + (" (report truncated)" if result.truncated else ""), fg="red")
            for entry in result.unstable_paths[:20]:
                hashes = ", ".join((h or "∅")[:12] + "…" for h in entry["hashes"])
                click.echo(f"  {entry['path']}: {hashes}")
        if result.error:
            click.echo(f"note: {result.error}")
    services.close()
    if result.verdict == "deterministic":
        sys.exit(0)
    if result.verdict == "unstable":
        sys.exit(1)
    sys.exit(3)


# ---------------------------------------------------------------------------
# matrix (capability 7)
# ---------------------------------------------------------------------------


@cli.command()
@click.option("--project", type=click.Path(path_type=Path), default=Path("."))
@click.option("--scenario", "scenario_file", required=True,
              type=click.Path(exists=True, path_type=Path), help="Scenario JSON file.")
@click.option("--baseline", required=True, help="Baseline version id.")
@click.option("--candidate", required=True, help="Candidate version id.")
@click.option("--fixtures", default=None,
              help="Comma-separated fixture ids to run through the scenario.")
@click.option("--all-fixtures", is_flag=True,
              help="Run every fixture in the museum through the scenario.")
@click.option("--repeats", default=3, type=click.IntRange(2, 10), show_default=True,
              help="Substrate determinism repeats per version (capability 9).")
@click.option("--no-substrate-check", is_flag=True,
              help="Skip the determinism substrate gate (verdicts then carry "
                   "reduced confidence; not recommended).")
@click.option("--json", "as_json", is_flag=True, help="Emit the matrix record as JSON.")
def matrix(scenario_file: Path, baseline: str, candidate: str, fixtures: str | None,
           all_fixtures: bool, repeats: int, no_substrate_check: bool, project: Path,
           as_json: bool) -> None:
    """Run a compatibility matrix: scenario × fixture set × version pair.

    Each cell runs through the existing run orchestration with bounded local
    concurrency. The determinism substrate is checked on both versions first:
    an unstable substrate refuses pass/fail (every cell inconclusive).
    Partial failures are never aggregated away — per-cell errors count as
    inconclusive and are preserved in the record.

    Aggregate exit codes: 0 = all pass/waived, 1 = any regression (takes
    precedence), 4 = any inconclusive cell or non-deterministic substrate,
    2 = usage error, 3 = execution error.
    """
    from ..matrix import MatrixRunner, MatrixRunStore, new_matrix_id

    services = _load_services(project)
    try:
        scenario = Scenario.model_validate(_read_json_file(scenario_file))
    except Exception as exc:
        _fail(f"invalid scenario {scenario_file}: {exc}")
        raise
    if services.project.get_version(baseline) is None:
        _fail(f"unknown baseline version: {baseline}")
        raise
    if services.project.get_version(candidate) is None:
        _fail(f"unknown candidate version: {candidate}")
        raise
    if all_fixtures and fixtures:
        _fail("pass either --fixtures or --all-fixtures, not both")
        raise
    if fixtures:
        fixture_ids = [f.strip() for f in fixtures.split(",") if f.strip()]
    elif all_fixtures:
        fixture_ids = [f["fixture_id"] for f in services.fixtures.list()]
    else:
        _fail("pass --fixtures F1,F2,... or --all-fixtures")
        raise
    if not fixture_ids:
        _fail("no fixtures selected")
        raise
    for fid in fixture_ids:
        if services.fixtures.get(fid) is None:
            _fail(f"unknown fixture: {fid}")
            raise
    contracts = []
    try:
        for ref in scenario.contracts:
            path = resolve_contract_ref(project / "contracts", ref)
            if not path.is_file():
                _fail(f"contract not found: {ref}")
            contracts.append(load_contract_file(_read_json_file(path)))
    except ContinuityLabError as exc:
        _fail(str(exc))
        raise

    store = MatrixRunStore(services.project.matrix_dir)
    runner = MatrixRunner(services.orchestrator, concurrency=2, substrate_repeats=repeats)
    matrix_id = new_matrix_id()
    try:
        record = runner.run(
            scenario=scenario, contracts=contracts, fixture_ids=fixture_ids,
            baseline_version_id=baseline, candidate_version_id=candidate,
            matrix_id=matrix_id, store=store,
            check_substrate=not no_substrate_check,
        )
    except CancelledError:
        _fail("matrix cancelled", 3)
        raise
    except SessionError as exc:
        _fail(str(exc), 3)
        raise
    except (AdapterError, ContinuityLabError) as exc:
        _fail(str(exc), 3)
        raise

    if as_json:
        click.echo(json.dumps(record, indent=2))
    else:
        summary = record["summary"]
        substrate = record.get("deterministic_substrate")
        click.secho(f"\nmatrix {matrix_id}: {record['status']}", bold=True)
        click.echo(f"scenario: {scenario.scenario_id} | {baseline} → {candidate}")
        click.echo(f"substrate deterministic: {substrate}")
        click.echo(f"cells: {len(record['cells'])} | passed: {summary['passed']} | "
                   f"waived: {summary['waived']} | regressed: {summary['regressed']} | "
                   f"inconclusive: {summary['inconclusive']}")
        for cell in record["cells"]:
            color = {"pass": "green", "waived": "yellow",
                     "regression": "red"}.get(cell["verdict"], "white")
            line = f"  {cell['fixture_id']}: {cell['verdict']}"
            if cell.get("regression_paths"):
                line += f" (paths: {', '.join(cell['regression_paths'][:5])})"
            if cell.get("error"):
                line += f" — {cell['error']}"
            if cell.get("reason"):
                line += f" — {cell['reason']}"
            click.secho(line, fg=color)
        if record.get("errors"):
            click.secho(f"cell errors preserved: {len(record['errors'])}", fg="yellow")

    services.close()
    summary = record["summary"]
    if summary["regressed"] > 0:
        sys.exit(1)
    if record.get("deterministic_substrate") is False or summary["inconclusive"] > 0:
        sys.exit(4)
    sys.exit(0)


# ---------------------------------------------------------------------------
# checkpoint (capability 4)
# ---------------------------------------------------------------------------


@cli.command()
@click.option("--project", type=click.Path(path_type=Path), default=Path("."))
@click.option("--version", "version_id", required=True, help="Version to capture from.")
@click.option("--fixture", "fixture_id", required=True, help="Source save fixture.")
@click.option("--trigger", default="manual", help="Provenance trigger label.")
@click.option("--actions", default=None,
              help="Comma-separated save action ids (default: checkpoints.actions "
                   "from continuitylab.json).")
@click.option("--json", "as_json", is_flag=True, help="Emit the capture outcome as JSON.")
def checkpoint(version_id: str, fixture_id: str, trigger: str, actions: str | None,
               project: Path, as_json: bool) -> None:
    """Capture a save snapshot from a version into the Save Museum.

    The captured fixture is content-addressed (re-capturing identical content
    under the same version is idempotent) and carries honest provenance:
    trigger, source version, source fixture, run id, capture time and actions.
    Fixtures are evidence: nothing is ever deleted automatically.

    Exit codes: 0 = captured, 2 = usage error, 3 = execution error.
    """
    from ..checkpoints import CheckpointService

    services = _load_services(project)
    if services.project.get_version(version_id) is None:
        _fail(f"unknown version: {version_id}")
        raise
    if services.fixtures.get(fixture_id) is None:
        _fail(f"unknown fixture: {fixture_id}")
        raise
    action_list = None
    if actions:
        action_list = [a.strip() for a in actions.split(",") if a.strip()]
    try:
        outcome = CheckpointService(services).capture(
            version_id=version_id, fixture_id=fixture_id, trigger=trigger,
            actions=action_list,
        )
    except CheckpointError as exc:
        _fail(str(exc), 3)
        raise
    except (SessionError, AdapterError, ContinuityLabError) as exc:
        _fail(str(exc), 3)
        raise
    if as_json:
        click.echo(json.dumps({k: v for k, v in outcome.items() if k != "record"},
                              indent=2, default=str))
    else:
        click.secho(f"checkpoint captured: {outcome['fixture_id']} "
                    f"(sha256 {outcome['sha256'][:12]}…)", fg="green")
        if outcome.get("retention_warning"):
            click.secho(f"warning: {outcome['retention_warning']}", fg="yellow")
    services.close()
    sys.exit(0)


# ---------------------------------------------------------------------------
# serve
# ---------------------------------------------------------------------------


@cli.command()
@click.option("--project", type=click.Path(path_type=Path), default=Path("."),
              help="Project directory containing continuitylab.json.")
@click.option("--host", default="127.0.0.1", show_default=True,
              help="Bind address. Keep 127.0.0.1 for local-first use (see SECURITY.md).")
@click.option("--port", type=int, default=8765, show_default=True)
def serve(project: Path, host: str, port: int) -> None:
    """Serve the local API and dashboard."""
    import uvicorn

    from ..api import create_app
    from ..api.app import DEFAULT_ALLOWED_HOSTS

    allowed = list(DEFAULT_ALLOWED_HOSTS)
    if host not in ("127.0.0.1", "localhost", "::1", "[::1]", "0.0.0.0"):
        # Operator explicitly bound a non-loopback address: allow its Host
        # header so legitimate access keeps working (see SECURITY.md §2.3).
        allowed.append(host)
    try:
        app = create_app(project, allowed_hosts=allowed)
    except ConfigError as exc:
        _fail(str(exc))
        raise
    click.echo(f"ContinuityLab API on http://{host}:{port} (project: {project})")
    uvicorn.run(app, host=host, port=port, log_level="info")


# ---------------------------------------------------------------------------
# report / bundle
# ---------------------------------------------------------------------------


@cli.command()
@click.argument("run_id")
@click.option("--format", "fmt", type=click.Choice(["md", "json", "html", "all"]), default="all")
@click.option("--output", type=click.Path(path_type=Path), default=None)
@click.option("--project", type=click.Path(path_type=Path), default=Path("."))
@click.option("--html", "html_out", type=click.Path(path_type=Path), default=None,
              help="Also write a fully self-contained single-file HTML report to this "
                   "exact path (embedded CSS/JS, waiver records joined; no external "
                   "fetches — renders offline and from file://).")
def report(run_id: str, fmt: str, output: Path | None, project: Path,
           html_out: Path | None) -> None:
    """Regenerate reports for a stored run."""
    services = _load_services(project)
    stored = services.db.get_run(run_id)
    if stored is None:
        _fail(f"unknown run: {run_id}")
    from ..core.models import RunRecord

    record = RunRecord.model_validate(stored["record"])
    waiver_index = _waiver_index(services)
    out_dir = Path(output) if output else services.project.data_dir / "exports" / run_id
    paths = write_reports(record, out_dir, project_name=services.project.config.name,
                          waiver_records=waiver_index)
    for kind, path in paths.items():
        click.echo(f"{kind}: {path}")
    if html_out:
        html_out.parent.mkdir(parents=True, exist_ok=True)
        html_out.write_text(
            generate_html(record, project_name=services.project.config.name,
                          waiver_records=waiver_index),
            encoding="utf-8",
        )
        click.echo(f"html: {html_out}")
    services.close()


@cli.group()
def bundle() -> None:
    """Reproduction bundle export and inspection."""


@bundle.command("export")
@click.argument("run_id")
@click.option("--output", type=click.Path(path_type=Path), default=None,
              help="Bundle file path (default: <project>/data/exports/<run_id>.bundle.zip).")
@click.option("--project", type=click.Path(path_type=Path), default=Path("."))
def bundle_export(run_id: str, output: Path | None, project: Path) -> None:
    """Export a reproduction bundle for a stored run."""
    services = _load_services(project)
    stored = services.db.get_run(run_id)
    if stored is None:
        _fail(f"unknown run: {run_id}")
    from ..core.models import RunRecord

    record = RunRecord.model_validate(stored["record"])
    # Locate scenario + contract sources.
    scenario_path = services.project.scenarios_dir / f"{stored['scenario_id']}.json"
    scenario_data = _read_json_file(scenario_path) if scenario_path.is_file() else None
    contract_data = []
    for result in stored["record"].get("contract_results", []):
        cid = result.get("contract_id")
        if not cid:
            continue
        for candidate in services.project.contracts_dir.rglob("*.json"):
            try:
                data = _read_json_file(candidate)
                if data.get("contract_id") == cid:
                    contract_data.append(data)
                    break
            except ContinuityLabError:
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
    out = Path(output) if output else services.project.data_dir / "exports" / f"{run_id}.bundle.zip"
    report_paths = write_reports(record, out.parent / run_id, project_name=services.project.config.name)
    path = export_bundle(
        record,
        output_path=out,
        scenario_data=scenario_data,
        contract_data=contract_data,
        fixture_metadata=fixture_metadata,
        report_paths=report_paths,
        project_name=services.project.config.name,
    )
    click.secho(f"bundle written: {path}", fg="green")
    services.close()


@bundle.command("inspect")
@click.argument("file", type=click.Path(exists=True, path_type=Path))
def bundle_inspect(file: Path) -> None:
    """Inspect a bundle manifest (safe: metadata only, nothing executed)."""
    try:
        manifest = inspect_bundle(file)
    except ValidationError as exc:
        _fail(str(exc))
        raise
    click.echo(json.dumps(manifest, indent=2))


if __name__ == "__main__":
    cli()