"""Coarse product category from the title, falling back to the description.

The category only selects comparison weights, so a wrong one is worse than
"Other". Terms are matched as whole words, and the title decides first: a
description often names other things ("fits any home").
"""

from __future__ import annotations

import re

__all__ = ["classify_category"]

_TERMS: dict[str, str] = {
    "Electronics": r"(?:smart|head|ear)?phones?|laptops?|\w*(?:macbook|chromebook|ultrabook)s?|headsets?|earbuds?|tablets?"
                   r"|cameras?|electronics|smart\s?watch(?:es)?|(?:bluetooth |portable |wireless )?speakers?|televisions?|tvs?|monitors?",
    "Fashion": r"clothing|(?:t-?)?shirts?|dress(?:es)?|shoes?|sneakers?|jackets?|fashion|handbags?|jeans|sweaters?|hoodies?",
    "Beauty": r"skin\s?care|cosmetics?|make-?up|shampoos?|perfumes?|beauty|moisturi[sz]ers?|serums?|lotions?",
    "Books": r"books?|novels?|paperbacks?|hardcovers?|isbn|textbooks?",
    "Home": r"furniture|kitchen|bedding|appliances?|mattress(?:es)?|lamps?|vacuums?|cookware|sofas?",
}
_PATTERNS = {name: re.compile(rf"\b(?:{terms})\b", re.IGNORECASE) for name, terms in _TERMS.items()}


def classify_category(title: str | None, description: str | None = None) -> str:
    """The category whose term appears last in the title, where product nouns
    usually sit ("phone case for kitchen" aside), else the only category the
    description names, else ``Other``."""
    text = title or ""
    ends = {name: max(m.end() for m in found) for name, pattern in _PATTERNS.items() if (found := list(pattern.finditer(text)))}
    if ends:
        return max(ends, key=lambda name: ends[name])
    named = [name for name, pattern in _PATTERNS.items() if pattern.search(description or "")]
    return named[0] if len(named) == 1 else "Other"
