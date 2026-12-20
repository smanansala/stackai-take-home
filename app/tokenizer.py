"""Turn text into search terms (D33)."""
from __future__ import annotations

import re

# letters and digits, with inner - . / , kept: HPS-C143, 1926.451, 2,500, 01/2023
_TERM = re.compile(r"[a-z0-9]+(?:[-./,][a-z0-9]+)*")
_PART = re.compile(r"[a-z0-9]+")
_THOUSANDS = re.compile(r"(?<=\d),(?=\d{3}(?!\d))")


VERSION = 2  # change it whenever the terms change: a saved index built by another version is rebuilt


def stem(word: str) -> str:
    """A rough English stem so that singular, plural, "-ing" and "-ed" forms match (D33). It need not be a real word,
    only the same for every form. Words with anything but the letters a to z are returned unchanged."""
    if len(word) <= 3 or not word.isalpha():
        return word
    if word.endswith("ies") and len(word) > 4:
        word = word[:-3] + "y"
    elif word.endswith("s") and not word.endswith(("ss", "us", "is")):
        word = word[:-1]
    for ending in ("ing", "ed"):
        base = word[: -len(ending)]
        if word.endswith(ending) and len(base) >= 3 and any(c in "aeiouy" for c in base):
            word = base
            break
    if len(word) > 3 and word.endswith("e"):
        word = word[:-1]  # damage, damaged, damaging
    if len(word) > 3 and word[-1] == word[-2] and word[-1] not in "aeiou":
        word = word[:-1]  # cancel, cancelled; bill, billing
    return word


def tokenize(text: str) -> list[str]:
    """Lowercase terms. A term with inner separators is kept whole and its parts are added after it.

    Commas inside numbers are removed first, so "$2,500" gives "2500". The currency sign is not a term."""
    text = _THOUSANDS.sub("", text.lower().replace("\u2019", "'").replace("\u00ad", ""))
    terms: list[str] = []
    for whole in _TERM.findall(text):
        terms.append(stem(whole))
        parts = _PART.findall(whole)
        if len(parts) > 1:
            terms.extend(stem(part) for part in parts)
    return terms
