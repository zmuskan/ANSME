"""
Deterministic, evidence-aware pairwise product comparison engine.

No database access, web requests, LLM calls, or external dependencies.

Public API:
    compare_products(product_a, product_b, context=None) -> dict

Evidence comes first
--------------------
A winner is only named when its own listing supports it. When the buyer stated
required requirements and both listings were checked against the same list, a
product has *sufficient fit* when its listing

  * confirms at least half of the required requirements, and at least one,
  * contradicts none of them, and
  * is not priced more than 10% above the stated maximum.

Unknown is not failed: a silent listing is never "not met". It is not proof
either, so it does not count as confirmed. Preferences never count for or
against sufficient fit.

    both fit         the weighted model below decides
    one fits         it wins (``only_feasible_option`` when the other breaks a
                     stated limit, else ``only_supported_option``), unless it
                     is rated below 2.5
    neither fits     no winner: ``no_fit`` when both break a stated limit,
                     otherwise ``insufficient_evidence``

``decision_state`` is ``winner``, ``tie``, ``insufficient_evidence`` or
``no_fit``. ``winning_key`` stays ``tie`` in the last three, so clients that
predate the state never see a winner that is not one.

Without required requirements, or with older inputs that carry no
per-requirement counts, there is no fit to prove: a product more than 10% over
budget loses to one that is not, and the weighted model decides the rest.

Winner selection: weighted multi-factor model (``weighted_multi_factor_v2``)
----------------------------------------------------------------------------
The winner is NOT decided by any single field. Each product is scored on up
to four merit dimensions, each normalized to 0..1:

    value            Price relative to the other product, and fit to the
                     user's budget when a budget in the same currency is
                     known. Requires both prices in one known currency.
                       relative_i = min(price) / price_i
                       budget_fit_i = 1 if price_i <= budget
                                      else max(0, 1 - (price_i - budget) / budget)
                       with budget:    value_i = 0.5 * budget_fit_i + 0.5 * relative_i
                       without budget: value_i = relative_i, and the dimension
                                       weight is multiplied by 0.6, because a
                                       price difference without a budget is a
                                       weak value signal (the verdict engine
                                       likewise treats value as unassessable
                                       without a budget).
    quality          Published star rating. When BOTH review counts are known,
                     the rating is reliability-adjusted with a Bayesian prior
                       adjusted = (n * rating + m * prior) / (n + m)
                     (prior = 3.5, m = 20) so a 5.0 from 3 reviews does not beat
                     a 4.6 from 5,000. If only one count is known, that rating
                     is adjusted only when it rests on fewer than 20 reviews;
                     an unknown count is never penalised.
                       quality = clamp((rating - 2.5) / 2.5, 0, 1)
                     (retail ratings cluster in 3.5-5.0; everything below 2.5
                     is uniformly poor).
    requirements     (met + 0.5 * unverified) / total. An unverified requirement
                     is neutral, so one lucky check out of four does not beat
                     three confirmed out of four.
    review_sentiment Positive-review ratio from actual review text. Star ratings
                     are never used as sentiment.

A dimension is only used when it can be assessed for BOTH products. Missing
data is unknown: it removes the dimension from the comparison instead of
counting as a zero. The composite is the weighted mean over the comparable
dimensions (weights renormalized to the comparable set).

Weights depend on the shared product category (``CATEGORY_WEIGHT_PROFILES``);
products in different or unknown categories use the default profile.

Close calls and tie-breakers
    If the composite margin is below ``DECISION_MARGIN`` (or nothing is
    comparable), tie-breakers are applied in order, each only when both
    values are known and differ:
        1. higher (reliability-adjusted) rating
        2. better requirements coverage
        3. lower verified price
        4. higher existing overall score (beyond ``SCORE_TIE_TOLERANCE``)
    Otherwise the result is a tie. Evidence completeness is never a
    tie-breaker, because that would treat missing data as negative evidence.

Confidence
    ``coverage`` = share of the profile weight that was comparable;
    ``completeness`` = the lower evidence completeness of the two products.
    confidence = coverage * (0.5 + 0.5 * completeness), halved for close calls.
    Labels: >= 0.6 high, >= 0.35 medium, otherwise low.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from typing import Any

from app.services.analysis_engine import analyze_product
from app.services.decision_insights import assess_robustness, requirement_matrix, trade_offs
from app.services.evidence_completeness import compute_evidence_completeness
from app.services.normalization import (
    KNOWN_CURRENCY_SYMBOLS,
    LOW_REVIEW_COUNT,
    currency_from_text,
    normalize_currency,
    reliability_adjusted_rating,
    to_finite_float,
    to_positive_float,
)

MODEL_NAME = "weighted_multi_factor_v2"

SCORE_TIE_TOLERANCE = 0.05
MAX_LABEL_LENGTH = 60
MAX_TRAITS = 5

#: Composite margins (0..1 scale) below this are close calls.
DECISION_MARGIN = 0.03
#: A price this far above the stated maximum is not an option when the other
#: product fits. Smaller overruns are weighed by the value dimension.
BUDGET_TOLERANCE = 0.10
#: How much a stated priority multiplies its dimension's weight.
PRIORITY_FACTOR = 2.0
#: Share of the checkable required requirements a listing must confirm before
#: its product can be named the winner.
MINIMUM_VERIFIED_SHARE = 0.5
#: Kinds of requirement no listing can settle ("lighter than my old one").
#: They stay unknown and are set aside when the share is worked out.
_UNCHECKABLE = ("comparative", "conditional", "unspecified")
DECISION_STATES = ("winner", "tie", "insufficient_evidence", "no_fit")
PRIORITIES = ("value", "quality", "requirements")
#: Ratings differing by less than this are treated as equal in tie-breaks.
RATING_TIE_TOLERANCE = 0.05

NO_BUDGET_VALUE_WEIGHT_FACTOR = 0.6
RATING_FLOOR = 2.5
RATING_CEILING = 5.0
DIMENSIONS = ("value", "quality", "requirements", "review_sentiment")

CATEGORY_WEIGHT_PROFILES: dict[str, dict[str, float]] = {
    "default": {"value": 0.30, "quality": 0.35, "requirements": 0.25, "review_sentiment": 0.10},
    # Fit to stated needs/specs matters most for electronics.
    "Electronics": {"value": 0.25, "quality": 0.30, "requirements": 0.35, "review_sentiment": 0.10},
    "Fashion": {"value": 0.35, "quality": 0.35, "requirements": 0.15, "review_sentiment": 0.15},
    "Beauty": {"value": 0.25, "quality": 0.35, "requirements": 0.20, "review_sentiment": 0.20},
    "Books": {"value": 0.30, "quality": 0.45, "requirements": 0.15, "review_sentiment": 0.10},
    "Home": {"value": 0.30, "quality": 0.35, "requirements": 0.25, "review_sentiment": 0.10},
}

# Common alternative field names. These are read-only compatibility aliases.
_PRICE_KEYS = ("price", "current_price", "selling_price", "sale_price")
_PRICE_TEXT_KEYS = ("price_text", "displayed_price", "formatted_price")
_CURRENCY_KEYS = ("price_currency", "currency", "currency_code")
_RATING_KEYS = ("rating", "average_rating", "star_rating")
_REVIEW_COUNT_KEYS = ("review_count", "reviews_count", "num_reviews", "ratings_count")
_REVIEW_LIST_KEYS = ("reviews", "customer_reviews", "review_texts")
# Explicit review-text sentiment only. The legacy ``sentiment_score`` field was
# a rescaled star rating and is deliberately NOT accepted here.
_SENTIMENT_KEYS = (
    "positive_review_ratio",
    "positive_review_fraction",
    "positive_sentiment_ratio",
)
_REQUIREMENT_SCORE_KEYS = (
    "requirements_match_score",
    "requirement_match_score",
    "requirements_coverage",
)
_SCORE_KEYS = ("overall_score", "final_score")


def compare_products(
    product_a: Mapping[str, Any],
    product_b: Mapping[str, Any],
    context: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """
    Compare two already-analyzed products.

    Args:
        product_a, product_b: Analyzed products. Recognised keys include
            title, price, price_currency, rating, review_count, overall_score,
            verdict, category, description, specifications, requirements,
            requirements_match_score, positive_review_ratio, and a nested
            ``analysis`` block from the analysis engine.
        context: Optional ``{"budget": float, "budget_currency": str}``
            describing the user's purchase constraints.

    Raises:
        TypeError: if either product is not a mapping.
    """
    if not isinstance(product_a, Mapping) or not isinstance(product_b, Mapping):
        raise TypeError("product_a and product_b must be mappings.")
    context = context if isinstance(context, Mapping) else {}

    name_a = _label(product_a, "Product A")
    name_b = _label(product_b, "Product B")

    price_a, price_b = _get_price(product_a), _get_price(product_b)
    currency_a, currency_b = _get_currency(product_a), _get_currency(product_b)
    prices_comparable = (
        currency_a is not None
        and currency_a == currency_b
        and price_a is not None
        and price_b is not None
    )

    rating_a, rating_b = _get_rating(product_a), _get_rating(product_b)
    score_a = _get_first_number(product_a, _SCORE_KEYS)
    score_b = _get_first_number(product_b, _SCORE_KEYS)
    requirement_a, requirement_b = _requirement_match(product_a), _requirement_match(product_b)
    reviews_a, reviews_b = _review_status(product_a), _review_status(product_b)
    sentiment_a, sentiment_b = _review_sentiment(product_a), _review_sentiment(product_b)
    completeness_a = compute_evidence_completeness(product_a)
    completeness_b = compute_evidence_completeness(product_b)

    budget = to_positive_float(context.get("budget"))
    budget_currency = normalize_currency(context.get("budget_currency"))
    budget_applies = (
        prices_comparable and budget is not None and budget_currency == currency_a
    )

    profile_name, profile = _weight_profile(product_a, product_b)
    priority = context.get("priority") if context.get("priority") in PRIORITIES else None
    profile = _prioritised(profile, priority)
    adjusted_rating_a, adjusted_rating_b, rating_adjusted = _reliability_adjusted_ratings(
        rating_a, rating_b, reviews_a["review_count"], reviews_b["review_count"]
    )
    # Overall scores are only a fair tie-breaker when both were computed from
    # the same kinds of evidence. The verdict engine renormalizes and caps
    # scores when price or rating is unknown, so a product with a missing
    # rating must not win or lose on that difference alone.
    overall_scores_comparable = (
        (price_a is None) == (price_b is None)
        and (rating_a is None) == (rating_b is None)
    )
    fit_a, fit_b = _required_fit(product_a, requirement_a), _required_fit(product_b, requirement_b)
    fit_checked = fit_a is not None and fit_b is not None and fit_a["required"] == fit_b["required"]
    violations_a = _violations(requirement_a, price_a, budget if budget_applies else None)
    violations_b = _violations(requirement_b, price_b, budget if budget_applies else None)

    def decide(
        weights: Mapping[str, float], prices: tuple[float | None, float | None] = (price_a, price_b)
    ) -> tuple[dict[str, dict[str, Any]], dict[str, Any], tuple[str, str, str, bool]]:
        """The whole decision for one set of weights and prices."""
        dims = _score_dimensions(
            profile=weights,
            price_a=prices[0] if prices_comparable else None,
            price_b=prices[1] if prices_comparable else None,
            budget=budget if budget_applies else None,
            rating_a=adjusted_rating_a,
            rating_b=adjusted_rating_b,
            rating_adjusted=rating_adjusted,
            requirement_a=_comparable_requirement_score(requirement_a, requirement_b),
            requirement_b=_comparable_requirement_score(requirement_b, requirement_a),
            sentiment_a=sentiment_a,
            sentiment_b=sentiment_b,
        )
        combined = _composite(dims)
        applied_budget = budget if budget_applies else None
        broken = (_violations(requirement_a, prices[0], applied_budget),
                  _violations(requirement_b, prices[1], applied_budget))
        ratings = (adjusted_rating_a, adjusted_rating_b)
        gate = (_evidence_gate((fit_a, fit_b), broken, ratings) if fit_checked and fit_a and fit_b
                else _feasibility_winner(broken, (requirement_a, requirement_b), ratings))
        return dims, combined, gate or _choose_winner(
            composite=combined,
            adjusted_rating_a=adjusted_rating_a,
            adjusted_rating_b=adjusted_rating_b,
            requirement_a=dims["requirements"]["product_a"],
            requirement_b=dims["requirements"]["product_b"],
            price_a=prices[0] if prices_comparable else None,
            price_b=prices[1] if prices_comparable else None,
            score_a=score_a if overall_scores_comparable else None,
            score_b=score_b if overall_scores_comparable else None,
        )

    dimensions, composite, (winner_key, rule, reason, close_call) = decide(profile)
    state = rule if rule in ("insufficient_evidence", "no_fit") else "tie" if winner_key == "tie" else "winner"
    winner_title = (
        name_a if winner_key == "product_a"
        else name_b if winner_key == "product_b"
        else "tie"
    )

    coverage = round(
        sum(profile[d] for d, info in dimensions.items() if info["status"] == "compared"), 2
    )
    confidence = _confidence(
        coverage,
        min(completeness_a["score"], completeness_b["score"]),
        close_call,
        winner_key,
    )
    robustness = assess_robustness(
        lambda weights, prices=(price_a, price_b): decide(weights, prices)[2][0],
        weights=profile,
        winner=winner_key,
        prices=(price_a, price_b) if prices_comparable else None,
        currency=currency_a,
    )
    winner_fit = fit_a if winner_key == "product_a" else fit_b if winner_key == "product_b" else None
    unsettled = bool(winner_fit and winner_fit["unknown"])
    if confidence["label"] == "high" and (robustness["label"] == "sensitive" or unsettled):
        confidence = {**confidence, "label": "medium"}

    warnings = _data_warnings(
        product_a=product_a,
        product_b=product_b,
        prices_comparable=prices_comparable,
        currency_a=currency_a,
        currency_b=currency_b,
        budget=budget,
        budget_applies=budget_applies,
        reviews_a=reviews_a,
        reviews_b=reviews_b,
        rating_a=rating_a,
        rating_b=rating_b,
        rating_adjusted=rating_adjusted,
        sentiment_a=sentiment_a,
        sentiment_b=sentiment_b,
        requirement_a=requirement_a,
        requirement_b=requirement_b,
        close_call=close_call,
        coverage=coverage,
        state=state,
        winner_fit=winner_fit,
        preferences_open=[_preferences_only_open(item) for item in (requirement_a, requirement_b)],
        winner_key=winner_key,
    )

    price_difference = None
    price_difference_percent = None
    if prices_comparable and price_a is not None and price_b is not None:
        price_difference = round(abs(price_a - price_b), 2)
        price_difference_percent = round(price_difference / max(price_a, price_b) * 100, 2)

    dimension_winners = {
        "overall_winner": _dimension_winner(score_a, score_b, name_a, name_b),
        "rating_winner": _dimension_winner(rating_a, rating_b, name_a, name_b),
        "price_winner": _dimension_winner(
            price_a if prices_comparable else None,
            price_b if prices_comparable else None,
            name_a,
            name_b,
            higher_is_better=False,
        ),
        "value_winner": _dimension_winner(
            dimensions["value"]["product_a"], dimensions["value"]["product_b"], name_a, name_b
        ),
        "quality_winner": _dimension_winner(
            dimensions["quality"]["product_a"], dimensions["quality"]["product_b"], name_a, name_b
        ),
        "requirements_winner": _dimension_winner(
            requirement_a["score"], requirement_b["score"], name_a, name_b
        ),
        "review_availability_winner": _dimension_winner(
            _review_availability_value(reviews_a),
            _review_availability_value(reviews_b),
            name_a,
            name_b,
        ),
        "review_sentiment_winner": _dimension_winner(sentiment_a, sentiment_b, name_a, name_b),
    }

    traits_a = _extract_traits(
        price_a, price_b, prices_comparable, requirement_a, requirement_b,
        reviews_a, reviews_b, sentiment_a, sentiment_b, rating_a, rating_b,
    )
    traits_b = _extract_traits(
        price_b, price_a, prices_comparable, requirement_b, requirement_a,
        reviews_b, reviews_a, sentiment_b, sentiment_a, rating_b, rating_a,
    )

    return {
        "winner": winner_title,
        "winning_key": winner_key,
        "decision_state": state,
        "score_difference": (
            round(abs(score_a - score_b), 2)
            if score_a is not None and score_b is not None
            else None
        ),
        "dimension_winners": dimension_winners,
        "comparison": {
            "price": _compare_price(
                price_a, price_b, currency_a, currency_b, name_a, name_b, prices_comparable
            ),
            "rating": _compare_rating(rating_a, rating_b, name_a, name_b),
            "overall": _compare_overall(
                score_a, score_b, name_a, name_b, _verdict(product_a), _verdict(product_b)
            ),
            "requirements": _compare_requirements(requirement_a, requirement_b, name_a, name_b),
            "reviews": _compare_reviews(reviews_a, reviews_b, name_a, name_b),
            "review_sentiment": _compare_sentiment(sentiment_a, sentiment_b, name_a, name_b),
        },
        "strengths_and_weaknesses": {"product_a": traits_a, "product_b": traits_b},
        "evidence": {
            "product_a": _evidence_summary(
                product_a, name_a, price_a, currency_a, rating_a, score_a,
                requirement_a, reviews_a, sentiment_a, completeness_a,
            ),
            "product_b": _evidence_summary(
                product_b, name_b, price_b, currency_b, rating_b, score_b,
                requirement_b, reviews_b, sentiment_b, completeness_b,
            ),
        },
        "decision_policy": {
            "model": MODEL_NAME,
            "dimensions": list(DIMENSIONS),
            "category_profile": profile_name,
            "weights": dict(profile),
            "decision_margin": DECISION_MARGIN,
            "priority": priority or "balanced",
            "budget_tolerance": BUDGET_TOLERANCE,
            "minimum_verified_share": MINIMUM_VERIFIED_SHARE,
            "tie_breakers": [
                "reliability_adjusted_rating",
                "requirements_match",
                "lower_verified_price",
                "overall_score",
            ],
        },
        "requirement_matrix": requirement_matrix(product_a, product_b),
        "trade_offs": trade_offs(
            names=(name_a, name_b),
            prices=(price_a, price_b) if prices_comparable else None,
            currency=currency_a,
            ratings=(adjusted_rating_a, adjusted_rating_b),
            matrix=requirement_matrix(product_a, product_b),
            violations=(violations_a, violations_b),
        ),
        "robustness": robustness,
        "decision": {
            "model": MODEL_NAME,
            "state": state,
            "rule": rule,
            "reason": reason,
            "close_call": close_call,
            "composite_scores": composite["scores"],
            "margin": composite["margin"],
            "dimension_scores": dimensions,
            "weight_coverage": coverage,
            "confidence": confidence,
            "budget_applied": budget_applies,
            "violations": {"product_a": violations_a, "product_b": violations_b},
            "required_fit": {
                "applied": fit_checked,
                "product_a": _fit_report(fit_a, violations_a),
                "product_b": _fit_report(fit_b, violations_b),
            },
            "evidence_completeness": {
                "product_a": completeness_a,
                "product_b": completeness_b,
            },
            "warnings": warnings,
            "price_comparable": prices_comparable,
            "currency_a": currency_a,
            "currency_b": currency_b,
            "price_difference": price_difference,
            "price_difference_percent_of_higher": price_difference_percent,
            "requirements_match": {"product_a": requirement_a, "product_b": requirement_b},
            "review_status": {"product_a": reviews_a, "product_b": reviews_b},
            "review_sentiment": {"product_a": sentiment_a, "product_b": sentiment_b},
        },
    }


# ---------------------------------------------------------------------------
# Multi-factor scoring
# ---------------------------------------------------------------------------

def _weight_profile(
    product_a: Mapping[str, Any], product_b: Mapping[str, Any]
) -> tuple[str, dict[str, float]]:
    category_a = product_a.get("category")
    category_b = product_b.get("category")
    if (
        isinstance(category_a, str)
        and category_a == category_b
        and category_a in CATEGORY_WEIGHT_PROFILES
    ):
        return category_a, CATEGORY_WEIGHT_PROFILES[category_a]
    return "default", CATEGORY_WEIGHT_PROFILES["default"]


def _prioritised(profile: Mapping[str, float], priority: str | None) -> dict[str, float]:
    """The profile with the buyer's priority weighted up, still summing to 1."""
    weights = {name: weight * (PRIORITY_FACTOR if name == priority else 1.0) for name, weight in profile.items()}
    total = sum(weights.values())
    return {name: round(weight / total, 4) for name, weight in weights.items()} if priority else dict(profile)


