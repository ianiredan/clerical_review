"""Pair state, session leases and audited SQLite commands."""
from dataclasses import asdict, dataclass
from typing import Iterable, Protocol
from uuid import uuid4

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
    def available(self):
        return not self.effective and (not self.owner or self.mine)

    @property
    def effective(self):
        return self.final or self.original


class Repository(Protocol):
    actor: str
    role: str

    def reviewed(self, key: str) -> set[int]: ...
    def pending(self, key: str, size: int) -> set[int]: ...
    def claim_next(self, key: str, start: int, size: int,
                   allowed: frozenset[int] | None = None) -> tuple[int, Pair]: ...
    def open_pair(self, key: str, pos: int, *, edit: bool = False) -> Pair: ...
    def inspect(self, key: str, pos: int) -> Pair: ...
    def save(self, key: str, pos: int, decision: Decision, expected: int) -> None: ...
    def inspect_many(self, key: str, positions: Iterable[int]) -> dict[int, Pair]: ...
    def save_batch(self, key: str, label: str, decisions: dict[int, Decision],
                   snapshot: dict[int, Pair]) -> None: ...
    def last_action(self, key: str, allowed: frozenset[int] | None = None) -> tuple[int, int]: ...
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

    def _available(self, db, key, size, allowed=None):
        """Pairs are implicit in the imported file. Exclude saved rows and other sessions."""
        unavailable = db.execute(
            """SELECT position FROM revisions WHERE dataset=? AND undone_at IS NULL
               UNION ALL SELECT position FROM leases WHERE dataset=? AND session<>? AND expires>?""",
            (key, key, self.session, self.clock()),
        )
        available = set(range(size) if allowed is None else allowed)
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

    def claim_next(self, key, start, size, allowed=None):
        """Choose and lock in one transaction, even when several reviewers arrive together."""
        with self.access("reviewer", write=True, dataset=key) as db:
            available = self._available(db, key, size, allowed)
            if available:
                pos = min(available, key=lambda i: (i - start - 1) % size)
            else:
                # Keep the comparison visible when the queue is finished or fully locked.
                pos = max(start, 0)
                if allowed is not None and pos not in allowed:
                    pos = min(allowed)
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

    def inspect_many(self, key, positions):
        with self.access() as db:
            return {pos: self._pair(db, key, pos) for pos in positions}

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
        with self.access("reviewer", write=True, dataset=key) as db:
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
        with self.access("solo", "reviewer", write=True, dataset=key) as db:
            pair = self._pair(db, key, position)
            if pair.final:
                raise WorkError("This pair has a final supervisor decision.")
            if self.role == "reviewer" and (not pair.mine or pair.reviewer not in (None, self.actor)):
                raise WorkError("No active lock for this tab. Refresh and check the pair before saving.")
            if expected is not None:
                _check(pair, expected)
            self._record(db, key, position, decision)
            self._release(db)

    def _record(self, db, key, pos, decision, **context):
        revision = db.execute(
            """INSERT INTO revisions(dataset,position,determination,cleanup,comment,actor,batch_id)
               VALUES (?,?,?,?,?,?,?)""",
            (key, pos, decision.determination, decision.cleanup, decision.comment,
             self.actor, context.get("batch_id")),
        ).lastrowid
        self.log(db, key, pos, "review_saved", revision=revision, **asdict(decision), **context)

    def save_batch(self, key, label, decisions, snapshot):
        """Lock the database only for the write. Validate the entire preview before saving."""
        if not decisions or not decisions.keys() <= snapshot.keys():
            raise WorkError("The cluster selection changed. Reopen the cluster.")
        with self.access("solo", "reviewer", write=True, dataset=key) as db:
            for pos, previous in snapshot.items():
                pair = self._pair(db, key, pos)
                if pair != previous:
                    raise WorkError(f"Pair {pos+1} changed or its lock expired. Nothing saved. "
                                    "Refresh the cluster and check the latest decisions.")
                available = pair.available
                if available != (pos in decisions) or (
                    available and decisions[pos].determination not in ("match", "non_match")
                ):
                    raise WorkError("The cluster selection changed. Nothing saved.")
            batch_id = uuid4().hex
            for pos, decision in decisions.items():
                self._release(db, expired=(key, pos))
                self._record(db, key, pos, decision, batch_id=batch_id, cluster=label)
            self._release(db)

    def _latest(self, db, key):
        return db.execute(
            """SELECT id, position, batch_id FROM revisions
               WHERE dataset=? AND actor=? AND undone_at IS NULL ORDER BY id DESC LIMIT 1""",
            (key, self.actor),
        ).fetchone()

    def last_action(self, key, allowed=None):
        """Disable undo if any part of the last save lies outside the current filter."""
        with self.access() as db:
            last = self._latest(db, key)
            if not last or (allowed is not None and last["position"] not in allowed):
                return 0, 0
            size = 1
            if last["batch_id"]:
                positions = db.execute("SELECT position FROM revisions WHERE batch_id=?",
                                       (last["batch_id"],)).fetchall()
                if allowed is not None and any(row[0] not in allowed for row in positions):
                    return 0, 0
                size = len(positions)
            return last["id"], size

    def undo(self, key, expected=None):
        with self.access("solo", "reviewer", write=True, dataset=key) as db:
            last = self._latest(db, key)
            if expected is not None and expected != (last["id"] if last else 0):
                raise WorkError("Your review history changed in another tab. Check before undoing.")
            if not last:
                return None
            rows = [last]
            context = {}
            if last["batch_id"]:
                rows = db.execute(
                    """SELECT id, position FROM revisions WHERE batch_id=? AND dataset=?
                       AND actor=? ORDER BY id""", (last["batch_id"], key, self.actor),
                ).fetchall()
                context = {"batch_id": last["batch_id"]}
            for row in rows:
                pair = self._pair(db, key, row["position"])
                if pair.final or (pair.owner and not pair.mine) or pair.revision != row["id"]:
                    raise WorkError("Your last review is locked, finalized or superseded.")
            for row in rows:
                pos = row["position"]
                self._release(db, expired=(key, pos))
                db.execute("UPDATE revisions SET undone_at=CURRENT_TIMESTAMP WHERE id=?", (row["id"],))
                prior = _review(db, key, pos)
                self.log(db, key, pos, "review_undone", revision=row["id"],
                         restored=prior and prior["id"], **context)
            first = rows[0]["position"]
            if self.role == "reviewer":
                self._open(db, key, first)
            return first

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
        with self.access("supervisor", write=True, dataset=key) as db:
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
        with self.access("supervisor", write=True, dataset=key) as db:
            pair = self._pair(db, key, pos)
            _check(pair, expected)
            if not pair.final or not reason.strip():
                raise WorkError("A final decision and a reopening reason are required.")
            db.execute("DELETE FROM finals WHERE dataset=? AND position=?", (key, pos))
            self.log(db, key, pos, "reopened", reason=reason)

    def results(self, key):
        with self.access(dataset=key) as db:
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
