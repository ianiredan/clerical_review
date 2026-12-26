"""SQLite schema, per-session identity and transaction boundaries."""
import hashlib
import hmac
import json
import os
import re
import secrets
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path


class WorkError(Exception):
    """An expected workflow conflict with a message safe to display."""


class QueueChanged(WorkError):
    """The queue was edited, removed or republished while a user was working."""


def publication_version(db, dataset):
    """Use the latest immutable queue event as an optimistic concurrency token."""
    row = db.execute("""SELECT coalesce((SELECT max(id) FROM audit_events
                      WHERE dataset=q.dataset AND position=-1), 0)
                      FROM shared_queues q WHERE q.dataset=?""", (dataset,)).fetchone()
    return row[0] if row else None


def current_publication(db, queue):
    """A re-upload after deletion must never inherit an earlier tab's drafts."""
    version = publication_version(db, queue.key)
    if version != queue.publication and db.execute(
        """SELECT 1 FROM audit_events WHERE dataset=? AND position=-1
           AND action='queue_deleted' AND id>?""", (queue.key, queue.publication)
    ).fetchone():
        return None
    return version


def check_publication(db, dataset, expected):
    """Reject stale writes, including after a delete and identical republication."""
    current = publication_version(db, dataset)
    if current is None:
        raise QueueChanged("Queue unavailable. Refresh the list and choose another queue.")
    if current != expected:
        raise QueueChanged("The queue changed. Reopen it and check the latest settings.")


def database_path():
    default = Path(__file__).resolve().parents[1] / "local" / "decisions.sqlite3"
    return Path(os.environ.get("REVIEW_DB", default)).expanduser()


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
CREATE TABLE IF NOT EXISTS accounts (
    name TEXT PRIMARY KEY, role TEXT NOT NULL CHECK(role IN ('reviewer','supervisor')),
    salt BLOB NOT NULL, digest BLOB NOT NULL
);
CREATE TABLE IF NOT EXISTS last_imports (
    actor TEXT PRIMARY KEY REFERENCES accounts(name) ON DELETE CASCADE,
    payload BLOB NOT NULL
);
CREATE TABLE IF NOT EXISTS shared_queues (
    dataset TEXT PRIMARY KEY,
    title TEXT NOT NULL, title_key TEXT NOT NULL UNIQUE,
    publisher TEXT NOT NULL REFERENCES accounts(name),
    published_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
    pair_count INTEGER NOT NULL CHECK(pair_count > 0),
    key_digest BLOB NOT NULL, payload BLOB NOT NULL
);
CREATE TABLE IF NOT EXISTS queue_choices (
    actor TEXT PRIMARY KEY REFERENCES accounts(name) ON DELETE CASCADE,
    dataset TEXT NOT NULL REFERENCES shared_queues(dataset) ON DELETE CASCADE
);
CREATE TABLE IF NOT EXISTS assignments (
    dataset TEXT NOT NULL, position INTEGER NOT NULL CHECK(position >= 0),
    assignee TEXT NOT NULL REFERENCES accounts(name), PRIMARY KEY(dataset, position)
);
CREATE TABLE IF NOT EXISTS leases (
    dataset TEXT NOT NULL, position INTEGER NOT NULL, owner TEXT NOT NULL,
    session TEXT NOT NULL UNIQUE, expires REAL NOT NULL, PRIMARY KEY(dataset, position)
);
CREATE TABLE IF NOT EXISTS finals (
    dataset TEXT NOT NULL, position INTEGER NOT NULL,
    revision INTEGER NOT NULL REFERENCES revisions(id),
    supervisor TEXT NOT NULL REFERENCES accounts(name),
    determination TEXT NOT NULL CHECK(determination IN ('match','non_match')),
    cleanup INTEGER NOT NULL CHECK(cleanup IN (0,1)), reason TEXT NOT NULL,
    decided_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
    PRIMARY KEY(dataset, position)
);
CREATE TABLE IF NOT EXISTS audit_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    occurred_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
    actor TEXT NOT NULL, dataset TEXT NOT NULL, position INTEGER NOT NULL,
    action TEXT NOT NULL, details TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS pair_events ON audit_events(dataset, position, id);
CREATE TRIGGER IF NOT EXISTS immutable_update BEFORE UPDATE ON audit_events
BEGIN SELECT RAISE(ABORT, 'Immutable audit event'); END;
CREATE TRIGGER IF NOT EXISTS immutable_delete BEFORE DELETE ON audit_events
BEGIN SELECT RAISE(ABORT, 'Immutable audit event'); END;
CREATE TRIGGER IF NOT EXISTS immutable_replace BEFORE INSERT ON audit_events
WHEN EXISTS (SELECT 1 FROM audit_events WHERE id=NEW.id)
BEGIN SELECT RAISE(ABORT, 'Immutable audit event'); END;
CREATE VIEW IF NOT EXISTS current_reviews AS
    SELECT r.* FROM revisions r WHERE undone_at IS NULL AND NOT EXISTS (
        SELECT 1 FROM revisions newer WHERE newer.dataset=r.dataset
        AND newer.position=r.position AND newer.undone_at IS NULL AND newer.id>r.id
    );
