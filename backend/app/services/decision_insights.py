"""
What a decision rests on, and what would change it.

Everything here is derived from values the engines already computed: no new
data, no model, no guesses.

* ``decision_confidence``  how far the evidence supports a single verdict
* ``checks_before_buying``  what the listing left open, as things to check
* ``verdict_scenarios``    the verdict recomputed under a stated change
* ``requirement_matrix``   both products side by side, requirement by requirement
* ``trade_offs``           what each product gives up
* ``assess_robustness``    whether the comparison winner survives other weights
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from typing import Any

from app.services.normalization import KNOWN_CURRENCY_SYMBOLS, LOW_REVIEW_COUNT, to_positive_float
from app.services.verdict_engine import compute_verdict

__all__ = ["assess_robustness", "checks_before_buying", "decision_confidence", "requirement_matrix",
           "specifications_with_conflicts", "trade_offs", "verdict_scenarios"]

_AVAILABILITY_TEXT = {"out_of_stock": "The listing says it is out of stock.", "preorder": "This is a pre-order or back-order."}


def _money(amount: float, currency: str | None) -> str:
    symbol = KNOWN_CURRENCY_SYMBOLS.get(currency or "", f"{currency} " if currency else "")
    return f"{symbol}{amount:,.0f}" if float(amount).is_integer() else f"{symbol}{amount:,.2f}"


def _assessments(analysis: Mapping[str, Any] | None) -> list[Mapping[str, Any]]:
    items = (analysis or {}).get("requirement_assessments")
    return [item for item in items if isinstance(item, Mapping) and item.get("requirement")] if isinstance(items, list) else []


def specifications_with_conflicts(product: Mapping[str, Any]) -> dict[str, Any] | None:
    """Specifications for requirement matching, with both values of a disputed
    row, so a contradicted number can never pass as a confirmed one."""
    specs = product.get("specifications")
    if not isinstance(specs, Mapping):
        return None
    merged = dict(specs)
    for conflict in product.get("data_conflicts") or []:
        name = str(conflict.get("field", "")).removeprefix("specifications.")
        if name in merged and str(conflict["field"]).startswith("specifications."):
            merged[name] = f"{merged[name]} / {conflict['other']}"
    return merged


# --------------------------------------------------------------------------- #
# One product
# --------------------------------------------------------------------------- #


def decision_confidence(product: Mapping[str, Any], analysis: Mapping[str, Any]) -> dict[str, Any]:
    """
    ``high`` with no open evidence problem, ``medium`` with one or two, else
    ``low``. Always ``low`` when price and rating are both missing. It
    describes the evidence, not the product, and is not a probability.
    """
    reasons: list[str] = []
    price, rating = to_positive_float(product.get("price")), to_positive_float(product.get("rating"))
    count = product.get("review_count")
    if price is None:
        reasons.append("The price was not found.")
    elif not product.get("price_currency"):
        reasons.append("The price has no stated currency.")
    if rating is None:
        reasons.append("No rating was found.")
    elif count is None:
        reasons.append("The number of reviews is not stated.")
    elif count < LOW_REVIEW_COUNT:
        reasons.append(f"The rating rests on only {count} review{'s' if count != 1 else ''}.")
    fields = [c.get("field", "") for c in product.get("data_conflicts") or []]
    if "price" in fields or "rating" in fields:
        reasons.append("The page gives different values for the " + " and ".join(f for f in ("price", "rating") if f in fields) + ".")
    variant = product.get("variant") or {}
    if variant.get("status") in ("unverified", "ambiguous"):
        reasons.append("The price may belong to another variant of this product.")
    if variant.get("product_match") == "unconfirmed":
        reasons.append("The page's product data does not clearly match its title.")
    summary = analysis.get("requirement_summary") or {}
    if summary.get("total") and summary.get("unverified", 0) * 2 > summary["total"]:
        reasons.append(f"{summary['unverified']} of {summary['total']} requirements could not be checked.")
    level = "high" if not reasons else "low" if len(reasons) > 2 or (price is None and rating is None) else "medium"
    return {"level": level, "reasons": reasons}


def checks_before_buying(product: Mapping[str, Any], analysis: Mapping[str, Any]) -> list[dict[str, str]]:
    """Open questions the buyer can settle, most decisive first."""
    checks: list[dict[str, str]] = []

    def add(topic: str, text: str) -> None:
        checks.append({"topic": topic, "text": text})

    variant = product.get("variant") or {}
    if variant.get("product_match") == "unconfirmed":
        add("identity", "Confirm this is the product you meant. The page's data does not match its title.")
    if variant.get("status") == "unverified":
        add("variant", "Confirm the price of the variant you picked. The page's data does not identify it.")
    elif variant.get("status") == "ambiguous" and variant.get("price_range"):
        low, high = variant["price_range"]
        currency = product.get("price_currency")
        add("variant", f"Pick a variant and check its price. Variants cost {_money(low, currency)} to {_money(high, currency)}.")
    for conflict in product.get("data_conflicts") or []:
        name = str(conflict.get("field", "")).removeprefix("specifications.")
        add("conflict", f"Check the {name.lower()}. The page states both {conflict.get('used')} and {conflict.get('other')}.")
    if product.get("availability") in _AVAILABILITY_TEXT:
        add("availability", _AVAILABILITY_TEXT[product["availability"]])
    if to_positive_float(product.get("price")) is None:
        add("price", "Check the price. It was not found on the page.")
    if to_positive_float(product.get("rating")) is None:
        add("rating", "Look for reviews elsewhere. No rating was found on the page.")
    elif product.get("review_count") is not None and product["review_count"] < LOW_REVIEW_COUNT:
        add("rating", "Look for more reviews. This rating rests on very few.")
    for item in _assessments(analysis):
        if item.get("status") in ("met", "not_met"):
            continue
        note = item.get("note")
        add("requirement", f"“{item['requirement']}”: {note}" if note
            else f"Ask the seller about “{item['requirement']}”. The listing does not settle it.")
    return checks[:12]


def verdict_scenarios(
    product: Mapping[str, Any], analysis: Mapping[str, Any], verdict: Mapping[str, Any], budget: float | None
) -> list[dict[str, Any]]:
    """
    The verdict recomputed after one stated change. Only changes that lead to
    a different verdict are listed, so an empty list means none of them would.
    """
    summary = dict(analysis.get("requirement_summary") or {})
    base = {"price": product.get("price"), "rating": product.get("rating"), "budget": budget,
            "review_count": product.get("review_count"), "requirement_summary": summary,
            "availability": product.get("availability")}
    found: list[dict[str, Any]] = []

    def scenario(change: str, **changed: Any) -> None:
        result = compute_verdict(**{**base, **changed})
        if result["verdict"] != verdict["verdict"]:
            found.append({"change": change, "verdict": result["verdict"], "overall_score": result["overall_score"]})

    open_required = sum(1 for item in _assessments(analysis)
                        if item.get("status") not in ("met", "not_met") and item.get("priority") != "preferred"
                        and not item.get("note"))
    if open_required:
        one = open_required == 1
        scenario("The unverified requirement turns out not to be met" if one
                 else f"The {open_required} unverified requirements turn out not to be met",
                 requirement_summary={**summary, "required_not_met": summary.get("required_not_met", 0) + open_required})
    price = to_positive_float(product.get("price"))
    if price is not None and budget is not None and price > budget:
        scenario(f"The price drops to your maximum of {_money(budget, product.get('price_currency'))}", price=budget)
    if product.get("availability") == "out_of_stock":
        scenario("It comes back in stock", availability="in_stock")
    count = product.get("review_count")
    if product.get("rating") is not None and count is not None and count < LOW_REVIEW_COUNT:
        scenario("The rating holds after 200 reviews", review_count=200)
    return found


# --------------------------------------------------------------------------- #
# Two products
# --------------------------------------------------------------------------- #

_RANK = {"met": 2, "unknown": 1, "contradicted": 1, "not_met": 0}


def requirement_matrix(product_a: Mapping[str, Any], product_b: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Each requirement checked for both products, with the evidence for each."""
    sides = [{str(item["requirement"]): item for item in _assessments(product.get("analysis"))}
             for product in (product_a, product_b)]
    rows: list[dict[str, Any]] = []
    for name in sides[0]:
        if name not in sides[1]:
            continue
        cells = [side[name] for side in sides]
        ranks = [_RANK.get(str(cell.get("status")), 1) for cell in cells]
        rows.append({
            "requirement": name,
            "priority": cells[0].get("priority", "required"),
            "product_a": _cell(cells[0]),
            "product_b": _cell(cells[1]),
            "advantage": "product_a" if ranks[0] > ranks[1] else "product_b" if ranks[1] > ranks[0] else None,
        })
    return rows