def _reliability_adjusted_ratings(
    rating_a: float | None,
    rating_b: float | None,
    count_a: int | None,
    count_b: int | None,
) -> tuple[float | None, float | None, bool]:
    """
    Shrink ratings toward the prior by review count.

    With both counts known, both are adjusted. With one known, that rating is
    adjusted only when it is known to rest on few reviews; the unknown count
    is neither penalised nor rewarded.
    """
    if rating_a is None or rating_b is None:
        return rating_a, rating_b, False
    both = count_a is not None and count_b is not None

    def adjust(rating: float, count: int | None) -> float:
        if count is None or (not both and count >= LOW_REVIEW_COUNT):
            return rating
        return reliability_adjusted_rating(rating, count)

    return adjust(rating_a, count_a), adjust(rating_b, count_b), both


def _comparable_requirement_score(own: Mapping[str, Any], other: Mapping[str, Any]) -> float | None:
    """
    The requirement score used to rank two products.

    When both were checked against the same list, unverified requirements
    count half: neither a pass nor a failure. Otherwise the plain ratio is used.
    """
    if own["score"] is None or other["score"] is None:
        return own["score"]
    a, b = own.get("summary") or {}, other.get("summary") or {}
    total = a.get("total")
    if not total or total != b.get("total"):
        return own["score"]
    return round((int(a.get("met") or 0) + 0.5 * int(a.get("unverified") or 0)) / total, 4)


