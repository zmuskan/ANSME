"""
The closest text on the page for a requirement that could not be verified.

A listing often answers a requirement in words the matcher does not accept
("Brightness has five levels" for "adjustable brightness"). This finds that passage with
BM25 over the page's own sentences and specification rows, so the buyer can
judge it. A passage is a pointer, never evidence: it does not change any
status, score or verdict.

BM25 plus character trigrams was measured against BM25 alone and a local
embedding model. The model ranked better (P@1 0.89 against 0.75 on 36 queries)
but needs a 133 MB download and about 90 ms per query, too much for a pointer
that decides nothing. See ``eval/results/decisions/retrieval.md``.
"""

from __future__ import annotations

import math
import re
from collections import Counter
from collections.abc import Mapping, Sequence
from typing import Any

__all__ = ["closest_passage", "page_passages", "rank_passages"]

MAX_PASSAGES = 300
MAX_PASSAGE_CHARS = 220
_K1, _B = 1.2, 0.75
_TRIGRAM_WEIGHT = 2.0
#: Below this score the best passage shares too little with the requirement.
MIN_SCORE = 1.0
_STOP = frozenset("a an and are at be by can do does for from has have in into is it its must need no not of on or our "
                  "should that the this to under up us want we with without your you least most".split())
_WORD = re.compile(r"[a-z0-9]+")
_SENTENCE = re.compile(r"(?<=[.!?;])\s+|\n+|\s\|\s")
_RELATED = re.compile(r"^\W*(?:you (?:may|might) also like|related (?:products|items)|similar (?:products|items)|recommended (?:for you|products|items)"
                      r"|(?:customers|people) also|frequently bought|recently viewed)\b", re.IGNORECASE)


def page_passages(content: str | None, specifications: Mapping[str, Any] | None = None,
                  description: str | None = None) -> list[str]:
    """Distinct sentences and specification rows, stopping at the first
    "You may also like" heading, after which text describes other products."""
    passages = [f"{name}: {value}" for name, value in (specifications or {}).items()]
    for piece in _SENTENCE.split(f"{description or ''}\n{content or ''}"):
        text = re.sub(r"\s+", " ", piece).strip(" -|•*")
        if _RELATED.match(text):
            break
        if len(text) >= 4:
            passages.append(text[:MAX_PASSAGE_CHARS])
    return list(dict.fromkeys(passages))[:MAX_PASSAGES]


def _words(text: str) -> list[str]:
    return [word for word in _WORD.findall(text.lower()) if word not in _STOP]


def _trigrams(words: Sequence[str]) -> set[str]:
    return {word[i:i + 3] for word in words if len(word) > 3 for i in range(len(word) - 2)}


def rank_passages(query: str, passages: Sequence[str], *, trigrams: bool = True) -> list[tuple[float, str]]:
    """``(score, passage)`` best first; ties keep page order."""
    documents = [_words(passage) for passage in passages]
    terms = set(_words(query))
    if not terms or not documents:
        return []
    average = sum(map(len, documents)) / len(documents) or 1.0
    frequency = Counter(term for document in documents for term in set(document))
    query_trigrams = _trigrams(sorted(terms))
    scored: list[tuple[float, str]] = []
    for passage, document in zip(passages, documents):
        counts = Counter(document)
        score = sum(
            math.log(1 + (len(documents) - frequency[term] + 0.5) / (frequency[term] + 0.5))
            * counts[term] * (_K1 + 1) / (counts[term] + _K1 * (1 - _B + _B * len(document) / average))
            for term in terms if counts[term]
        )
        if trigrams and query_trigrams:
            score += _TRIGRAM_WEIGHT * len(query_trigrams & _trigrams(document)) / len(query_trigrams)
        scored.append((score, passage))
    return sorted(scored, key=lambda item: -item[0])


def closest_passage(requirement: str, passages: Sequence[str]) -> str | None:
    """The best passage when it is close enough to be worth showing."""
    ranked = rank_passages(requirement, passages)
    return ranked[0][1] if ranked and ranked[0][0] >= MIN_SCORE else None
