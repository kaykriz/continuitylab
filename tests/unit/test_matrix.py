"""Matrix run aggregation and orchestration honesty (capability 7, ADR 0011).

Covers: aggregate_cells counting (every cell exactly once; error/cancelled
absorbed into inconclusive but preserved), the substrate gate refusing
pass/fail on unstable substrate, per-cell error preservation, regression path
reporting, bounded concurrency, and mid-run cancellation.
"""
from __future__ import annotations

import pytest

from continuitylab.core.errors import CancelledError, SessionError
from continuitylab.matrix import (
    MatrixCell,
    MatrixRunner,
    MatrixRunStore,
    aggregate_cells,
    new_matrix_id,
)

from continuitylab.contracts.schema import load_contract_file

from ._phase2_helpers import ABILITIES_CONTRACT, make_project, make_scenario

CONTRACTS = [load_contract_file(ABILITIES_CONTRACT)]


# ---------------------------------------------------------------------------
# aggregate_cells (pure)
# ---------------------------------------------------------------------------


def test_aggregate_counts_every_cell_exactly_once():
    cells = [
        MatrixCell(fixture_id="f1", verdict="pass"),
        MatrixCell(fixture_id="f2", verdict="waived"),
        MatrixCell(fixture_id="f3", verdict="regression"),
        MatrixCell(fixture_id="f4", verdict="inconclusive"),
        MatrixCell(fixture_id="f5", verdict="error"),
        MatrixCell(fixture_id="f6", verdict="cancelled"),
    ]
    summary = aggregate_cells(cells)
    assert summary.to_dict() == {
        "passed": 1, "waived": 1, "regressed": 1, "inconclusive": 3,
    }
    assert summary.passed + summary.waived + summary.regressed + summary.inconclusive == 6


def test_aggregate_empty():
    summary = aggregate_cells([])
    assert summary.to_dict() == {"passed": 0, "waived": 0, "regressed": 0, "inconclusive": 0}


def test_cell_to_dict_omits_absent_optional_fields():
    data = MatrixCell(fixture_id="f1", verdict="pass", run_id="r1").to_dict()
    assert data == {"fixture_id": "f1", "verdict": "pass", "run_id": "r1"}
    data2 = MatrixCell(
        fixture_id="f2", verdict="regression", run_id="r2",
        regression_paths=["a.b"],
    ).to_dict()
    assert data2["regression_paths"] == ["a.b"]
    data3 = MatrixCell(fixture_id="f3", verdict="error", error="boom").to_dict()
    assert data3["error"] == "boom"


# ---------------------------------------------------------------------------
# MatrixRunner end-to-end on mock adapters
# ---------------------------------------------------------------------------


def _runner(services, **kwargs):
    store = MatrixRunStore(services.project.matrix_dir)
    return MatrixRunner(services.orchestrator, **kwargs), store


def test_matrix_passes_on_deterministic_substrate(tmp_path):
    project, services = make_project(tmp_path, versions={
        "game-1.0": {"mock_regressions": "false"},
        "game-1.1": {"mock_regressions": "false"},
    })
    save2 = tmp_path / "save2.bin"
    save2.write_bytes(b"PHASE2-TEST-SAVE-2")
    services.fixtures.import_fixture(
        save2, fixture_id="save-002", game_version_id="game-1.0",
        schema_version="1", description="second save", tags=["quest"],
    )
    scenario = make_scenario()
    runner, store = _runner(services, concurrency=2)
    record = runner.run(
        scenario=scenario, contracts=CONTRACTS, fixture_ids=["save-001", "save-002"],
        baseline_version_id="game-1.0", candidate_version_id="game-1.1",
        matrix_id=new_matrix_id(), store=store,
    )
    assert record["status"] == "completed"
    assert record["deterministic_substrate"] is True
    assert record["summary"] == {"passed": 2, "waived": 0, "regressed": 0,
                                 "inconclusive": 0}
    assert [c["fixture_id"] for c in record["cells"]] == ["save-001", "save-002"]
    assert record["errors"] == []
    # persisted and retrievable
    fetched = store.get(record["matrix_id"])
    assert fetched is not None and fetched["status"] == "completed"
    services.close()


def test_matrix_regression_cell_reports_paths(tmp_path):
    project, services = make_project(tmp_path)  # 1.1 regresses by default
    scenario = make_scenario()
    runner, store = _runner(services, concurrency=1)
    record = runner.run(
        scenario=scenario, contracts=CONTRACTS, fixture_ids=["save-001"],
        baseline_version_id="game-1.0", candidate_version_id="game-1.1",
        matrix_id=new_matrix_id(), store=store,
    )
    assert record["summary"]["regressed"] == 1
    cell = record["cells"][0]
    assert cell["verdict"] == "regression"
    assert cell["regression_paths"]  # honest, bounded path list
    assert len(cell["regression_paths"]) <= 50
    services.close()


