"""Splink comparison filters over original, zero-based prediction positions."""
from dataclasses import dataclass

import pandas as pd

from .database import WorkError
from .ingest import Queue, gamma_columns

Selections = dict[str, tuple[str, ...]]


@dataclass(frozen=True)
class ComparisonLevels:
    """Keep a compact code per pair and the original descriptions for the picker."""
    options: tuple[str, ...]
    codes: pd.Series


def _ordered_levels(labels: pd.Series, raw: pd.Series | None) -> ComparisonLevels:
    """Use numeric gamma only for ordering. Keep the supplied label as the filter value."""
    if raw is None:
        options = sorted(labels.dropna().unique())
    else:
        numeric = pd.to_numeric(raw, errors="coerce").replace([float("inf"), -float("inf")], pd.NA)
        # Repeated descriptions stay together at their lowest level. Alphabetical order
        # breaks ties and keeps labels without a numeric sort key at the end.
        ranks = numeric.groupby(labels, sort=True).min().sort_values(kind="stable")
        options = list(ranks.index)
    if labels.isna().any() and "(Missing)" not in options:
        options.append("(Missing)")
    codes = pd.Categorical(labels.fillna("(Missing)"), categories=options).codes
    return ComparisonLevels(tuple(options), pd.Series(codes))


def comparison_levels(queue: Queue) -> dict[str, ComparisonLevels]:
    """Build filters only from populated gamma_[comparison]_label columns."""
    if queue.member_file:
        return {}
    levels = {}
    for column in gamma_columns(queue.rows.columns):
        if not column.endswith("_label"):
            continue
        raw = column.removesuffix("_label")
        labels = queue.rows[column].astype("string")
        labels = labels.mask(labels.str.strip() == "")
        if labels.notna().any():
            levels[raw.removeprefix("gamma_")] = _ordered_levels(labels, queue.rows.get(raw))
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
