"""Edge-case tests for the multi-factor comparison engine (pure, no I/O)."""

from __future__ import annotations

import os
import unittest

os.environ.setdefault("DATABASE_URL", "sqlite://")

from app.services.comparison_engine import DECISION_MARGIN, compare_products


def product(title: str, **fields) -> dict:
    return {"title": title, "price_currency": "INR", **fields}


class WinnerSelectionTests(unittest.TestCase):
    def test_cheapest_product_does_not_win_on_price_alone(self) -> None:
        # Regression: the old engine picked the lower price before anything else.
        result = compare_products(
            product("Cheap but poorly rated", price=100.0, rating=2.0),
            product("Slightly dearer, excellent", price=105.0, rating=4.8),
        )
        self.assertEqual(result["winning_key"], "product_b")
        self.assertEqual(result["decision"]["rule"], "weighted_score")

    def test_highest_rating_does_not_win_regardless_of_price(self) -> None:
        result = compare_products(
            product("Good and cheap", price=100.0, rating=4.5),
            product("Marginally better, 10x price", price=1000.0, rating=4.6),
        )
        self.assertEqual(result["winning_key"], "product_a")

    def test_budget_overrun_penalises_value(self) -> None:
        a = product("Within budget", price=900.0, rating=4.2)
        b = product("Double the budget", price=2000.0, rating=4.6)
        with_budget = compare_products(a, b, {"budget": 1000, "budget_currency": "INR"})
        self.assertTrue(with_budget["decision"]["budget_applied"])
        self.assertEqual(with_budget["winning_key"], "product_a")
        value = with_budget["decision"]["dimension_scores"]["value"]
        self.assertGreater(value["product_a"], value["product_b"])

    def test_budget_in_other_currency_is_not_applied(self) -> None:
        result = compare_products(
            product("A", price=900.0, rating=4.2),
            product("B", price=2000.0, rating=4.6),
            {"budget": 1000, "budget_currency": "USD"},
        )
        self.assertFalse(result["decision"]["budget_applied"])
        self.assertTrue(any("budget was not applied" in w for w in result["decision"]["warnings"]))

    def test_requirements_fit_can_outweigh_price(self) -> None:
        def assessed(score: float) -> dict:
            return {"requirement_match": score, "requirements_assessed": True,
                    "matched_requirements": [], "unmatched_requirements": []}

        result = compare_products(
            product("Fits needs", price=120.0, rating=4.3, category="Electronics",
                    analysis=assessed(10.0)),
            product("Cheaper, misses needs", price=100.0, rating=4.3, category="Electronics",
                    analysis=assessed(0.0)),
        )
        self.assertEqual(result["decision_policy"]["category_profile"], "Electronics")
        self.assertEqual(result["winning_key"], "product_a")

    def test_unassessed_requirement_placeholder_is_ignored(self) -> None:
        # Legacy analyses stored a neutral 5.0 when no requirements were given.
        result = compare_products(
            product("A", price=100.0, rating=4.0,
                    analysis={"requirement_match": 5.0, "requirements_assessed": False}),
            product("B", price=100.0, rating=4.0,
                    analysis={"requirement_match": 0.0}),
        )
        self.assertEqual(
            result["decision"]["dimension_scores"]["requirements"]["status"], "unavailable"
        )

    def test_few_perfect_reviews_do_not_beat_many_strong_reviews(self) -> None:
        result = compare_products(
            product("Three reviews", price=100.0, rating=5.0, review_count=3),
            product("Five thousand reviews", price=100.0, rating=4.6, review_count=5000),
        )
        self.assertEqual(result["winning_key"], "product_b")
        self.assertIn("Reliability-adjusted", result["decision"]["dimension_scores"]["quality"]["note"])

    def test_unknown_review_count_is_not_penalised(self) -> None:
        result = compare_products(
            product("Unknown count", price=100.0, rating=4.6),
            product("Known count", price=100.0, rating=4.6, review_count=5000),
        )
        quality = result["decision"]["dimension_scores"]["quality"]
        self.assertEqual(quality["product_a"], quality["product_b"])
        self.assertEqual(result["winning_key"], "tie")

    def test_missing_price_is_unknown_not_a_loss(self) -> None:
        result = compare_products(
            product("No price, great rating", price=None, rating=4.8),
            product("Priced, average rating", price=100.0, rating=4.0),
        )
        dims = result["decision"]["dimension_scores"]
        self.assertEqual(dims["value"]["status"], "unavailable")
        self.assertEqual(result["winning_key"], "product_a")
        self.assertEqual(result["dimension_winners"]["price_winner"], "N/A")

    def test_star_rating_derived_sentiment_is_not_used(self) -> None:
        result = compare_products(
            product("A", price=100.0, rating=4.0, sentiment_score=9.0),
            product("B", price=100.0, rating=4.0, sentiment_score=1.0),
        )
        self.assertIsNone(result["decision"]["review_sentiment"]["product_a"])
        self.assertEqual(result["winning_key"], "tie")

    def test_explicit_review_sentiment_is_used(self) -> None:
        result = compare_products(
            product("Loved", price=100.0, rating=4.0, positive_review_ratio=0.95),
            product("Disliked", price=100.0, rating=4.0, positive_review_ratio=0.2),
        )
        self.assertEqual(
            result["decision"]["dimension_scores"]["review_sentiment"]["status"], "compared"
        )
        self.assertEqual(result["winning_key"], "product_a")

    def test_nothing_comparable_and_equal_scores_is_a_tie_with_zero_confidence(self) -> None:
        result = compare_products({"title": "A"}, {"title": "B"})
        self.assertEqual(result["winning_key"], "tie")
        self.assertEqual(result["decision"]["rule"], "insufficient_distinguishing_evidence")
        self.assertEqual(result["decision"]["confidence"]["score"], 0.0)
        self.assertIsNone(result["decision"]["composite_scores"])

    def test_close_call_is_flagged_and_decided_by_rating_tie_breaker(self) -> None:
        result = compare_products(
            product("Cheaper", price=100.0, rating=4.2),
            product("Better rated", price=150.0, rating=4.7),
        )
        margin = abs(result["decision"]["margin"])
        self.assertLess(margin, DECISION_MARGIN)
        self.assertTrue(result["decision"]["close_call"])
        self.assertEqual(result["decision"]["rule"], "tie_breaker_rating")
        self.assertEqual(result["winning_key"], "product_b")
        self.assertNotEqual(result["decision"]["confidence"]["label"], "high")

    def test_swapping_products_swaps_the_winner(self) -> None:
        a = product("A", price=100.0, rating=3.5, review_count=40)
        b = product("B", price=140.0, rating=4.7, review_count=900)
        forward = compare_products(a, b)["winning_key"]
        backward = compare_products(b, a)["winning_key"]
        self.assertEqual({forward, backward}, {"product_a", "product_b"})
        self.assertNotEqual(forward, backward)

    def test_mismatched_categories_use_default_profile(self) -> None:
        result = compare_products(
            product("A", category="Books", price=10.0, rating=4.0),
            product("B", category="Fashion", price=10.0, rating=4.0),
        )
        self.assertEqual(result["decision_policy"]["category_profile"], "default")

    def test_out_of_range_and_zero_ratings_are_unknown(self) -> None:
        result = compare_products(
            product("Zero", price=100.0, rating=0),
            product("Seven", price=100.0, rating=7.0),
        )
        self.assertEqual(result["dimension_winners"]["rating_winner"], "N/A")

    def test_arbitrary_three_letter_word_is_not_a_currency(self) -> None:
        # Regression: "NEW 100" used to be read as currency "NEW".
        result = compare_products(
            {"title": "A", "price": 100.0, "price_raw": "NEW 100"},
            {"title": "B", "price": 120.0, "price_raw": "NEW 120"},
        )
        self.assertIsNone(result["decision"]["currency_a"])
        self.assertFalse(result["decision"]["price_comparable"])

    def test_currency_symbols_are_normalised(self) -> None:
        result = compare_products(
            {"title": "A", "price": 100.0, "price_currency": "₹"},
            {"title": "B", "price": 120.0, "price_currency": "inr"},
        )
        self.assertTrue(result["decision"]["price_comparable"])

    def test_evidence_completeness_is_reported_but_never_decides(self) -> None:
        rich = product("Rich listing", price=100.0, rating=4.0, review_count=10,
                       description="Long description", brand="Brand",
                       image_url="https://img.example/a.jpg")
        sparse = product("Sparse listing", price=100.0, rating=4.0, review_count=10)
        result = compare_products(rich, sparse)
        completeness = result["decision"]["evidence_completeness"]
        self.assertGreater(completeness["product_a"]["score"], completeness["product_b"]["score"])
        self.assertEqual(result["winning_key"], "tie")


if __name__ == "__main__":
    unittest.main()
