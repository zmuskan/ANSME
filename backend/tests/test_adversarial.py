"""
Adversarial and regression tests for the scoring layer.

Covers the verdict engine's missing-data semantics, and comparison cases that
are easy to get wrong: budget fit, requirements fit, missing data, review-count
reliability, negated feature mentions, category-specific weights and
insufficient evidence.
"""

from __future__ import annotations

import os
import unittest
from unittest.mock import AsyncMock, patch
from uuid import uuid4

os.environ.setdefault("DATABASE_URL", "sqlite://")

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api import analyze as analyze_module
from app.auth import get_current_user_id
from app.core.rate_limit import reset_all_limiters
from app.db.database import get_db
from app.services.analysis_engine import analyze_product
from app.services.comparison_engine import LOW_REVIEW_COUNT, compare_products
from app.services.normalization import contains_unnegated
from app.services.verdict_engine import MAX_SCORE_INCOMPLETE_EVIDENCE, compute_verdict

BUDGET = {"budget": 1000, "budget_currency": "INR"}


def product(title: str, **fields) -> dict:
    return {"title": title, "price_currency": "INR", **fields}


def assessed(score: float) -> dict:
    return {
        "requirement_match": score,
        "requirements_assessed": True,
        "matched_requirements": [],
        "unmatched_requirements": [],
    }


# --------------------------------------------------------------------------- #
# Verdict engine: missing data is unknown, not a 2.5-star rating
# --------------------------------------------------------------------------- #


class VerdictMissingDataTests(unittest.TestCase):
    def test_complete_data_scores_exactly_as_before(self) -> None:
        # 0.45 * 10 + 0.45 * 9.6 + 0.10 * 10 = 9.82 -> 9.8 (original formula).
        result = compute_verdict(price=90000, rating=4.8, budget=100000)
        self.assertEqual(result["overall_score"], 9.8)
        self.assertEqual(result["verdict"], "WORTH IT")
        self.assertEqual(
            result["metrics"],
            {"value_score": 10.0, "rating_score": 9.6, "confidence_score": 10.0},
        )
        self.assertEqual(result["missing_inputs"], [])
        self.assertEqual(result["contributions"], {"value": 4.5, "rating": 4.32, "confidence": 1.0})

    def test_missing_rating_is_not_reported_as_a_score(self) -> None:
        result = compute_verdict(price=900, rating=None, budget=1000)
        self.assertIsNone(result["metrics"]["rating_score"])
        self.assertEqual(result["missing_inputs"], ["rating"])
        self.assertEqual(result["contributions"]["rating"], 0.0)

    def test_missing_rating_is_not_treated_as_a_poor_rating(self) -> None:
        # Regression: a missing rating used to score 5.0, identical to a real
        # 2.5-star rating, so "unknown" was indistinguishable from "mediocre".
        unknown = compute_verdict(price=900, rating=None, budget=1000)
        mediocre = compute_verdict(price=900, rating=2.5, budget=1000)
        poor = compute_verdict(price=900, rating=1.0, budget=1000)
        self.assertGreater(unknown["overall_score"], mediocre["overall_score"])
        self.assertGreater(unknown["overall_score"], poor["overall_score"])

    def test_missing_evidence_cannot_earn_worth_it(self) -> None:
        for kwargs in (
            {"price": 900, "rating": None, "budget": 1000},
            {"price": None, "rating": 5.0, "budget": 1000},
            {"price": None, "rating": 4.9},
        ):
            with self.subTest(**kwargs):
                result = compute_verdict(**kwargs)
                self.assertLessEqual(result["overall_score"], MAX_SCORE_INCOMPLETE_EVIDENCE)
                self.assertEqual(result["verdict"], "CONSIDER")

    def test_missing_price_with_budget_is_unknown_value(self) -> None:
        result = compute_verdict(price=None, rating=4.0, budget=1000)
        self.assertIsNone(result["metrics"]["value_score"])
        self.assertEqual(result["missing_inputs"], ["price"])

    def test_no_evidence_at_all_is_skip(self) -> None:
        result = compute_verdict(price=None, rating=None, budget=1000)
        self.assertEqual(result["overall_score"], 3.0)
        self.assertEqual(result["verdict"], "SKIP")
        self.assertEqual(result["missing_inputs"], ["price", "rating"])

    def test_over_budget_without_rating_is_still_skip(self) -> None:
        result = compute_verdict(price=2000, rating=None, budget=1000)
        self.assertEqual(result["verdict"], "SKIP")

    def test_contributions_add_up_to_the_overall_score(self) -> None:
        for kwargs in (
            {"price": 900, "rating": 3.7, "budget": 1000},
            {"price": 1300, "rating": None, "budget": 1000},
            {"price": None, "rating": 2.0},
            {"price": 900, "rating": None, "budget": 1000},  # capped
            {"price": None, "rating": 5.0},  # capped
        ):
            with self.subTest(**kwargs):
                result = compute_verdict(**kwargs)
                total = sum(result["contributions"].values())
                self.assertAlmostEqual(total, result["overall_score"], delta=0.06)

    def test_cap_is_reported(self) -> None:
        self.assertTrue(compute_verdict(price=900, rating=None, budget=1000)["evidence_cap_applied"])
        self.assertFalse(compute_verdict(price=900, rating=4.0, budget=1000)["evidence_cap_applied"])
        self.assertFalse(compute_verdict(price=2000, rating=None, budget=1000)["evidence_cap_applied"])

    def test_invalid_inputs_are_unknown(self) -> None:
        for rating in (0, -1, 5.5, float("nan"), "abc", True):
            with self.subTest(rating=rating):
                result = compute_verdict(price=900, rating=rating, budget=1000)
                self.assertIsNone(result["metrics"]["rating_score"])


