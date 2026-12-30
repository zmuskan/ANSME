"""
Reading a buyer's requirements, and reading a listing for evidence on them.

``parse_request`` turns free text into separate requirements, each with

* a polarity: something wanted, or something to avoid ("no camera");
* a priority: required (the default) or preferred ("ideally red");
* a kind: feature, numeric, count, price, or a kind one listing cannot answer
  (conditional, comparative, unitless number).

``evaluate_feature`` decides whether a listing states a feature, rules it out,
or says nothing usable. A multi-word feature must be stated as a unit:
"wireless" in one place and "charging" in another is not wireless charging.

Rules only, no model: the same text always gives the same answer. Where the
rules cannot tell, the answer is ``unknown``.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass, replace
from functools import lru_cache
from typing import Literal

from app.services.normalization import currency_from_text
from app.services.numeric_requirements import NumericConstraint, parse_constraints

__all__ = ["Requirement", "Segment", "Unit", "evaluate_count", "evaluate_feature", "evaluate_price",
           "parse_request", "parse_units"]

Status = Literal["met", "not_met", "unknown"]

# --------------------------------------------------------------------------- #
# Vocabulary
# --------------------------------------------------------------------------- #


@dataclass(frozen=True)
class Unit:
    """One searchable idea in a requirement: a word, or a phrase with equivalents."""

    label: str
    pattern: re.Pattern[str]                    # states it (and, when negated, denies it)
    implied: re.Pattern[str] | None = None      # also states it; its negation proves nothing
    denied: re.Pattern[str] | None = None       # rules it out on its own
    known: bool = False                         # a listed topic or concept, not a free word


def _concept(label: str, pattern: str, implied: str | None = None, denied: str | None = None) -> Unit:
    return Unit(label, re.compile(pattern), re.compile(implied) if implied else None,
                re.compile(denied) if denied else None, known=True)


#: (trigger in the request, unit). Only equivalences a reader would not dispute.
_CONCEPTS: tuple[tuple[re.Pattern[str], Unit], ...] = tuple(
    (re.compile(trigger), unit) for trigger, unit in (
        (r"\bin[\s-]?stock\b", _concept(
            "in stock", r"\bin[\s-]stock\b", denied=r"\bout[\s-]of[\s-]stock\b|\bsold[\s-]out\b|\bunavailable\b")),
        (r"\b(?:non|anti)[\s-]?(?:slip|skid)\b|\bslip[\s-]resistant\b",
         _concept("non-slip", r"\b(?:non|anti)[\s-]?(?:slip|skid)\b|\bslip[\s-]resistant\b")),
        (r"\bwater[\s-]?resist(?:ant|ance)\b", _concept(
            "water resistant", r"\bwater[\s-]?resist(?:ant|ance)\b",
            implied=r"\bwater-?proof\b|\bip(?:x|[0-6])[4-9]\b")),
        (r"\bwater-?proof\b", _concept("waterproof", r"\bwater-?proof\b", implied=r"\bip(?:x|[0-6])[78]\b")),
        (r"\bdishwasher[\s-]?safe\b", _concept(
            "dishwasher safe", r"\bdishwasher[\s-]?safe\b|\bsafe (?:to use )?in (?:the |a )?dishwashers?\b"
            r"|(?<=suitable for )dishwashers?\b|(?<=suitable for the )dishwashers?\b",
            denied=r"\bhand[\s-]?wash(?:ing)? only\b")),
        (r"\boven[\s-]?(?:safe|proof)\b", _concept(
            "oven safe", r"\boven[\s-]?(?:safe|proof)\b|\bsafe (?:to use )?in (?:the |an |a )?ovens?\b")),
        (r"\bwall[\s-]?mount(?:able|ed)\b", _concept(
            "wall mountable", r"\bwall[\s-]?mount(?:able|ed)\b|\bmount(?:ed|able)? on (?:a|the|your) wall\b")),
        (r"\bnoise[\s-]?cancel\w*|\banc\b", _concept("noise cancelling", r"\bnoise[\s-]?cancel\w*|\banc\b")),
        (r"\bwireless[\s-]charg\w+", _concept("wireless charging", r"\bwireless(?:ly)?[\s-]charg\w+|\bqi2?[\s-](?:certified|charg\w+)")),
        (r"\b(?:fast|quick|rapid)[\s-]?charg\w+", _concept(
            "fast charging", r"\b(?:fast|quick|rapid|super|turbo)[\s-]?charg\w+")),
        (r"\b4k\b|\buhd\b|\bultra[\s-]hd\b", _concept("4k", r"\b4k\b|\buhd\b|\bultra[\s-]hd\b", implied=r"\b3840\s*[x×]\s*2160\b")),
        (r"\b(?:usb[\s-]?(?:type[\s-]?)?c|type[\s-]c)\b", _concept("usb-c", r"\b(?:usb[\s-]?(?:type[\s-]?)?c|type[\s-]c)\b")),
        (r"\bwi[\s-]?fi\b", _concept("wifi", r"\bwi[\s-]?fi\b")),
        (r"\btouch[\s-]?screen\b", _concept("touchscreen", r"\btouch[\s-]?(?:screen|display)\b")),
        (r"\b(?:headphone|audio|aux)[\s-]?(?:jack|port|socket)\b", _concept(
            "headphone jack", r"\b(?:headphone|audio|aux|3\.5\s?mm)(?:\s\w+)?[\s-]?(?:jack|port|socket)\b")),
        (r"\bmachine[\s-]?wash(?:able|ed)?\b", _concept(
            "machine washable", r"\bmachine[\s-]?wash(?:able|ed)?\b", denied=r"\b(?:dry[\s-]?clean|hand[\s-]?wash(?:ing)?) only\b")),
        (r"\blight[\s-]?weight\b", _concept("lightweight", r"\blight[\s-]?weight\b")),
        (r"\bfold(?:able|ing|s)\b", _concept("foldable", r"\bfold(?:able|ing|s)\b")),
        (r"\b(?:wireless|cordless)\b", _concept("wireless", r"\b(?:wireless|cordless|wire-free)\b")),
    )
)

#: Topic -> words that mean the same thing. Related ideas are left out on
#: purpose: "fast" is not performance, "charging" is not a battery, and a
#: board game is not a gaming product.
_TOPICS: dict[str, tuple[str, ...]] = {
    "gaming": ("gaming", "gamer", "gamers"),
    "camera": ("camera", "cameras", "webcam"),
    "battery": ("battery", "batteries"),
    "student": ("student", "students", "college"),
    "budget": ("budget", "budget-friendly", "affordable", "inexpensive", "economical"),
    "office": ("office", "offices", "workplace", "business"),
    "travel": ("travel", "travelling", "traveling", "portable"),
    "music": ("music", "audio"),
    "performance": ("performance", "powerful"),
    "display": ("display", "displays", "screen", "screens"),
}
_TOPIC_BY_WORD = {word: topic for topic, words in _TOPICS.items() for word in words if word not in ("audio", "business")}

_STOPWORDS = frozenset("""
    a an and or the for to of in on with my i me we us need needs needed want wants good best great nice use using
    something that is are be it its this very also at least most than must should shall have has having would like
    looking prefer preferred preferably ideally ideal essential required require requires requirement please get
    buy find some any really which can will feature features include includes including plus bonus possible
    mandatory definitely absolutely only just new included comes
