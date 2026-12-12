"""Pair state, session leases and audited SQLite commands."""
from dataclasses import asdict, dataclass
from typing import Protocol

from .database import Database, WorkError

LEASE_SECONDS = 900


@dataclass(frozen=True)
class Decision:
    determination: str | None
    cleanup: bool
    comment: str


@dataclass(frozen=True)
class Pair:
    version: int
    revision: int | None
    reviewer: str | None
    original: Decision | None
    supervisor: str | None
    final: Decision | None
    owner: str | None
    mine: bool
    expires: float | None

    @property
    def effective(self):
        return self.final or self.original


class Repository(Protocol):
    actor: str
    role: str

    def reviewed(self, key: str) -> set[int]: ...
    def pending(self, key: str, size: int) -> set[int]: ...
    def claim_next(self, key: str, start: int, size: int) -> tuple[int, Pair]: ...
    def open_pair(self, key: str, pos: int, *, edit: bool = False) -> Pair: ...
    def inspect(self, key: str, pos: int) -> Pair: ...
    def save(self, key: str, pos: int, decision: Decision, expected: int) -> None: ...
    def last_save(self, key: str) -> int: ...
    def undo(self, key: str, expected: int) -> int | None: ...
    def release(self) -> None: ...
    def results(self, key: str) -> list[dict]: ...


def _review(db, key, pos):
    return db.execute("SELECT * FROM current_reviews WHERE dataset=? AND position=?",
                      (key, pos)).fetchone()


def _check(pair, expected):
    if pair.version != expected:
        raise WorkError("This pair changed. Refresh and check the latest review before retrying.")


