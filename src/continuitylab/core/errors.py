"""Error hierarchy for ContinuityLab.

Every error carries a stable machine-readable ``code`` so the CLI, API and
dashboard can react programmatically without parsing messages.
"""
from __future__ import annotations


class ContinuityLabError(Exception):
    """Base class for all ContinuityLab errors."""

    code = "E_CL_BASE"

    def __init__(self, message: str, *, details: dict | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.details = details or {}

    def __str__(self) -> str:  # pragma: no cover - trivial
        if self.details:
            return f"[{self.code}] {self.message} ({self.details})"
        return f"[{self.code}] {self.message}"


class ConfigError(ContinuityLabError):
    code = "E_CL_CONFIG"


class ValidationError(ContinuityLabError):
    code = "E_CL_VALIDATION"


class FixtureError(ContinuityLabError):
    code = "E_CL_FIXTURE"


class FixtureTamperedError(FixtureError):
    code = "E_CL_FIXTURE_TAMPERED"


class UnsafePathError(ValidationError):
    code = "E_CL_UNSAFE_PATH"


class AdapterError(ContinuityLabError):
    code = "E_CL_ADAPTER"


class AdapterTimeoutError(AdapterError):
    code = "E_CL_ADAPTER_TIMEOUT"


class AdapterCrashedError(AdapterError):
    code = "E_CL_ADAPTER_CRASHED"


class ProtocolError(AdapterError):
    code = "E_CL_PROTOCOL"


class SessionError(ContinuityLabError):
    code = "E_CL_SESSION"


class ContractError(ContinuityLabError):
    code = "E_CL_CONTRACT"


class ExplorationError(ContinuityLabError):
    code = "E_CL_EXPLORATION"


class MinimisationError(ContinuityLabError):
    code = "E_CL_MINIMISATION"


class ReportError(ContinuityLabError):
    code = "E_CL_REPORT"


class CancelledError(ContinuityLabError):
    """Raised cooperatively when a job/run is cancelled by request.

    Long-running operations check for cancellation at step boundaries and
    raise this error; the job executor records the job as ``cancelled`` and
    run records carry the ``cancelled`` verdict. A cancelled run is never
    counted as a pass.
    """

    code = "E_CL_CANCELLED"


class CheckpointError(ContinuityLabError):
    """Automatic save-checkpoint capture failed (capability 4)."""

    code = "E_CL_CHECKPOINT"


class GateFailure(ContinuityLabError):
    """Raised when the release compatibility gate fails (exit code 1)."""

    code = "E_CL_GATE"


EXIT_CODES = {
    0: "success / all required contracts pass",
    1: "regression detected (gate failure)",
    2: "usage or input validation error",
    3: "execution or environment error",
    4: "inconclusive (bounded exploration did not conclude)",
}