def _cell(item: Mapping[str, Any]) -> dict[str, Any]:
    status = item.get("status")
    evidence, note = item.get("evidence"), item.get("note")
    return {"status": status if status in ("met", "not_met") else "unknown",
            **({"note": note[:200]} if isinstance(note, str) else {}),
            "evidence": [{"source": str(e.get("source")), "text": str(e.get("text"))[:200]}
                         for e in (evidence if isinstance(evidence, list) else [])[:2] if isinstance(e, Mapping)]}


def trade_offs(
    *, names: tuple[str, str], prices: tuple[float | None, float | None] | None, currency: str | None,
    ratings: tuple[float | None, float | None], matrix: Sequence[Mapping[str, Any]],
    violations: tuple[list[str], list[str]],
) -> list[dict[str, str]]:
    """Factual differences, each naming the product it favours."""
    found: list[dict[str, str]] = []
    keys = ("product_a", "product_b")

    def add(kind: str, side: int, text: str) -> None:
        found.append({"kind": kind, "favours": keys[side], "text": f"{names[side]} {text}"})

    if prices and prices[0] and prices[1] and prices[0] != prices[1]:
        low = 0 if prices[0] < prices[1] else 1
        gap = abs(prices[0] - prices[1])
        add("price", low, f"costs {_money(round(gap, 2), currency)} less ({gap / max(prices[0], prices[1]):.0%}).")
    if ratings[0] is not None and ratings[1] is not None and abs(ratings[0] - ratings[1]) >= 0.05:
        better = 0 if ratings[0] > ratings[1] else 1
        add("rating", better, f"is rated {abs(ratings[0] - ratings[1]):.1f} stars higher, allowing for review counts.")
    for row in matrix:
        for side in (0, 1):
            mine, other = row[keys[side]]["status"], row[keys[1 - side]]["status"]
            if mine == "met" and other != "met":
                state = "rules it out" if other == "not_met" else "does not say"
                add("requirement", side, f"meets “{row['requirement']}”; the other listing {state}.")
    for side in (0, 1):
        if "over_budget" in violations[1 - side] and "over_budget" not in violations[side]:
            add("budget", side, "stays within reach of your budget; the other does not.")
    return found


