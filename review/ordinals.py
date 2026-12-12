"""Recognize English street ordinals without changing the source text."""
import re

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

# Prefer "twenty first" to "first". Boundaries exclude fragments like "Firstwood".
_UNDER_100 = "|".join(sorted(_WORDS, key=len, reverse=True)).replace(" ", "[ -]")
_ORDINAL = re.compile(
    rf"\b(?:(?P<hundreds>{'|'.join(_ONES)}) hundred(?:th| (?:and )?(?P<rest>{_UNDER_100}))"
    rf"|(?P<word>{_UNDER_100})|(?P<number>[1-9][0-9]{{0,2}})(?P<suffix>st|nd|rd|th))\b"
)


def _replace(match: re.Match) -> str:
    if digits := match["number"]:
        number = int(digits)
        suffix = "th" if 11 <= number % 100 <= 13 else {1: "st", 2: "nd", 3: "rd"}.get(number % 10, "th")
        return digits if match["suffix"] == suffix else match[0]
    hundreds = 100 * (_ONES.index(match["hundreds"]) + 1) if match["hundreds"] else 0
    word = match["word"] or match["rest"]
    return str(hundreds + (_WORDS[word.replace("-", " ")] if word else 0))


def ordinal_hint(left: str, right: str) -> str | None:
    a, b = left.casefold(), right.casefold()
    if a != b and _ORDINAL.sub(_replace, a) == _ORDINAL.sub(_replace, b):
        return "Equivalent ordinal"
    return None
