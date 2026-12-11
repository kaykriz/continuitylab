"""SQLite metadata database for ContinuityLab projects.

The database stores *metadata* only. Fixture bytes live in the immutable museum
store; run records live as JSON artifacts under ``runs/`` (the database keeps a
copy for fast querying).
"""
from __future__ import annotations

import json
import sqlite3
import threading
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

from ..core.errors import ConfigError

SCHEMA_VERSION = 1

_SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS versions (
    version_id TEXT PRIMARY KEY,
    game_id TEXT NOT NULL,
    label TEXT NOT NULL DEFAULT '',
    adapter TEXT NOT NULL DEFAULT 'godot',
    launch_json TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS fixtures (
    fixture_id TEXT PRIMARY KEY,
    game_version_id TEXT NOT NULL,
    schema_version TEXT NOT NULL DEFAULT '',
    description TEXT NOT NULL DEFAULT '',
    tags_json TEXT NOT NULL DEFAULT '[]',
    provenance_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL,
    sha256 TEXT NOT NULL,
    file_path TEXT NOT NULL,
    size_bytes INTEGER NOT NULL DEFAULT 0,
    validation_status TEXT NOT NULL DEFAULT 'unvalidated',
    validation_message TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS runs (
    run_id TEXT PRIMARY KEY,
    scenario_id TEXT NOT NULL,
    created_at TEXT NOT NULL,
    fixture_id TEXT NOT NULL,
    baseline_version_id TEXT NOT NULL,
    candidate_version_id TEXT NOT NULL,
    verdict TEXT NOT NULL,
    summary TEXT NOT NULL DEFAULT '',
    reproducibility_hash TEXT NOT NULL DEFAULT '',
    record_json TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS compatibility_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    fixture_id TEXT NOT NULL,
    candidate_version_id TEXT NOT NULL,
    run_id TEXT NOT NULL,
    verdict TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS contracts (
    contract_id TEXT PRIMARY KEY,
    file_path TEXT NOT NULL,
    title TEXT NOT NULL DEFAULT '',
    rule_count INTEGER NOT NULL DEFAULT 0,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS scenarios (
    scenario_id TEXT PRIMARY KEY,
    file_path TEXT NOT NULL,
    title TEXT NOT NULL DEFAULT '',
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_history_fixture ON compatibility_history(fixture_id);
CREATE INDEX IF NOT EXISTS idx_runs_scenario ON runs(scenario_id);
"""


class Database:
    """Thin, explicit SQLite wrapper. One connection per project database.

    Thread-safe: the API runs jobs in worker threads while serving requests
    from the event loop, so all access is serialised through an RLock and the
    connection allows cross-thread use (WAL mode handles reader/writer
    concurrency at the file level).
    """

    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(str(self.path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._migrate()

    def _fetchone(self, sql: str, params: tuple = ()) -> sqlite3.Row | None:
        with self._lock:
            return self._conn.execute(sql, params).fetchone()

    def _migrate(self) -> None:
        tables = {
            row["name"]
            for row in self._conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            )
        }
        if "meta" not in tables:
            self._conn.executescript(_SCHEMA)
            self._conn.execute(
                "INSERT INTO meta(key, value) VALUES('schema_version', ?)",
                (str(SCHEMA_VERSION),),
            )
            self._conn.commit()
            return
        cur = self._conn.execute("SELECT value FROM meta WHERE key='schema_version'")
        row = cur.fetchone()
        current = int(row["value"]) if row else 0
        if current > SCHEMA_VERSION:
            raise ConfigError(
                f"database schema version {current} is newer than supported {SCHEMA_VERSION}"
            )
        if current < SCHEMA_VERSION:
            # Forward migrations would be applied here.
            raise ConfigError("database migration path not implemented for this upgrade")

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        with self._lock:
            try:
                yield self._conn
                self._conn.commit()
            except Exception:
                self._conn.rollback()
                raise

    def execute(self, sql: str, params: tuple = ()) -> sqlite3.Cursor:
        with self.transaction() as conn:
            return conn.execute(sql, params)

    def query(self, sql: str, params: tuple = ()) -> list[sqlite3.Row]:
        with self._lock:
            return list(self._conn.execute(sql, params).fetchall())

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    # -- versions -----------------------------------------------------------

    def upsert_version(self, record: dict[str, Any]) -> None:
        with self.transaction() as conn:
            conn.execute(
                """INSERT INTO versions(version_id, game_id, label, adapter, launch_json,
                   metadata_json, created_at)
                   VALUES(?,?,?,?,?,?,?)
                   ON CONFLICT(version_id) DO UPDATE SET
                     game_id=excluded.game_id, label=excluded.label,
                     adapter=excluded.adapter, launch_json=excluded.launch_json,
                     metadata_json=excluded.metadata_json""",
                (
                    record["version_id"],
                    record["game_id"],
                    record.get("label", ""),
                    record.get("adapter", "godot"),
                    json.dumps(record.get("launch", {}), sort_keys=True),
                    json.dumps(record.get("metadata", {}), sort_keys=True),
                    record.get("created_at", ""),
                ),
            )

    def get_version(self, version_id: str) -> dict[str, Any] | None:
        row = self._fetchone(
            "SELECT * FROM versions WHERE version_id=?", (version_id,)
        )
        if row is None:
            return None
        return {
            "version_id": row["version_id"],
            "game_id": row["game_id"],
            "label": row["label"],
            "adapter": row["adapter"],
            "launch": json.loads(row["launch_json"]),
            "metadata": json.loads(row["metadata_json"]),
        }

    def list_versions(self) -> list[dict[str, Any]]:
        rows = self.query("SELECT version_id FROM versions ORDER BY version_id")
        return [v for v in (self.get_version(r["version_id"]) for r in rows) if v]

    def delete_version(self, version_id: str) -> bool:
        cur = self.execute("DELETE FROM versions WHERE version_id=?", (version_id,))
        return cur.rowcount > 0

    # -- fixtures -----------------------------------------------------------

    def insert_fixture(self, record: dict[str, Any]) -> None:
        with self.transaction() as conn:
            conn.execute(
                """INSERT INTO fixtures(fixture_id, game_version_id, schema_version,
                   description, tags_json, provenance_json, created_at, sha256,
                   file_path, size_bytes, validation_status, validation_message)
                   VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",
                (
                    record["fixture_id"],
                    record["game_version_id"],
                    record.get("schema_version", ""),
                    record.get("description", ""),
                    json.dumps(record.get("tags", [])),
                    json.dumps(record.get("provenance", {})),
                    record["created_at"],
                    record["sha256"],
                    record["file_path"],
                    record.get("size_bytes", 0),
                    record.get("validation_status", "unvalidated"),
                    record.get("validation_message", ""),
                ),
            )

    def get_fixture(self, fixture_id: str) -> dict[str, Any] | None:
        row = self._fetchone("SELECT * FROM fixtures WHERE fixture_id=?", (fixture_id,))
        return _fixture_row(row) if row else None

    def list_fixtures(self) -> list[dict[str, Any]]:
        rows = self.query("SELECT fixture_id FROM fixtures ORDER BY created_at, fixture_id")
        return [f for f in (self.get_fixture(r["fixture_id"]) for r in rows) if f]

    def set_fixture_validation(
        self, fixture_id: str, status: str, message: str = ""
    ) -> None:
        self.execute(
            "UPDATE fixtures SET validation_status=?, validation_message=? WHERE fixture_id=?",
            (status, message, fixture_id),
        )

    # -- runs -----------------------------------------------------------------

    def insert_run(self, record: dict[str, Any]) -> None:
        with self.transaction() as conn:
            conn.execute(
                """INSERT OR REPLACE INTO runs(run_id, scenario_id, created_at, fixture_id,
                   baseline_version_id, candidate_version_id, verdict, summary,
                   reproducibility_hash, record_json)
                   VALUES(?,?,?,?,?,?,?,?,?,?)""",
                (
                    record["run_id"],
                    record["scenario_id"],
                    record["created_at"],
                    record["fixture_id"],
                    record["baseline_version_id"],
                    record["candidate_version_id"],
                    record["verdict"],
                    record.get("summary", ""),
                    record.get("reproducibility_hash", ""),
                    json.dumps(record.get("record", {}), default=str),
                ),
            )
            conn.execute(
                """INSERT INTO compatibility_history(fixture_id, candidate_version_id,
                   run_id, verdict, created_at) VALUES(?,?,?,?,?)""",
                (
                    record["fixture_id"],
                    record["candidate_version_id"],
                    record["run_id"],
                    record["verdict"],
                    record["created_at"],
                ),
            )

    def get_run(self, run_id: str) -> dict[str, Any] | None:
        row = self._fetchone("SELECT * FROM runs WHERE run_id=?", (run_id,))
        if row is None:
            return None
        return {
            "run_id": row["run_id"],
            "scenario_id": row["scenario_id"],
            "created_at": row["created_at"],
            "fixture_id": row["fixture_id"],
            "baseline_version_id": row["baseline_version_id"],
            "candidate_version_id": row["candidate_version_id"],
            "verdict": row["verdict"],
            "summary": row["summary"],
            "reproducibility_hash": row["reproducibility_hash"],
            "record": json.loads(row["record_json"]),
        }

    def list_runs(self, limit: int = 100) -> list[dict[str, Any]]:
        rows = self.query(
            "SELECT run_id FROM runs ORDER BY created_at DESC, run_id DESC LIMIT ?", (limit,)
        )
        return [r for r in (self.get_run(x["run_id"]) for x in rows) if r]

    def history_for_fixture(self, fixture_id: str) -> list[dict[str, Any]]:
        rows = self.query(
            """SELECT candidate_version_id, run_id, verdict, created_at
               FROM compatibility_history WHERE fixture_id=? ORDER BY created_at""",
            (fixture_id,),
        )
        return [dict(r) for r in rows]

    def history_for_game(self, game_id: str, limit: int = 500) -> list[dict[str, Any]]:
        """Compatibility history rows for one game (capability 8).

        ``compatibility_history`` carries no game_id column; the game is
        resolved through the candidate version (``versions.game_id``). Rows
        whose candidate version is no longer registered are skipped — their
        game provenance cannot be established honestly.
        """
        rows = self.query(
            """SELECT h.fixture_id, h.candidate_version_id, h.run_id, h.verdict,
                      h.created_at
               FROM compatibility_history h
               JOIN versions v ON v.version_id = h.candidate_version_id
               WHERE v.game_id = ?
               ORDER BY h.created_at DESC, h.rowid DESC LIMIT ?""",
            (game_id, limit),
        )
        return [dict(r) for r in rows]

    # -- contracts / scenarios cache ------------------------------------------

    def upsert_contract(self, contract_id: str, file_path: str, title: str, rule_count: int,
                        updated_at: str) -> None:
        self.execute(
            """INSERT INTO contracts(contract_id, file_path, title, rule_count, updated_at)
               VALUES(?,?,?,?,?)
               ON CONFLICT(contract_id) DO UPDATE SET file_path=excluded.file_path,
                 title=excluded.title, rule_count=excluded.rule_count,
                 updated_at=excluded.updated_at""",
            (contract_id, file_path, title, rule_count, updated_at),
        )

    def upsert_scenario(self, scenario_id: str, file_path: str, title: str,
                        updated_at: str) -> None:
        self.execute(
            """INSERT INTO scenarios(scenario_id, file_path, title, updated_at)
               VALUES(?,?,?,?)
               ON CONFLICT(scenario_id) DO UPDATE SET file_path=excluded.file_path,
                 title=excluded.title, updated_at=excluded.updated_at""",
            (scenario_id, file_path, title, updated_at),
        )


def _fixture_row(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "fixture_id": row["fixture_id"],
        "game_version_id": row["game_version_id"],
        "schema_version": row["schema_version"],
        "description": row["description"],
        "tags": json.loads(row["tags_json"]),
        "provenance": json.loads(row["provenance_json"]),
        "created_at": row["created_at"],
        "sha256": row["sha256"],
        "file_path": row["file_path"],
        "size_bytes": row["size_bytes"],
        "validation_status": row["validation_status"],
        "validation_message": row["validation_message"],
    }