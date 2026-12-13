"""Exact, case-sensitive source comparison. No trimming or normalisation."""
from dataclasses import dataclass
from typing import Any

import pandas as pd
from rapidfuzz.distance import Levenshtein

LABELS = {"unique_id": "Unique ID", "dob": "Date of birth", "id": "ID",
          "date_of_birth": "Date of birth"}


@dataclass(frozen=True)
class Comparison:
    label: str
    status: str
    left: str | None
    right: str | None
    # Each range addresses the original left and right strings by code point.
    edits: list[tuple[int, int, int, int]]


def source_text(value: Any) -> str | None:
    """Treat nulls and empty strings as missing while preserving spaces and zeros."""
    if value is None or (pd.api.types.is_scalar(value) and pd.isna(value)):
        return None
    return str(value) if str(value) != "" else None


def field_label(field: str) -> str:
    """Use a familiar label for common fields and expand underscores elsewhere."""
    return LABELS.get(field, field.replace("_", " ").capitalize())


def compare(field: str, left: Any, right: Any) -> Comparison:
    """Classify the source values and locate edits for character highlighting."""
    a, b = source_text(left), source_text(right)
    label = field_label(field)
    edits = []
    if a is None or b is None:
        status = "empty" if a is b else "missing"
    elif a == b:
        status = "exact"
    else:
        status = "different"
        edits = [(i, j, k, m) for op, i, j, k, m in Levenshtein.opcodes(a, b)
                 if op != "equal"]
    return Comparison(label, status, a, b, edits)
