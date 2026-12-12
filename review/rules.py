"""Advisory rules for nonempty, differing values. Never change source values or labels."""
from collections.abc import Callable
from datetime import datetime

Hint = Callable[[str, str], str | None]


def alias_rule(groups: list[list[str]]) -> Hint:
    """Each group explicitly defines interchangeable names for a single field."""
    if not isinstance(groups, list):
        raise ValueError("aliases must be a list of name groups")
    names = []
    for group in groups:
        if not isinstance(group, list) or not all(isinstance(v, str) and v.strip() for v in group):
            raise ValueError("each alias group must be a list of nonempty names")
        variants = {v.casefold() for v in group}
        if len(variants) < 2:
            raise ValueError("each alias group needs at least two distinct names")
        names.append(variants)

    def check(left: str, right: str) -> str | None:
        a, b = left.casefold(), right.casefold()
        if a != b and any(a in group and b in group for group in names):
            return "Possible name variant"
        return None

    return check


def date_rule(fmt: str) -> Hint:
    """Only flag a day/month swap between valid dates in the declared format."""
    if fmt not in ("%Y-%m-%d", "%Y%m%d", "%d/%m/%Y", "%m/%d/%Y", "%d-%m-%Y", "%m-%d-%Y"):
        raise ValueError("unsupported date_format (see README for supported formats)")

    def check(left: str, right: str) -> str | None:
        try:
            a, b = (datetime.strptime(value, fmt).date() for value in (left, right))
        except ValueError:
            return None
        if a != b and (a.year, a.month, a.day) == (b.year, b.day, b.month):
            return "Possible day/month swap"
        return None

    return check


# Register additional per-field settings here. A factory validates the setting
# once and returns a function that takes the two original strings.
RULES = {"aliases": alias_rule, "date_format": date_rule}