def _violations(requirements: Mapping[str, Any], price: float | None, budget: float | None) -> list[str]:
    """Stated limits this product is known to break."""
    found: list[str] = []
    if int((requirements.get("summary") or {}).get("required_not_met") or 0) > 0:
        found.append("requirement_not_met")
    if price is not None and budget is not None and price > budget * (1 + BUDGET_TOLERANCE):
        found.append("over_budget")
    return found


def _required_fit(product: Mapping[str, Any], requirement: Mapping[str, Any]) -> dict[str, int] | None:
    """
    Counts for the required requirements, or ``None`` when none were stated or
    the input has no per-requirement counts (analyses saved by older versions).
    """
    summary = requirement.get("summary") or {}
    required = summary.get("required_total")
    if not isinstance(required, int) or required <= 0:
        return None
    met, not_met = int(summary.get("required_met") or 0), int(summary.get("required_not_met") or 0)
    items = _nested_analysis(product).get("requirement_assessments")
    uncheckable = sum(
        1 for item in (items if isinstance(items, list) else [])
        if isinstance(item, Mapping) and item.get("method") in _UNCHECKABLE
        and item.get("priority") != "preferred" and item.get("status") not in ("met", "not_met")
    )
    return {
        "required": required,
        "met": met,
        "not_met": not_met,
        "unknown": max(0, required - met - not_met),
        "checkable": max(0, required - uncheckable),
        "preferred_met": max(0, int(summary.get("met") or 0) - met),
    }