class SQLiteStore(Database):
    def reviewed(self, key):
        with self.access() as db:
            return {row[0] for row in db.execute(
                "SELECT DISTINCT position FROM revisions WHERE dataset=? AND undone_at IS NULL",
                (key,),
            )}

    def _available(self, db, key, size):
        """Pairs are implicit in the imported file. Exclude saved rows and other sessions."""
        unavailable = db.execute(
            """SELECT position FROM revisions WHERE dataset=? AND undone_at IS NULL
               UNION ALL SELECT position FROM leases WHERE dataset=? AND session<>? AND expires>?""",
            (key, key, self.session, self.clock()),
        )
        available = set(range(size))
        available.difference_update(row[0] for row in unavailable)
        return available

    def pending(self, key, size):
        """Shared work for reviewers or outstanding referrals for supervisors."""
        with self.access("reviewer", "supervisor") as db:
            if self.role == "supervisor":
                return {r[0] for r in db.execute(
                    """SELECT r.position FROM current_reviews r
                       LEFT JOIN finals f USING(dataset,position)
                       WHERE r.dataset=? AND r.determination='needs_review' AND f.revision IS NULL""",
                    (key,),
                )}
            return self._available(db, key, size)

    def claim_next(self, key, start, size):
        """Choose and lock in one transaction, even when several reviewers arrive together."""
        with self.access("reviewer", write=True) as db:
            available = self._available(db, key, size)
            if available:
                pos = min(available, key=lambda i: (i - start - 1) % size)
            else:
                # Keep the comparison visible when the queue is finished or fully locked.
                pos = max(start, 0)
            return pos, self._open(db, key, pos)

    def _pair(self, db, key, pos):
        params = key, pos
        original = _review(db, key, pos)
        final = db.execute("SELECT * FROM finals WHERE dataset=? AND position=?", params).fetchone()
        lease = db.execute(
            "SELECT * FROM leases WHERE dataset=? AND position=? AND expires>?",
            (*params, self.clock()),
        ).fetchone()
        version = db.execute(
            "SELECT coalesce(max(id),0) FROM audit_events WHERE dataset=? AND position=?", params
        ).fetchone()[0]
        return Pair(
            version, original and original["id"],
            original and original["actor"],
            original and Decision(original["determination"], bool(original["cleanup"]), original["comment"]),
            final and final["supervisor"],
            final and Decision(final["determination"], bool(final["cleanup"]), final["reason"]),
            lease and lease["owner"], bool(lease and lease["session"] == self.session),
            lease and lease["expires"],
        )

    def inspect(self, key, pos):
        with self.access() as db:
            return self._pair(db, key, pos)

    def current(self, key, position):
        return self.inspect(key, position).effective

    def _release(self, db, *, expired=None):
        if expired is None:
            row = db.execute("SELECT * FROM leases WHERE session=?", (self.session,)).fetchone()
        else:
            row = db.execute(
                "SELECT * FROM leases WHERE dataset=? AND position=? AND expires<=?",
                (*expired, self.clock()),
            ).fetchone()
        if row:
            db.execute("DELETE FROM leases WHERE session=?", (row["session"],))
            action = "lock_expired" if row["expires"] <= self.clock() else "lock_released"
            self.log(db, row["dataset"], row["position"], action, owner=row["owner"])

    def release(self):
        with self.access(write=True) as db:
            self._release(db)

    def open_pair(self, key, pos, *, edit=False):
        """Move a tab's one lease. Browsing a completed review never blocks adjudication."""
        if self.role != "reviewer":
            return self.inspect(key, pos)
        with self.access("reviewer", write=True) as db:
            return self._open(db, key, pos, edit=edit)

    def _open(self, db, key, pos, *, edit=False):
        self._release(db)
        self._release(db, expired=(key, pos))
        pair = self._pair(db, key, pos)
        if pair.owner or pair.final:
            return pair
        if pair.original and (not edit or pair.reviewer != self.actor):
            return pair
        expires = self.clock() + LEASE_SECONDS
        db.execute("INSERT INTO leases VALUES (?,?,?,?,?)",
                   (key, pos, self.actor, self.session, expires))
        self.log(db, key, pos, "lock_acquired", expires=expires)
        return self._pair(db, key, pos)

    def save(self, key, position, decision, expected=None):
        with self.access("solo", "reviewer", write=True) as db:
            pair = self._pair(db, key, position)
            if pair.final:
                raise WorkError("This pair has a final supervisor decision.")
            if self.role == "reviewer" and (not pair.mine or pair.reviewer not in (None, self.actor)):
                raise WorkError("No active lock for this tab. Refresh and check the pair before saving.")
            if expected is not None:
                _check(pair, expected)
            revision = db.execute(
                """INSERT INTO revisions(dataset, position, determination, cleanup, comment, actor)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                (key, position, decision.determination, decision.cleanup, decision.comment, self.actor),
            ).lastrowid
            self.log(db, key, position, "review_saved", revision=revision, **asdict(decision))
            self._release(db)

    def last_save(self, key):
        with self.access() as db:
            return db.execute(
                """SELECT coalesce(max(id),0) FROM revisions
                   WHERE dataset=? AND actor=? AND undone_at IS NULL""", (key, self.actor),
            ).fetchone()[0]

    def undo(self, key, expected=None):
        with self.access("solo", "reviewer", write=True) as db:
            last = db.execute(
                """SELECT id, position FROM revisions
                   WHERE dataset=? AND actor=? AND undone_at IS NULL ORDER BY id DESC LIMIT 1""",
                (key, self.actor),
            ).fetchone()
            if expected is not None and expected != (last["id"] if last else 0):
                raise WorkError("Your review history changed in another tab. Check before undoing.")
            if not last:
                return None
            pos = last["position"]
            pair = self._pair(db, key, pos)
            if (pair.final or (pair.owner and not pair.mine)
                    or pair.revision != last["id"]):
                raise WorkError("Your last review is locked, finalized or superseded.")
            self._release(db, expired=(key, pos))
            db.execute("UPDATE revisions SET undone_at=CURRENT_TIMESTAMP WHERE id=?", (last["id"],))
            prior = _review(db, key, pos)
            self.log(db, key, pos, "review_undone", revision=last["id"],
                     restored=prior and prior["id"])
            if self.role == "reviewer":
                # Release the old tab lock and reclaim any newly unreviewed pair atomically.
                self._open(db, key, pos)
            return pos

    def workload(self, key):
        with self.access("supervisor") as db:
            return [dict(row) for row in db.execute(
                """SELECT u.name AS reviewer, count(r.id) AS reviewed,
                          (SELECT count(*) FROM leases l WHERE l.dataset=?
                           AND l.owner=u.name AND l.expires>?) AS active_locks
                   FROM accounts u LEFT JOIN current_reviews r ON r.actor=u.name AND r.dataset=?
                   WHERE u.role='reviewer' GROUP BY u.name ORDER BY u.name""",
                (key, self.clock(), key),
            )]

    def adjudicate(self, key, pos, decision, expected):
        if decision.determination not in ("match", "non_match") or not decision.comment.strip():
            raise WorkError("Choose a final match decision and enter a reason.")
        with self.access("supervisor", write=True) as db:
            pair = self._pair(db, key, pos)
            _check(pair, expected)
            if pair.owner or pair.final or not pair.original or pair.reviewer == self.actor:
                raise WorkError("Choose an unlocked, reviewed pair without a final decision.")
            self._release(db, expired=(key, pos))
            revision = _review(db, key, pos)["id"]
            db.execute(
                """INSERT INTO finals(dataset,position,revision,supervisor,determination,cleanup,reason)
                   VALUES (?,?,?,?,?,?,?)""",
                (key, pos, revision, self.actor, decision.determination,
                 decision.cleanup, decision.comment),
            )
            self.log(db, key, pos, "supervisor_decision", revision=revision, **asdict(decision))

    def reopen(self, key, pos, reason, expected):
        with self.access("supervisor", write=True) as db:
            pair = self._pair(db, key, pos)
            _check(pair, expected)
            if not pair.final or not reason.strip():
                raise WorkError("A final decision and a reopening reason are required.")
            db.execute("DELETE FROM finals WHERE dataset=? AND position=?", (key, pos))
            self.log(db, key, pos, "reopened", reason=reason)

    def results(self, key):
        with self.access() as db:
            return [dict(row) for row in db.execute(
                """SELECT r.position, coalesce(f.determination,r.determination) AS determination,
                          coalesce(f.cleanup,r.cleanup) AS cleanup, r.comment, r.reviewed_at,
                          a.assignee, r.actor AS reviewer, r.determination AS reviewer_determination,
                          r.cleanup AS reviewer_cleanup, f.supervisor,
                          f.determination AS supervisor_determination, f.cleanup AS supervisor_cleanup,
                          f.reason AS supervisor_reason, f.decided_at AS supervisor_at
                   FROM current_reviews r LEFT JOIN finals f USING(dataset,position)
                   LEFT JOIN assignments a USING(dataset,position)
                   WHERE r.dataset=? ORDER BY r.position""", (key,)
            )]