""".split())

_TOKEN_RE = re.compile(r"[a-z0-9]+")
_COMPOUND_RE = re.compile(r"\b(?:(non|anti)[\s-]([a-z0-9]+)|([a-z]{2,})-free)\b")


@lru_cache(maxsize=512)
def _word_unit(word: str) -> Unit:
    topic = _TOPIC_BY_WORD.get(word)
    if topic:
        return Unit(topic, re.compile(r"\b(?:" + "|".join(map(re.escape, _TOPICS[topic])) + r")\b"), known=True)
    stem = word[:-1] if len(word) > 3 and word.endswith("s") and not word.endswith("ss") else word
    return Unit(word, re.compile(rf"\b{re.escape(stem)}(?:s|es)?\b"))


def parse_units(text: str) -> list[Unit]:
    """The searchable ideas in ``text``, in order and without filler words."""
    found: list[tuple[int, Unit]] = []
    spans: list[tuple[int, int]] = []

    def free(start: int, end: int) -> bool:
        return not any(s < end and start < e for s, e in spans)

    for trigger, unit in _CONCEPTS:
        for match in trigger.finditer(text):
            if free(*match.span()):
                found.append((match.start(), unit))
                spans.append(match.span())
    for match in _COMPOUND_RE.finditer(text):
        if free(*match.span()):
            prefix, word, free_of = match.groups()
            label = f"{prefix}-{word}" if prefix else f"{free_of}-free"
            pattern = rf"\b{prefix}[\s-]?{word}\b" if prefix else rf"\b{free_of}[\s-]free\b"
            found.append((match.start(), Unit(label, re.compile(pattern))))
            spans.append(match.span())
    for match in _TOKEN_RE.finditer(text):
        word = match.group()
        if len(word) >= 2 and word not in _STOPWORDS and free(*match.span()):
            found.append((match.start(), _word_unit(word)))
    units: list[Unit] = []
    for _, unit in sorted(found, key=lambda item: item[0]):
        if unit.label not in (u.label for u in units):
            units.append(unit)
    return units


# --------------------------------------------------------------------------- #
# Parsing the request
# --------------------------------------------------------------------------- #


@dataclass(frozen=True)
class Requirement:
    label: str
    kind: str                       # feature | numeric | count | price | conditional | comparative | unspecified
    text: str = ""
    units: tuple[Unit, ...] = ()
    avoid: bool = False
    preferred: bool = False
    limit: tuple[str, float, str | None] | None = None   # (operator, amount, currency) for price and count
    note: str | None = None         # why it cannot be evaluated


_SENTENCE_SPLIT = re.compile(r"[;\n!?]+|(?<!\d)\.|\.(?!\d)")
_CHUNK_SPLIT = re.compile(r"(?<!\d),|,(?!\d)|\b(?:and|but|with|plus|also)\b|&|\s\+\s")
_BETWEEN = re.compile(r"\bbetween\s+(\S+(?:\s+[a-z]+)?)\s+and\s+(?=[₹$€£\d])")
_CONDITION = re.compile(r"\b(?:if|unless|when|whenever|in case|depending on)\b(?!\s+(?:possible|available|you can))")
_PREFER = re.compile(r"\b(?:prefer(?:red|ably|ence)?|ideally|nice[\s-]to[\s-]have|would like|would love|bonus|optional(?:ly)?"
                     r"|would be (?:nice|great|good)|if (?:possible|available)|when possible)\b")
_PREFER_ONCE = re.compile(r"\b(?:optional|if (?:possible|available)|when possible|would be (?:nice|great|good)|bonus)\W*$")
_REQUIRE = re.compile(r"\b(?:must|need|needs|required?|requires|essential|mandatory|has to|have to)\b")
_FILLER_START = re.compile(
    r"^(?:\W|(?:i|we|it|which|that|this|must|should|need|needs|want|wants|have|has|be|to|a|an|the|please|also|or|ideally"
    r"|prefer|preferred|preferably|would|like|love|looking|for|nice|required?|requires|essential|optional|optionally"
    r"|bonus|is|are|some|really|definitely|with|get|buy|find)\b)+")
_FILLER_END = re.compile(r"(?:\W|\b(?:please|required|essential|mandatory|optional|preferred|if possible|if available"
                         r"|when possible|is a must|would be (?:nice|great|good)|bonus)\b)+$")
_AVOID = re.compile(r"\b(?:no|not|without|avoid|avoiding|never|nothing with|don'?t (?:want|need|like)|do not (?:want|need|like)"
                    r"|exclud(?:e|es|ing)|free (?:of|from)|isn'?t|shouldn'?t|mustn'?t|anything but)\b(?!\s+(?:only|just)\b)")
_FREE_SUFFIX = re.compile(r"^([a-z][a-z ]*?)[\s-]free$")
_NOT_AVOIDED = frozenset({"hands", "hassle", "worry", "stress", "wire", "care", "risk", "duty"})
_COMPARATIVE = re.compile(r"\b(?:better|worse|more|less|fewer|[a-z]{3,}er|same|as [a-z]+)\b.*\b(?:than|as)\b")
_VAGUE = re.compile(r"\btoo\b")
_MONEY = re.compile(r"(₹|rs\.?|inr|us\$|usd|\$|€|eur|£|gbp)\s*(\d[\d.,]*)\s*(k)?\b|(\d[\d.,]*)\s*(k)?\s*(₹|€|£|inr|usd|eur|gbp|dollars?|euros?|pounds? sterling|rupees?|rs\b)")
_MAX_WORDS = r"(?:under|below|less than|at most|no more than|not more than|not over|up to|within|max(?:imum)?(?: of)?|cheaper than|upto)"
_MIN_WORDS = r"(?:over|above|more than|at least|no less than|not less than|not under|min(?:imum)?(?: of)?|from)"
_PRICE_WORDS = re.compile(rf"\b(?:{_MAX_WORDS}|{_MIN_WORDS}|budget(?: of| is)?|price[ds]?|cost(?:s|ing)?|around|about)\b|[<>≤≥]")
_COUNT = re.compile(rf"^(?:(?P<op>{_MAX_WORDS}|{_MIN_WORDS}|exactly)\s+)?(?P<n>\d+|one|two|three|four|five|six|seven|eight|nine|ten)\s+(?P<noun>[a-z].*)$")
_BARE_LIMIT = re.compile(rf"^(?:{_MAX_WORDS}|{_MIN_WORDS})\s+\d[\d.,]*\s*k?$")
_NUMBER_WORDS = {w: i for i, w in enumerate("zero one two three four five six seven eight nine ten".split())}
#: Words that name what a mass is measured of. Without one, the words before
#: "under 2 kg" describe the product ("gaming laptop under 2 kg").
_MEASURED = re.compile(r"\b(?:weigh\w*|weight|load\w*|capacit\w*|support\w*|hold\w*|limit|carr(?:y|ies)|lift\w*|payload|user)\b")
_MASS_TAIL = re.compile(rf"^(?P<head>.+?)\s+(?P<tail>(?:{_MAX_WORDS}|{_MIN_WORDS}|[<>≤≥])\s*\d.*)$")

_CONDITIONAL_NOTE = "Conditional requirements are not evaluated. State what you need directly."
_COMPARATIVE_NOTE = "This compares with another product, which one listing cannot answer."
_VAGUE_NOTE = "This has no measurable limit. Add a number, such as \"under 2 kg\"."
_BARE_NOTE = "Add a unit or currency so this number can be checked."
_CONTRADICTION_NOTE = "Your own requirements contradict each other here, so neither is counted."


def parse_request(text: str | None) -> list[Requirement]:
    """Every separate requirement in the buyer's text, in order, without repeats."""
    if not isinstance(text, str) or not text.strip():
        return []
    lowered = re.sub(r"[ \t]+", " ", text.replace("’", "'").replace("″", '"').lower())
    lowered = _BETWEEN.sub(r"\1 to ", lowered)
    found: list[Requirement] = []
    for sentence in _SENTENCE_SPLIT.split(lowered):
        preferred = False
        for chunk in _condition_chunks(sentence):
            if _CONDITION.search(chunk):
                found.append(Requirement(chunk.strip(" ,."), "conditional", chunk, note=_CONDITIONAL_NOTE))
                continue
            for part in _CHUNK_SPLIT.split(chunk):
                if not part or not part.strip():
                    continue
                once = bool(_PREFER_ONCE.search(part))
                if _PREFER.search(part) and not once:
                    preferred = True
                elif _REQUIRE.search(part):
                    preferred = False
                found += [replace(item, preferred=preferred or once) for item in _parse_part(part.strip())]
    unique: list[Requirement] = []
    for item in found:
        if item.label not in (u.label for u in unique):
            unique.append(item)
    return _mark_contradictions(unique)