def _enough_verified(fit: Mapping[str, int]) -> bool:
    return fit["met"] > 0 and fit["not_met"] == 0 and fit["met"] >= MINIMUM_VERIFIED_SHARE * fit["checkable"]


def _fit_report(fit: Mapping[str, int] | None, violations: Sequence[str]) -> dict[str, Any] | None:
    if fit is None:
        return None
    status = (
        "contradicted" if fit["not_met"]
        else "unverified" if not fit["met"]
        else "confirmed" if not fit["unknown"]
        else "partial"
    )
    return {**fit, "status": status, "sufficient": _enough_verified(fit) and not violations}


_BROKEN = {"requirement_not_met": "fails a requirement you stated", "over_budget": "is well over your budget"}


def _broken_text(violations: Sequence[str]) -> str:
    return " and ".join(_BROKEN[item] for item in violations)


def _fit_sentence(label: str, fit: Mapping[str, int], broken: Sequence[str]) -> str:
    """One product's standing, in the terms the policy uses."""
    of = f"{fit['required']} thing{'s' if fit['required'] != 1 else ''} you need"
    if fit["not_met"]:
        text = f"The listing for {label} rules out {fit['not_met']} of the {of} and confirms {fit['met']}"
    elif fit["met"]:
        text = f"The listing for {label} confirms {fit['met']} of the {of}"
    elif fit["preferred_met"]:
        text = f"The listing for {label} only confirms nice-to-haves, and none of the {of}"
    else:
        text = f"The listing for {label} confirms none of the {of}"
    return text + (", but the price is well over your budget." if "over_budget" in broken else ".")


def _evidence_gate(
    fits: tuple[Mapping[str, int], Mapping[str, int]],
    broken: tuple[list[str], list[str]],
    ratings: tuple[float | None, float | None],
) -> tuple[str, str, str, bool] | None:
    """The decision when at least one product lacks sufficient fit."""
    sufficient = [_enough_verified(fit) and not violations for fit, violations in zip(fits, broken)]
    if all(sufficient):
        return None
    labels = ("Product A", "Product B")
    standing = " ".join(_fit_sentence(*item) for item in zip(labels, fits, broken))
    if any(sufficient):
        side = 0 if sufficient[0] else 1
        rating = ratings[side]
        if rating is None or rating >= RATING_FLOOR:
            key = ("product_a", "product_b")[side]
            if broken[1 - side]:
                return key, "only_feasible_option", (
                    f"{labels[side]} is the only one that fits: the other product {_broken_text(broken[1 - side])}."
                ), False
            return key, "only_supported_option", (
                f"{labels[side]} is the only one whose listing backs up enough of what you need. {standing}"
            ), False
        standing += f" {labels[side]} is also rated below {RATING_FLOOR}, too low to recommend."
    if all(broken):
        return "tie", "no_fit", f"Neither product fits. {standing}", False
    return "tie", "insufficient_evidence", (
        f"{standing} A lower price or a higher rating can't show that a product does what you need."
    ), False


def _preferences_only_open(requirement: Mapping[str, Any]) -> bool:
    """Only preferences were stated, and this listing confirms none of them."""
    summary = requirement.get("summary") or {}
    return bool(summary.get("preferred_total")) and summary.get("required_total") == 0 and not summary.get("met")


def _feasibility_winner(
    broken: tuple[list[str], list[str]],
    requirements: tuple[Mapping[str, Any], Mapping[str, Any]],
    ratings: tuple[float | None, float | None],
) -> tuple[str, str, str, bool] | None:
    """Without required requirements to prove, a product that breaks a stated
    limit loses to one that does not."""
    if bool(broken[0]) == bool(broken[1]):
        return None
    side = 1 if broken[0] else 0
    met = [int((item.get("summary") or {}).get("required_met") or 0) for item in requirements]
    if met[side] < met[1 - side] or (ratings[side] is not None and ratings[side] < RATING_FLOOR):
        return None
    return ("product_a", "product_b")[side], "only_feasible_option", (
        f"{('Product A', 'Product B')[side]} is the only one that fits: the other product {_broken_text(broken[1 - side])}."
    ), False