def test_matrix_unstable_substrate_refuses_pass_fail(tmp_path):
    project, services = make_project(tmp_path, versions={
        "game-1.0": {"mock_regressions": "false"},
        "game-1.1": {"mock_regressions": "false",
                     "mock_nondeterminism": "true"},
    })
    save2 = tmp_path / "save2.bin"
    save2.write_bytes(b"PHASE2-TEST-SAVE-2")
    services.fixtures.import_fixture(
        save2, fixture_id="save-002", game_version_id="game-1.0",
        schema_version="1", description="second save", tags=["quest"],
    )
    scenario = make_scenario()
    runner, store = _runner(services, concurrency=2)
    record = runner.run(
        scenario=scenario, contracts=CONTRACTS, fixture_ids=["save-001", "save-002"],
        baseline_version_id="game-1.0", candidate_version_id="game-1.1",
        matrix_id=new_matrix_id(), store=store,
    )
    assert record["deterministic_substrate"] is False
    assert record["summary"] == {"passed": 0, "waived": 0, "regressed": 0,
                                 "inconclusive": 2}
    for cell in record["cells"]:
        assert cell["verdict"] == "inconclusive"
        assert cell["reason"]  # honest reason preserved
    # substrate diagnostics preserved
    assert record["substrate"]["candidate"]["deterministic"] is False
    services.close()


def test_matrix_substrate_check_error_is_honest(tmp_path):
    """If the substrate check itself fails, the matrix refuses pass/fail and
    records the failure — it never silently proceeds."""
    project, services = make_project(tmp_path)

    class BrokenProbeRunner(MatrixRunner):
        def run(self, **kwargs):
            # Force the substrate check to fail by probing an unknown version
            # through a patched check_determinism.
            import continuitylab.matrix.runner as runner_mod

            original = runner_mod.check_determinism

            def exploding(*args, **kw):
                raise SessionError("substrate probe exploded")

            runner_mod.check_determinism = exploding
            try:
                return super().run(**kwargs)
            finally:
                runner_mod.check_determinism = original

    scenario = make_scenario()
    runner = BrokenProbeRunner(services.orchestrator, concurrency=1)
    store = MatrixRunStore(services.project.matrix_dir)
    record = runner.run(
        scenario=scenario, contracts=CONTRACTS, fixture_ids=["save-001"],
        baseline_version_id="game-1.0", candidate_version_id="game-1.1",
        matrix_id=new_matrix_id(), store=store,
    )
    assert record["deterministic_substrate"] is False
    assert "substrate probe exploded" in record["substrate"]["error"]
    assert record["summary"]["inconclusive"] == 1
    services.close()


def test_matrix_cancel_marks_unstarted_cells_cancelled(tmp_path):
    project, services = make_project(tmp_path)
    save2 = tmp_path / "save2.bin"
    save2.write_bytes(b"PHASE2-TEST-SAVE-2")
    services.fixtures.import_fixture(
        save2, fixture_id="save-002", game_version_id="game-1.0",
        schema_version="1", description="second save", tags=["quest"],
    )
    scenario = make_scenario()
    runner, store = _runner(services, concurrency=1)
    cancel_flag = {"value": False}

    # Deterministic cancellation point: wrap run_scenario so the flag flips
    # exactly when the first cell's run completes. With concurrency=1 the
    # second cell then starts afterwards and its first cancel check (before
    # start) sees the flag — no timing race.
    real_run = services.orchestrator.run_scenario

    def wrapped(scenario_arg, contracts_arg, *args, **kwargs):
        result = real_run(scenario_arg, contracts_arg, *args, **kwargs)
        cancel_flag["value"] = True
        return result

    services.orchestrator.run_scenario = wrapped
    matrix_id = new_matrix_id()
    with pytest.raises(CancelledError):
        runner.run(
            scenario=scenario, contracts=CONTRACTS, fixture_ids=["save-001", "save-002"],
            baseline_version_id="game-1.0", candidate_version_id="game-1.0",
            matrix_id=matrix_id, store=store,
            cancel_check=lambda: cancel_flag["value"],
        )
    record = store.get(matrix_id)
    assert record is not None
    assert record["status"] == "cancelled"
    verdicts = {c["fixture_id"]: c["verdict"] for c in record["cells"]}
    assert verdicts["save-001"] == "pass"
    assert verdicts["save-002"] == "cancelled"
    assert record["cancelled_fixtures"] == ["save-002"]
    services.close()


def test_matrix_validates_inputs(tmp_path):
    project, services = make_project(tmp_path)
    runner, store = _runner(services, concurrency=1)
    scenario = make_scenario()
    with pytest.raises(SessionError, match="unknown baseline"):
        runner.run(scenario=scenario, contracts=CONTRACTS, fixture_ids=["save-001"],
                   baseline_version_id="nope", candidate_version_id="game-1.1",
                   matrix_id=new_matrix_id(), store=store)
    with pytest.raises(SessionError, match="unknown candidate"):
        runner.run(scenario=scenario, contracts=CONTRACTS, fixture_ids=["save-001"],
                   baseline_version_id="game-1.0", candidate_version_id="nope",
                   matrix_id=new_matrix_id(), store=store)
    with pytest.raises(SessionError, match="at least one fixture"):
        runner.run(scenario=scenario, contracts=CONTRACTS, fixture_ids=[],
                   baseline_version_id="game-1.0", candidate_version_id="game-1.1",
                   matrix_id=new_matrix_id(), store=store)
    with pytest.raises(SessionError, match="unknown fixture"):
        runner.run(scenario=scenario, contracts=CONTRACTS, fixture_ids=["nope"],
                   baseline_version_id="game-1.0", candidate_version_id="game-1.1",
                   matrix_id=new_matrix_id(), store=store)
    services.close()


def test_matrix_store_rejects_traversal_ids(tmp_path):
    store = MatrixRunStore(tmp_path / "matrix")
    assert store.get("../../etc/passwd") is None
    assert store.get("a" * 65) is None  # over the 64-char pattern budget
    assert store.list() == []