class AnalyzeEndpointMissingRatingTests(unittest.TestCase):
    """The API must not show an invented rating score or contribution."""

    def setUp(self) -> None:
        reset_all_limiters()
        app = FastAPI()
        app.include_router(analyze_module.router)
        app.dependency_overrides[get_db] = lambda: iter([None])
        app.dependency_overrides[get_current_user_id] = lambda: uuid4()
        self.client = TestClient(app)

    def tearDown(self) -> None:
        self.client.close()
        reset_all_limiters()

    def test_unrated_product_has_no_rating_score_or_contribution(self) -> None:
        extracted = {
            "status": "success",
            "url": "https://shop.example/item",
            "title": "Unrated kettle",
            "description": "Electric kettle 1.5 litre",
            "price": 900.0,
            "price_currency": "INR",
            "rating": None,
        }
        with patch.object(
            analyze_module, "extract_product_data", new=AsyncMock(return_value=extracted)
        ):
            response = self.client.post(
                "/analyze",
                json={
                    "urls": ["https://shop.example/item"],
                    "budget": 1000,
                    "budget_currency": "INR",
                    "save_history": False,
                },
            )
        self.assertEqual(response.status_code, 200, response.text)
        result = response.json()["products"][0]
        self.assertEqual(result["status"], "success")
        self.assertIsNone(result["metrics"]["rating_score"])
        self.assertNotIn("Rating contribution", result["score_breakdown"])
        self.assertEqual(result["missing_inputs"], ["rating"])
        self.assertEqual(result["verdict"], "CONSIDER")
        self.assertAlmostEqual(
            sum(result["score_breakdown"].values()), result["overall_score"], delta=0.06
        )


# --------------------------------------------------------------------------- #
# Comparison engine: adversarial cases
# --------------------------------------------------------------------------- #


class BudgetFitAdversarialTests(unittest.TestCase):
    def test_cheap_in_budget_junk_does_not_beat_slightly_over_budget_quality(self) -> None:
        result = compare_products(
            product("In budget, 2.1 stars", price=500, rating=2.1, review_count=900),
            product("5% over, 4.7 stars", price=1050, rating=4.7, review_count=900),
            BUDGET,
        )
        self.assertEqual(result["winning_key"], "product_b")

    def test_when_both_exceed_budget_the_smaller_overrun_is_preferred(self) -> None:
        result = compare_products(
            product("10% over", price=1100, rating=4.0),
            product("200% over", price=3000, rating=4.4),
            BUDGET,
        )
        self.assertEqual(result["winning_key"], "product_a")
        value = result["decision"]["dimension_scores"]["value"]
        self.assertGreater(value["product_a"], value["product_b"])

    def test_budget_without_currency_is_not_assumed(self) -> None:
        result = compare_products(
            product("A", price=900, rating=4.0),
            product("B", price=2000, rating=4.0),
            {"budget": 1000, "budget_currency": None},
        )
        self.assertFalse(result["decision"]["budget_applied"])


class RequirementAdversarialTests(unittest.TestCase):
    def test_full_requirement_fit_beats_cheaper_better_rated_non_fit(self) -> None:
        result = compare_products(
            product("Meets every requirement", price=150, rating=3.9, analysis=assessed(10.0)),
            product("Misses all, cheaper, loved", price=100, rating=4.8, review_count=5000,
                    analysis=assessed(0.0)),
        )
        self.assertEqual(result["winning_key"], "product_a")

    def test_requirements_assessed_for_only_one_product_are_not_compared(self) -> None:
        result = compare_products(
            product("Assessed", price=100, rating=4.0, analysis=assessed(10.0)),
            product("Not assessed", price=100, rating=4.0),
        )
        self.assertNotEqual(
            result["decision"]["dimension_scores"]["requirements"].get("status"), "compared"
        )