def _quality(rating: float) -> float:
    return _clamp01((rating - RATING_FLOOR) / (RATING_CEILING - RATING_FLOOR))


def _budget_fit(price: float, budget: float) -> float:
    if price <= budget:
        return 1.0
    return _clamp01(1.0 - (price - budget) / budget)


def _unavailable(weight: float, note: str) -> dict[str, Any]:
    return {
        "status": "unavailable",
        "product_a": None,
        "product_b": None,
        "weight": 0.0,
        "profile_weight": weight,
        "note": note,
    }


def _compared(a: float, b: float, weight: float, profile_weight: float, note: str) -> dict[str, Any]:
    return {
        "status": "compared",
        "product_a": round(a, 4),
        "product_b": round(b, 4),
        "weight": round(weight, 4),
        "profile_weight": profile_weight,
        "note": note,
    }


def _score_dimensions(
    *,
    profile: Mapping[str, float],
    price_a: float | None,
    price_b: float | None,
    budget: float | None,
    rating_a: float | None,
    rating_b: float | None,
    rating_adjusted: bool,
    requirement_a: float | None,
    requirement_b: float | None,
    sentiment_a: float | None,
    sentiment_b: float | None,
) -> dict[str, dict[str, Any]]:
    dims: dict[str, dict[str, Any]] = {}

    weight = profile["value"]
    if price_a is not None and price_b is not None:
        low = min(price_a, price_b)
        relative_a, relative_b = low / price_a, low / price_b
        if budget is not None:
            dims["value"] = _compared(
                0.5 * _budget_fit(price_a, budget) + 0.5 * relative_a,
                0.5 * _budget_fit(price_b, budget) + 0.5 * relative_b,
                weight,
                weight,
                "Relative price and fit to the stated budget.",
            )
        else:
            dims["value"] = _compared(
                relative_a,
                relative_b,
                weight * NO_BUDGET_VALUE_WEIGHT_FACTOR,
                weight,
                "Relative price only; no comparable budget was supplied, so "
                "price carries reduced weight.",
            )
    else:
        dims["value"] = _unavailable(
            weight, "Both prices in one known currency are required."
        )

    weight = profile["quality"]
    if rating_a is not None and rating_b is not None:
        dims["quality"] = _compared(
            _quality(rating_a),
            _quality(rating_b),
            weight,
            weight,
            "Reliability-adjusted rating (both review counts known)."
            if rating_adjusted
            else "Published rating; review counts are not both known, so "
            "rating reliability was not adjusted.",
        )
    else:
        dims["quality"] = _unavailable(weight, "Both published ratings are required.")

    weight = profile["requirements"]
    if requirement_a is not None and requirement_b is not None:
        dims["requirements"] = _compared(
            requirement_a,
            requirement_b,
            weight,
            weight,
            "Share of the stated requirements the listing meets; an unverified "
            "requirement counts as half (not verified specification compliance).",
        )
    else:
        dims["requirements"] = _unavailable(
            weight, "Requirements were not assessed for both products."
        )

    weight = profile["review_sentiment"]
    if sentiment_a is not None and sentiment_b is not None:
        dims["review_sentiment"] = _compared(
            sentiment_a, sentiment_b, weight, weight, "Positive-review ratio from review text."
        )
    else:
        dims["review_sentiment"] = _unavailable(
            weight, "Review text sentiment is not available for both products."
        )

    return dims


def _composite(dimensions: Mapping[str, Mapping[str, Any]]) -> dict[str, Any]:
    compared = [d for d in dimensions.values() if d["status"] == "compared"]
    total_weight = sum(d["weight"] for d in compared)
    if not compared or total_weight <= 0:
        return {"scores": None, "margin": None}
    a = sum(d["weight"] * d["product_a"] for d in compared) / total_weight
    b = sum(d["weight"] * d["product_b"] for d in compared) / total_weight
    return {
        "scores": {"product_a": round(a, 4), "product_b": round(b, 4)},
        "margin": round(a - b, 4),
    }


def _choose_winner(
    *,
    composite: Mapping[str, Any],
    adjusted_rating_a: float | None,
    adjusted_rating_b: float | None,
    requirement_a: float | None,
    requirement_b: float | None,
    price_a: float | None,
    price_b: float | None,
    score_a: float | None,
    score_b: float | None,
) -> tuple[str, str, str, bool]:
    """Return ``(winning_key, rule, reason, close_call)``."""
    margin = composite["margin"]
    if margin is not None and abs(margin) >= DECISION_MARGIN:
        key = "product_a" if margin > 0 else "product_b"
        label = "Product A" if key == "product_a" else "Product B"
        return (
            key,
            "weighted_score",
            f"{label} scores higher overall on what could be compared for both.",
            False,
        )

    close_call = margin is not None
    prefix = (
        "The weighted scores are within the decision margin; "
        if close_call
        else "No merit dimension could be compared for both products; "
    )

    if (
        adjusted_rating_a is not None
        and adjusted_rating_b is not None
        and abs(adjusted_rating_a - adjusted_rating_b) >= RATING_TIE_TOLERANCE
    ):
        key = "product_a" if adjusted_rating_a > adjusted_rating_b else "product_b"
        label = "Product A" if key == "product_a" else "Product B"
        return key, "tie_breaker_rating", f"{prefix}{label} has the higher rating.", close_call

    if requirement_a is not None and requirement_b is not None and requirement_a != requirement_b:
        key = "product_a" if requirement_a > requirement_b else "product_b"
        label = "Product A" if key == "product_a" else "Product B"
        return (
            key,
            "tie_breaker_requirements",
            f"{prefix}{label} matches more of the stated requirements.",
            close_call,
        )

    if price_a is not None and price_b is not None and price_a != price_b:
        key = "product_a" if price_a < price_b else "product_b"
        label = "Product A" if key == "product_a" else "Product B"
        return (
            key,
            "tie_breaker_price",
            f"{prefix}{label} has the lower verified price in the shared currency.",
            close_call,
        )

    if (
        score_a is not None
        and score_b is not None
        and abs(score_a - score_b) > SCORE_TIE_TOLERANCE
    ):
        key = "product_a" if score_a > score_b else "product_b"
        label = "Product A" if key == "product_a" else "Product B"
        return (
            key,
            "tie_breaker_overall_score",
            f"{prefix}{label} has the higher existing overall score.",
            close_call,
        )

    return (
        "tie",
        "insufficient_distinguishing_evidence",
        "The available comparable evidence does not establish a reliable winner.",
        close_call,
    )


def _confidence(
    coverage: float, completeness: float, close_call: bool, winner_key: str
) -> dict[str, Any]:
    score = coverage * (0.5 + 0.5 * completeness)
    if close_call:
        score *= 0.5
    if winner_key == "tie":
        score = 0.0
    score = round(_clamp01(score), 2)
    label = "high" if score >= 0.6 else "medium" if score >= 0.35 else "low"
    return {"score": score, "label": label}


