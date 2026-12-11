"""Matrix runs (capability 7, ADR 0011).

A matrix run drives one scenario × a fixture set × a version pair through the
existing run orchestration with bounded local concurrency (the job executor's
worker bound is reused; no distributed execution). Per-cell verdicts are
aggregated honestly: partial failures are never aggregated away (a cell error
counts as inconclusive and is preserved in the record's ``errors`` list), and
the matrix refuses to present pass/fail when the determinism substrate
(capability 9) is unstable — every cell is then inconclusive.
"""
from .runner import (
    MatrixCell,
    MatrixRunner,
    MatrixSummary,
    aggregate_cells,
    new_matrix_id,
)
from .store import MatrixRunStore

__all__ = [
    "MatrixCell",
    "MatrixRunner",
    "MatrixRunStore",
    "MatrixSummary",
    "aggregate_cells",
    "new_matrix_id",
]