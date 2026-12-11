"""Matrix run persistence (capability 7).

Matrix records are JSON artifacts under ``data/matrix/<matrix_id>.json``
(written atomically). The museum database schema is intentionally not
extended for matrix runs in this phase: the record is a derived aggregate of
run records, and the run records themselves remain the authoritative
evidence. Ids are validated against the strict traversal-safe pattern before
any filesystem access.
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

_ID_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")


class MatrixRunStore:
    def __init__(self, matrix_dir: Path) -> None:
        self._dir = Path(matrix_dir)

    def save(self, record: dict[str, Any]) -> None:
        matrix_id = record.get("matrix_id", "")
        if not _ID_PATTERN.match(matrix_id):
            raise ValueError(f"invalid matrix id: {matrix_id!r}")
        self._dir.mkdir(parents=True, exist_ok=True)
        target = self._dir / f"{matrix_id}.json"
        tmp = target.with_suffix(".tmp")
        tmp.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
        tmp.replace(target)

    def get(self, matrix_id: str) -> dict[str, Any] | None:
        if not _ID_PATTERN.match(matrix_id):
            return None  # traversal-safe by construction
        path = self._dir / f"{matrix_id}.json"
        if not path.is_file():
            return None
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return None

    def list(self, limit: int = 50) -> list[dict[str, Any]]:
        """List matrix run summaries, newest first."""
        if not self._dir.is_dir():
            return []
        summaries: list[dict[str, Any]] = []
        for path in self._dir.glob("*.json"):
            try:
                record = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                continue
            if not isinstance(record, dict) or "matrix_id" not in record:
                continue
            summaries.append({
                "matrix_id": record.get("matrix_id"),
                "status": record.get("status"),
                "scenario_id": record.get("scenario_id"),
                "baseline_version_id": record.get("baseline_version_id"),
                "candidate_version_id": record.get("candidate_version_id"),
                "created_at": record.get("created_at"),
                "finished_at": record.get("finished_at"),
                "deterministic_substrate": record.get("deterministic_substrate"),
                "summary": record.get("summary", {}),
                "fixture_count": len(record.get("fixture_ids", [])),
            })
        summaries.sort(key=lambda s: (s.get("created_at") or "", s.get("matrix_id") or ""),
                      reverse=True)
        return summaries[:limit]