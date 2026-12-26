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
        # Missing labels can coexist with valid levels, including zero and -1.
        # Never guess what the model meant by a particular number.
        if raw in columns:
            numbers = queue.rows[raw].astype("string")
            values = values.fillna("Gamma " + numbers.mask(numbers.str.strip() == ""))
        if values.isna().all():
            continue
        values = values.fillna("(Missing)")
        codes, options = pd.factorize(values, sort=True)
        levels[name] = ComparisonLevels(tuple(options), pd.Series(codes))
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
