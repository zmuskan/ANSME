"""
Comparisons must not name a winner its own listing does not support.

Every scenario runs the production path: ``_process_url`` for each product, the
``/analytics/compare`` request schema, then the engine. Product A is cheaper
and better rated throughout, so price and rating alone would pick it.
"""

from __future__ import annotations

import copy
import os
import unittest

os.environ.setdefault("DATABASE_URL", "sqlite://")

from app.schemas.analyze import CompareRequest
from app.services.comparison_engine import DECISION_STATES, compare_products
from eval.run_decisions import analyse

NEEDS = "bluetooth, waterproof, microphone, carry case"
A = {"title": "Aro", "price": 2000.0, "price_currency": "INR", "rating": 4.8, "review_count": 900}
B = {"title": "Bex", "price": 2600.0, "price_currency": "INR", "rating": 4.3, "review_count": 900}


def send(a: dict, b: dict, context: dict | None = None) -> dict:
    request = CompareRequest.model_validate({"product_a": a, "product_b": b, "context": context})
    return compare_products(
        request.product_a.model_dump(exclude_none=True), request.product_b.model_dump(exclude_none=True),
        request.context.model_dump(exclude_none=True) if request.context else None,
    )


def compare(a: str, b: str, needs: str | None = NEEDS, /, *, budget: float | None = None, **changes) -> dict:
    sides = [analyse({**base, "description": text, **changes.get(key, {})}, budget, needs)
             for base, text, key in ((A, a, "a"), (B, b, "b"))]
    result = send(*sides, {"budget": budget, "budget_currency": "INR"} if budget else None)
    mirrored = send(*sides[::-1], {"budget": budget, "budget_currency": "INR"} if budget else None)
    flip = {"product_a": "product_b", "product_b": "product_a", "tie": "tie"}
    assert mirrored["winning_key"] == flip[result["winning_key"]], "The order of the products changed the decision."
    assert mirrored["decision_state"] == result["decision_state"]
    return result


class RequiredScenarioTests(unittest.TestCase):
    def assert_no_winner(self, result: dict, state: str) -> None:
        self.assertEqual((result["decision_state"], result["winning_key"], result["winner"]), (state, "tie", "tie"))
        self.assertEqual(result["decision"]["rule"], state)
        self.assertEqual(result["decision"]["confidence"], {"score": 0.0, "label": "low"})
        self.assertIsNone(result["robustness"]["price_to_change"])
        # Price and rating are still compared on their own.
        self.assertEqual(result["dimension_winners"]["price_winner"], "Aro")
        self.assertEqual(result["dimension_winners"]["rating_winner"], "Aro")
        self.assertIn("cheaper", result["comparison"]["price"])

    def test_1_neither_listing_verifies_anything(self) -> None:
        result = compare("Loud.", "Red.")
        self.assert_no_winner(result, "insufficient_evidence")
        self.assertIn("confirms none of the 4 things you need", result["decision"]["reason"])
        for side in ("product_a", "product_b"):
            self.assertEqual(result["decision"]["required_fit"][side]["status"], "unverified")
            self.assertEqual(result["decision"]["violations"][side], [])
        self.assertEqual({row["product_a"]["status"] for row in result["requirement_matrix"]}, {"unknown"})

    def test_2_silent_listing_does_not_beat_partial_evidence(self) -> None:
        enough = compare("Loud.", "Bluetooth. Waterproof.")
        self.assertEqual((enough["decision_state"], enough["winning_key"]), ("winner", "product_b"))
        self.assertEqual(enough["decision"]["rule"], "only_supported_option")
        self.assertEqual(enough["decision"]["required_fit"]["product_a"]["status"], "unverified")
        self.assertNotEqual(enough["decision"]["confidence"]["label"], "high")
        self.assertIn("does not settle 2 of the 4", " ".join(enough["decision"]["warnings"]))
        # One of four is not enough to recommend either.
        self.assert_no_winner(compare("Loud.", "Bluetooth."), "insufficient_evidence")

    def test_3_a_contradiction_is_not_an_unknown(self) -> None:
        supported = compare("Bluetooth. Not waterproof. Microphone.", "Bluetooth. Waterproof.")
        self.assertEqual((supported["winning_key"], supported["decision"]["rule"]), ("product_b", "only_feasible_option"))
        self.assertEqual(supported["decision"]["required_fit"]["product_a"]["status"], "contradicted")
        # The other product being ruled out does not prove that a silent one fits.
        silent = compare("Bluetooth. Not waterproof.", "Red.")
        self.assert_no_winner(silent, "insufficient_evidence")
        self.assertEqual([silent["decision"]["required_fit"][k]["status"] for k in ("product_a", "product_b")],
                         ["contradicted", "unverified"])

    def test_4_partial_evidence_on_both(self) -> None:
        both_enough = compare("Bluetooth. Waterproof.", "Bluetooth. Microphone.")
        self.assertEqual((both_enough["decision_state"], both_enough["winning_key"]), ("winner", "product_a"))
        self.assertEqual(both_enough["decision"]["rule"], "weighted_score")
        stronger = compare("Bluetooth.", "Bluetooth. Waterproof. Microphone.")
        self.assertEqual((stronger["winning_key"], stronger["decision"]["rule"]), ("product_b", "only_supported_option"))
        self.assert_no_winner(compare("Bluetooth.", "Waterproof."), "insufficient_evidence")

    def test_5_same_evidence_different_price(self) -> None:
        same = {"b": {"rating": 4.8}}
        result = compare("Bluetooth. Waterproof. Microphone. Carry case included.",
                         "Bluetooth. Waterproof. Microphone. Carry case included.", **same)
        self.assertEqual((result["decision_state"], result["winning_key"]), ("winner", "product_a"))
        # The same silence on both sides is still silence, whatever the price.
        silent = compare("Loud.", "Loud.", **same)
        self.assertEqual((silent["decision_state"], silent["dimension_winners"]["price_winner"]),
                         ("insufficient_evidence", "Aro"))

    def test_6_no_requirements_compares_price_and_rating(self) -> None:
        for needs in (None, "", "something good please"):
            result = compare("Loud.", "Red.", needs)
            self.assertEqual((result["decision_state"], result["winning_key"]), ("winner", "product_a"), needs)
            self.assertFalse(result["decision"]["required_fit"]["applied"])

    def test_7_preferences_do_not_stand_in_for_requirements(self) -> None:
        needs = "bluetooth, waterproof, ideally red, ideally a carry case"
        result = compare("Red. Carry case included.", "Loud.", needs)
        self.assert_no_winner(result, "insufficient_evidence")
        self.assertIn("only confirms nice-to-haves", result["decision"]["reason"])
        supported = compare("Red. Carry case included.", "Bluetooth. Waterproof. Not red.", needs)
        self.assertEqual(supported["winning_key"], "product_b")   # a missed preference rules nothing out

    def test_8_both_fail_a_required_requirement(self) -> None:
        result = compare("Bluetooth. Not waterproof.", "Bluetooth. Waterproof. No microphone.")
        self.assert_no_winner(result, "no_fit")
        self.assertIn("Neither product fits", result["decision"]["reason"])
        self.assertIn("rules out 1 of the 4 things you need and confirms 2", result["decision"]["reason"])


