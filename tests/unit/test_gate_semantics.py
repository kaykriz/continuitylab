"""GateRequirement.is_satisfied semantics (phase 2 correctness fix).

The historical bug: ``require_no_regressions`` was accepted by the config
schema and silently ignored — the gate only ever consulted
``allowed_verdicts``. With the old Literal (["pass", "waived"]) a regression
always blocked anyway, so the field was unobservable. ``allowed_verdicts``
was extended additively to include ``"regression"`` and ``"inconclusive"``
so both behaviours are now expressible and testable:

* ``require_no_regressions=True`` — any regression blocks regardless of
  ``allowed_verdicts``;
* ``require_no_regressions=False`` — the gate defers entirely to
  ``allowed_verdicts``.
"""
from __future__ import annotations

from continuitylab.config import GateRequirement


def test_require_no_regressions_blocks_regression_even_if_allowed():
    req = GateRequirement(
        requirement_id="r1", scenario="s", require_no_regressions=True,
        allowed_verdicts=["pass", "waived", "regression"],
    )
    assert req.is_satisfied("regression") is False
    assert req.is_satisfied("pass") is True
    assert req.is_satisfied("waived") is True


def test_require_no_regressions_false_defers_to_allowed_verdicts():
    req = GateRequirement(
        requirement_id="r1", scenario="s", require_no_regressions=False,
        allowed_verdicts=["pass", "waived", "regression"],
    )
    assert req.is_satisfied("regression") is True
    assert req.is_satisfied("inconclusive") is False  # not listed


def test_default_semantics_preserved():
    req = GateRequirement(requirement_id="r1", scenario="s")
    assert req.require_no_regressions is True  # default unchanged
    assert req.allowed_verdicts == ["pass", "waived"]
    assert req.is_satisfied("pass") is True
    assert req.is_satisfied("waived") is True
    assert req.is_satisfied("regression") is False
    assert req.is_satisfied("inconclusive") is False


def test_regression_flag_only_blocks_regression():
    req = GateRequirement(
        requirement_id="r1", scenario="s", require_no_regressions=True,
        allowed_verdicts=["pass", "waived", "inconclusive"],
    )
    assert req.is_satisfied("inconclusive") is True
    assert req.is_satisfied("regression") is False


def test_error_verdict_never_satisfied_by_default_config():
    req = GateRequirement(
        requirement_id="r1", scenario="s", require_no_regressions=False,
        allowed_verdicts=["pass", "waived", "regression", "inconclusive"],
    )
    assert req.is_satisfied("error") is False
    assert req.is_satisfied("cancelled") is False