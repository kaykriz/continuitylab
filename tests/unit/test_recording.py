"""Unit tests for the cl-session/1 recording subsystem (ADR 0008).

Covers the writer/reader boundary discipline (malformed / oversize / truncated
records are typed errors, bounded IO) and the converter's honest coverage
reporting (uncovered actions are reported and excluded, never silently
dropped; no catalog means no honest conversion).
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from continuitylab.recording import (
    SCHEMA_SESSION,
    ActionRecord,
    CatalogRecord,
    CoverageReport,
    SessionLogError,
    SessionLogMalformedError,
    SessionLogOversizeError,
    SessionLogTruncatedError,
    SessionLogWriter,
    SessionMeta,
    convert_session_to_scenario,
    new_recording_id,
    read_session_log,
)

CATALOG = [
    {"action_id": "collect_scrap", "description": "Collect", "params": [], "category": "gather"},
    {
        "action_id": "craft_coil",
        "description": "Craft",
        "params": [{"name": "amount", "type": "integer", "required": False}],
        "category": "craft",
    },
    {"action_id": "restore_power", "description": "Power", "params": [], "category": "quest"},
]


def make_meta(**overrides) -> SessionMeta:
    data = {
        "type": "meta",
        "schema": SCHEMA_SESSION,
        "recording_id": "rec-unit00000001",
        "project_id": "unit-test",
        "game_id": "unit-game",
        "version_id": "unit-1.0",
        "fixture_id": "save-001",
        "adapter_id": "mock",
        "created_at": "2026-12-10T00:00:00+00:00",
    }
    data.update(overrides)
    return SessionMeta.model_validate(data)


def write_session(tmp_path: Path, *, catalog=CATALOG, actions=None, **meta_overrides) -> Path:
    path = tmp_path / "session.ndjson"
    with SessionLogWriter(path, make_meta(**meta_overrides), catalog) as writer:
        for action in actions or []:
            writer.record_action(**action)
    return path


# ---------------------------------------------------------------------------
# writer / reader round trip
# ---------------------------------------------------------------------------


def test_round_trip_preserves_meta_catalog_and_actions(tmp_path):
    path = write_session(
        tmp_path,
        actions=[
            {"action_id": "collect_scrap", "params": {}, "observation_hash": "a" * 64, "ok": True},
            {"action_id": "craft_coil", "params": {"amount": 1}, "observation_hash": "b" * 64, "ok": True},
            {"action_id": "restore_power", "ok": False, "error": "requires a crafted coil"},
        ],
    )
    log = read_session_log(path)
    assert log.meta.recording_id == "rec-unit00000001"
    assert log.meta.game_id == "unit-game"
    assert log.meta.fixture_id == "save-001"
    assert log.catalogued_action_ids() == {"collect_scrap", "craft_coil", "restore_power"}
    assert log.action_count == 3
    assert [(a.step_index, a.action_id, a.ok) for a in log.actions] == [
        (0, "collect_scrap", True),
        (1, "craft_coil", True),
        (2, "restore_power", False),
    ]
    assert log.actions[0].observation_hash == "a" * 64
    assert log.actions[2].observation_hash is None
    assert log.actions[2].error == "requires a crafted coil"
    assert log.actions[1].params == {"amount": 1}
    assert log.actions[0].timestamp  # non-empty


def test_writer_assigns_monotonic_step_indexes(tmp_path):
    path = tmp_path / "session.ndjson"
    with SessionLogWriter(path, make_meta(), CATALOG) as writer:
        for i in range(5):
            record = writer.record_action("collect_scrap")
            assert record.step_index == i
        assert writer.step_index == 5


def test_writer_without_catalog(tmp_path):
    path = write_session(tmp_path, catalog=None, actions=[{"action_id": "collect_scrap"}])
    log = read_session_log(path)
    assert log.catalog is None
    assert log.catalogued_action_ids() is None


def test_missing_file_raises_session_log_error(tmp_path):
    with pytest.raises(SessionLogError):
        read_session_log(tmp_path / "nope.ndjson")


def test_recording_id_pattern():
    recording_id = new_recording_id()
    assert recording_id.startswith("rec-")
    make_meta(recording_id=recording_id)  # must satisfy the meta pattern


# ---------------------------------------------------------------------------
# malformed records (strict boundary validation)
# ---------------------------------------------------------------------------


def _meta_line(**overrides) -> str:
    data = make_meta(**overrides).model_dump(by_alias=True)
    return json.dumps(data)


def test_empty_file_is_malformed(tmp_path):
    path = tmp_path / "empty.ndjson"
    path.write_text("")
    with pytest.raises(SessionLogMalformedError, match="no meta record"):
        read_session_log(path)


def test_action_only_log_is_malformed(tmp_path):
    path = tmp_path / "actions-only.ndjson"
    record = ActionRecord(
        type="action", step_index=0, action_id="collect_scrap", ok=True,
        timestamp="2026-12-10T00:00:00+00:00",
    )
    path.write_text(json.dumps(record.model_dump(by_alias=True)) + "\n")
    with pytest.raises(SessionLogMalformedError, match="action record before|no meta record"):
        read_session_log(path)


def test_invalid_json_is_malformed(tmp_path):
    path = tmp_path / "bad-json.ndjson"
    path.write_text(_meta_line() + "\n{not json}\n")
    with pytest.raises(SessionLogMalformedError, match="line 2"):
        read_session_log(path)


def test_wrong_schema_is_malformed(tmp_path):
    path = tmp_path / "bad-schema.ndjson"
    # Written raw: make_meta() itself rejects a wrong schema at construction.
    data = make_meta().model_dump(by_alias=True)
    data["schema"] = "cl-session/2"
    path.write_text(json.dumps(data) + "\n")
    with pytest.raises(SessionLogMalformedError):
        read_session_log(path)


def test_unknown_record_type_is_malformed(tmp_path):
    path = tmp_path / "unknown-type.ndjson"
    path.write_text(
        _meta_line() + "\n" + json.dumps({"type": "keypress", "key": "w"}) + "\n"
    )
    with pytest.raises(SessionLogMalformedError, match="unknown record type"):
        read_session_log(path)


def test_action_before_meta_is_malformed(tmp_path):
    path = tmp_path / "action-first.ndjson"
    record = ActionRecord(
        type="action", step_index=0, action_id="collect_scrap", ok=True,
        timestamp="2026-12-10T00:00:00+00:00",
    )
    path.write_text(json.dumps(record.model_dump(by_alias=True)) + "\n" + _meta_line() + "\n")
    with pytest.raises(SessionLogMalformedError, match="no meta record|action record before"):
        read_session_log(path)


def test_duplicate_meta_is_malformed(tmp_path):
    path = tmp_path / "dup-meta.ndjson"
    path.write_text(_meta_line() + "\n" + _meta_line(recording_id="rec-second000001") + "\n")
    with pytest.raises(SessionLogMalformedError, match="duplicate meta|must be first"):
        read_session_log(path)


def test_catalog_after_actions_is_malformed(tmp_path):
    path = tmp_path / "late-catalog.ndjson"
    catalog_line = json.dumps(CatalogRecord(type="catalog", actions=CATALOG).model_dump(by_alias=True))
    action = ActionRecord(
        type="action", step_index=0, action_id="collect_scrap", ok=True,
        timestamp="2026-12-10T00:00:00+00:00",
    )
    path.write_text(_meta_line() + "\n" + json.dumps(action.model_dump(by_alias=True))
                    + "\n" + catalog_line + "\n")
    with pytest.raises(SessionLogMalformedError, match="catalog"):
        read_session_log(path)


def test_unknown_fields_in_action_are_malformed(tmp_path):
    path = tmp_path / "extra-fields.ndjson"
    record = {
        "type": "action", "step_index": 0, "action_id": "collect_scrap", "ok": True,
        "timestamp": "2026-12-10T00:00:00+00:00", "surprise": "field",
    }
    path.write_text(_meta_line() + "\n" + json.dumps(record) + "\n")
    with pytest.raises(SessionLogMalformedError, match="invalid ActionRecord"):
        read_session_log(path)


def test_non_increasing_step_index_is_malformed(tmp_path):
    path = tmp_path / "step-order.ndjson"
    lines = [_meta_line()]
    for step in (0, 2, 2, 3):
        record = ActionRecord(
            type="action", step_index=step, action_id="collect_scrap", ok=True,
            timestamp="2026-12-10T00:00:00+00:00",
        )
        lines.append(json.dumps(record.model_dump(by_alias=True)))
    path.write_text("\n".join(lines) + "\n")
    with pytest.raises(SessionLogMalformedError, match="strictly increasing"):
        read_session_log(path)


def test_negative_step_index_is_malformed(tmp_path):
    path = tmp_path / "negative-step.ndjson"
    # Written raw: the pydantic model itself rejects ge=0 at construction.
    record = {
        "type": "action", "step_index": -1, "action_id": "collect_scrap", "ok": True,
        "timestamp": "2026-12-10T00:00:00+00:00",
    }
    path.write_text(_meta_line() + "\n" + json.dumps(record) + "\n")
    with pytest.raises(SessionLogMalformedError):
        read_session_log(path)


# ---------------------------------------------------------------------------
# oversize + truncation (bounded IO)
# ---------------------------------------------------------------------------


def test_writer_rejects_oversize_record(tmp_path):
    path = tmp_path / "oversize.ndjson"
    # Cap sized so meta + catalog fit, but a 2000-char param record does not.
    with SessionLogWriter(path, make_meta(), CATALOG, max_record_bytes=1000) as writer:
        with pytest.raises(SessionLogOversizeError):
            writer.record_action("collect_scrap", {"blob": "x" * 2000})
    # The writer stays usable for records within the cap.
    with SessionLogWriter(path, make_meta(), CATALOG, max_record_bytes=1000) as writer:
        writer.record_action("collect_scrap")


def test_reader_rejects_oversize_line(tmp_path):
    path = tmp_path / "oversize-read.ndjson"
    big = "x" * 5000
    path.write_text(_meta_line() + "\n" + json.dumps({"type": "action", "blob": big}) + "\n")
    with pytest.raises(SessionLogOversizeError, match="per-record cap"):
        read_session_log(path, max_record_bytes=1000)


def test_reader_rejects_oversize_file(tmp_path):
    path = tmp_path / "oversize-file.ndjson"
    lines = [_meta_line()]
    for i in range(20):
        record = ActionRecord(
            type="action", step_index=i, action_id="collect_scrap", ok=True,
            timestamp="2026-12-10T00:00:00+00:00",
        )
        lines.append(json.dumps(record.model_dump(by_alias=True)))
    path.write_text("\n".join(lines) + "\n")
    with pytest.raises(SessionLogOversizeError, match="file cap"):
        read_session_log(path, max_file_bytes=500)


def test_truncated_final_line_is_refused(tmp_path):
    path = tmp_path / "truncated.ndjson"
    partial = json.dumps({"type": "action", "step_index": 0, "action_id": "collect_scrap"})
    path.write_text(_meta_line() + "\n" + partial)  # no trailing newline
    with pytest.raises(SessionLogTruncatedError, match="truncated"):
        read_session_log(path)


def test_blank_lines_are_tolerated(tmp_path):
    path = tmp_path / "blank-lines.ndjson"
    record = ActionRecord(
        type="action", step_index=0, action_id="collect_scrap", ok=True,
        timestamp="2026-12-10T00:00:00+00:00",
    )
    path.write_text(_meta_line() + "\n\n" + json.dumps(record.model_dump(by_alias=True)) + "\n\n")
    log = read_session_log(path)
    assert log.action_count == 1


# ---------------------------------------------------------------------------
# converter: honest coverage
# ---------------------------------------------------------------------------


def _session_with_mixed_actions(tmp_path):
    return write_session(
        tmp_path,
        actions=[
            {"action_id": "collect_scrap", "params": {}, "ok": True},
            {"action_id": "fly_to_moon", "params": {}, "ok": False, "error": "unknown action"},
            {"action_id": "craft_coil", "params": {"amount": 2}, "ok": True},
            {"action_id": "swim", "params": {}, "ok": True},
            {"action_id": "restore_power", "params": {}, "ok": False, "error": "requires a coil"},
        ],
    )


def test_converter_reports_and_excludes_uncovered_actions(tmp_path):
    log = read_session_log(_session_with_mixed_actions(tmp_path))
    result = convert_session_to_scenario(
        log,
        fixture_id="save-001",
        baseline_version_id="unit-1.0",
        candidate_version_id="unit-1.1",
        contracts=["abilities.json"],
    )
    coverage = result.coverage
    assert isinstance(coverage, CoverageReport)
    assert coverage.total_actions == 5
    assert coverage.covered == 3
    assert coverage.uncovered == 2
    assert coverage.catalog_size == 3
    assert [entry["action_id"] for entry in coverage.uncovered_actions] == ["fly_to_moon", "swim"]
    assert [entry["step_index"] for entry in coverage.uncovered_actions] == [1, 3]
    # Uncovered actions are excluded; covered ones keep session order + params.
    assert [(a.action_id, a.params) for a in result.scenario.actions] == [
        ("collect_scrap", {}),
        ("craft_coil", {"amount": 2}),
        ("restore_power", {}),
    ]
    # Failed-but-covered actions are kept (the run judges them on both sides).
    assert coverage.failed_covered == 1
    # The scenario is labelled with its coverage (never masquerades as complete).
    assert "3/5" in result.scenario.metadata["semantic_coverage"]
    assert "fly_to_moon" in result.scenario.metadata["semantic_coverage"]
    assert result.scenario.metadata["recorded_from_session"] == "rec-unit00000001"
    assert result.scenario.contracts == ["abilities.json"]
    assert "uncovered" in result.coverage.format()


def test_converter_scenario_validates_as_cl_scenario(tmp_path):
    from continuitylab.core.models import Scenario

    log = read_session_log(_session_with_mixed_actions(tmp_path))
    result = convert_session_to_scenario(
        log, fixture_id="save-001",
        baseline_version_id="unit-1.0", candidate_version_id="unit-1.1",
    )
    Scenario.model_validate(result.scenario.model_dump(by_alias=True))


def test_converter_default_scenario_id_derives_from_recording(tmp_path):
    log = read_session_log(_session_with_mixed_actions(tmp_path))
    result = convert_session_to_scenario(
        log, fixture_id="save-001",
        baseline_version_id="unit-1.0", candidate_version_id="unit-1.1",
    )
    assert result.scenario.scenario_id == "session-rec-unit00000001"


def test_converter_without_catalog_refuses(tmp_path):
    log = read_session_log(write_session(tmp_path, catalog=None,
                                         actions=[{"action_id": "collect_scrap"}]))
    with pytest.raises(SessionLogError, match="no action catalog"):
        convert_session_to_scenario(
            log, fixture_id="save-001",
            baseline_version_id="unit-1.0", candidate_version_id="unit-1.1",
        )


def test_converter_explicit_catalog_overrides_session_catalog(tmp_path):
    log = read_session_log(_session_with_mixed_actions(tmp_path))
    result = convert_session_to_scenario(
        log, fixture_id="save-001",
        baseline_version_id="unit-1.0", candidate_version_id="unit-1.1",
        catalog=[{"action_id": "collect_scrap"}],
    )
    # Only collect_scrap is catalogued in the supplied catalog.
    assert result.coverage.covered == 1
    assert result.coverage.uncovered == 4
    assert [a.action_id for a in result.scenario.actions] == ["collect_scrap"]


def test_converter_empty_catalog_marks_everything_uncovered(tmp_path):
    log = read_session_log(write_session(tmp_path, catalog=[],
                                         actions=[{"action_id": "collect_scrap"}]))
    result = convert_session_to_scenario(
        log, fixture_id="save-001",
        baseline_version_id="unit-1.0", candidate_version_id="unit-1.1",
    )
    assert result.coverage.covered == 0
    assert result.coverage.uncovered == 1
    assert result.scenario.actions == []


def test_converter_malformed_explicit_catalog_refuses(tmp_path):
    log = read_session_log(_session_with_mixed_actions(tmp_path))
    with pytest.raises(SessionLogError, match="action_id"):
        convert_session_to_scenario(
            log, fixture_id="save-001",
            baseline_version_id="unit-1.0", candidate_version_id="unit-1.1",
            catalog=[{"no_action_id": True}],
        )


def test_converter_empty_session_yields_empty_scenario(tmp_path):
    log = read_session_log(write_session(tmp_path))
    result = convert_session_to_scenario(
        log, fixture_id="save-001",
        baseline_version_id="unit-1.0", candidate_version_id="unit-1.1",
    )
    assert result.coverage.total_actions == 0
    assert result.coverage.covered == 0
    assert result.scenario.actions == []
    assert "0/0" in result.scenario.metadata["semantic_coverage"]