def _condition_chunks(sentence: str) -> list[str]:
    """Split off a conditional clause together with its consequence."""
    if not _CONDITION.search(sentence):
        return [sentence]
    pieces = re.split(r"(?<!\d),|,(?!\d)", sentence)
    chunks: list[str] = []
    index = 0
    while index < len(pieces):
        piece = pieces[index]
        starts = _CONDITION.match(piece.strip())
        if starts and index + 1 < len(pieces) and not re.search(r"\b(?:then|must|should|needs?)\b", piece):
            piece = f"{piece},{pieces[index + 1]}"
            index += 1
        chunks.append(piece)
        index += 1
    return chunks


def _clean(text: str) -> str:
    return _FILLER_END.sub("", _FILLER_START.sub("", text)).strip()


def _operator(before: str) -> str:
    if re.search(rf"\b{_MIN_WORDS}\s*$|[>≥]\s*$", before) and not re.search(rf"\b{_MAX_WORDS}\s*$", before):
        return "min"
    return "max"


def _money(part: str) -> tuple[re.Match[str], float, str | None] | None:
    match = _MONEY.search(part)
    if match is None:
        return None
    symbol, amount, thousand = (match[1], match[2], match[3]) if match[2] else (match[6], match[4], match[5])
    try:
        value = float(amount.rstrip(".,").replace(",", "")) * (1000 if thousand else 1)
    except ValueError:
        return None
    word = symbol.strip()
    word = {"dollar": "USD", "dollars": "USD", "euro": "EUR", "euros": "EUR"}.get(word, "GBP" if word.startswith("pound") else word)
    return match, value, currency_from_text(word)