class NegationTests(unittest.TestCase):
    def test_negation_helper(self) -> None:
        cases = {
            "this phone is waterproof": True,
            "this phone is not waterproof": False,
            "non-waterproof case": False,
            "without waterproof seals": False,
            "isn't waterproof at all": False,
            "not only waterproof but also rugged": True,
            "not great, but waterproof": True,
            "not cheap. waterproof though": True,
            "no.  waterproof to 5m": True,
        }
        for text, expected in cases.items():
            with self.subTest(text=text):
                self.assertIs(contains_unnegated(r"\bwaterproof", text), expected)

    def test_negated_feature_does_not_satisfy_a_requirement(self) -> None:
        positive = analyze_product(
            title="Phone X", description="Waterproof phone, great for gaming.",
            price=10000, rating=4.2, requirements="waterproof gaming", price_currency="INR",
        )
        negated = analyze_product(
            title="Phone X", description="This phone is not waterproof. Not suitable for gaming.",
            price=10000, rating=4.2, requirements="waterproof gaming", price_currency="INR",
        )
        self.assertEqual(positive["requirement_match"], 10.0)
        # Both are explicitly denied, so both count as not met (they used to be
        # "unknown", which hid a stated failure from the buyer).
        self.assertEqual(negated["requirement_match"], 0.0)
        self.assertEqual(negated["requirement_summary"]["not_met"], 2)
        self.assertEqual(negated["matched_requirements"], [])

    def test_product_denying_a_feature_does_not_beat_one_that_has_it(self) -> None:
        result = compare_products(
            product("Denies it", price=100, rating=4.2,
                    description="This watch is not waterproof", requirements=["waterproof"]),
            product("Has it", price=100, rating=4.2,
                    description="Waterproof steel watch", requirements=["waterproof"]),
        )
        self.assertEqual(result["winning_key"], "product_b")


class ReviewReliabilityAdversarialTests(unittest.TestCase):
    def test_three_perfect_reviews_lose_to_thousands_of_strong_reviews(self) -> None:
        result = compare_products(
            product("3 reviews, 5.0", price=100, rating=5.0, review_count=3),
            product("2000 reviews, 4.3", price=100, rating=4.3, review_count=2000),
        )
        self.assertEqual(result["winning_key"], "product_b")

    def test_zero_review_rating_does_not_beat_established_rating(self) -> None:
        result = compare_products(
            product("0 reviews, 5.0", price=100, rating=5.0, review_count=0),
            product("2000 reviews, 4.3", price=100, rating=4.3, review_count=2000),
        )
        self.assertEqual(result["winning_key"], "product_b")

    def test_low_review_count_is_warned_when_adjustment_is_impossible(self) -> None:
        result = compare_products(
            product("3 reviews, 5.0", price=100, rating=5.0, review_count=3),
            product("Unknown count, 4.3", price=100, rating=4.3),
        )
        warnings = result["decision"]["warnings"]
        self.assertTrue(any("only 3 reviews" in w for w in warnings), warnings)
        self.assertTrue(any("reliability was not adjusted" in w for w in warnings), warnings)

    def test_no_warning_for_well_reviewed_products(self) -> None:
        result = compare_products(
            product("A", price=100, rating=4.5, review_count=LOW_REVIEW_COUNT),
            product("B", price=100, rating=4.4, review_count=900),
        )
        self.assertFalse(any("may not be reliable" in w for w in result["decision"]["warnings"]))


class CategoryWeightAdversarialTests(unittest.TestCase):
    def pair(self, category: str) -> dict:
        return compare_products(
            product("Fits needs", price=100, rating=4.0, category=category,
                    analysis=assessed(9.0)),
            product("Better loved", price=100, rating=4.7, category=category,
                    analysis=assessed(3.0)),
        )

    def test_category_profile_changes_the_decision_for_the_same_evidence(self) -> None:
        electronics = self.pair("Electronics")
        books = self.pair("Books")
        self.assertEqual(electronics["decision_policy"]["category_profile"], "Electronics")
        self.assertEqual(books["decision_policy"]["category_profile"], "Books")
        # Electronics weights requirements fit most; Books weights rating most.
        self.assertEqual(electronics["winning_key"], "product_a")
        self.assertEqual(books["winning_key"], "product_b")

    def test_unknown_category_falls_back_to_default(self) -> None:
        result = self.pair("Garden gnomes")
        self.assertEqual(result["decision_policy"]["category_profile"], "default")


