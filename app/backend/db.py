"""Conversation storage: plain ``sqlite3``, one file, migrations in a list.

Why plain sqlite3 and not an ORM: the whole schema is four tables and the queries are a dozen
statements, so an ORM would add a dependency and a mapping layer without removing any work.
Why a migration list and not Alembic: the same reason, plus the migration path must be
re-runnable on a fresh machine with one command. ``MIGRATIONS`` is append-only; each entry
runs once and is recorded in ``schema_migrations``.

An answer is stored as the JSON payload the API returned (segments + verified citations), so
reopening a conversation shows exactly what was shown when it was generated - re-running the
pipeline later could produce a different answer, and history must not silently rewrite itself.
"""
from __future__ import annotations

import json
import sqlite3
import threading
import time
import uuid
from contextlib import contextmanager
from pathlib import Path

SCHEMA_VERSION_TABLE = """
CREATE TABLE IF NOT EXISTS schema_migrations (
    version    INTEGER PRIMARY KEY,
    applied_at TEXT NOT NULL
)"""

MIGRATIONS: list[tuple[int, str]] = [
    (1, """
    CREATE TABLE conversations (
        id         TEXT PRIMARY KEY,
        title      TEXT NOT NULL,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
    );
    CREATE TABLE messages (
        id              TEXT PRIMARY KEY,
        conversation_id TEXT NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
        position        INTEGER NOT NULL,
        role            TEXT NOT NULL CHECK (role IN ('user', 'assistant')),
        text            TEXT NOT NULL DEFAULT '',
        payload         TEXT NOT NULL DEFAULT '{}',
        status          TEXT NOT NULL DEFAULT '',
        seconds         REAL NOT NULL DEFAULT 0,
        created_at      TEXT NOT NULL
    );
    CREATE INDEX idx_messages_conversation ON messages(conversation_id, position);
    CREATE TABLE feedback (
        id         TEXT PRIMARY KEY,
        message_id TEXT NOT NULL REFERENCES messages(id) ON DELETE CASCADE,
        rating     TEXT NOT NULL CHECK (rating IN ('up', 'down')),
        comment    TEXT NOT NULL DEFAULT '',
        created_at TEXT NOT NULL
    );
    CREATE UNIQUE INDEX idx_feedback_message ON feedback(message_id);
    """),
]


def now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime())


def new_id() -> str:
    return uuid.uuid4().hex[:16]