def _parse_part(part: str) -> list[Requirement]:
    money = _money(part)
    if money is not None:
        match, value, currency = money
        rest = _clean(_PRICE_WORDS.sub(" ", part[: match.start()] + " " + part[match.end():]))
        item = Requirement(_clean(part[_price_start(part, match):]) or part, "price", part,
                           limit=(_operator(part[: match.start()].rstrip()), value, currency))
        return (_parse_part(rest) if parse_units(rest) else []) + [item]

    constraints = parse_constraints(part)
    if constraints:
        split = _MASS_TAIL.match(part)
        if split and constraints[0].dimension == "mass" and not _MEASURED.search(part) and parse_units(_clean(split["head"])):
            return _parse_part(split["head"]) + _parse_part(split["tail"])
        return [Requirement(_strip_priority(part), "numeric", _strip_priority(part))]
    text = _clean(part)
    if _BARE_LIMIT.match(text):
        return [Requirement(text, "unspecified", text, note=_BARE_NOTE)]
    if _COMPARATIVE.search(text):
        return [Requirement(text, "comparative", text, note=_COMPARATIVE_NOTE)]
    if _VAGUE.search(text):
        return [Requirement(text, "unspecified", text, note=_VAGUE_NOTE)]
    count = _parse_count(text)
    if count is not None:
        return [count]

    avoid_match = _AVOID.search(part)
    suffix = _FREE_SUFFIX.match(text)
    avoid = avoid_match is not None
    if avoid_match:
        text = part[avoid_match.end():]
    elif suffix and suffix.group(1).split()[-1] not in _NOT_AVOIDED:
        avoid, text = True, suffix.group(1)
    text = _clean(text)
    units = parse_units(text)
    if not units:
        return []
    if len(units) > 1 and all(unit.known for unit in units):
        groups = [(unit,) for unit in units]     # "gaming camera battery" is a list of topics
    else:
        groups = [tuple(units)]
    return [Requirement(("no " if avoid else "") + (g[0].label if len(g) == 1 else text), "feature", text, g, avoid=avoid)
            for g in groups]


