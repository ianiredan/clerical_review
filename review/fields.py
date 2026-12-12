"""Field presentation shared by any review UI. All names refer to source column stems."""
from dataclasses import asdict, dataclass, field
from itertools import zip_longest
from pathlib import Path
import tomllib

from .aliases import AliasIndex, load_aliases
from .comparison import Comparison, compare, field_label, source_text
from .ingest import Queue
from .rules import RULES, Hint, alias_hint


@dataclass(frozen=True)
class FieldProfile:
    order: tuple[str, ...] = ()
    labels: dict[str, str] = field(default_factory=dict)
    rules: dict[str, tuple[Hint, ...]] = field(default_factory=dict)
    warnings: tuple[str, ...] = ()

    def label(self, name: str) -> str:
        return self.labels.get(name, field_label(name))


DEFAULT = FieldProfile()


def load_profile(path: Path) -> FieldProfile:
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
        unknown = settings.keys() - {"label", "alias_file", *RULES}
        if unknown:
            raise ValueError(f"Unknown settings for {name}: {', '.join(sorted(unknown))}")
        if "label" in settings:
            label = settings["label"]
            if not isinstance(label, str) or not label.strip():
                raise ValueError(f"Expected a nonempty label for {name}")
            labels[name] = label
        try:
            rules[name] = tuple(factory(settings[key]) for key, factory in RULES.items()
                                if key in settings)
        except ValueError as error:
            raise ValueError(f"{name}: {error}") from error
        if "alias_file" in settings:
            link = settings["alias_file"]
            if not isinstance(link, str) or not link.strip():
                raise ValueError(f"{name}: alias_file must be a path or link")
            if link not in files:
                try:
                    files[link] = load_aliases(link, path.parent)
                except ValueError as error:
                    files[link] = str(error)
            index = files[link]
            if isinstance(index, str):
                warnings.append(f"Alias file skipped for {name}. {index}")
            else:
                message = "Possible name variant" if "aliases" in settings else "Possible alias"
                rules[name] += (alias_hint(index, message),)
    return FieldProfile(tuple(order), labels, rules, tuple(warnings))


def display_fields(queue: Queue, record: dict, profile: FieldProfile = DEFAULT):
    """Render identifiers first, then configured comparisons, then remaining pairs."""
    keys = dict.fromkeys(col[:-2] for col in queue.identifiers if col[:-2] != "source_dataset")
    # Keep paired fields intact even if the reviewer selected just one side.
    for name in keys:
        if name in queue.fields:
            yield asdict(Comparison(profile.label(name), "identifier", source_text(record[name + "_l"]),
                                    source_text(record[name + "_r"]), []))

    # Different datasets can have unrelated key names or unequal numbers of key parts.
    unpaired = [col for col in queue.identifiers if col[:-2] not in queue.fields]
    left = [col for col in unpaired if col.endswith("_l")]
    right = [col for col in unpaired if col.endswith("_r")]
    for a, b in zip_longest(left, right):
        label = " / ".join(profile.label(col[:-2]) for col in (a, b) if col)
        yield asdict(Comparison(label, "identifier", source_text(record.get(a)),
                                source_text(record.get(b)), []))

    available = set(queue.fields) - keys.keys() - {"source_dataset"}
    for name in dict.fromkeys((*profile.order, *queue.fields)):
        if name not in available:
            continue
        result = compare(name, record[name + "_l"], record[name + "_r"])
        row = asdict(result)
        row["label"] = profile.label(name)
        if result.status == "different":
            hints = (check(result.left, result.right) for check in profile.rules.get(name, ()))
            message = " · ".join(dict.fromkeys(filter(None, hints)))
            if message:
                row["hint"] = message
        yield row
