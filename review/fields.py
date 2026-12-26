"""Field presentation shared by any review UI. All names refer to source column stems."""
from dataclasses import asdict, dataclass, field
from itertools import zip_longest
from pathlib import Path
import tomllib

from .aliases import AliasIndex, load_aliases
from .comparison import Comparison, compare, field_label, source_text
from .ingest import Queue
from .rules import FILE_RULES, Hint, alias_hint, compile_rules, hint_text


@dataclass(frozen=True)
class FieldProfile:
    order: tuple[str, ...] = ()
    labels: dict[str, str] = field(default_factory=dict)
    rules: dict[str, tuple[Hint, ...]] = field(default_factory=dict)
    warnings: tuple[str, ...] = ()

    def label(self, name: str) -> str:
        """Look up the configured label or derive one from the source column name."""
        return self.labels.get(name, field_label(name))


DEFAULT = FieldProfile()


def load_profile(path: Path) -> FieldProfile:
    """Read field settings and compile checks, reporting unavailable alias files."""
    if not path.exists():
        return DEFAULT
    with path.open("rb") as stream:
        config = tomllib.load(stream)
    unknown = config.keys() - {"order", "fields"}
    if unknown:
        raise ValueError(f"Unknown settings: {', '.join(sorted(unknown))}")
    order = config.get("order", [])
    fields = config.get("fields", {})
    if not isinstance(order, list) or not all(isinstance(n, str) and n.strip() for n in order):
        raise ValueError("order must be a list of field names")
    if len(set(order)) != len(order):
        raise ValueError("order contains duplicate field names")
    if not isinstance(fields, dict):
        raise ValueError("fields must contain a table for each configured field")

    labels, rules = {}, {}
    files: dict[str, AliasIndex | str] = {}
    warnings = []
    for name, settings in fields.items():
        if not isinstance(settings, dict):
            raise ValueError(f"Expected a table for fields.{name}")
        if "label" in settings:
            label = settings["label"]
            if not isinstance(label, str) or not label.strip():
                raise ValueError(f"Expected a nonempty label for {name}")
            labels[name] = label
        try:
            checks = compile_rules(settings)
        except ValueError as error:
            raise ValueError(f"{name}: {error}") from error
        for option, message in FILE_RULES.items():
            if option not in settings:
                continue
            link = settings[option]
            if not isinstance(link, str) or not link.strip():
                raise ValueError(f"{name}: {option} must be a path or link")
            if link not in files:
                try:
                    files[link] = load_aliases(link, path.parent)
                except ValueError as error:
                    files[link] = str(error)
            index = files[link]
            if isinstance(index, str):
                warnings.append(f"Skipped {option} for {name}. {index}")
            else:
                checks.append(alias_hint(index, message))
        rules[name] = tuple(checks)
    return FieldProfile(tuple(order), labels, rules, tuple(warnings))


@dataclass(frozen=True)
class Field:
    label: str
    left: str | None
    right: str | None
    # A missing comparison name marks an unformatted identifier.
    name: str | None = None


def layout(queue: Queue, profile: FieldProfile = DEFAULT):
    """Share the same key alignment, order and labels between pair and cluster views."""
    keys = dict.fromkeys(col[:-2] for col in queue.identifiers if col[:-2] != "source_dataset")
    for name in keys:
        if name in queue.fields:
            yield Field(queue.id_labels.get(name) or profile.label(name), name + "_l", name + "_r")

    unpaired = [col for col in queue.identifiers if col[:-2] not in queue.fields]
    left = [col for col in unpaired if col.endswith("_l")]
    right = [col for col in unpaired if col.endswith("_r")]
    for a, b in zip_longest(left, right):
        label = " / ".join(queue.id_labels.get(col[:-2]) or profile.label(col[:-2])
                           for col in (a, b) if col)
        yield Field(label, a, b)

    available = set(queue.fields) - keys.keys() - {"source_dataset"}
    for name in dict.fromkeys((*profile.order, *queue.fields)):
        if name in available:
            yield Field(profile.label(name), name + "_l", name + "_r", name)


def compare_field(field: Field, left, right, profile: FieldProfile) -> dict:
    """Keep keys unformatted and attach advisory hints to differing values only."""
    if field.name is None:
        return asdict(Comparison(field.label, "identifier", source_text(left), source_text(right), []))
    result = compare(field.name, left, right)
    row = asdict(result)
    row["label"] = field.label
    # Hints explain differences without changing colours or character highlights.
    if result.status == "different":
        message = hint_text(profile.rules.get(field.name, ()), result.left, result.right)
        if message:
            row["hint"] = message
    return row


def display_fields(queue: Queue, record: dict, profile: FieldProfile = DEFAULT):
    """Yield the current pair in display order with the configured field checks."""
    for field in layout(queue, profile):
        yield compare_field(field, record.get(field.left), record.get(field.right), profile)