# ---------------------------------------------------------------------------
# Field extraction
# ---------------------------------------------------------------------------

def _get_price(product: Mapping[str, Any]) -> float | None:
    for key in (*_PRICE_KEYS, *_PRICE_TEXT_KEYS):
        if key in product:
            value = _parse_price(product.get(key))
            if value is not None:
                return value
    return None


def _parse_price(value: Any) -> float | None:
    """Parse a positive price from a number or a simple formatted string."""
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, float)):
        return to_positive_float(value)
    if not isinstance(value, str):
        return None
    cleaned = re.sub(r"(?i)\b(?:INR|USD|EUR|GBP|RS\.?|RUPEES?)\b", "", value)
    for symbol in ("₹", "$", "€", "£", ","):
        cleaned = cleaned.replace(symbol, "")
    cleaned = cleaned.strip()
    if not re.fullmatch(r"\d+(?:\.\d+)?", cleaned):
        return None
    return to_positive_float(cleaned)


def _get_currency(product: Mapping[str, Any]) -> str | None:
    for key in _CURRENCY_KEYS:
        currency = normalize_currency(product.get(key))
        if currency is not None:
            return currency
    # Infer currency only from an explicit symbol/code in a price string.
    for key in ("price_raw", *_PRICE_TEXT_KEYS, "price"):
        value = product.get(key)
        if isinstance(value, str):
            currency = currency_from_text(value)
            if currency is not None:
                return currency
    return None


def _get_rating(product: Mapping[str, Any]) -> float | None:
    """Return a rating in (0, 5]; zero or out-of-range values are unknown."""
    for key in _RATING_KEYS:
        if key in product:
            number = to_positive_float(product.get(key))
            if number is not None and number <= 5.0:
                return number
    return None


def _nested_analysis(product: Mapping[str, Any]) -> Mapping[str, Any]:
    analysis = product.get("analysis")
    return analysis if isinstance(analysis, Mapping) else {}


def _requirement_match(product: Mapping[str, Any]) -> dict[str, Any]:
    """
    Requirement coverage on a 0..1 scale, or ``None`` when not assessable.

    Sources, in order: an explicit structured score; the analysis engine's
    ``requirement_match`` (0-10) when requirements were actually assessed;
    lexical coverage of ``requirements`` against the product text.
    """
    for key in _REQUIREMENT_SCORE_KEYS:
        if key in product:
            score = _normalise_ratio(product.get(key))
            if score is not None:
                return {"score": score, "method": "provided_structured_score",
                        "matched": None, "total": None}

    analysis = _nested_analysis(product)
    summary = analysis.get("requirement_summary")
    if isinstance(summary, Mapping) and summary.get("status") == "insufficient_evidence":
        # The analysis looked and could not verify any requirement: unknown,
        # which must not fall through to a count that scores it as unmet.
        total = summary.get("total")
        return {"score": None, "method": "insufficient_evidence", "matched": None, "summary": dict(summary),
                "total": total if isinstance(total, int) else None}
    if analysis.get("requirements_assessed") is True:
        raw = to_finite_float(analysis.get("requirement_match"))
        if raw is not None and 0.0 <= raw <= 10.0:
            matched = analysis.get("matched_requirements")
            unmatched = analysis.get("unmatched_requirements")
            total = (
                len(matched) + len(unmatched)
                if isinstance(matched, list) and isinstance(unmatched, list)
                else None
            )
            if isinstance(summary, Mapping) and isinstance(summary.get("evaluated"), int):
                total = summary["evaluated"]  # the score's denominator
            return {
                "score": round(raw / 10.0, 4),
                "summary": dict(summary) if isinstance(summary, Mapping) else None,
                "method": "analysis_engine_lexical",
                "matched": len(matched) if isinstance(matched, list) else None,
                "total": total,
            }

    # Products that were not analysed: check their requirements the same way.
    requirements = _as_text_list(product.get("requirements") or product.get("user_requirements"))
    if not requirements or not _product_text_parts(product):
        return {"score": None, "method": "unavailable", "matched": None,
                "total": len(requirements) if requirements else None}
    specifications = product.get("specifications") or product.get("attributes")
    features = product.get("features")
    description = [product.get("description")] + (list(features) if isinstance(features, (list, tuple)) else [])
    result = analyze_product(
        product.get("title"),
        "\n".join(text for text in description if isinstance(text, str)),
        _get_price(product),
        None,
        requirements="\n".join(requirements),
        price_currency=_get_currency(product),
        specifications=specifications if isinstance(specifications, Mapping) else None,
    )
    details = result.get("requirement_summary") or {}
    return {
        "score": round(result["requirement_match"] / 10.0, 4) if result["requirement_match"] is not None else None,
        "method": "lexical_listing_text",
        "matched": details.get("met"),
        "total": details.get("evaluated"),
        "summary": details,
    }


def _product_text_parts(product: Mapping[str, Any]) -> list[str]:
    parts: list[str] = []
    for key in ("title", "description", "features", "attributes", "specifications",
                "category", "brand"):
        value = product.get(key)
        if isinstance(value, str):
            parts.append(value)
        elif isinstance(value, Mapping):
            parts.extend(
                f"{k} {v}" for k, v in value.items()
                if isinstance(k, str) and isinstance(v, (str, int, float))
            )
        elif isinstance(value, Sequence) and not isinstance(value, (str, bytes)):
            parts.extend(str(item) for item in value if isinstance(item, (str, int, float)))
    return parts


def _as_text_list(value: Any) -> list[str]:
    if isinstance(value, str):
        return [value.strip()] if value.strip() else []
    if isinstance(value, Sequence) and not isinstance(value, (str, bytes)):
        return [item.strip() for item in value if isinstance(item, str) and item.strip()]
    return []


def _normalise_ratio(value: Any) -> float | None:
    """Accept a ratio on a 0-1 or 0-100 scale."""
    number = to_finite_float(value)
    if number is None:
        return None
    if 0 <= number <= 1:
        return number
    if 1 < number <= 100:
        return number / 100
    return None


def _review_status(product: Mapping[str, Any]) -> dict[str, Any]:
    explicit_count = _get_first_number(product, _REVIEW_COUNT_KEYS)
    count = explicit_count if explicit_count is not None and explicit_count >= 0 else None

    review_items = None
    for key in _REVIEW_LIST_KEYS:
        value = product.get(key)
        if isinstance(value, Sequence) and not isinstance(value, (str, bytes)):
            review_items = value
            break

    if count is not None:
        has_reviews: bool | None = count > 0
        source = "review_count"
    elif review_items is not None:
        count = len(review_items)
        has_reviews = count > 0
        source = "review_list"
    else:
        has_reviews = None
        source = "unknown"

    return {
        "has_reviews": has_reviews,
        "review_count": int(count) if count is not None else None,
        "source": source,
    }


