"""Session-level actions. The repository owns all durable state."""
from dataclasses import dataclass, field

import pandas as pd

from .clusters import Membership
from .comparison import source_text
from .ingest import Queue
from .store import Decision, Repository

LABELS = {"match": "Match", "non_match": "Non-match", "needs_review": "Needs review"}


@dataclass
class Review:
    queue: Queue
    store: Repository
    membership: Membership = field(init=False)
    reviewed: set[int] = field(init=False)
    position: int = 0
    notice: str = ""
    version: int = 0

    def __post_init__(self):
        self.membership = Membership(self.queue)
        self.reviewed = self.store.reviewed(self.queue.key)
        self._advance(-1)

    @property
    def decision(self):
        return self.store.current(self.queue.key, self.position)

    def _advance(self, start):
        size = len(self.queue)
        if len(self.reviewed) == size:
            return
        for step in range(1, size + 1):
            candidate = (start + step) % size
            if candidate not in self.reviewed:
                self.position = candidate
                return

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
            self.store.save(key, self.position, Decision(determination, cleanup, comment))
            self.reviewed.add(self.position)
            self.notice = f"Saved pair {self.position + 1}"
            self._advance(self.position)
        elif action == "undo":
            previous = self.store.undo(key)
            if previous is not None:
                self.position = previous
                if self.decision is None:
                    self.reviewed.discard(previous)
                self.notice = f"Undid pair {previous + 1}"
        elif action == "go_to":
            if type(pair_number) is int and 1 <= pair_number <= len(self.queue):
                self.position = pair_number - 1
            else:
                self.notice = f"Enter a pair number from 1 to {len(self.queue):,}."
        elif action == "skip":
            old = self.position
            self._advance(old)
            if old == self.position:
                self.notice = "No other unreviewed pairs"
        elif action in ("previous", "next"):
            delta = 1 if action == "next" else -1
            self.position = min(max(self.position + delta, 0), len(self.queue) - 1)
        else:
            raise ValueError("Unknown action")
        self.version += 1

    def export_csv(self) -> bytes:
        rows = self.store.results(self.queue.key)
        ids = (*self.queue.cluster_columns, *self.queue.identifiers)
        columns = ["dataset_sha256", "pair_number", *ids, "determination", "cleanup",
                   "comment", "reviewed_at"]
        for row in rows:
            i = row.pop("position")
            row.update(dataset_sha256=self.queue.key, pair_number=i + 1)
            for col in ids:
                row[col] = source_text(self.queue.rows[col].iat[i])
        return pd.DataFrame(rows, columns=columns).to_csv(index=False).encode("utf-8-sig")
