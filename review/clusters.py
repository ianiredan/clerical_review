"""File-scoped cluster membership. A group provides context, never a match label."""
from dataclasses import dataclass

from .comparison import source_text
from .fields import DEFAULT, Field, FieldProfile, layout
from .ingest import Queue


@dataclass(frozen=True)
class Member:
    source: str | None
    values: tuple[str | None, ...]


@dataclass(frozen=True)
class Cluster:
    label: str
    fields: tuple[Field, ...]
    members: tuple[Member, ...]
    # Original queue position -> member indices on each side, absent outside this group.
    pairs: dict[int, tuple[int | None, int | None]]
    incomplete_keys: bool
    conflicting_keys: bool


def _label(value):
    text = source_text(value)
    return text if text and text.strip() else None


class Membership:
    """Index pair positions once. Materialize only the requested cluster."""

    def __init__(self, queue: Queue):
        self.queue = queue
        self.positions: dict[str, list[int]] = {}
        self.sides: list[tuple[str | None, str | None]] = []
        columns = queue.cluster_columns
        if not columns:
            return
        # A side-specific column is authoritative when present, even for a blank value.
        shared = queue.rows.get("cluster_id")
        series = [queue.rows.get(f"cluster_id_{side}", shared) for side in "lr"]
        for i in range(len(queue)):
            a, b = (_label(col.iat[i]) if col is not None else None for col in series)
            self.sides.append((a, b))
            if a is not None:
                self.positions.setdefault(a, []).append(i)
            if b is not None and b != a:
                self.positions.setdefault(b, []).append(i)

    def labels(self, position: int) -> tuple[str, ...]:
        if not self.sides:
            return ()
        return tuple(dict.fromkeys(label for label in self.sides[position] if label is not None))

    def cluster(self, label: str, profile: FieldProfile = DEFAULT) -> Cluster:
        fields = tuple(layout(self.queue, profile))
        id_columns = {
            side: tuple(col for col in self.queue.identifiers
                        if col.endswith("_" + side) and col != "source_dataset_" + side)
            for side in "lr"
        }
        members, seen, first_values, pairs = [], {}, {}, {}
        incomplete = conflicting = False
        for position in self.positions[label]:
            record = self.queue.row(position)
            indices = [None, None]
            for offset, side in enumerate("lr"):
                if self.sides[position][offset] != label:
                    continue
                source = source_text(record.get("source_dataset_" + side))
                values = tuple(source_text(record.get(f.left if side == "l" else f.right))
                               for f in fields)
                member = Member(source, values)
                key = tuple(source_text(record[col]) for col in id_columns[side])
                if self.queue.member_file:
                    # Native input rows are distinct. Only the generated anchor repeats.
                    identity = ("anchor",) if side == "l" else ("member", position)
                elif not key or not all(k and k.strip() for k in key) or (
                    "source_dataset" in self.queue.fields and not (source and source.strip())
                ):
                    incomplete = True
                    identity = ("occurrence", position, side)
                else:
                    # Never collapse different datasets or conflicting versions of a key.
                    identity = ("record", source, key, values)
                    if first_values.setdefault((source, key), values) != values:
                        conflicting = True
                if identity not in seen:
                    seen[identity] = len(members)
                    members.append(member)
                indices[offset] = seen[identity]
            pairs[position] = tuple(indices)
        return Cluster(label, fields, tuple(members), pairs, incomplete, conflicting)
