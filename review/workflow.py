"""Session-level actions. The repository owns all durable state."""
from dataclasses import dataclass, field

import pandas as pd

from .batch import Batch, internal_positions
from .clusters import Cluster, Membership
from .database import WorkError
from .comparison import source_text
from .ingest import Queue
from .store import Decision, Pair, Repository

LABELS = {"match": "Match", "non_match": "Non-match", "needs_review": "Needs review"}


@dataclass
class Review:
    queue: Queue
    store: Repository
    membership: Membership = field(init=False)
    reviewed: set[int] = field(init=False)
    pair: Pair = field(init=False)
    pending: set[int] = field(init=False, default_factory=set)
    undo_target: int = field(init=False)
    undo_size: int = field(init=False)
    position: int = 0
    notice: str = ""
    version: int = 0

    def __post_init__(self):
        self.membership = Membership(self.queue)
        self._advance(-1)

    @property
    def decision(self):
        return self.pair.effective

    @property
    def editable(self):
        return self.store.role == "solo" or self.pair.mine

    def _progress(self):
        key = self.queue.key
        self.reviewed = self.store.reviewed(key)
        self.undo_target, self.undo_size = self.store.last_action(key)
        if self.store.role != "solo":
            self.pending = self.store.pending(key, len(self.queue))

    def refresh(self):
        self._progress()
        self.pair = self.store.inspect(self.queue.key, self.position)
        self.version += 1

    def _open(self, position, *, edit=False):
        self.pair = self.store.open_pair(self.queue.key, position, edit=edit)
        self.position = position

    def _advance(self, start):
        size = len(self.queue)
        if self.store.role == "reviewer":
            self.position, self.pair = self.store.claim_next(self.queue.key, start, size)
            self._progress()
            return
        self._progress()
        if self.store.role == "solo":
            if len(self.reviewed) == size:
                self.pair = self.store.inspect(self.queue.key, self.position)
                return
            for step in range(1, size + 1):
                candidate = (start + step) % size
                if candidate not in self.reviewed:
                    return self._open(candidate)
        elif self.pending:
            candidate = min(self.pending, key=lambda pos: (pos - start - 1) % size)
            return self._open(candidate)
        self._open(self.position)

    def preview_cluster(self, cluster: Cluster) -> Batch:
        if cluster.label not in self.membership.labels(self.position):
            raise WorkError("Open the cluster from a pair in this queue.")
        key = self.queue.key
        pairs = self.store.inspect_many(key, internal_positions(cluster))
        return Batch(key, cluster.label, self.position, pairs)

    def decide_cluster(self, batch: Batch, matches: list[int], none: bool, drafts: dict):
        if (batch.key != self.queue.key or batch.origin != self.position
                or batch.label not in self.membership.labels(self.position)
                or set(batch.pairs) != {pos for pos in self.membership.positions[batch.label]
                                        if self.membership.sides[pos] == (batch.label, batch.label)}):
            raise WorkError("The queue changed. Reopen the cluster.")
        decisions = batch.decisions(matches, none, drafts)
        self.store.save_batch(batch.key, batch.label, decisions, batch.pairs)
        for pos in decisions:
            drafts.pop(pos, None)
        count = sum(d.determination == "match" for d in decisions.values())
        other = len(decisions) - count
        self.notice = (f"Cluster saved · {count} {'match' if count == 1 else 'matches'} · "
                       f"{other} {'non-match' if other == 1 else 'non-matches'}")
        self.version += 1
        self._advance(self.position)

    def act(self, action: str, comment: str = "", cleanup: bool = False,
            *, pair_number: int | None = None):
        self.notice = ""
        key = self.queue.key
        if action in LABELS or action == "cleanup":
            if action == "cleanup":
                previous = self.decision
                determination = previous.determination if previous else None
                cleanup = True
            else:
                determination = action
            self.store.save(key, self.position, Decision(determination, cleanup, comment),
                            self.pair.version)
            self.reviewed.add(self.position)
            self.notice = f"Saved pair {self.position + 1}"
            self._advance(self.position)
        elif action == "undo":
            size = self.undo_size
            previous = self.store.undo(key, self.undo_target)
            if previous is not None:
                self.position = previous
                self.pair = self.store.inspect(key, previous)
                self._progress()
                self.notice = (f"Undid {size} cluster decisions" if size > 1
                               else f"Undid pair {previous + 1}")
            else:
                self.notice = "No review to undo"
        elif action == "release":
            self.store.release()
            self.refresh()
            self.notice = "Lock released"
        elif action in ("refresh", "edit"):
            self._open(self.position, edit=action == "edit" or self.pair.mine)
            self._progress()
        elif action == "go_to":
            if type(pair_number) is int and 1 <= pair_number <= len(self.queue):
                self._open(pair_number - 1)
                self._progress()
            else:
                self.notice = f"Enter a pair number from 1 to {len(self.queue):,}."
        elif action == "skip":
            old = self.position
            self._advance(old)
            if old == self.position:
                self.notice = ("No other unreviewed pairs" if self.store.role == "solo"
                               else "No other pending work")
        elif action in ("previous", "next"):
            delta = 1 if action == "next" else -1
            self._open(min(max(self.position + delta, 0), len(self.queue) - 1))
            self._progress()
        else:
            raise ValueError("Unknown action")
        self.version += 1

    def export_csv(self) -> bytes:
        rows = self.store.results(self.queue.key)
        ids = (*self.queue.cluster_columns, *self.queue.identifiers)
        columns = ["dataset_sha256", "pair_number", *ids, "determination", "cleanup",
                   "comment", "reviewed_at", "assignee", "reviewer", "reviewer_determination",
                   "reviewer_cleanup", "supervisor", "supervisor_determination",
                   "supervisor_cleanup", "supervisor_reason", "supervisor_at"]
        for row in rows:
            i = row.pop("position")
            row.update(dataset_sha256=self.queue.key, pair_number=i + 1)
            for col in ids:
                row[col] = source_text(self.queue.rows[col].iat[i])
        return pd.DataFrame(rows, columns=columns).to_csv(index=False).encode("utf-8-sig")
