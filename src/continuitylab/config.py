"""Project configuration and paths.

A ContinuityLab project directory contains ``continuitylab.json`` (trusted
project state written by the project owner), a data directory (SQLite metadata,
museum, runs, sessions) and project files (scenarios, contracts).

No machine-specific absolute paths are stored: all paths in configuration are
relative to the project directory or use documented placeholders.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Literal

from pydantic import Field

from .core.errors import ConfigError
from .core.models import StrictModel, VersionRef, utc_now_iso

SCHEMA_PROJECT = "cl-project/1"
CONFIG_FILENAME = "continuitylab.json"


class ToolConfig(StrictModel):
    """Optional tool locations. Placeholders may be used in launch commands."""

    godot_bin: str | None = None
    """Path to the Godot 4 binary; defaults to $CONTINUITYLAB_GODOT_BIN or 'godot'."""


class GateRequirement(StrictModel):
    """One requirement of the release compatibility gate."""

    requirement_id: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
    description: str = ""
    scenario: str
    """Scenario id (from the project's scenarios directory) or scenario file path."""
    require_no_regressions: bool = True
    """When True (default), a ``regression`` verdict blocks the requirement
    regardless of ``allowed_verdicts``. When False, the gate defers entirely to
    ``allowed_verdicts`` — which may then list ``"regression"`` to tolerate it
    (an explicit, documented choice; see docs/BEHAVIOUR_CONTRACTS.md §6)."""
    allowed_verdicts: list[Literal["pass", "waived", "regression", "inconclusive"]] = Field(
        default_factory=lambda: ["pass", "waived"]
    )
    """Verdicts that satisfy this requirement when ``require_no_regressions``
    does not block first. The default (``["pass", "waived"]``) preserves the
    historical gate semantics."""

    def is_satisfied(self, verdict: str) -> bool:
        """True when ``verdict`` satisfies this requirement.

        ``require_no_regressions=True`` blocks any ``regression`` verdict
        regardless of ``allowed_verdicts``; ``False`` defers entirely to
        ``allowed_verdicts``.
        """
        if self.require_no_regressions and verdict == "regression":
            return False
        return verdict in self.allowed_verdicts


class GateConfig(StrictModel):
    requirements: list[GateRequirement] = Field(default_factory=list)


class CheckpointsConfig(StrictModel):
    """Automatic save-checkpoint policy (capability 4, ADR 0011 §checkpoints).

    Captures save snapshots at configured milestones into the Save Museum via
    the existing safe-import path, with honest provenance metadata. Fixtures
    are content-addressed: re-capturing identical content under the same
    version is idempotent (the museum store deduplicates by hash).
    """

    enabled: bool = False
    """Master switch. When False, no automatic capture ever happens."""
    on_pass: bool = True
    """Capture after a run/gate requirement whose verdict is ``pass`` or
    ``waived`` (candidate version)."""
    actions: list[str] = Field(default_factory=lambda: ["save_game"])
    """Semantic action ids executed before capture (the adapter must return a
    ``save_path`` for the last successful action; see ADAPTER_PROTOCOL §3.7)."""
    tags: list[str] = Field(default_factory=lambda: ["auto-checkpoint"])
    """Tags applied to auto-captured fixtures."""
    fixture_prefix: str = Field(
        default="checkpoint", pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]{0,32}$"
    )
    """Fixture id prefix: ``<prefix>-<version_id>-<sha256[:12]>``."""
    max_fixtures: int | None = Field(default=None, ge=1)
    """Advisory cap: when the museum holds more auto-checkpoint fixtures than
    this, a warning is emitted. Fixtures are evidence and are never deleted
    automatically (museum immutability, ADR-0005)."""


class ProjectConfig(StrictModel):
    schema_: Literal[SCHEMA_PROJECT] = Field(alias="schema")
    project_id: str = Field(pattern=r"^[a-z0-9][a-z0-9._-]{0,63}$")
    name: str = ""
    data_dir: str = "data"
    tools: ToolConfig = Field(default_factory=ToolConfig)
    versions: list[VersionRef] = Field(default_factory=list)
    gate: GateConfig = Field(default_factory=GateConfig)
    checkpoints: CheckpointsConfig = Field(default_factory=CheckpointsConfig)

    model_config = {"extra": "forbid", "populate_by_name": True}


