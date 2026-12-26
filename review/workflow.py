"""Session-level actions. The repository owns all durable state."""
from bisect import bisect_left, bisect_right
from dataclasses import dataclass, field

import pandas as pd

from .batch import Batch, internal_positions
from .clusters import Cluster, Membership
from .database import WorkError
from .comparison import source_text
from .filters import ComparisonLevels, Selections, comparison_levels, matching_positions
from .ingest import Queue
from .store import Decision, Pair, Repository

LABELS = {"match": "Match", "non_match": "Non-match", "needs_review": "Needs review"}


@dataclass
class Review:
    queue: Queue
    store: Repository
    levels: dict[str, ComparisonLevels] = field(init=False)
    filters: Selections = field(init=False, default_factory=dict)
    positions: range | tuple[int, ...] = field(init=False)
    allowed: frozenset[int] | None = field(init=False, default=None)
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
        self.levels = comparison_levels(self.queue)
        self.positions = range(len(self.queue))
        self.membership = Membership(self.queue)
        self._advance(-1)

    @property
    def decision(self):
        return self.pair.effective

    @property
    def editable(self):
        return self.store.role == "solo" or self.pair.mine

    def includes(self, position: int) -> bool:
        """Test an original queue position without changing the underlying file order."""
        return self.allowed is None or position in self.allowed

    def update_settings(self, queue: Queue):
        """Rebuild ID-dependent cluster membership without advancing or reclaiming a pair."""
        if queue.key != self.queue.key or len(queue) != len(self.queue):
            raise WorkError("Open the new queue to review a different file.")
        self.queue = queue
        self.membership = Membership(queue)
        self.refresh()

    def set_filters(self, selection: Selections):
        """Apply a tab-local selection while keeping identity, drafts and history intact."""
        positions = matching_positions(self.levels, selection, len(self.queue))
        if not positions:
            raise WorkError("No pairs match. Change or clear a comparison.")
        self.filters = selection.copy()
        self.positions = positions
        self.allowed = frozenset(positions) if selection else None
        self.notice = ""
        if selection:
            self._advance(-1)
            self.version += 1
        else:
            self.refresh()

    def available_positions(self):
        """Restrict both shared work and supervisor referrals to matching pairs."""
        pending = self.store.pending(self.queue.key, len(self.queue))
        return pending if self.allowed is None else pending.intersection(self.allowed)

    def _progress(self):
        key = self.queue.key
        self.reviewed = self.store.reviewed(key)
        self.undo_target, self.undo_size = self.store.last_action(key, self.allowed)
        if self.store.role != "solo":
            self.pending = self.available_positions()

    def refresh(self):
        self._progress()
        self.pair = self.store.inspect(self.queue.key, self.position)
        self.version += 1

    def _open(self, position, *, edit=False):
        self.pair = self.store.open_pair(self.queue.key, position, edit=edit)
        self.position = position

    def _advance(self, start):
        """Wrap within the selection and preserve original pair numbers throughout."""
        size = len(self.queue)
        if self.store.role == "reviewer":
            self.position, self.pair = self.store.claim_next(
                self.queue.key, start, size, self.allowed
            )
            self._progress()
            return
        self._progress()
        if self.store.role == "solo" and len(self.reviewed) < size:
            first = bisect_right(self.positions, start)
            for step in range(len(self.positions)):
                candidate = self.positions[(first + step) % len(self.positions)]
                if candidate not in self.reviewed:
                    return self._open(candidate)
        elif self.pending:
            candidate = min(self.pending, key=lambda pos: (pos - start - 1) % size)
            return self._open(candidate)
        # Fully reviewed selections still allow browsing and corrections.
        self._open(self.position if self.includes(self.position) else self.positions[0])

    def preview_cluster(self, cluster: Cluster) -> Batch:
        if cluster.label not in self.membership.labels(self.position):
            raise WorkError("Open the cluster from a pair in this queue.")
        key = self.queue.key
        positions = [p for p in internal_positions(cluster) if self.includes(p)]
        pairs = self.store.inspect_many(key, positions)
        return Batch(key, cluster.label, self.position, pairs)

    def decide_cluster(self, batch: Batch, matches: list[int], none: bool, drafts: dict):
        if (batch.key != self.queue.key or batch.origin != self.position
                or batch.label not in self.membership.labels(self.position)
                or set(batch.pairs) != {
                    pos for pos in self.membership.positions[batch.label]
                    if self.includes(pos) and self.membership.sides[pos] == (batch.label, batch.label)
                }):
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
        elif action == "clear_filters":
            return self.set_filters({})
        elif action == "undo":
            if self.filters and not self.undo_size:
                raise WorkError("Clear filters to check your full undo history.")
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
                if self.includes(pair_number - 1):
                    self._open(pair_number - 1)
                    self._progress()
                else:
                    self.notice = "That pair is outside your filters. Clear filters to open it."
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
            index = bisect_left(self.positions, self.position) + delta
            self._open(self.positions[min(max(index, 0), len(self.positions) - 1)])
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
