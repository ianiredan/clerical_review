"""SQLite adapter. Each save adds a revision. Undo exposes the previous revision."""
import sqlite3
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol


@dataclass(frozen=True)
class Decision:
    determination: str | None
    cleanup: bool
    comment: str


class Repository(Protocol):
    def reviewed(self, key: str) -> set[int]: ...
    def current(self, key: str, position: int) -> Decision | None: ...
    def save(self, key: str, position: int, decision: Decision) -> None: ...
    def undo(self, key: str) -> int | None: ...
    def results(self, key: str) -> list[dict]: ...


SCHEMA = """
CREATE TABLE IF NOT EXISTS revisions (
    id INTEGER PRIMARY KEY,
    dataset TEXT NOT NULL,
    position INTEGER NOT NULL CHECK(position >= 0),
    determination TEXT CHECK(determination IN ('match', 'non_match', 'needs_review')),
    cleanup INTEGER NOT NULL CHECK(cleanup IN (0, 1)),
    comment TEXT NOT NULL,
    reviewed_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
    undone_at TEXT,
    CHECK(determination IS NOT NULL OR cleanup = 1)
);
CREATE INDEX IF NOT EXISTS active_pair ON revisions(dataset, position, id)
    WHERE undone_at IS NULL;
CREATE INDEX IF NOT EXISTS active_history ON revisions(dataset, id)
    WHERE undone_at IS NULL;
"""


class SQLiteStore:
    def __init__(self, path: Path):
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        with self.connection() as db:
            db.executescript(SCHEMA)

    @contextmanager
    def connection(self):
        db = sqlite3.connect(self.path, timeout=5)
        db.row_factory = sqlite3.Row
        try:
            with db:
                yield db
        finally:
            db.close()

    def reviewed(self, key):
        with self.connection() as db:
            return {row[0] for row in db.execute(
                "SELECT DISTINCT position FROM revisions WHERE dataset=? AND undone_at IS NULL",
                (key,),
            )}

    def current(self, key, position):
        with self.connection() as db:
            row = db.execute(
                """SELECT determination, cleanup, comment FROM revisions
                   WHERE dataset=? AND position=? AND undone_at IS NULL
                   ORDER BY id DESC LIMIT 1""", (key, position)
            ).fetchone()
        return Decision(row[0], bool(row[1]), row[2]) if row else None

    def save(self, key, position, decision):
        with self.connection() as db:
            db.execute(
                """INSERT INTO revisions(dataset, position, determination, cleanup, comment)
                   VALUES (?, ?, ?, ?, ?)""",
                (key, position, decision.determination, decision.cleanup, decision.comment),
            )

    def undo(self, key):
        with self.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            last = db.execute(
                """SELECT id, position FROM revisions WHERE dataset=? AND undone_at IS NULL
                   ORDER BY id DESC LIMIT 1""", (key,)
            ).fetchone()
            if not last:
                return None
            db.execute("UPDATE revisions SET undone_at=CURRENT_TIMESTAMP WHERE id=?", (last["id"],))
            return last["position"]

    def results(self, key):
        with self.connection() as db:
            return [dict(row) for row in db.execute(
                """SELECT position, determination, cleanup, comment, reviewed_at
                   FROM revisions WHERE id IN (
                     SELECT max(id) FROM revisions
                     WHERE dataset=? AND undone_at IS NULL GROUP BY position
                   ) ORDER BY position""", (key,)
            )]
