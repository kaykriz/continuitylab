"""Determinism substrate (capability 9, ADR 0011).

Repeat-observation probing: the same fixture + action sequence is replayed
N times against a single build; observations are canonicalised (reusing
:mod:`continuitylab.core.canonical`) and compared per path. Honest
diagnostics report which paths varied and their per-repeat hashes.

The matrix runner (capability 7) uses this as a substrate gate: a matrix
refuses to present pass/fail verdicts when the substrate is unstable.
"""
from .probe import (
    MAX_REPORTED_UNSTABLE_PATHS,
    DeterminismProbe,
    DeterminismResult,
    RepeatAnalysis,
    analyse_repeats,
    check_determinism,
)

__all__ = [
    "MAX_REPORTED_UNSTABLE_PATHS",
    "DeterminismProbe",
    "DeterminismResult",
    "RepeatAnalysis",
    "analyse_repeats",
    "check_determinism",
]