def _price_start(part: str, match: re.Match[str]) -> int:
    words = list(_PRICE_WORDS.finditer(part[: match.start()]))
    return words[-1].start() if words else match.start()


def _strip_priority(part: str) -> str:
    text = re.sub(r"^(?:\W|(?:i|we|must|should|need|needs|want|have|has|be|a|an|the|ideally|prefer|preferably|would|like"
                  r"|please|also|or|it)\b)+", "", part)
    return _FILLER_END.sub("", text).strip() or part


def _parse_count(text: str) -> Requirement | None:
    match = _COUNT.match(text)
    if match is None:
        return None
    noun = match["noun"]
    # "2 burners" and "at least 3 hdmi ports" are counts; "2 way radio" is not.
    if not match["op"] and not re.search(r"[a-z]{2,}s$", noun):
        return None
    units = tuple(parse_units(noun))
    if not units:
        return None
    number = float(_NUMBER_WORDS.get(match["n"]) or match["n"])
    operator = "exact" if match["op"] == "exactly" else _operator(match["op"]) if match["op"] else "min"
    if operator != "exact" and match["op"] and match["op"].startswith(("over", "above", "more than")):
        number += 1
    if operator == "max" and match["op"].startswith(("under", "below", "less than")):
        number -= 1
    return Requirement(text, "count", text, units, limit=(operator, number, None))


