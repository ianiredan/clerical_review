"""Splink comparison filters over original, zero-based prediction positions."""
from dataclasses import dataclass, field

import pandas as pd

from .database import WorkError
from .ingest import Queue, gamma_columns

Selections = dict[str, tuple[str, ...]]


@dataclass(frozen=True)
class ComparisonLevels:
    """Keep a compact code per pair and the original descriptions for the picker."""
    options: tuple[str, ...]
    codes: pd.Series
    descriptions: dict[str, str] = field(default_factory=dict)

    def display(self, option: str) -> str:
        """Show the paired gamma value without changing the label used for filtering."""
        return self.descriptions.get(option, option)


def _ordered_levels(labels: pd.Series, raw: pd.Series | None) -> ComparisonLevels | None:
    """Sort the distinct labels by numeric gamma, then encode rows in that same order."""
    values = labels
    numeric = pd.Series(pd.NA, index=labels.index, dtype="Float64")
    if raw is not None:
        text = raw.astype("string")
        text = text.mask(text.str.strip() == "")
        values = labels.fillna("Gamma " + text)
        numeric = pd.to_numeric(text, errors="coerce").replace([float("inf"), -float("inf")], pd.NA)
    if values.isna().all():
        return None

    # Keep one choice per label, even if a file reuses a description at several levels.
    # Unnumbered labels sort after numbered choices. True blanks always come last.
    ranks = numeric.groupby(values, sort=True).min().sort_values(kind="stable")
    options = list(ranks.index)
    if values.isna().any() and "(Missing)" not in options:
        options.append("(Missing)")
    codes = pd.Categorical(values.fillna("(Missing)"), categories=options).codes

    descriptions = {}
    if raw is not None:
        pairs = pd.DataFrame({"label": labels, "gamma": numeric}).dropna().drop_duplicates()
        for label, group in pairs.sort_values("gamma").groupby("label"):
            numbers = ", ".join(str(int(n)) if int(n) == n else str(n) for n in group["gamma"])
            descriptions[label] = f"{numbers} = {label}"
    return ComparisonLevels(tuple(options), pd.Series(codes), descriptions)


def comparison_levels(queue: Queue) -> dict[str, ComparisonLevels]:
    """Prefer a supplied label for each pair, falling back to its literal gamma level."""
    if queue.member_file:
        return {}
    columns = gamma_columns(queue.rows.columns)
    levels = {}
    for column in columns:
        name = column.removeprefix("gamma_").removesuffix("_label")
        if name in levels:
            continue
        raw = f"gamma_{name}"
        label = raw + "_label"
        values = pd.Series(pd.NA, index=queue.rows.index, dtype="string")
        if label in columns:
            values = queue.rows[label].astype("string")
            values = values.mask(values.str.strip() == "")
        level = _ordered_levels(values, queue.rows[raw] if raw in columns else None)
        if level is not None:
            levels[name] = level
    return levels


def matching_positions(levels: dict[str, ComparisonLevels], selection: Selections,
                       size: int) -> range | tuple[int, ...]:
    """Union selected labels within a comparison and intersect across comparisons."""
    if not selection:
        return range(size)
    matches = pd.Series(True, index=range(size))
    for name, choices in selection.items():
        level = levels.get(name)
        if not level or not choices or not set(choices).issubset(level.options):
            raise WorkError("Comparison options changed. Reopen the filters.")
        codes = [level.options.index(choice) for choice in choices]
        matches &= level.codes.isin(codes)
    return tuple(matches.index[matches])
