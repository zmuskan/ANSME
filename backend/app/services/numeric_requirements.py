"""
Deterministic numeric requirement matching ("minimum capacity 120 kg").

Keyword matching treats "120", "kg" and "capacity" as independent words, so a
listing that says "capacity 100 kg" earned partial credit for a 120 kg
requirement, and "1200 kg" matched "120". This module parses a numeric
constraint from a requirement and compares it with the quantities stated in
the product text:

* exact ("120 kg"), minimum ("at least / minimum / 120 kg or more"),
  maximum ("up to / under / 120 kg max") and range ("100-120 kg",
  "between 100 and 120 kg") constraints;
* unit conversion within one dimension (kg/g/lb/oz, mm/cm/m/inch/ft,
  ml/l, W/kW, lm, mAh, Wh, MB/GB/TB, Hz/kHz/MHz/GHz, V, s/min/h). Values in a
  different dimension are never compared. Bounds are compared exactly (up to
  floating-point error); an exact requirement allows only half of the last
  displayed digit, and only for a value converted from another unit;
* the status is ``met`` only when every relevant stated value satisfies
  the constraint, ``not_met`` when every one contradicts it, and
  ``unknown`` when no comparable value is stated or the values conflict.

Relevant values: if the requirement names a subject ("capacity"), only
quantities in clauses mentioning that subject (or, for mass, a load-bearing
synonym) are used; if none do, the result is ``unknown``. A requirement with
no subject ("120 kg") uses every quantity of that dimension. Every number of a
size ("60 x 30 x 20 cm") and both ends of a stated range count. Negated
quantities ("not 120 kg") are ignored, and "10.000" (English 10, German 10000)
is not read. No LLM is involved.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Literal

from app.services.normalization import _is_negated, _is_negated_after

NumericStatus = Literal["met", "not_met", "unknown"]

# unit spelling -> (dimension, factor to the dimension's base unit)
_UNITS: dict[str, tuple[str, float]] = {}


def _add(dimension: str, factor: float, *names: str) -> None:
    for name in names:
        _UNITS[name] = (dimension, factor)


_add("mass", 1.0, "kg", "kgs", "kilogram", "kilograms", "kilo", "kilos")
_add("mass", 0.001, "g", "gm", "gms", "gram", "grams")
_add("mass", 0.000001, "mg", "milligram", "milligrams")
_add("mass", 0.45359237, "lb", "lbs", "pound", "pounds")
_add("mass", 0.028349523125, "oz", "ounce", "ounces")
_add("length", 0.001, "mm", "millimetre", "millimetres", "millimeter", "millimeters")
_add("length", 0.01, "cm", "centimetre", "centimetres", "centimeter", "centimeters")
_add("length", 1.0, "m", "metre", "metres", "meter", "meters")
_add("length", 0.0254, "inch", "inches")
_add("length", 0.3048, "ft", "foot", "feet")
_add("volume", 0.001, "ml", "millilitre", "millilitres", "milliliter", "milliliters")
_add("volume", 1.0, "l", "ltr", "litre", "litres", "liter", "liters")
_add("power", 1.0, "w", "watt", "watts")
_add("power", 1000.0, "kw", "kilowatt", "kilowatts")
_add("charge", 1.0, "mah")
_add("energy", 1.0, "wh")
_add("data", 0.001, "mb")
_add("data", 1.0, "gb")
_add("data", 1000.0, "tb")
_add("frequency", 1.0, "hz")
_add("frequency", 1e3, "khz")
_add("frequency", 1e6, "mhz")
_add("frequency", 1e9, "ghz")
_add("voltage", 1.0, "v", "volt", "volts")
_add("time", 1.0, "s", "sec", "secs", "second", "seconds")
_add("time", 60.0, "min", "mins", "minute", "minutes")
_add("time", 3600.0, "h", "hr", "hrs", "hour", "hours")
# Days and weeks are fixed lengths. A bare "d" is usually "3D", so it is not a unit.
_add("time", 86400.0, "day", "days")
_add("time", 604800.0, "week", "weeks", "wk", "wks")
# Electric current. A bare "a" only counts when written against the number
# ("2.1A"); "2 a day" is not 2 amperes (see ``_unit_ok``).
_add("current", 0.001, "ma", "milliamp", "milliamps", "milliampere", "milliamperes")
_add("current", 1.0, "a", "amp", "amps", "ampere", "amperes")
_add("length", 0.0254, '"')
_add("resolution", 1.0, "mp", "megapixel", "megapixels")
_add("sound", 1.0, "db", "dba", "decibel", "decibels")
_add("rotation", 1.0, "rpm")
_add("brightness", 1.0, "nit", "nits")
# Lumens are light output and nits are screen luminance: they never compare.
_add("light", 1.0, "lm", "lumen", "lumens")
_add("data rate", 1.0, "mbps")
_add("data rate", 1000.0, "gbps")
# Months and years convert exactly into each other but not into days, so they
# are a dimension of their own (warranties, shelf life).
_add("calendar", 1.0, "month", "months")
_add("calendar", 12.0, "year", "years", "yr", "yrs")

_UNIT_ALT = "|".join(sorted((re.escape(u) for u in _UNITS), key=len, reverse=True))
_NUMBER = r"\d+(?:[.,]\d+)*"
# A quantity: number, optional space or hyphen, unit, then not another letter.
_QUANTITY_RE = re.compile(rf"(?<![\w.,])({_NUMBER})\s*-?\s*({_UNIT_ALT})(?![a-z0-9])")
# "100-120 kg", "100 kg to 120 kg", "between 100 and 120 kg" ("and" only after "between",
# so "8 GB RAM and 128 GB storage" stays two quantities).
_RANGE_RE = re.compile(
    rf"(?<![\w.,])(?:between\s+({_NUMBER})\s*(?:({_UNIT_ALT})\s*)?and"
    rf"|({_NUMBER})\s*(?:({_UNIT_ALT})\s*)?(?:-|–|—|to))\s*({_NUMBER})\s*({_UNIT_ALT})(?![a-z0-9])"
)


# Sizes: "60 x 30 x 20 cm", "60cm x 30cm", "2 x 1.5 l" (every number is a stated value).
_DIMS_RE = re.compile(
    rf"(?<![\w.,])({_NUMBER})\s*(?:({_UNIT_ALT})\s*)?[x×*]\s*({_NUMBER})\s*(?:({_UNIT_ALT})\s*)?"
    rf"(?:[x×*]\s*({_NUMBER})\s*)?({_UNIT_ALT})(?![a-z0-9])"
)


def _range_parts(match: re.Match[str]) -> tuple[str, str | None, str, str]:
    b_lo, b_unit, d_lo, d_unit, hi, hi_unit = match.groups()
    return (b_lo or d_lo), (b_unit or d_unit), hi, hi_unit
# Qualifiers may sit up to three words before the number ("minimum load capacity 120 kg").
_GAP = r"(?:\s+[a-z]+){0,3}\s*$"
_NOT = r"(?<!not\s)(?<!no\s)"
_MIN_BEFORE = re.compile(
    r"(?:at\s+least|not\s+(?:under|below)|minimum(?:\s+of)?|(?<!\d\s)(?<!\d)min\.?|no\s+less\s+than|not\s+less\s+than|>=|≥)" + _GAP)
_MIN_STRICT_BEFORE = re.compile(_NOT + r"(?:more\s+than|greater\s+than|over|above|exceeding|>)" + _GAP)
_MAX_BEFORE = re.compile(
    r"(?:at\s+most|not\s+(?:over|above)|maximum(?:\s+of)?|max\.?|no\s+more\s+than|not\s+more\s+than|up\s+to|within|<=|≤)" + _GAP)
_MAX_STRICT_BEFORE = re.compile(_NOT + r"(?:less\s+than|under|below|<)" + _GAP)
_MIN_AFTER = re.compile(r"^\s*(?:or\s+(?:more|above|higher|greater)|and\s+(?:above|up)|\+|minimum|min\b)")
_MAX_AFTER = re.compile(r"^\s*(?:or\s+(?:less|below|lower|fewer)|and\s+(?:below|under)|maximum|max\b)")
# Clauses: sentence ends, ";", newlines, non-numeric commas and "and"/"but".
_CLAUSE_SPLIT_RE = re.compile(r"(?<!\d)[.,]|[.,](?!\d)|[;\n!?]|\b(?:and|but|while|whereas)\b")
_BETWEEN_RE = re.compile(rf"\bbetween\s+({_NUMBER}(?:\s*(?:{_UNIT_ALT}))?)\s+and\s+")
_WORD_RE = re.compile(r"[a-z][a-z]+")
_SUBJECT_STOPWORDS = frozenset({
    "a", "an", "and", "or", "the", "for", "to", "of", "in", "on", "with", "my", "need", "needs",
    "want", "wants", "must", "should", "be", "is", "are", "has", "have", "at", "least", "most",
    "minimum", "maximum", "min", "max", "more", "less", "than", "over", "above", "under", "below",
    "up", "no", "not", "between", "within", "greater", "exceeding", "higher", "lower", "fewer",
    "about", "around", "approx", "approximately", "it", "that", "can", "support",
    "exactly", "exact", "precisely", "only", "just",
})
_BOUND_EPSILON = 1e-9  # relative; absorbs binary floating-point error only


@dataclass(frozen=True)
class StatedValue:
    clause: int
    value: float              # base units
    tolerance: float          # base units; non-zero only for a converted decimal value
    factor: float             # unit factor as written on the page


@dataclass(frozen=True)
class NumericConstraint:
    text: str                 # the requirement clause, e.g. "minimum capacity 120 kg"
    dimension: str
    low: float | None         # in base units
    high: float | None
    low_strict: bool = False
    high_strict: bool = False
    exact: bool = False
    subject: tuple[str, ...] = ()
    factor: float = 1.0       # unit factor of the requirement as written

    def accepts(self, stated: StatedValue) -> bool:
        value = stated.value
        eps = _BOUND_EPSILON * max(1.0, abs(value))
        if self.exact:
            # Same unit: equal up to floating-point error. Converted value ("4.4 lb" for
            # 2 kg): within half of the last digit the page displays.
            tolerance = stated.tolerance if stated.factor != self.factor else 0.0
            return abs(value - (self.low or 0.0)) <= tolerance + eps
        if self.low is not None and (value <= self.low + eps if self.low_strict else value < self.low - eps):
            return False
        if self.high is not None and (value >= self.high - eps if self.high_strict else value > self.high + eps):
            return False
        return True


_AMBIGUOUS_DOT_THOUSANDS_RE = re.compile(r"[1-9]\d{0,2}\.\d{3}")


def _parse_number(raw: str) -> tuple[float, int] | None:
    """
    (value, decimal places). '1,200' -> 1200, '1,5' -> 1.5, '1.299,00' -> 1299.0.
    '10.000' is None: it is 10 in English and 10000 in German, so it is ambiguous.
    """
    if "," in raw and "." in raw:
        raw = raw.replace(".", "").replace(",", ".") if raw.rfind(",") > raw.rfind(".") else raw.replace(",", "")
    elif "," in raw:
        parts = raw.split(",")
        raw = raw.replace(",", "") if all(len(p) == 3 for p in parts[1:]) else raw.replace(",", ".")
    elif _AMBIGUOUS_DOT_THOUSANDS_RE.fullmatch(raw):
        return None
    if raw.count(".") > 1:
        return None
    try:
        value = float(raw)
    except ValueError:
        return None
    return value, len(raw.split(".", 1)[1]) if "." in raw else 0


def _to_float(raw: str) -> float | None:
    parsed = _parse_number(raw)
    return parsed[0] if parsed else None


def _unit_ok(number_text: str, unit: str, raw_span: str, following: str = "") -> bool:
    # "5G"/"4g" without a space is a network generation, not grams.
    if unit == "g" and " " not in raw_span and number_text in {"2", "3", "4", "5", "6"}:
        return False
    # A lone "a" is amperes when written against the number ("2.1A") or when no
    # word follows it ("output 2.1 a"); "2 a day" is an article.
    if unit == "a" and not re.fullmatch(r"[\d.,]+a", raw_span) and re.match(r"\s*[a-z]", following):
        return False
    return True


#: Words that name the same quantity, per dimension. If a requirement uses one,
#: clauses using any of them are relevant, so "supports 120 kg" also sees "maximum
#: user weight 100 kg". Only load-bearing mass terms: "weight" alone (the product's
#: own weight) and "max weight" (ambiguous) are deliberately not members, and the
#: group never applies to other dimensions ("storage capacity" is not a load).
_SUBJECT_GROUPS: dict[str, frozenset[str]] = {
    "mass": frozenset({"capacity", "load", "support", "hold", "user weight", "weight capacity",
                       "weight limit"}),
    "length": frozenset({"screen", "display"}),
    "data": frozenset({"storage", "ssd", "hdd", "rom"}),
}
#: Clauses about something other than the product itself.
_PACKAGE_RE = re.compile(r"\b(?:shipping|package|packaging|packaged|parcel|carton|gross|boxed)\b")
_LOAD_RE = re.compile(r"\b(?:capacity|load|support\w*|hold\w*|user|limit|payload|carr(?:y|ies))\b")
_OWN_WEIGHT_RE = re.compile(r"\bweigh(?:s|t|ts|ing)?\b")


def _subject_terms(text: str) -> tuple[str, ...]:
    words: list[str] = []
    for word in _WORD_RE.findall(text):
        if word in _SUBJECT_STOPWORDS or word in _UNITS:
            continue
        stem = word[:-1] if word.endswith("s") and len(word) > 4 else word
        if stem not in words:
            words.append(stem)
    return tuple(words)


def _expanded_subject(constraint: "NumericConstraint") -> tuple[str, ...]:
    group = _SUBJECT_GROUPS.get(constraint.dimension)
    words = list(constraint.subject)
    if group and (any(word in group for word in words)
                  or any(phrase in constraint.text for phrase in group if " " in phrase)):
        words += [term for term in sorted(group) if term not in words]
    return tuple(words)


def _clauses(text: str) -> list[str]:
    """Lower-cased clauses; "between 100 and 120 kg" is kept whole as "100 to 120 kg"."""
    text = _BETWEEN_RE.sub(r"\1 to ", (text or "").lower())
    text = re.sub(r"(\d)\+(?=\s*[a-z])", r"\1 ", text)
    return [c.strip() for c in _CLAUSE_SPLIT_RE.split(text) if c and c.strip()]


def _tolerance(decimals: int, factor: float) -> float:
    """Half of the last displayed digit, in base units (only for decimal values)."""
    return 0.5 * 10.0 ** -decimals * factor if decimals else 0.0


def _dimension_sets(clause: str, dimension: str | None = None):
    """(match, [(value, tolerance, factor), ...]) for each size such as "60 x 30 x 20 cm":
    every number takes its own unit or the trailing one. The list is empty when a
    number is unparseable, units mix dimensions, or the dimension differs; the match is
    still returned so no part of the size is read as a lone quantity."""
    for match in _DIMS_RE.finditer(clause):
        a, a_unit, b, b_unit, c, unit = match.groups()
        size_dim = _UNITS[unit][0]
        items: list[tuple[float, float, float]] = []
        for raw, own in ((a, a_unit), (b, b_unit), (c, None)):
            if raw is None:
                continue
            dim, factor = _UNITS[own or unit]
            parsed = _parse_number(raw)
            if parsed is None or dim != size_dim:
                items = []
                break
            items.append((parsed[0] * factor, _tolerance(parsed[1], factor), factor))
        yield match, (items if dimension in (None, size_dim) else [])


def _ranges(clause: str, dimension: str | None = None, skip: list[tuple[int, int]] = ()):
    """(match, dimension, low, high, (lo_tol, lo_factor), (hi_tol, hi_factor)) per stated range."""
    for match in _RANGE_RE.finditer(clause):
        if any(start <= match.start() < end for start, end in skip):
            continue
        lo_raw, lo_unit, hi_raw, hi_unit = _range_parts(match)
        dim, hi_factor = _UNITS[hi_unit]
        lo_dim, lo_factor = _UNITS[lo_unit] if lo_unit else (dim, hi_factor)
        lo, hi = _parse_number(lo_raw), _parse_number(hi_raw)
        if lo is None or hi is None or lo_dim != dim or (dimension and dim != dimension):
            continue
        ends = sorted([(lo[0] * lo_factor, _tolerance(lo[1], lo_factor), lo_factor),
                       (hi[0] * hi_factor, _tolerance(hi[1], hi_factor), hi_factor)])
        yield match, dim, ends[0], ends[1]


def _quantities(clause: str, skip: list[tuple[int, int]], dimension: str | None = None):
    """(match, dimension, base value, tolerance, factor) per single quantity outside ``skip``."""
    for match in _QUANTITY_RE.finditer(clause):
        if any(start <= match.start() < end for start, end in skip):
            continue
        number_text, unit = match.groups()
        parsed = _parse_number(number_text)
        dim, factor = _UNITS[unit]
        if parsed is None or not _unit_ok(number_text, unit, match.group(0), clause[match.end():]):
            continue
        if dimension and dim != dimension:
            continue
        yield match, dim, parsed[0] * factor, _tolerance(parsed[1], factor), factor


def requirement_clauses(text: str) -> list[str]:
    """Public clause splitter used by the keyword matcher for mixed requirements."""
    return _clauses(text)


def parse_constraints(requirement: str) -> list[NumericConstraint]:
    """Every numeric constraint in ``requirement``. Each clause has its own subject,
    so "8 GB RAM and 128 GB storage" gives (8 GB, ram) and (128 GB, storage).
    Multi-dimension sizes ("60 x 40 cm") are not parsed as constraints."""
    constraints: list[NumericConstraint] = []
    requirement = re.sub(r"(?<![\w.,])(\d[\d.,]*)\+(?=\s*[a-z])", r"at least \1", (requirement or "").lower())
    for clause in _clauses(requirement):
        found: list[NumericConstraint] = []
        spans = [m.span() for m, _ in _dimension_sets(clause)]
        for match, dim, lo, hi in _ranges(clause, skip=spans):
            spans.append(match.span())
            found.append(NumericConstraint(text=clause, dimension=dim, low=lo[0], high=hi[0], factor=hi[2]))
        for match, dim, value, _, factor in _quantities(clause, spans):
            before, after = clause[: match.start()], clause[match.end():]
            kind = dict(low=None, high=None, low_strict=False, high_strict=False, exact=False)
            if _MIN_BEFORE.search(before) or _MIN_AFTER.search(after):
                kind.update(low=value)
            elif _MAX_BEFORE.search(before) or _MAX_AFTER.search(after):
                kind.update(high=value)
            elif _MIN_STRICT_BEFORE.search(before):
                kind.update(low=value, low_strict=True)
            elif _MAX_STRICT_BEFORE.search(before):
                kind.update(high=value, high_strict=True)
            else:
                kind.update(low=value, high=value, exact=True)
            found.append(NumericConstraint(text=clause, dimension=dim, factor=factor, **kind))
        stripped = _QUANTITY_RE.sub(" ", _RANGE_RE.sub(" ", _DIMS_RE.sub(" ", clause)))
        subject = _subject_terms(stripped)
        constraints += [NumericConstraint(**{**c.__dict__, "subject": subject}) for c in found]
    return constraints


def _negated(clause: str, match: re.Match[str]) -> bool:
    return _is_negated(clause, match.start()) or _is_negated_after(clause, match.end())


def _stated_values(text: str, dimension: str) -> list[StatedValue]:
    """Each un-negated quantity of ``dimension``, tagged with its clause index.
    A stated range or a size ("60 x 30 x 20 cm") contributes every number."""
    values: list[StatedValue] = []
    for index, clause in enumerate(_clauses(text)):
        spans: list[tuple[int, int]] = []
        for match, items in _dimension_sets(clause, dimension):
            spans.append(match.span())
            if not _negated(clause, match):
                values += [StatedValue(index, v, t, f) for v, t, f in items]
        for match, _, lo, hi in _ranges(clause, dimension, skip=spans):
            spans.append(match.span())
            if not _negated(clause, match):
                values += [StatedValue(index, *lo), StatedValue(index, *hi)]
        for match, _, value, tolerance, factor in _quantities(clause, spans, dimension):
            if not _negated(clause, match):
                values.append(StatedValue(index, value, tolerance, factor))
    return values


def _relevant_values(constraint: NumericConstraint, product_text: str) -> list[StatedValue]:
    """Stated values of the constraint's dimension that are about its subject.

    With a subject, only clauses mentioning it count. A weight limit reads the
    product's own weight, never its load rating or package weight, and a
    battery-life limit never reads the charging time."""
    values = _stated_values(product_text, constraint.dimension)
    if not values:
        return values
    clauses = _clauses(product_text)
    if not _PACKAGE_RE.search(constraint.text):
        values = [v for v in values if not _PACKAGE_RE.search(clauses[v.clause])]
    if constraint.dimension == "time" and not re.search(r"\bcharg", constraint.text):
        values = [v for v in values if not re.search(r"\bcharg(?:e|ing)\b", clauses[v.clause])]
    own_weight = [v for v in values if _OWN_WEIGHT_RE.search(clauses[v.clause]) and not _LOAD_RE.search(clauses[v.clause])] \
        if constraint.dimension == "mass" and not _LOAD_RE.search(constraint.text) else []
    subject = _expanded_subject(constraint)
    if not subject:
        return own_weight or values
    if own_weight and all(term.startswith("weigh") for term in constraint.subject):
        return own_weight
    selected: list[StatedValue] = []
    for index in dict.fromkeys(v.clause for v in values):
        mentions = [m.start() for term in subject for m in re.finditer(rf"\b{re.escape(term)}", clauses[index])]
        if mentions:
            in_clause = [v for v in values if v.clause == index]
            selected += _labelled_value(clauses[index], constraint.dimension, mentions, in_clause)
    return selected


def _labelled_value(clause: str, dimension: str, mentions: list[int], values: list[StatedValue]) -> list[StatedValue]:
    """In "16GB RAM 512GB SSD" the RAM value is the one written before "RAM".
    Used only where every value in the clause is followed by its label;
    otherwise all values count and a disagreement stays ``unknown``."""
    matches = [m for m, *_ in _quantities(clause, [], dimension)]
    if len(values) < 2 or len(matches) != len(values):
        return values
    ends_with_label = bool(re.search(r"[a-z]", clause[matches[-1].end():]))
    if not ends_with_label:
        return values
    labelled = [value for i, (match, value) in enumerate(zip(matches, values))
                if any(match.end() <= at < (matches[i + 1].start() if i + 1 < len(matches) else len(clause)) for at in mentions)]
    return labelled or values


def states_comparable_value(requirement: str, product_text: str) -> bool:
    """True when ``product_text`` states at least one value relevant to a numeric
    constraint of ``requirement`` (whether it satisfies, contradicts or conflicts)."""
    return any(_relevant_values(c, product_text) for c in parse_constraints(requirement))


def evaluate_constraint(constraint: NumericConstraint, product_text: str) -> NumericStatus:
    """
    'met' only if every relevant stated value satisfies the constraint, 'not_met'
    if every one contradicts it, otherwise 'unknown'. When the requirement names a
    subject ("capacity"), only values in clauses mentioning it are relevant; if no
    such clause has a comparable value the result is 'unknown', never a match on
    an unrelated number elsewhere on the page.
    """
    values = _relevant_values(constraint, product_text)
    if not values:
        return "unknown"
    verdicts = {constraint.accepts(v) for v in values}
    if verdicts == {True}:
        return "met"
    if verdicts == {False}:
        return "not_met"
    return "unknown"  # conflicting stated values are never 'met'


def evaluate_requirement(requirement: str, product_text: str) -> NumericStatus | None:
    """Status of every numeric constraint in ``requirement`` combined, or None
    when the requirement has no numeric constraint (use keyword matching)."""
    constraints = parse_constraints(requirement)
    if not constraints:
        return None
    statuses = {evaluate_constraint(c, product_text) for c in constraints}
    if "not_met" in statuses:
        return "not_met"
    if statuses == {"met"}:
        return "met"
    return "unknown"
