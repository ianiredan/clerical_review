"""Cluster review is a set of explicit queue pairs, never a Cartesian product."""
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation

from .clusters import Cluster
from .comparison import source_text
from .database import WorkError
from .ingest import Queue
from .store import Decision, Pair


@dataclass(frozen=True)
class Batch:
    key: str
    label: str
    origin: int
    pairs: dict[int, Pair]

    @property
    def eligible(self):
        return {pos: pair for pos, pair in self.pairs.items() if pair.available}

    def decisions(self, matches, none, drafts):
        eligible = self.eligible
        if (not eligible or type(none) is not bool or not isinstance(matches, list)
                or any(type(pos) is not int or pos not in eligible for pos in matches)
                or bool(matches) == none):
            raise WorkError("Select matching pairs or explicitly choose no matches.")
        chosen = set(matches)
        result = {}
        for pos in eligible:
            revision, comment, cleanup = drafts.get(pos, (None, "", False))
            if revision is not None:
                comment, cleanup = "", False
            result[pos] = Decision("match" if pos in chosen else "non_match", cleanup, comment)
        return result


def internal_positions(cluster: Cluster):
    return [pos for pos, endpoints in cluster.pairs.items() if None not in endpoints]


def _number(text, probability):
    try:
        value = Decimal(text)
    except (TypeError, InvalidOperation):
        return None
    if not value.is_finite() or (probability and not 0 <= value <= 1):
        return None
    return value


def scores(queue: Queue, batch: Batch):
    """Rank on one complete metric. Never promote a runner-up if the leader is protected."""
    values = {}
    for pos in batch.pairs:
        values[pos] = {
            field: source_text(queue.rows[field].iat[pos]) if field in queue.rows else None
            for field in ("match_probability", "match_weight")
        }
    ranking, leader, note = [], None, ""
    if any(v for row in values.values() for v in row.values()):
        for field, label in (("match_probability", "probability"), ("match_weight", "weight")):
            numeric = {pos: _number(row[field], field == "match_probability")
                       for pos, row in values.items()}
            if None in numeric.values():
                continue
            ranking = sorted(numeric, key=numeric.get, reverse=True)
            top = ranking[0]
            if len(ranking) > 1 and numeric[top] == numeric[ranking[1]]:
                note = f"Highest {label} tied. Choose manually."
            elif top not in batch.eligible:
                note = f"Highest {label} is on a saved or locked pair."
            else:
                leader = top
                note = f"Ranked by {label}"
            break
        else:
            note = "Incomplete scores. Choose manually."
    return values, ranking, leader, note
