"""Compile field settings into advisory checks on original, nonempty strings."""
from collections.abc import Callable
from datetime import datetime
from functools import cache
import unicodedata

from jellyfish import metaphone
from nicknames import name_triplets
from rapidfuzz.distance import Levenshtein

from .aliases import AliasIndex
from .ordinals import ordinal_hint

Hint = Callable[[str, str], str | None]
NICKNAME = "Known nickname"
ALIAS = "Known alias"


def alias_rule(groups: list[list[str]]) -> Hint:
    """Each group explicitly defines interchangeable variants for a single field."""
    if not isinstance(groups, list):
        raise ValueError("aliases must be a list of groups")
    index = AliasIndex()
    for number, group in enumerate(groups):
        if not isinstance(group, list) or not all(isinstance(v, str) and v.strip() for v in group):
            raise ValueError("each alias group must be a list of nonempty values")
        variants = {v.casefold() for v in group}
        if len(variants) < 2:
            raise ValueError("each alias group needs at least two distinct values")
        for variant in variants:
            index.add(str(number), variant)
    return alias_hint(index, ALIAS)


def alias_hint(index: AliasIndex, message: str) -> Hint:
    """Build a field check using direct nickname links or shared alias groups."""
    matches = index.directly_linked if message == NICKNAME else index.matches

    def check(left: str, right: str) -> str | None:
        """Return the configured label when the two values are linked."""
        return message if matches(left, right) else None
    return check


@cache
def _nickname_pairs() -> frozenset[tuple[str, str]]:
    """Cache direct name and nickname pairs from the offline dictionary."""
    return frozenset((a.casefold(), b.casefold()) for a, relation, b in name_triplets()
                     if relation == "has_nickname")


def nickname_hint(left: str, right: str) -> str | None:
    """Check both directions without inferring links from a shared nickname."""
    a, b = left.casefold(), right.casefold()
    pairs = _nickname_pairs()
    if a != b and ((a, b) in pairs or (b, a) in pairs):
        return NICKNAME
    return None


def initial_hint(left: str, right: str) -> str | None:
    """Compare a single initial, optionally followed by a period, with a longer name."""
    short, long = sorted((left, right), key=len)
    initial = short.removesuffix(".")
    if (len(initial) == 1 and initial.isalpha() and len(long) > 1 and long[1].isalpha()
            and initial.casefold() == long[0].casefold()):
        return "Matching initial"
    return None


def phonetic_hint(left: str, right: str) -> str | None:
    """Flag distinct alphabetic names that share a nonempty Metaphone code."""
    if (min(len(left), len(right)) >= 3 and left.isalpha() and right.isalpha()
            and left.casefold() != right.casefold()):
        code = metaphone(left)
        if code and code == metaphone(right):
            return "Possible phonetic similarity"
    return None


def spelling_hint(left: str, right: str) -> str | None:
    """Flag a single edit between longer names with the same first letter."""
    a, b = left.casefold(), right.casefold()
    if (min(len(a), len(b)) >= 5 and a.isalpha() and b.isalpha() and a[0] == b[0]
            and Levenshtein.distance(a, b, score_cutoff=1) == 1):
        return "Possible spelling variant"
    return None


def formatting_rule(ignored: Callable[[str], bool]) -> Hint:
    """Build a check that ignores only the configured class of characters."""
    def clean(value: str) -> str:
        """Produce a temporary comparison string without changing the source value."""
        return "".join(c for c in value if not ignored(c))

    def check(left: str, right: str) -> str | None:
        """Require matching nonempty text after removing the selected characters."""
        a, b = clean(left), clean(right)
        if a and a == b and left != right:
            return "Formatting difference only"
        return None
    return check


def adjacent_swap(a: str, b: str) -> bool:
    """Check whether swapping one adjacent pair of digits explains every difference."""
    if len(a) != len(b):
        return False
    for i, (x, y) in enumerate(zip(a, b)):
        # The first mismatch fixes the only possible swap position.
        if x != y:
            return (x.isdecimal() and y.isdecimal() and a[i:i+2] == b[i:i+2][::-1]
                    and a[i+2:] == b[i+2:])
    return False


def digit_hint(left: str, right: str) -> str | None:
    """Describe an adjacent digit swap for the review table."""
    return "Adjacent digit transposition" if adjacent_swap(left, right) else None


def date_rule(fmt: str, *, digits=False, years=False) -> Hint:
    """Only report date hints for valid dates in the field's explicit format."""
    if fmt not in ("%Y-%m-%d", "%Y%m%d", "%d/%m/%Y", "%m/%d/%Y", "%d-%m-%Y", "%m-%d-%Y"):
        raise ValueError("unsupported date_format (see README for supported formats)")

    def check(left: str, right: str) -> str | None:
        """Check valid dates for calendar swaps before testing digit edits."""
        try:
            a, b = (datetime.strptime(value, fmt).date() for value in (left, right))
        except ValueError:
            return None
        if a == b:
            return None
        if (a.year, a.month, a.day) == (b.year, b.day, b.month):
            return "Possible day/month swap"
        if (a.month, a.day) == (b.month, b.day):
            if digits and adjacent_swap(str(a.year), str(b.year)):
                return "Possible year digit transposition"
            if years and abs(a.year - b.year) == 1:
                return "One-year difference"
        if digits:
            return digit_hint(left, right)
        return None
    return check


# Register a factory for structured settings, a two-string check for switches,
# or a hint message for an indexed CSV. All checks leave comparison status intact.
RULES = {"aliases": alias_rule}
SWITCHES = {
    "normalize_ordinals": ordinal_hint,
    "detect_nicknames": nickname_hint,
    "detect_initials": initial_hint,
    "detect_phonetic_similarity": phonetic_hint,
    "detect_spelling_variants": spelling_hint,
    "ignore_punctuation": formatting_rule(lambda c: unicodedata.category(c).startswith("P")),
    "ignore_spacing": formatting_rule(str.isspace),
}
FILE_RULES = {"alias_file": ALIAS, "nickname_file": NICKNAME,
              "abbreviation_file": "Equivalent abbreviation"}
DATE_SETTINGS = {"date_format", "detect_digit_transposition", "detect_year_difference"}


def compile_rules(settings: dict) -> list[Hint]:
    """Validate field settings once, keeping date and identifier checks distinct."""
    unknown = settings.keys() - {"label", *RULES, *SWITCHES, *FILE_RULES, *DATE_SETTINGS}
    if unknown:
        raise ValueError(f"unknown settings: {', '.join(sorted(unknown))}")
    for key in (*SWITCHES, "detect_digit_transposition", "detect_year_difference"):
        if key in settings and not isinstance(settings[key], bool):
            raise ValueError(f"{key} must be true or false")
    checks = [factory(settings[key]) for key, factory in RULES.items() if key in settings]
    checks.extend(check for key, check in SWITCHES.items() if settings.get(key))
    digits = settings.get("detect_digit_transposition", False)
    years = settings.get("detect_year_difference", False)
    if "date_format" in settings:
        checks.append(date_rule(settings["date_format"], digits=digits, years=years))
    elif years:
        raise ValueError("detect_year_difference requires date_format")
    elif digits:
        checks.append(digit_hint)
    return checks


def hint_text(checks: tuple[Hint, ...], left: str, right: str) -> str:
    """Combine distinct hints in rule order, preferring a nickname over a generic alias."""
    messages = dict.fromkeys(filter(None, (check(left, right) for check in checks)))
    if NICKNAME in messages:
        messages.pop(ALIAS, None)
    return " · ".join(messages)