class InsufficientEvidenceTests(unittest.TestCase):
    def assert_tie(self, result: dict) -> None:
        self.assertEqual(result["winning_key"], "tie")
        self.assertEqual(result["decision"]["rule"], "insufficient_distinguishing_evidence")
        self.assertEqual(result["decision"]["confidence"]["label"], "low")

    def test_titles_only(self) -> None:
        self.assert_tie(compare_products({"title": "A"}, {"title": "B"}))

    def test_one_product_with_data_and_one_without_is_not_a_win(self) -> None:
        # Missing data on one side must not hand the other side a victory.
        self.assert_tie(compare_products(
            product("Data", price=100, rating=4.5, review_count=300), {"title": "Nothing"},
        ))

    def test_prices_in_different_currencies_are_not_compared(self) -> None:
        self.assert_tie(compare_products(
            {"title": "A", "price": 100, "price_currency": "USD"},
            {"title": "B", "price": 50, "price_currency": "INR"},
        ))

    def test_overall_score_tie_breaker_ignores_missing_rating_difference(self) -> None:
        # Regression: the verdict score of an unrated product differs only
        # because its rating is unknown, so it must not decide the winner.
        self.assert_tie(compare_products(
            product("Rated", price=100, rating=4.0, overall_score=8.2),
            product("Unrated", price=100, overall_score=7.9),
        ))

    def test_overall_score_tie_breaker_still_used_for_like_for_like_evidence(self) -> None:
        result = compare_products(
            product("A", price=100, rating=4.0, overall_score=8.2, category="Books"),
            product("B", price=100, rating=4.0, overall_score=7.9, category="Books"),
        )
        self.assertEqual(result["winning_key"], "product_a")
        self.assertEqual(result["decision"]["rule"], "tie_breaker_overall_score")


if __name__ == "__main__":
    unittest.main()


class PriceThresholdTextTests(unittest.TestCase):
    """Found by the evaluation (eval/): a page without structured price data
    reported its free-shipping threshold as the product price."""

    def test_shipping_threshold_is_not_the_price(self):
        from app.services.product_extractor import _price_text_details

        cases = {
            "Free shipping over $100. Sheet set $89.00": 89.0,
            "Free delivery on orders above ₹499 | Price ₹1,299": 1299.0,
            "Save $20 today! Now $79": 79.0,
            "Spend £50 for a gift. £12.50": 12.5,
            "Price: $49.99": 49.99,
        }
        for text, expected in cases.items():
            self.assertEqual(_price_text_details(text)["amount"], expected, text)

    def test_only_threshold_amounts_give_no_price(self):
        from app.services.product_extractor import _price_text_details

        self.assertIsNone(_price_text_details("Free shipping over $100")["amount"])


class TrailingNegationTests(unittest.TestCase):
    """Negations placed after the feature ("X is not supported") must not
    count as a match, in either the lexical matcher or the shared helper."""

    def test_helper_recognises_trailing_negation_in_the_same_clause(self):
        self.assertFalse(contains_unnegated(r"\bwireless charging", "wireless charging is not supported"))
        self.assertFalse(contains_unnegated(r"\bcase", "carry case not included."))
        # A different clause, or a non-denial, does not negate.
        self.assertTrue(contains_unnegated(r"\bwireless charging", "wireless charging. stand not included"))
        self.assertTrue(contains_unnegated(r"\bzoom", "optical zoom is supported, not digital"))

    def test_lexical_requirement_does_not_match_a_trailing_denial(self):
        result = analyze_product("Phone X", "Wireless charging is not supported on this model.",
                                 None, None, requirements="wireless charging")
        self.assertNotEqual(result["requirement_match"], 10)


class ConflictingRequirementTextTests(unittest.TestCase):
    """A requirement that the listing both affirms and denies is not met."""

    def test_lexical_single_product_match_ignores_conflicting_text(self):
        text = "Sturdy shell for hikers. The shell is breathable. Note: not breathable in humid weather."
        result = analyze_product("Trail shell", text, None, None, requirements="breathable")
        # Affirmed and denied: unverified, so not scored (was 0.0 before
        # unverified items were excluded from the score).
        self.assertEqual(result["matched_requirements"], [])
        self.assertIsNone(result["requirement_match"])
        self.assertEqual(result["requirement_summary"]["status"], "insufficient_evidence")

    def test_comparison_requirement_ignores_conflicting_text(self):
        from app.services.comparison_engine import _requirement_match

        def score(text):
            return _requirement_match({"title": "Shell", "description": text, "requirements": ["breathable"]})["score"]

        self.assertIsNone(score("The shell is breathable. Not breathable in humid weather."))
        self.assertEqual(score("The shell is breathable."), 1.0)