class Project:
    """Resolves a project directory into its configuration, database and stores."""

    def __init__(self, project_dir: Path) -> None:
        self.project_dir = Path(project_dir).resolve()
        self.config_path = self.project_dir / CONFIG_FILENAME
        if not self.config_path.is_file():
            raise ConfigError(
                f"no {CONFIG_FILENAME} in {self.project_dir}; run 'continuitylab init' first"
            )
        try:
            data = json.loads(self.config_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise ConfigError(f"invalid {CONFIG_FILENAME}: {exc}") from exc
        try:
            self.config = ProjectConfig.model_validate(data)
        except Exception as exc:
            raise ConfigError(f"invalid {CONFIG_FILENAME}: {exc}") from exc

        self.data_dir = self.project_dir / self.config.data_dir
        self.museum_dir = self.data_dir / "museum"
        self.runs_dir = self.data_dir / "runs"
        self.sessions_dir = self.data_dir / "sessions"
        self.scenarios_dir = self.project_dir / "scenarios"
        self.contracts_dir = self.project_dir / "contracts"
        self.exports_dir = self.data_dir / "exports"
        self.determinism_dir = self.data_dir / "determinism"
        self.matrix_dir = self.data_dir / "matrix"

    # -- construction ----------------------------------------------------------

    @classmethod
    def init(
        cls,
        project_dir: Path,
        *,
        project_id: str,
        name: str = "",
        force: bool = False,
    ) -> "Project":
        project_dir = Path(project_dir)
        config_path = project_dir / CONFIG_FILENAME
        if config_path.exists() and not force:
            raise ConfigError(
                f"{CONFIG_FILENAME} already exists in {project_dir} (use --force to re-init)"
            )
        project_dir.mkdir(parents=True, exist_ok=True)
        config = ProjectConfig(
            schema=SCHEMA_PROJECT,
            project_id=project_id,
            name=name or project_id,
        )
        config_path.write_text(
            json.dumps(config.model_dump(by_alias=True), indent=2) + "\n", encoding="utf-8"
        )
        for sub in ("scenarios", "contracts"):
            (project_dir / sub).mkdir(parents=True, exist_ok=True)
        return cls(project_dir)

    # -- accessors ---------------------------------------------------------------

    def save_config(self) -> None:
        self.config_path.write_text(
            json.dumps(self.config.model_dump(by_alias=True), indent=2) + "\n",
            encoding="utf-8",
        )

    def get_version(self, version_id: str) -> VersionRef | None:
        for v in self.config.versions:
            if v.version_id == version_id:
                return v
        return None

    def add_version(self, version: VersionRef) -> None:
        if self.get_version(version.version_id) is not None:
            raise ConfigError(f"version {version.version_id!r} already registered")
        self.config.versions.append(version)
        self.save_config()

    def remove_version(self, version_id: str) -> bool:
        before = len(self.config.versions)
        self.config.versions = [v for v in self.config.versions if v.version_id != version_id]
        if len(self.config.versions) == before:
            return False
        self.save_config()
        return True

    def resolve_command(self, command: list[str], *, session_dir: Path) -> list[str]:
        """Substitute placeholders in a launch command.

        Supported: ``{project_dir}``, ``{data_dir}``, ``{session_dir}``,
        ``{godot_bin}``. Relative command elements resolve against the project
        directory.
        """
        godot_bin = self.config.tools.godot_bin
        if godot_bin is None:
            import os

            godot_bin = os.environ.get("CONTINUITYLAB_GODOT_BIN", "godot")
        replacements = {
            "{project_dir}": str(self.project_dir),
            "{data_dir}": str(self.data_dir),
            "{session_dir}": str(session_dir),
            "{godot_bin}": str(godot_bin),
        }
        resolved = []
        for element in command:
            for key, value in replacements.items():
                element = element.replace(key, value)
            resolved.append(element)
        # first element: resolve relative to project dir if not absolute/PATH
        if resolved and not Path(resolved[0]).is_absolute() and not _on_path(resolved[0]):
            resolved[0] = str(self.project_dir / resolved[0])
        return resolved

    def ensure_dirs(self) -> None:
        for d in (self.data_dir, self.museum_dir, self.runs_dir, self.sessions_dir,
                  self.scenarios_dir, self.contracts_dir, self.exports_dir,
                  self.determinism_dir, self.matrix_dir):
            d.mkdir(parents=True, exist_ok=True)


def _on_path(name: str) -> bool:
    import os
    import shutil

    return shutil.which(name) is not None


def load_project(project_dir: Path) -> Project:
    return Project(project_dir)


def new_run_id() -> str:
    import uuid

    return f"run-{uuid.uuid4().hex[:12]}"


def new_session_id() -> str:
    import uuid

    return f"sess-{uuid.uuid4().hex[:12]}"