def _mark_contradictions(items: list[Requirement]) -> list[Requirement]:
    """Requirements no product could satisfy together are the request's problem."""
    clash: set[int] = set()
    parsed: list[list[NumericConstraint]] = [parse_constraints(i.text) if i.kind == "numeric" else [] for i in items]
    for a in range(len(items)):
        for b in range(a + 1, len(items)):
            x, y = items[a], items[b]
            if x.kind == y.kind == "feature" and x.avoid != y.avoid and \
                    {u.label for u in x.units} == {u.label for u in y.units}:
                clash |= {a, b}
            if x.kind == y.kind == "price" and x.limit and y.limit and x.limit[2] == y.limit[2] and x.limit[0] != y.limit[0]:
                low, high = (x, y) if x.limit[0] == "min" else (y, x)
                if low.limit[1] > high.limit[1]:
                    clash |= {a, b}
            for p in parsed[a]:
                for q in parsed[b]:
                    if p.dimension == q.dimension and p.subject == q.subject and (
                            (p.low is not None and q.high is not None and p.low > q.high)
                            or (q.low is not None and p.high is not None and q.low > p.high)):
                        clash |= {a, b}
    return [replace(item, note=_CONTRADICTION_NOTE) if i in clash else item for i, item in enumerate(items)]


# --------------------------------------------------------------------------- #
# Reading the listing
# --------------------------------------------------------------------------- #


@dataclass(frozen=True)
class Segment:
    """A title, a sentence, or one "name: value" specification row."""

    source: str
    raw: str

    @property
    def text(self) -> str:
        return self.raw.replace("’", "'").lower()


_BOUNDARY = re.compile(r"[.;:!?,()\n]|\b(?:but|however|although|though|while|whereas)\b")
_WORDS = re.compile(r"[a-z0-9']+")
_NEGATORS = frozenset("""not no non without never nor lacks lack lacking zero isnt isn't doesnt doesn't dont don't cannot
    cant can't wont won't arent aren't unsuitable excludes excluding""".split())
#: Words allowed between a negator and what it denies ("does not have a built-in ...").
_BETWEEN_OK = frozenset("""a an the any built in fully suitable for designed made of from with use have has include includes
    included support supports feature features come comes offer offers been be is equipped real genuine integrated completely
    truly official provide provides contain contains intended or nor""".split())
#: Words allowed right after a denied thing. Any other word means something
#: else is denied: "no camera shutter" says nothing about the camera.
_AFTER_OK = frozenset("""is are was on for in or and with at to support supported included available function functionality
    feature features capability connectivity version mode provided offered rated certified when nor of""".split())
_IDIOM = re.compile(r"\bno need\b|\bdon't worry\b|\bnever worry\b|\bno (?:more )?(?:worr|hassle)|\b(?:without|not|never|no) "
                    r"(?:\w+ )?(?:compromis|sacrific|losing|giving up)|\bgoodbye to\b|\binstead of\b|\bunlike\b"
                    r"|\bregardless of\b|\b(?:compatible with|works with|fits|for) (?:any|all|most|every)\b|\breplac(?:es|ing|ement)\b|\boptional\b")
_IMITATION = re.compile(r"\b(?:faux|vegan|synthetic|imitation|artificial|fake|pu)[\s-]$")
_FREE_OF = re.compile(r"\bfree (?:of|from)\b[^.;:]*$")
_FREE_AFTER = re.compile(r"^(?:-free\b| free(?=$|[.,;)]))")
_AFTER_DENIAL = re.compile(r"\b(?:not|isn't|aren't|wasn't|weren't) (?:\w+ )?(?:supported|included|available|provided|offered)\b"
                           r"|\b(?:is|are) (?:unavailable|unsupported|excluded)\b|\b(?:sold|available|purchased) separately\b")