def _review_sentiment(product: Mapping[str, Any]) -> float | None:
    """
    Explicit review-text sentiment on a 0..1 scale, or ``None``.

    Star ratings, verdicts and descriptions are never treated as sentiment.
    """
    for key in _SENTIMENT_KEYS:
        if key in product:
            value = _normalise_ratio(product.get(key))
            if value is not None:
                return value
    nested = _nested_analysis(product).get("review_sentiment")
    if isinstance(nested, Mapping) and nested.get("status") == "assessed":
        value = to_finite_float(nested.get("score"))
        if value is not None and 0.0 <= value <= 1.0:
            return value
    return None


# ---------------------------------------------------------------------------
# Presentation
# ---------------------------------------------------------------------------

def _evidence_summary(
    product: Mapping[str, Any],
    name: str,
    price: float | None,
    currency: str | None,
    rating: float | None,
    score: float | None,
    requirements: dict[str, Any],
    reviews: dict[str, Any],
    sentiment: float | None,
    completeness: dict[str, Any],
) -> dict[str, Any]:
    return {
        "title": name,
        "price": price,
        "price_currency": currency,
        "rating": rating,
        "overall_score": score,
        "requirements_match": requirements,
        "review_count": reviews["review_count"],
        "has_reviews": reviews["has_reviews"],
        "positive_review_ratio": sentiment,
        "evidence_completeness": completeness,
        "verdict": _verdict(product),
    }


def _extract_traits(
    target_price: float | None,
    opponent_price: float | None,
    prices_comparable: bool,
    target_req: dict[str, Any],
    opponent_req: dict[str, Any],
    target_reviews: dict[str, Any],
    opponent_reviews: dict[str, Any],
    target_sentiment: float | None,
    opponent_sentiment: float | None,
    target_rating: float | None,
    opponent_rating: float | None,
) -> dict[str, list[str]]:
    strengths: list[str] = []
    weaknesses: list[str] = []

    if prices_comparable and target_price is not None and opponent_price is not None:
        if target_price < opponent_price:
            strengths.append(
                f"Lower price ({_fmt_number(target_price)} vs {_fmt_number(opponent_price)})"
            )
        elif target_price > opponent_price:
            weaknesses.append(
                f"Higher price ({_fmt_number(target_price)} vs {_fmt_number(opponent_price)})"
            )

    req_a, req_b = target_req["score"], opponent_req["score"]
    if req_a is not None and req_b is not None and req_a != req_b:
        if req_a > req_b:
            strengths.append(f"Better requirements match ({req_a:.0%})")
        else:
            weaknesses.append(f"Weaker requirements match ({req_a:.0%})")

    has_a, has_b = target_reviews["has_reviews"], opponent_reviews["has_reviews"]
    if has_a is True and has_b is False:
        strengths.append("Customer reviews are available")
    elif has_a is False and has_b is True:
        weaknesses.append("No customer reviews are available")

    if target_sentiment is not None and opponent_sentiment is not None:
        if target_sentiment > opponent_sentiment:
            strengths.append(f"More positive review sentiment ({target_sentiment:.0%})")
        elif target_sentiment < opponent_sentiment:
            weaknesses.append(f"Less positive review sentiment ({target_sentiment:.0%})")

    if target_rating is not None and opponent_rating is not None:
        if target_rating > opponent_rating:
            strengths.append(
                f"Higher published rating ({target_rating:.1f} vs {opponent_rating:.1f})"
            )
        elif target_rating < opponent_rating:
            weaknesses.append(
                f"Lower published rating ({target_rating:.1f} vs {opponent_rating:.1f})"
            )

    # Never fabricate generic positive or negative evidence.
    if not strengths:
        strengths.append("No verified comparative advantage identified")
    if not weaknesses:
        weaknesses.append("No verified comparative disadvantage identified")
    return {"strengths": strengths[:MAX_TRAITS], "weaknesses": weaknesses[:MAX_TRAITS]}


def _compare_price(
    price_a: float | None,
    price_b: float | None,
    currency_a: str | None,
    currency_b: str | None,
    name_a: str,
    name_b: str,
    prices_comparable: bool,
) -> str:
    if not prices_comparable or price_a is None or price_b is None:
        return (
            "A reliable price comparison is unavailable: both prices must be "
            "known in a shared currency. Available currencies: "
            f"{currency_a or 'unknown'} and {currency_b or 'unknown'}."
        )
    symbol = _currency_symbol(currency_a)
    if price_a == price_b:
        return f"Both products cost {symbol}{_fmt_number(price_a)}."
    if price_a < price_b:
        cheaper, pricier, low, high = name_a, name_b, price_a, price_b
    else:
        cheaper, pricier, low, high = name_b, name_a, price_b, price_a
    difference = high - low
    return (
        f"{cheaper} is cheaper by {symbol}{_fmt_number(difference)} "
        f"({difference / high * 100:.1f}% less than {pricier})."
    )


def _compare_rating(
    rating_a: float | None, rating_b: float | None, name_a: str, name_b: str
) -> str:
    if rating_a is None and rating_b is None:
        return "Published ratings are unavailable for both products."
    if rating_a is None:
        return f"Rating is unavailable for {name_a}."
    if rating_b is None:
        return f"Rating is unavailable for {name_b}."
    if rating_a == rating_b:
        return f"Both products have the same published rating ({rating_a:.1f})."
    higher = name_a if rating_a > rating_b else name_b
    return f"{higher} has the higher published rating."


def _compare_overall(
    score_a: float | None,
    score_b: float | None,
    name_a: str,
    name_b: str,
    verdict_a: str | None,
    verdict_b: str | None,
) -> str:
    if score_a is None and score_b is None:
        sentence = "An overall-score comparison is unavailable."
    elif score_a is None:
        sentence = f"An overall score is unavailable for {name_a}."
    elif score_b is None:
        sentence = f"An overall score is unavailable for {name_b}."
    elif abs(score_a - score_b) <= SCORE_TIE_TOLERANCE:
        sentence = f"Both products have essentially the same overall score ({score_a:.1f})."
    else:
        leader = name_a if score_a > score_b else name_b
        sentence = (
            f"{leader} has the higher overall score "
            f"({max(score_a, score_b):.1f} vs {min(score_a, score_b):.1f})."
        )
    if verdict_a and verdict_b:
        sentence += f" Existing verdicts: {name_a} — {verdict_a}; {name_b} — {verdict_b}."
    return sentence


def _compare_requirements(
    requirement_a: dict[str, Any], requirement_b: dict[str, Any], name_a: str, name_b: str
) -> str:
    a, b = requirement_a["score"], requirement_b["score"]
    if a is None and b is None:
        return "Requirement matching could not be assessed for either product."
    if a is None:
        return f"Requirement matching is unavailable for {name_a}."
    if b is None:
        return f"Requirement matching is unavailable for {name_b}."
    if a == b:
        return f"Both products have the same assessed requirement match ({a:.0%})."
    better = name_a if a > b else name_b
    return f"{better} has the higher assessed requirement match."