def assess_robustness(
    decide: Callable[..., str], *, weights: Mapping[str, float], winner: str,
    prices: tuple[float | None, float | None] | None, currency: str | None,
) -> dict[str, Any]:
    """
    Re-decide with each weight halved, doubled and removed.

    ``stable_share`` is the share of these variations that keep the winner:
    ``robust`` when all do, ``mostly_stable`` from 75%, else ``sensitive``.
    ``price_to_change`` is the price at which the other product would win.
    """
    variations: list[tuple[str, str]] = []
    for name, weight in weights.items():
        if name == "review_sentiment":
            continue    # never available without review text
        for label, factor in (("matters half as much", 0.5), ("matters twice as much", 2.0), ("is ignored", 0.0)):
            variations.append((f"{name} {label}", decide({**weights, name: weight * factor})))
    stable = sum(result == winner for _, result in variations) / len(variations)
    label = "robust" if stable == 1 else "mostly_stable" if stable >= 0.75 else "sensitive"
    priorities = {name: decide({**weights, name: weights[name] * 2}) for name in ("value", "quality", "requirements")}
    return {
        "label": label if winner != "tie" else "tie",
        "stable_share": round(stable, 2),
        "variations_tested": len(variations),
        "changes_winner": [{"if": name, "winner": result} for name, result in variations if result != winner],
        "winner_by_priority": priorities,
        "price_to_change": _price_to_change(decide, weights, winner, prices, currency),
    }


def _price_to_change(
    decide: Callable[..., str], weights: Mapping[str, float], winner: str,
    prices: tuple[float | None, float | None] | None, currency: str | None,
) -> dict[str, Any] | None:
    """The highest lower price at which the losing product wins, to 1%."""
    if winner == "tie" or not prices or not prices[0] or not prices[1]:
        return None
    loser = 1 if winner == "product_a" else 0
    key = ("product_a", "product_b")[loser]
    for percent in range(99, 9, -1):
        candidate = round(prices[loser] * percent / 100, 2)
        trial = (candidate, prices[1]) if loser == 0 else (prices[0], candidate)
        if decide(weights, trial) == key:
            return {"product": key, "price": candidate, "currency": currency, "drop_percent": 100 - percent}
    return None