"""


def _digest(password, salt):
    return hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 600_000)


def create_account(path, name, role, password):
    """Local operator command only. The Streamlit app cannot provision accounts."""
    if not re.fullmatch(r"[a-z][a-z0-9._-]{0,39}", name) or name == "local":
        raise WorkError("Use a lowercase username starting with a letter, excluding local.")
    if role not in ("supervisor", "reviewer") or len(password) < 12:
        raise WorkError("Choose a reviewer or supervisor and a password of at least 12 characters.")
    salt = secrets.token_bytes(16)
    digest = _digest(password, salt)
    with Database(path).connection(write=True) as db:
        if role != "supervisor" and not db.execute(
            "SELECT 1 FROM accounts WHERE role='supervisor'"
        ).fetchone():
            raise WorkError("Create a supervisor first.")
        if db.execute("SELECT 1 FROM accounts WHERE name=?", (name,)).fetchone():
            raise WorkError("That account already exists.")
        db.execute("INSERT INTO accounts VALUES (?,?,?,?)", (name, role, salt, digest))


class Database:
    def __init__(self, path: Path, *, clock=time.time):
        self.path = path
        self.clock = clock
        self.session = secrets.token_hex(24)
        self.actor = "local"
        self.role = "solo"
        self.import_key = None
        self.credential = None
        self.publications = {}
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        with self.connection() as db:
            db.executescript("BEGIN IMMEDIATE;\n" + SCHEMA)
            columns = {r["name"] for r in db.execute("PRAGMA table_info(revisions)")}
            if "actor" not in columns:
                db.execute("ALTER TABLE revisions ADD COLUMN actor TEXT NOT NULL DEFAULT 'local'")
            if "batch_id" not in columns:
                db.execute("ALTER TABLE revisions ADD COLUMN batch_id TEXT")
            db.execute("""CREATE INDEX IF NOT EXISTS batch_history ON revisions(batch_id)
                          WHERE batch_id IS NOT NULL""")
            if db.execute("SELECT 1 FROM accounts LIMIT 1").fetchone():
                self.role = None

    @contextmanager
    def connection(self, *, write=False):
        db = sqlite3.connect(self.path, timeout=5)
        db.row_factory = sqlite3.Row
        try:
            db.execute("PRAGMA foreign_keys=ON")
            if write:
                db.execute("BEGIN IMMEDIATE")
            with db:
                yield db
        finally:
            db.close()

    def login(self, name, password):
        if self.role is not None:
            raise WorkError("Sign out before changing accounts.")
        with self.connection() as db:
            user = db.execute("SELECT * FROM accounts WHERE name=?", (name,)).fetchone()
        candidate = _digest(password, user["salt"] if user else bytes(16))
        if not user or not hmac.compare_digest(user["digest"], candidate):
            raise WorkError("Incorrect username or password.")
        # Separate the file encryption key from the stored password verifier.
        self.import_key = _digest(password, b"pairwise/import/v1/" + user["salt"])
        self.credential = self._fingerprint(user)
        self.actor, self.role = user["name"], user["role"]

    @staticmethod
    def _fingerprint(user):
        return hashlib.sha256(user["salt"] + user["digest"]).digest()

    def invalidate(self):
        self.role = self.credential = self.import_key = None

    def authorized(self, db):
        if self.role == "solo":
            return not db.execute("SELECT 1 FROM accounts LIMIT 1").fetchone()
        user = db.execute(
            "SELECT salt,digest FROM accounts WHERE name=? AND role=?", (self.actor, self.role)
        ).fetchone()
        return bool(user and self.credential == self._fingerprint(user))

    @contextmanager
    def access(self, *roles, write=False, dataset=None):
        with self.connection(write=write) as db:
            if not write:
                db.execute("BEGIN")
            if not self.authorized(db):
                raise WorkError("Sign in again to continue.")
            if roles and self.role not in roles:
                raise WorkError("Your role cannot perform this action.")
            if dataset in self.publications:
                check_publication(db, dataset, self.publications[dataset])
            yield db

    def log(self, db, key, pos, action, **details):
        db.execute("""INSERT INTO audit_events(actor,dataset,position,action,details)
                      VALUES (?,?,?,?,?)""",
                   (self.actor, key, pos, action, json.dumps(details, ensure_ascii=False)))

    def history(self, key, pos):
        with self.access() as db:
            return [{**row, "details": json.loads(row["details"])} for row in db.execute(
                "SELECT * FROM audit_events WHERE dataset=? AND position=? ORDER BY id DESC",
                (key, pos),
            )]
