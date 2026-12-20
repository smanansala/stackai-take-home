"""Turn text into search terms (D33)."""
from __future__ import annotations

import re

# letters and digits, with inner - . / , kept: HPS-C143, 1926.451, 2,500, 01/2023
_TERM = re.compile(r"[a-z0-9]+(?:[-./,][a-z0-9]+)*")
_PART = re.compile(r"[a-z0-9]+")
_THOUSANDS = re.compile(r"(?<=\d),(?=\d{3}(?!\d))")


def tokenize(text: str) -> list[str]:
    """Lowercase terms. A term with inner separators is kept whole and its parts are added after it.

    Commas inside numbers are removed first, so "$2,500" gives "2500". The currency sign is not a term."""
    text = _THOUSANDS.sub("", text.lower().replace("\u2019", "'").replace("\u00ad", ""))
    terms: list[str] = []
    for whole in _TERM.findall(text):
        terms.append(whole)
        parts = _PART.findall(whole)
        if len(parts) > 1:
            terms.extend(parts)
    return terms