class Database:
    """One SQLite file. Thread-safe by a single lock around every write."""

    def __init__(self, path: Path | str):
        self.path = Path(path)
        if str(self.path) != ":memory:":
            self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(self.path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA foreign_keys = ON")
        self._conn.execute("PRAGMA journal_mode = WAL")
        self.migrate()

    # ---- schema ----------------------------------------------------------------------
    def migrate(self) -> list[int]:
        """Apply the pending migrations, in order. Returns the versions applied."""
        applied: list[int] = []
        with self._lock:
            self._conn.execute(SCHEMA_VERSION_TABLE)
            done = {r["version"] for r in self._conn.execute(
                "SELECT version FROM schema_migrations")}
            for version, sql in MIGRATIONS:
                if version in done:
                    continue
                self._conn.executescript(sql)
                self._conn.execute(
                    "INSERT INTO schema_migrations (version, applied_at) VALUES (?, ?)",
                    (version, now()))
                applied.append(version)
            self._conn.commit()
        return applied

    @property
    def version(self) -> int:
        row = self._conn.execute("SELECT MAX(version) AS v FROM schema_migrations").fetchone()
        return int(row["v"] or 0)

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    @contextmanager
    def write(self):
        with self._lock:
            try:
                yield self._conn
                self._conn.commit()
            except Exception:
                self._conn.rollback()
                raise

    # ---- conversations ---------------------------------------------------------------
    def create_conversation(self, title: str, conversation_id: str | None = None) -> str:
        cid = conversation_id or new_id()
        stamp = now()
        with self.write() as conn:
            conn.execute("INSERT INTO conversations (id, title, created_at, updated_at) "
                         "VALUES (?, ?, ?, ?)", (cid, title, stamp, stamp))
        return cid

    def conversation(self, cid: str) -> dict | None:
        row = self._conn.execute("SELECT * FROM conversations WHERE id = ?", (cid,)).fetchone()
        return dict(row) if row else None

    def list_conversations(self, limit: int = 100) -> list[dict]:
        rows = self._conn.execute(
            """SELECT c.*, COUNT(m.id) AS message_count,
                      MAX(CASE WHEN m.role = 'user' THEN m.text END) AS last_question
               FROM conversations c LEFT JOIN messages m ON m.conversation_id = c.id
               GROUP BY c.id ORDER BY c.updated_at DESC, c.created_at DESC LIMIT ?""",
            (limit,)).fetchall()
        return [dict(r) for r in rows]

    def rename_conversation(self, cid: str, title: str) -> bool:
        with self.write() as conn:
            cur = conn.execute("UPDATE conversations SET title = ?, updated_at = ? "
                               "WHERE id = ?", (title, now(), cid))
        return cur.rowcount > 0

    def delete_conversation(self, cid: str) -> bool:
        with self.write() as conn:
            cur = conn.execute("DELETE FROM conversations WHERE id = ?", (cid,))
        return cur.rowcount > 0

    def touch(self, cid: str) -> None:
        with self.write() as conn:
            conn.execute("UPDATE conversations SET updated_at = ? WHERE id = ?", (now(), cid))

    # ---- messages --------------------------------------------------------------------
    def add_message(self, cid: str, role: str, text: str, payload: dict | None = None,
                    status: str = "", seconds: float = 0.0,
                    message_id: str | None = None) -> dict:
        mid = message_id or new_id()
        stamp = now()
        with self.write() as conn:
            pos = conn.execute("SELECT COALESCE(MAX(position), -1) + 1 AS p FROM messages "
                               "WHERE conversation_id = ?", (cid,)).fetchone()["p"]
            conn.execute(
                """INSERT INTO messages (id, conversation_id, position, role, text, payload,
                                         status, seconds, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (mid, cid, pos, role, text, json.dumps(payload or {}, ensure_ascii=False),
                 status, seconds, stamp))
            conn.execute("UPDATE conversations SET updated_at = ? WHERE id = ?", (stamp, cid))
        return {"id": mid, "conversation_id": cid, "position": pos, "role": role,
                "text": text, "payload": payload or {}, "status": status,
                "seconds": seconds, "created_at": stamp}

    def messages(self, cid: str) -> list[dict]:
        rows = self._conn.execute(
            """SELECT m.*, f.rating AS feedback_rating, f.comment AS feedback_comment
               FROM messages m LEFT JOIN feedback f ON f.message_id = m.id
               WHERE m.conversation_id = ? ORDER BY m.position""", (cid,)).fetchall()
        out = []
        for row in rows:
            item = dict(row)
            item["payload"] = json.loads(item.get("payload") or "{}")
            out.append(item)
        return out

    def message(self, mid: str) -> dict | None:
        row = self._conn.execute("SELECT * FROM messages WHERE id = ?", (mid,)).fetchone()
        if not row:
            return None
        item = dict(row)
        item["payload"] = json.loads(item.get("payload") or "{}")
        return item

    def history_for(self, cid: str, turns: int) -> list[dict]:
        """The last ``turns`` exchanges as ``answer()`` expects them: role + plain text.

        Refusals are included: "the previous question could not be answered" is context a
        follow-up rewrite needs. Only the visible text is passed, never the citations.
        """
        rows = self.messages(cid)
        keep = rows[-(turns * 2):] if turns > 0 else []
        return [{"role": r["role"], "content": r["text"]} for r in keep if r["text"]]

    # ---- feedback --------------------------------------------------------------------
    def set_feedback(self, mid: str, rating: str, comment: str = "") -> dict:
        fid = new_id()
        stamp = now()
        with self.write() as conn:
            conn.execute(
                """INSERT INTO feedback (id, message_id, rating, comment, created_at)
                   VALUES (?, ?, ?, ?, ?)
                   ON CONFLICT(message_id) DO UPDATE SET
                       rating = excluded.rating, comment = excluded.comment,
                       created_at = excluded.created_at""",
                (fid, mid, rating, comment, stamp))
        return {"message_id": mid, "rating": rating, "comment": comment, "created_at": stamp}

    def feedback_of(self, mid: str) -> dict | None:
        row = self._conn.execute("SELECT * FROM feedback WHERE message_id = ?",
                                 (mid,)).fetchone()
        return dict(row) if row else None

    def feedback_counts(self) -> dict:
        rows = self._conn.execute(
            "SELECT rating, COUNT(*) AS n FROM feedback GROUP BY rating").fetchall()
        return {r["rating"]: r["n"] for r in rows}
