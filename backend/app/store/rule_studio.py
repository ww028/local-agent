"""SQLite persistence for the Aim 2 rule studio experiment.

Kept in its own file (like the precheck experiment): the business database stays
untouched, and the whole store can be deleted without losing chats or documents.
"""

from __future__ import annotations

import json
import sqlite3
from contextlib import closing
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS rule_sessions (
  id TEXT PRIMARY KEY, source TEXT NOT NULL, source_sha TEXT NOT NULL,
  status TEXT NOT NULL, model TEXT NOT NULL, error TEXT,
  created_at TEXT NOT NULL, updated_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS rule_revisions (
  session_id TEXT NOT NULL, revision INTEGER NOT NULL, kind TEXT NOT NULL,
  draft TEXT, contract TEXT, extraction TEXT, base_revision INTEGER, note TEXT,
  ok INTEGER NOT NULL, created_at TEXT NOT NULL,
  PRIMARY KEY(session_id, revision));
CREATE TABLE IF NOT EXISTS rule_versions (
  session_id TEXT NOT NULL, version INTEGER NOT NULL, revision INTEGER NOT NULL,
  draft TEXT NOT NULL, compiled TEXT NOT NULL, draft_sha TEXT NOT NULL, source TEXT NOT NULL,
  confirmed_at TEXT NOT NULL, PRIMARY KEY(session_id, version));
CREATE TABLE IF NOT EXISTS rule_executions (
  execution_id TEXT PRIMARY KEY, session_id TEXT NOT NULL, version INTEGER NOT NULL,
  applicant TEXT NOT NULL, material TEXT NOT NULL, presence TEXT, result TEXT,
  status TEXT NOT NULL, error TEXT, model TEXT, created_at TEXT NOT NULL);
"""


class RuleStudioRepository:
    def __init__(self, path: Path):
        self.path = Path(path)

    def connect(self) -> sqlite3.Connection:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(self.path)
        conn.row_factory = sqlite3.Row
        conn.executescript(SCHEMA)
        conn.commit()
        return conn

    def recover(self) -> int:
        """Extraction runs synchronously; anything left 'extracting' died with the process."""
        with closing(self.connect()) as conn, conn:
            cursor = conn.execute(
                "UPDATE rule_sessions SET status='failed', error='interrupted', "
                "updated_at=datetime('now') WHERE status='extracting'")
            return cursor.rowcount

    def create_session(self, key: str, source: str, source_sha: str, model: str) -> None:
        with closing(self.connect()) as conn, conn:
            conn.execute(
                "INSERT INTO rule_sessions VALUES (?,?,?,?,?,NULL,datetime('now'),datetime('now'))",
                (key, source, source_sha, 'extracting', model))

    def set_status(self, key: str, status: str, error: str | None = None) -> None:
        with closing(self.connect()) as conn, conn:
            conn.execute(
                "UPDATE rule_sessions SET status=?, error=?, updated_at=datetime('now') WHERE id=?",
                (status, error, key))

    def touch_source(self, key: str, source: str, source_sha: str) -> None:
        with closing(self.connect()) as conn, conn:
            conn.execute(
                "UPDATE rule_sessions SET source=?, source_sha=?, updated_at=datetime('now') WHERE id=?",
                (source, source_sha, key))

    def add_revision(self, key: str, revision: int, kind: str, draft, contract, extraction,
                     base_revision, note, ok: bool) -> None:
        with closing(self.connect()) as conn, conn:
            conn.execute(
                "INSERT INTO rule_revisions VALUES (?,?,?,?,?,?,?,?,?,datetime('now'))",
                (key, revision, kind, json.dumps(draft, ensure_ascii=False),
                 json.dumps(contract, ensure_ascii=False),
                 json.dumps(extraction, ensure_ascii=False), base_revision, note, int(ok)))

    def add_version(self, key: str, version: int, revision: int, draft, compiled,
                    draft_sha: str, source: str) -> None:
        with closing(self.connect()) as conn, conn:
            conn.execute(
                "INSERT INTO rule_versions VALUES (?,?,?,?,?,?,?,datetime('now'))",
                (key, version, revision, json.dumps(draft, ensure_ascii=False),
                 json.dumps(compiled, ensure_ascii=False), draft_sha, source))

    def add_execution(self, execution_id: str, key: str, version: int, applicant: str,
                      material: str, presence, result, status: str, error, model) -> None:
        with closing(self.connect()) as conn, conn:
            conn.execute(
                "INSERT INTO rule_executions VALUES (?,?,?,?,?,?,?,?,?,?,datetime('now'))",
                (execution_id, key, version, applicant, material,
                 json.dumps(presence, ensure_ascii=False) if presence is not None else None,
                 json.dumps(result, ensure_ascii=False) if result is not None else None,
                 status, error, model))

    def session(self, key: str):
        with closing(self.connect()) as conn:
            row = conn.execute("SELECT * FROM rule_sessions WHERE id=?", (key,)).fetchone()
            if row is None:
                return None
            return {**dict(row),
                    'revisions': self._revisions(conn, key),
                    'versions': self._versions(conn, key),
                    'executions': self._executions(conn, key)}

    def sessions(self, limit: int = 30) -> list[dict]:
        with closing(self.connect()) as conn:
            rows = conn.execute(
                "SELECT s.*, (SELECT MAX(revision) FROM rule_revisions r WHERE r.session_id=s.id) AS latest_revision,"
                " (SELECT MAX(version) FROM rule_versions v WHERE v.session_id=s.id) AS latest_version"
                " FROM rule_sessions s ORDER BY s.updated_at DESC, s.rowid DESC LIMIT ?",
                (limit,)).fetchall()
        return [dict(row) for row in rows]

    def _revisions(self, conn, key):
        rows = conn.execute("SELECT * FROM rule_revisions WHERE session_id=? ORDER BY revision",
                            (key,)).fetchall()
        return [{**dict(row), 'draft': json.loads(row['draft']) if row['draft'] else None,
                 'contract': json.loads(row['contract']) if row['contract'] else None,
                 'extraction': json.loads(row['extraction']) if row['extraction'] else None,
                 'ok': bool(row['ok'])} for row in rows]

    def _versions(self, conn, key):
        rows = conn.execute("SELECT * FROM rule_versions WHERE session_id=? ORDER BY version",
                            (key,)).fetchall()
        return [{**dict(row), 'draft': json.loads(row['draft']),
                 'compiled': json.loads(row['compiled'])} for row in rows]

    def _executions(self, conn, key):
        rows = conn.execute("SELECT * FROM rule_executions WHERE session_id=? ORDER BY created_at DESC, rowid DESC",
                            (key,)).fetchall()
        return [{**dict(row),
                 'presence': json.loads(row['presence']) if row['presence'] else None,
                 'result': json.loads(row['result']) if row['result'] else None} for row in rows]