class PolicyEdgeTests(unittest.TestCase):
    def test_only_preferences_stated_never_block_a_winner_but_qualify_it(self) -> None:
        result = compare("Loud.", "Loud.", "ideally red, ideally waterproof")
        self.assertEqual((result["decision_state"], result["winning_key"]), ("winner", "product_a"))
        self.assertIn("confirms none of the things you would like", " ".join(result["decision"]["warnings"]))

    def test_requirements_no_listing_can_settle_are_set_aside_but_prove_nothing(self) -> None:
        needs = "bluetooth, lighter than my old one, not too heavy"
        self.assertEqual(compare("Bluetooth.", "Loud.", needs)["winning_key"], "product_a")
        self.assertEqual(compare("Loud.", "Loud.", "lighter than my old one")["decision_state"], "insufficient_evidence")

    def test_a_proven_product_far_over_budget_is_not_recommended(self) -> None:
        result = compare("Loud.", "Bluetooth. Waterproof. Microphone.", budget=2100)
        self.assertEqual(result["decision_state"], "insufficient_evidence")
        self.assertIn("well over your budget", result["decision"]["reason"])

    def test_a_proven_but_poorly_rated_product_is_not_recommended(self) -> None:
        result = compare("Loud.", "Bluetooth. Waterproof. Microphone.", b={"rating": 2.0})
        self.assertEqual(result["decision_state"], "insufficient_evidence")
        self.assertIn("too low to recommend", result["decision"]["reason"])

    def test_fully_confirmed_fit_keeps_high_confidence(self) -> None:
        full = {"brand": "X", "image_url": "https://x.example/i.jpg", "specifications": {"Colour": "Red"}}
        text = "Bluetooth. Waterproof. Microphone. Carry case included."
        result = compare(text, text, a=full, b={**full, "price": 6000.0})
        self.assertEqual(result["decision"]["confidence"]["label"], "high")


class CompatibilityTests(unittest.TestCase):
    """Analyses saved by, or sent from, versions without per-requirement counts."""

    def old(self, base: dict, matched: list[str], unmatched: list[str]) -> dict:
        total = len(matched) + len(unmatched)
        return {**base, "overall_score": 8.0, "verdict": "WORTH IT", "analysis": {
            "requirement_match": round(len(matched) / total * 10, 1), "requirements_assessed": True,
            "matched_requirements": matched, "unmatched_requirements": unmatched}}

    def test_old_analyses_are_still_compared_with_the_weighted_model(self) -> None:
        result = send(self.old(A, [], ["bluetooth", "waterproof"]), self.old(B, ["bluetooth", "waterproof"], []))
        self.assertEqual((result["decision_state"], result["winning_key"]), ("winner", "product_b"))
        self.assertEqual(result["decision"]["required_fit"], {"applied": False, "product_a": None, "product_b": None})

    def test_summary_without_the_newer_fields_does_not_raise(self) -> None:
        for summary in ({"status": "assessed", "total": 2, "met": 1, "not_met": 0}, {"required_total": "2"}, {"required_total": 0}):
            side = self.old(A, ["bluetooth"], ["waterproof"])
            side["analysis"]["requirement_summary"] = summary
            self.assertIn(send(side, copy.deepcopy(side))["decision_state"], DECISION_STATES)

    def test_one_side_unchecked_is_reported(self) -> None:
        result = send(analyse({**A, "description": "Bluetooth."}, None, "bluetooth"), {**B})
        self.assertFalse(result["decision"]["required_fit"]["applied"])
        self.assertIn("only checked for one of the products", " ".join(result["decision"]["warnings"]))

    def test_every_field_older_clients_read_is_still_there(self) -> None:
        for result in (compare("Loud.", "Red."), compare("Bluetooth. Waterproof.", "Loud.")):
            self.assertIn(result["winning_key"], ("product_a", "product_b", "tie"))
            self.assertLessEqual({"winner", "winning_key", "score_difference", "dimension_winners", "comparison", "evidence",
                                  "strengths_and_weaknesses", "decision_policy", "requirement_matrix", "trade_offs",
                                  "robustness", "decision"}, result.keys())


if __name__ == "__main__":
    unittest.main()