_AFTER_NEUTRAL = re.compile(r"^-(?:like|style|look|ready|compatible)\b|^\W*(?:is |are )?(?:optional|not (?:needed|required|necessary)|needed|required|necessary)\b")
_VALUE_NO = re.compile(r"^(?:no|none|not (?:supported|included|available|provided)|absent|without|unsupported|false|sold separately)\W*$")
_VALUE_NEUTRAL = re.compile(r"^(?:n/?a|optional|-+|unknown|varies|not (?:specified|stated|applicable))\W*$")
_NAME_NO = re.compile(r"\b(?:not included|excluded|does not include|sold separately)\b")


def _classify(segment: Segment, start: int, end: int, own_words: frozenset[str]) -> str:
    """Whether the mention at ``start:end`` affirms, denies or proves nothing."""
    text = segment.text
    if segment.source == "specifications" and ":" in text:
        name_end = text.index(":")
        if end <= name_end:
            value = text[name_end + 1:].strip()
            if _VALUE_NO.match(value):
                return "deny"
            if _VALUE_NEUTRAL.match(value):
                return "neutral"
        elif _NAME_NO.search(text[:name_end]):
            return "deny"
    sentence_before = text[:start]
    boundaries = list(_BOUNDARY.finditer(sentence_before))
    before = sentence_before[boundaries[-1].end():] if boundaries else sentence_before
    boundary = _BOUNDARY.search(text, end)
    after = text[end: boundary.start() if boundary else len(text)]
    if _IDIOM.search(before) or _AFTER_NEUTRAL.match(after):
        return "neutral"
    if _IMITATION.search(before) or _FREE_AFTER.match(text[end:]) or _FREE_OF.search(sentence_before):
        return "deny"
    words = _WORDS.findall(before)[-5:]
    for index in range(len(words) - 1, -1, -1):
        if words[index] not in _NEGATORS:
            continue
        between = words[index + 1:]
        if between and between[0] in ("only", "just"):
            break
        if any(word not in _BETWEEN_OK and word not in own_words for word in between):
            if len(between) > 3:
                break       # too far away to concern this mention
            return "neutral"
        following = _WORDS.findall(after)
        return "deny" if not following or following[0] in _AFTER_OK or following[0] in _NEGATORS else "neutral"
    if _AFTER_DENIAL.search(" ".join(_WORDS.findall(after)[:6])):
        return "deny"
    return "affirm"


_IN_ORDER_GAP = re.compile(r"^[\s/-]*(?:(?!(?:with|for|and|or|without|by|not|no)\b)[a-z0-9']+[\s/-]+)?$")
_REVERSED_GAP = re.compile(r"^\s*(?::\s*)?(?:(?:is|are|of|in|made|from|the|a|an|fully|comes|has|been)\s+)*(not\s+)?$")


def _phrase_spans(units: Sequence[Unit], text: str) -> list[tuple[int, int, bool]]:
    """``(start, end, denied)`` where the units occur together as one phrase."""
    spans = [(m.start(), m.end()) for m in units[0].pattern.finditer(text)]
    for unit in units[1:]:
        matches = [m.span() for m in unit.pattern.finditer(text)]
        spans = [(s, m_end) for s, e in spans for m_start, m_end in matches
                 if m_start >= e and _IN_ORDER_GAP.match(text[e:m_start])]
    found = [(s, e, False) for s, e in spans]
    # "The keyboard is not backlit", "Height adjustable".
    head, rest = units[-1], units[:-1]
    for h in head.pattern.finditer(text):
        for s, e, _ in (_phrase_spans(rest, text) if len(rest) > 1 else [(*m.span(), False) for m in rest[0].pattern.finditer(text)]):
            gap = _REVERSED_GAP.match(text[h.end():s]) if s >= h.end() else None
            if gap:
                found.append((h.start(), e, bool(gap.group(1))))
    return found


