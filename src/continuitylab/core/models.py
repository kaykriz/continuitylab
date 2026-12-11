"""Core data models for ContinuityLab.

All models are strict pydantic v2 models. Unknown fields are rejected at every
trust boundary (files, adapter messages, API input) via ``model_config``.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .canonical import canonical_json, state_hash

SCHEMA_OBSERVATION = "cl-observation/1"
SCHEMA_PROFILE = "cl-game-profile/1"
SCHEMA_SCENARIO = "cl-scenario/1"


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=False)


# ---------------------------------------------------------------------------
# Observations
# ---------------------------------------------------------------------------


class Observation(StrictModel):
    """A canonical gameplay observation snapshot emitted by a game adapter."""

    schema_: Literal[SCHEMA_OBSERVATION] = Field(alias="schema")
    observations: dict[str, Any]
    state_hash: str | None = None  # filled by engine canonicalisation if absent
    captured_at: str | None = None
    step_index: int | None = None
    action_id: str | None = None

    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    @model_validator(mode="after")
    def _fill_hash(self) -> "Observation":
        if not self.state_hash:
            self.state_hash = state_hash(self.observations)
        return self


# ---------------------------------------------------------------------------
# Game profile (declared by adapters; data, never code)
# ---------------------------------------------------------------------------


class QueryDef(StrictModel):
    """Declarative semantic query used by behavioural contracts.

    ``kind == "path"``: resolve ``path`` (dotted, ``*`` wildcards allowed,
    ``{param}`` placeholders substituted from rule inputs).
    ``kind == "membership"``: test whether ``value`` (from ``{param}``) is an
    element of the list at ``path``.
    """

    name: str
    kind: Literal["path", "membership"]
    path: str
    description: str = ""


class SetPathDef(StrictModel):
    """A dotted path pattern whose list values are unordered sets."""

    pattern: str
    description: str = ""


class ActionParamDef(StrictModel):
    name: str
    type: Literal["string", "integer", "number", "boolean"]
    required: bool = True
    description: str = ""


class ActionDef(StrictModel):
    """A semantic action declared by the game's action catalog."""

    action_id: str
    description: str = ""
    params: list[ActionParamDef] = Field(default_factory=list)
    category: str = ""


class GameProfile(StrictModel):
    """Profile declared by a game adapter at ``hello`` time."""

    schema_: Literal[SCHEMA_PROFILE] = Field(alias="schema")
    game_id: str
    observation_schema: str = "outpost-observations/1"
    queries: list[QueryDef] = Field(default_factory=list)
    set_paths: list[SetPathDef] = Field(default_factory=list)
    actions: list[ActionDef] = Field(default_factory=list)

    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    def set_path_patterns(self) -> tuple[str, ...]:
        return tuple(sp.pattern for sp in self.set_paths)

    def query(self, name: str) -> QueryDef | None:
        for q in self.queries:
            if q.name == name:
                return q
        return None


# ---------------------------------------------------------------------------
# Versions and launch configuration
# ---------------------------------------------------------------------------


class LaunchSpec(StrictModel):
    """How to start a game process. Command elements are resolved by the
    engine: ``{project_dir}``, ``{data_dir}``, ``{session_dir}`` placeholders
    are substituted; relative paths resolve against the project directory.
    The command itself comes only from trusted project configuration."""

    command: list[str] = Field(min_length=1)
    env: dict[str, str] = Field(default_factory=dict)
    startup_timeout_seconds: float = Field(default=60.0, gt=0)
    request_timeout_seconds: float = Field(default=30.0, gt=0)
    shutdown_timeout_seconds: float = Field(default=10.0, gt=0)


class VersionRef(StrictModel):
    """A registered game version build."""

    version_id: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
    game_id: str
    label: str = ""
    adapter: Literal["godot", "mock", "custom"] = "godot"
    launch: LaunchSpec
    metadata: dict[str, str] = Field(default_factory=dict)


# ---------------------------------------------------------------------------
# Scenarios and actions
# ---------------------------------------------------------------------------


class ActionSpec(StrictModel):
    """One semantic action invocation within a scenario."""

    action_id: str
    params: dict[str, Any] = Field(default_factory=dict)
    label: str = ""


class ExplorationLimits(StrictModel):
    max_depth: int = Field(default=6, ge=1, le=64)
    max_states: int = Field(default=200, ge=1, le=100_000)
    max_actions_per_state: int = Field(default=12, ge=1, le=256)
    timeout_seconds: float = Field(default=300.0, gt=0)
    seed: int = Field(default=0, ge=0)


class Scenario(StrictModel):
    """A reproducible investigation scenario."""

    schema_: Literal[SCHEMA_SCENARIO] = Field(alias="schema")
    scenario_id: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
    title: str = ""
    description: str = ""
    fixture_id: str
    baseline_version_id: str
    candidate_version_id: str
    actions: list[ActionSpec] = Field(default_factory=list)
    contracts: list[str] = Field(default_factory=list)  # contract file paths/ids
    exploration: ExplorationLimits | None = None
    check_save_reload: bool = False
    metadata: dict[str, str] = Field(default_factory=dict)

    model_config = ConfigDict(extra="forbid", populate_by_name=True)


# ---------------------------------------------------------------------------
# Run records
# ---------------------------------------------------------------------------


class StepRecord(StrictModel):
    """One action step in a run: both versions' observations after the action."""

    index: int
    action: ActionSpec
    baseline_state_hash: str
    candidate_state_hash: str
    baseline_observation: dict[str, Any]
    candidate_observation: dict[str, Any]
    baseline_error: str | None = None
    candidate_error: str | None = None
    diverged: bool = False


class RunRecord(StrictModel):
    """Complete persisted record of one compatibility run."""

    run_id: str
    scenario_id: str
    created_at: str = Field(default_factory=utc_now_iso)
    fixture_id: str
    fixture_hash: str
    baseline_version_id: str
    candidate_version_id: str
    tool_version: str
    seed: int = 0
    steps: list[StepRecord] = Field(default_factory=list)
    baseline_profile: dict[str, Any] | None = None
    candidate_profile: dict[str, Any] | None = None
    baseline_hello: dict[str, Any] | None = None
    candidate_hello: dict[str, Any] | None = None
    contract_results: list[dict[str, Any]] = Field(default_factory=list)
    first_divergence: dict[str, Any] | None = None
    verdict: Literal["pass", "regression", "waived", "inconclusive", "error", "cancelled"] = (
        "inconclusive"
    )
    """Run verdict. ``cancelled`` is recorded when the run was stopped by
    cooperative cancellation at a step boundary; it is never a pass."""
    summary: str = ""
    reproducibility: dict[str, Any] = Field(default_factory=dict)

    def reproducibility_hash(self) -> str:
        payload = {
            "scenario_id": self.scenario_id,
            "fixture_hash": self.fixture_hash,
            "baseline_version_id": self.baseline_version_id,
            "candidate_version_id": self.candidate_version_id,
            "steps": [
                {
                    "action_id": s.action.action_id,
                    "params": s.action.params,
                    "baseline_state_hash": s.baseline_state_hash,
                    "candidate_state_hash": s.candidate_state_hash,
                }
                for s in self.steps
            ],
        }
        return state_hash(payload)