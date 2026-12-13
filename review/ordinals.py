"""Recognize English street ordinals without changing the source text."""
import re
from itertools import zip_longest

_SMALL = ("first second third fourth fifth sixth seventh eighth ninth tenth eleventh "
          "twelfth thirteenth fourteenth fifteenth sixteenth seventeenth eighteenth "
          "nineteenth").split()
_TENS = "twenty thirty forty fifty sixty seventy eighty ninety".split()
_ONES = "one two three four five six seven eight nine".split()
_WORDS = {word: n for n, word in enumerate(_SMALL, 1)}
for tens, word in enumerate(_TENS, 2):
    _WORDS[word[:-1] + "ieth"] = tens * 10
    for unit, ordinal in enumerate(_SMALL[:9], 1):
        _WORDS[f"{word} {ordinal}"] = tens * 10 + unit

# Use the same vocabulary for parsing and displaying compound ordinals.
_NAMES = {number: word.replace(" ", "-") for word, number in _WORDS.items()}

# Prefer "twenty first" to "first". Boundaries exclude fragments like "Firstwood".
_UNDER_100 = "|".join(sorted(_WORDS, key=len, reverse=True)).replace(" ", "[ -]")
_ORDINAL = re.compile(
    rf"\b(?:(?P<hundreds>{'|'.join(_ONES)}) hundred(?:th| (?:and )?(?P<rest>{_UNDER_100}))"
    rf"|(?P<word>{_UNDER_100})|(?P<number>[1-9][0-9]{{0,2}})(?P<suffix>st|nd|rd|th)?)\b"
)


def _suffix(number: int) -> str:
    """Return the English ordinal suffix for a positive street number."""
    # The teens override the final digit, including in numbers like 111.
    if 11 <= number % 100 <= 13:
        return "th"
    return {1: "st", 2: "nd", 3: "rd"}.get(number % 10, "th")


def _number(match: re.Match[str]) -> int | None:
    """Read a plain number, suffixed number or written ordinal from 1 to 999."""
    if digits := match["number"]:
        number = int(digits)
        # A missing suffix is valid. A wrong suffix such as 11st is not.
        return number if match["suffix"] in (None, _suffix(number)) else None
    hundreds = 100 * (_ONES.index(match["hundreds"]) + 1) if match["hundreds"] else 0
    word = match["word"] or match["rest"]
    return hundreds + (_WORDS[word.replace("-", " ")] if word else 0)


def _forms(number: int) -> str:
    """Show all three forms in a consistent order regardless of the input pair."""
    hundreds, remainder = divmod(number, 100)
    if hundreds:
        name = f"{_ONES[hundreds - 1]} hundred"
        name += f" and {_NAMES[remainder]}" if remainder else "th"
    else:
        name = _NAMES[remainder]
    return f"{number} = {number}{_suffix(number)} = {name.capitalize()}"


def ordinal_hint(left: str, right: str) -> str | None:
    """Explain equivalent street numbers only when the rest of the names agree."""
    a, b = left.casefold(), right.casefold()
    start_a = start_b = 0
    changed = {}
    # Compare the gaps too, so e.g. East First and West 1st never get a hint.
    for x, y in zip_longest(_ORDINAL.finditer(a), _ORDINAL.finditer(b)):
        if x is None or y is None or a[start_a:x.start()] != b[start_b:y.start()]:
            return None
        start_a, start_b = x.end(), y.end()
        if x[0] == y[0]:
            continue
        number = _number(x)
        if number is None or number != _number(y):
            return None
        # Explain each changed number once, in street-name order.
        changed[number] = None
    if not changed or a[start_a:] != b[start_b:]:
        return None
    return " · ".join(_forms(number) for number in changed)