def _signals(units: Sequence[Unit], segments: Sequence[Segment]) -> dict[str, list[Segment]]:
    """Segments that affirm and that deny the units taken together."""
    signals: dict[str, list[Segment]] = {"affirm": [], "deny": []}
    own = frozenset(word for unit in units for word in _WORDS.findall(unit.label))

    def add(kind: str, segment: Segment) -> None:
        if kind in signals and segment not in signals[kind]:
            signals[kind].append(segment)

    for segment in segments:
        text = segment.text
        if len(units) == 1:
            unit = units[0]
            for match in unit.pattern.finditer(text):
                add(_classify(segment, *match.span(), own), segment)
            if unit.implied:
                for match in unit.implied.finditer(text):
                    if _classify(segment, *match.span(), own) == "affirm":
                        add("affirm", segment)
            if unit.denied and unit.denied.search(text):
                add("deny", segment)
            continue
        for start, end, denied in _phrase_spans(units, text):
            add("deny" if denied else _classify(segment, start, end, own), segment)
        if segment.source == "specifications":
            matches = [unit.pattern.search(text) for unit in units]     # "Base Material: Iron" is an iron base
            if all(matches):
                kinds = {_classify(segment, *m.span(), own) for m in matches if m}
                add("deny" if "deny" in kinds else "affirm" if kinds == {"affirm"} else "neutral", segment)
    return signals


def evaluate_feature(requirement: Requirement, segments: Sequence[Segment]) -> tuple[Status, list[Segment], str | None]:
    """``(status, segments that support it, note)`` for one feature."""
    units = requirement.units
    signals = _signals(units, segments)
    if len(units) > 1 and not signals["affirm"] and not signals["deny"]:
        title = [segment for segment in segments if segment.source == "title"]
        if _signals(units[-1:], title)["affirm"]:
            # The title says what the product is ("laptop"), so what remains to
            # be shown is what the buyer wants of it ("gaming").
            signals = _signals(units[:-1], segments)
        else:
            # "No notifications" rules out smart notifications.
            signals["deny"] = _signals(units[-1:], segments)["deny"]
    affirmed, denied = signals["affirm"], signals["deny"]
    if affirmed and denied:
        return "unknown", affirmed + [s for s in denied if s not in affirmed], "The listing contradicts itself on this."
    if not affirmed and not denied:
        return "unknown", [], None
    stated = bool(affirmed)
    return ("met" if stated != requirement.avoid else "not_met"), affirmed or denied, None


def evaluate_count(requirement: Requirement, segments: Sequence[Segment]) -> tuple[Status, list[Segment]]:
    """"At least 3 HDMI ports" against "HDMI ports: 3" or "three HDMI ports"."""
    assert requirement.limit is not None
    operator, wanted, _ = requirement.limit
    found: list[tuple[float, Segment]] = []
    number = r"(?<![\w.,])(\d{1,3}|" + "|".join(list(_NUMBER_WORDS)[1:]) + r")(?![\w.,]*\d)"
    for segment in segments:
        text = segment.text
        for start, end, _ in _phrase_spans(requirement.units, text) if len(requirement.units) > 1 else \
                [(*m.span(), False) for m in requirement.units[0].pattern.finditer(text)]:
            if _classify(segment, start, end, frozenset()) != "affirm":
                continue
            match = re.search(number + r"\s*(?:x\s*)?(?:[a-z][\w.-]*\s+)?$", text[:start])
            if match is None and segment.source == "specifications":
                match = re.match(r"\s*:\s*" + number + r"\s*$", text[end:])
            if match:
                value = match.group(1)
                found.append((float(_NUMBER_WORDS.get(value) or value), segment))
    if not found:
        return "unknown", []
    verdicts = {value >= wanted if operator == "min" else value <= wanted if operator == "max" else value == wanted
                for value, _ in found}
    support = list(dict.fromkeys(segment for _, segment in found))
    return ("unknown" if len(verdicts) > 1 else "met" if verdicts == {True} else "not_met"), support


def evaluate_price(requirement: Requirement, price: float | None, currency: str | None) -> tuple[Status, str | None]:
    """A price limit against the extracted price; other currencies are not converted."""
    assert requirement.limit is not None
    operator, limit, limit_currency = requirement.limit
    if price is None or currency is None:
        return "unknown", "The listing's price or currency is not known."
    if limit_currency != currency:
        return "unknown", "The price is in a different currency, and ANSME does not convert currencies."
    return ("met" if (price <= limit if operator == "max" else price >= limit) else "not_met"), None