def _compare_reviews(
    reviews_a: dict[str, Any], reviews_b: dict[str, Any], name_a: str, name_b: str
) -> str:
    a, b = reviews_a["has_reviews"], reviews_b["has_reviews"]
    if a is None or b is None:
        return (
            "Review availability is unknown for at least one product; "
            "unknown does not mean zero reviews."
        )
    if a and not b:
        return f"{name_a} has customer reviews; {name_b} has none reported."
    if b and not a:
        return f"{name_b} has customer reviews; {name_a} has none reported."
    if not a and not b:
        return "Neither product has reported customer reviews."

    def fmt(count: int | None) -> str:
        return "unknown" if count is None else str(count)

    return (
        f"Both products have reviews. Reported counts: "
        f"{fmt(reviews_a['review_count'])} and {fmt(reviews_b['review_count'])}."
    )


def _compare_sentiment(
    sentiment_a: float | None, sentiment_b: float | None, name_a: str, name_b: str
) -> str:
    if sentiment_a is None or sentiment_b is None:
        return (
            "Comparable review sentiment is unavailable. "
            "Published star ratings are not treated as sentiment."
        )
    if sentiment_a == sentiment_b:
        return "Both products have the same assessed positive-review ratio."
    better = name_a if sentiment_a > sentiment_b else name_b
    return f"{better} has the higher assessed positive-review ratio."


def _data_warnings(
    *,
    product_a: Mapping[str, Any],
    product_b: Mapping[str, Any],
    prices_comparable: bool,
    currency_a: str | None,
    currency_b: str | None,
    budget: float | None,
    budget_applies: bool,
    reviews_a: dict[str, Any],
    reviews_b: dict[str, Any],
    rating_a: float | None,
    rating_b: float | None,
    rating_adjusted: bool,
    sentiment_a: float | None,
    sentiment_b: float | None,
    requirement_a: dict[str, Any],
    requirement_b: dict[str, Any],
    close_call: bool,
    coverage: float,
    state: str,
    winner_fit: Mapping[str, int] | None,
    preferences_open: Sequence[bool],
    winner_key: str,
) -> list[str]:
    warnings: list[str] = []
    if winner_fit and winner_fit["unknown"]:
        count = winner_fit["unknown"]
        warnings.append(
            f"The listing for {'Product A' if winner_key == 'product_a' else 'Product B'} does not settle {count} of the "
            f"{winner_fit['required']} things you need. Check {'it' if count == 1 else 'them'} before you buy."
        )
    if state == "winner" and preferences_open[0 if winner_key == "product_a" else 1]:
        warnings.append(
            f"{'Product A' if winner_key == 'product_a' else 'Product B'} wins on price and rating. "
            "Its listing confirms none of the things you would like."
        )
    assessed = [bool((item.get("summary") or {}).get("total")) for item in (requirement_a, requirement_b)]
    if assessed[0] != assessed[1]:
        warnings.append("Your requirements were only checked for one of the products, so they did not decide the result.")
    if not prices_comparable:
        warnings.append(
            "Price and value could not be compared because both prices in a "
            "shared, known currency are required."
        )
    if budget is not None and not budget_applies:
        warnings.append(
            "The budget was not applied because its currency does not match "
            "the comparable product prices."
        )
    if rating_a is not None and rating_b is not None and not rating_adjusted:
        warnings.append(
            "Review counts are not known for both products, so rating "
            "reliability was not adjusted."
        )
    for label, rating, reviews in (
        ("Product A", rating_a, reviews_a),
        ("Product B", rating_b, reviews_b),
    ):
        count = reviews["review_count"]
        if rating is not None and count is not None and count < LOW_REVIEW_COUNT:
            warnings.append(
                f"{label}'s rating is based on only {count} "
                f"review{'s' if count != 1 else ''}, so it may not be reliable."
            )
    # No warning for unknown review availability: a missing rating or review
    # count is already reported where it matters, on the product itself.
    if sentiment_a is None or sentiment_b is None:
        warnings.append("Comparable customer-review sentiment is unavailable.")
    if "lexical" in requirement_a["method"] or "lexical" in requirement_b["method"]:
        warnings.append(
            "Lexical requirement matches indicate text coverage, not verified "
            "specification compliance."
        )
    if close_call:
        warnings.append(
            "The weighted scores are very close; the result was decided by a tie-breaker."
        )
    if coverage < 0.35:
        warnings.append(
            "Less than a third of the scoring dimensions could be compared; "
            "treat the result as low confidence."
        )
    for label, product, currency in (
        ("Product A", product_a, currency_a),
        ("Product B", product_b, currency_b),
    ):
        if _get_price(product) is not None and currency is None:
            warnings.append(f"{label} has a numeric price but no verified currency.")
    return list(dict.fromkeys(warnings))


# ---------------------------------------------------------------------------
# General utilities
# ---------------------------------------------------------------------------

def _dimension_winner(
    val_a: float | None,
    val_b: float | None,
    name_a: str,
    name_b: str,
    higher_is_better: bool = True,
) -> str:
    """Winner on one dimension; ``"N/A"`` unless both values are known."""
    if val_a is None or val_b is None:
        return "N/A"
    if val_a == val_b:
        return "tie"
    if higher_is_better:
        return name_a if val_a > val_b else name_b
    return name_a if val_a < val_b else name_b


def _review_availability_value(reviews: dict[str, Any]) -> float | None:
    value = reviews["has_reviews"]
    return None if value is None else (1.0 if value else 0.0)


def _get_first_number(product: Mapping[str, Any], keys: Sequence[str]) -> float | None:
    for key in keys:
        if key in product:
            number = to_finite_float(product.get(key))
            if number is not None:
                return number
    return None


def _clamp01(value: float) -> float:
    return max(0.0, min(1.0, value))


def _verdict(product: Mapping[str, Any]) -> str | None:
    value = product.get("verdict")
    if isinstance(value, str) and value.strip():
        return value.strip().upper()
    return None


def _label(product: Mapping[str, Any], fallback: str) -> str:
    title = product.get("title")
    if not isinstance(title, str) or not title.strip():
        title = product.get("name")
    if isinstance(title, str) and title.strip():
        text = title.strip()
        if len(text) > MAX_LABEL_LENGTH:
            return text[: MAX_LABEL_LENGTH - 1].rstrip() + "…"
        return text
    return fallback


def _fmt_number(value: float | None) -> str:
    if value is None:
        return "N/A"
    if float(value).is_integer():
        return f"{value:,.0f}"
    return f"{value:,.2f}"


def _currency_symbol(currency: str | None) -> str:
    return KNOWN_CURRENCY_SYMBOLS.get(currency or "", f"{currency or ''} ")


__all__ = [
    "CATEGORY_WEIGHT_PROFILES",
    "DECISION_MARGIN",
    "LOW_REVIEW_COUNT",
    "MAX_LABEL_LENGTH",
    "DECISION_STATES",
    "MINIMUM_VERIFIED_SHARE",
    "MODEL_NAME",
    "SCORE_TIE_TOLERANCE",
    "compare_products",
]
