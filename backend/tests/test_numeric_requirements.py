"""Deterministic numeric requirement matching (no LLM involved)."""

import unittest

from app.services.analysis_engine import analyze_product
from app.services.comparison_engine import _requirement_match, compare_products
from app.services.numeric_requirements import evaluate_requirement, parse_constraints


class NumericEvaluatorTests(unittest.TestCase):
    def check(self, requirement, text, expected):
        self.assertEqual(evaluate_requirement(requirement, text), expected, f"{requirement!r} vs {text!r}")

    def test_minimum_constraint(self):
        self.check("minimum capacity 120 kg", "Max load capacity 100 kg.", "not_met")
        self.check("minimum capacity 120 kg", "Load capacity: 150 kg.", "met")
        self.check("at least 120 kg", "Holds 120 kg.", "met")            # inclusive bound
        self.check("120 kg or more", "Supports up to 119.5 kg.", "not_met")
        self.check("more than 2 kg", "Weighs 2 kg.", "not_met")            # strict bound

    def test_maximum_constraint(self):
        self.check("weight under 2 kg", "Product weight 1.8 kg. Max load 120 kg.", "met")
        self.check("not more than 2 kg", "Weighs 2.5 kg.", "not_met")
        self.check("max 0.5 w standby", "Standby power 0.3 W.", "met")

    def test_exact_constraint(self):
        self.check("120 kg", "Rated for 100 kg.", "not_met")
        self.check("120 kg", "Rated for 120 kg.", "met")
        self.check("120 kg", "Rated for 1200 kg.", "not_met")             # no substring match

    def test_range_constraint(self):
        self.check("100-120 kg", "Supports 130 kg.", "not_met")
        self.check("between 100 and 120 kg", "Supports 110 kg.", "met")
        self.check("100 to 120 kg", "Supports 100 kg.", "met")            # inclusive ends
        # A stated product range is met only if all of it satisfies the requirement.
        self.check("at least 100 kg", "Load range 80-150 kg.", "unknown")

    def test_missing_value_is_unknown(self):
        self.check("minimum capacity 120 kg", "Sturdy steel frame with armrests.", "unknown")

    def test_incompatible_units_are_unknown(self):
        self.check("minimum capacity 120 kg", "Seat height 120 cm.", "unknown")
        self.check("capacity 2 l", "Capacity 2 kg.", "unknown")

    def test_convertible_units(self):
        self.check("at least 1.5 l", "Capacity 1500 ml.", "met")
        self.check("at least 2 l", "Capacity 1500 ml.", "not_met")
        self.check("at least 264 lb", "Max load 120 kg.", "met")          # 120 kg = 264.55 lb
        self.check("at least 30 min battery", "Battery lasts 0.5 hours.", "met")
        self.check("minimum 1 tb", "Storage: 512 GB.", "not_met")

    def test_conflicting_values_are_never_met(self):
        self.check("capacity 120 kg", "Capacity 120 kg. Capacity 100 kg in recline mode.", "unknown")
        self.check("supports 120 kg",
                   "Supports up to 120 kg. Recommended maximum user weight: 100 kg.", "unknown")

    def test_decimal_and_zero_values(self):
        self.check("1,5 l", "Capacity 1.5 L", "met")                      # decimal comma
        self.check("minimum 4000 mah", "5,000 mAh battery", "met")        # thousands comma
        self.check("at least 800 lumens", "Light output: 470 lm", "not_met")
        self.check("at least 800 lm", "1,100 lumens", "met")
        self.check("at least 800 lumens", "Brightness 1000 nits", "unknown")      # luminance, not light output
        self.check("0 g sugar", "Sugar: 0 g per serving.", "met")
        self.check("0 g sugar", "Sugar: 4.5 g per serving.", "not_met")

    def test_negated_and_unrelated_values(self):
        self.check("capacity 120 kg", "Capacity is not 120 kg.", "unknown")
        self.check("capacity 120 kg", "Capacity: 100 kg (not 120 kg).", "not_met")
        # "it is 100 kg" does not name the subject, so it is not used: unknown, not met.
        self.check("capacity 120 kg", "Capacity is not 120 kg, it is 100 kg.", "unknown")
        self.check("max load 120 kg", "Max load 120 kg. Product weight 8 kg.", "met")  # subject scoping

    def test_each_clause_keeps_its_own_subject(self):
        self.check("8 gb ram and 128 gb storage", "8GB RAM, 128 GB storage", "met")
        self.check("8 gb ram and 256 gb storage", "8GB RAM, 128 GB storage", "not_met")

    def test_non_numeric_requirements_are_left_to_keyword_matching(self):
        self.assertIsNone(evaluate_requirement("5g phone", "Supports 5G."))  # network, not grams
        self.assertIsNone(evaluate_requirement("dishwasher safe", "Dishwasher safe."))
        self.assertEqual(parse_constraints("gaming camera battery"), [])


class ReviewRegressionTests(unittest.TestCase):
    """Defects found in the pre-commit review."""

    def check(self, requirement, text, expected):
        self.assertEqual(evaluate_requirement(requirement, text), expected, f"{requirement!r} vs {text!r}")

    def test_boundaries_are_inclusive_unless_strict(self):
        self.check("at least 100 kg", "Load capacity 100 kg.", "met")
        self.check("max 100 kg", "Load capacity 100 kg.", "met")
        self.check("100-120 kg", "Load capacity 100 kg.", "met")
        self.check("100-120 kg", "Load capacity 120 kg.", "met")
        self.check("100-120 kg", "Load capacity 99.9 kg.", "not_met")
        self.check("over 100 kg", "Load capacity 100 kg.", "not_met")
        self.check("under 100 kg", "Load capacity 100 kg.", "not_met")

    def test_exact_match_has_no_percentage_slack(self):
        # Was 'met': a 0.5% tolerance accepted 100.4 kg as exactly 100 kg.
        self.check("exactly 100 kg", "Load capacity 100.4 kg.", "not_met")
        self.check("100 kg", "Load capacity 100.04 kg.", "not_met")
        self.check("exactly 100 kg", "Load capacity 100.0 kg.", "met")

    def test_converted_values_use_displayed_precision_only(self):
        self.check("2 kg", "Weighs 4.4 lb.", "met")     # 4.4 lb = 1.996 kg, shown to 0.1 lb
        self.check("2 kg", "Weighs 4 lb.", "not_met")   # 1.814 kg; whole numbers get no slack
        self.check("at least 2 kg", "Weighs 4.4 lb.", "not_met")  # bounds are never widened

    def test_floating_point_conversions_are_exact_at_bounds(self):
        for litres, millilitres in (("0.7", "700"), ("0.3", "300"), ("1.1", "1100"), ("2.2", "2200")):
            self.check(f"at least {litres} l", f"Capacity {millilitres} ml.", "met")
            self.check(f"max {litres} l", f"Capacity {millilitres} ml.", "met")
            self.check(f"{litres} l", f"Capacity {millilitres} ml.", "met")

    def test_unrelated_numbers_never_satisfy_a_named_subject(self):
        # Was 'met': no clause mentioned capacity, so every kg value was used.
        self.check("minimum capacity 120 kg", "Ships in a 150 kg crate.", "unknown")

    def test_product_weight_is_not_confused_with_load_limit(self):
        # Was 'unknown': "max weight" pulled the load-capacity synonyms in.
        self.check("max weight 10 kg", "Weight 8 kg. Max load 120 kg.", "met")

    def test_load_synonyms_do_not_apply_to_other_dimensions(self):
        self.check("storage capacity 1 tb", "Storage 128 GB. Supports microSD up to 1 TB.", "not_met")

    def test_every_number_in_a_size_is_a_stated_value(self):
        # Was 'met': only the last number of "60 x 30 x 20 cm" was read.
        self.check("max 50 cm", "Dimensions 60 x 30 x 20 cm.", "unknown")
        self.check("max 70 cm", "Dimensions 60 x 30 x 20 cm.", "met")
        self.check("max 10 cm", "Dimensions 60cm x 30cm.", "not_met")

    def test_ambiguous_dot_thousands_are_not_read(self):
        # Was 'not_met': "10.000 mAh" was read as 10 mAh.
        self.check("minimum 5000 mah", "10.000 mAh battery", "unknown")
        self.check("minimum 5000 mah", "10,000 mAh battery", "met")
        self.check("at least 0.5 kg", "Weighs 0.750 kg.", "met")  # leading zero is unambiguous

    def test_separate_specification_rows_stay_independent(self):
        product = {"title": "Chair", "requirements": ["max weight 10 kg"],
                   "specifications": {"Weight": "8 kg", "Load capacity": "150 kg"}}
        self.assertEqual(_requirement_match(product)["score"], 1.0)


class SingleProductWorkflowTests(unittest.TestCase):
    def analyse(self, requirements, description):
        return analyze_product("Office chair", description, None, None, requirements=requirements)

    def test_numeric_contradiction_gets_no_partial_credit(self):
        result = self.analyse("minimum capacity 120 kg", "Max load capacity 100 kg.")
        self.assertEqual(result["requirement_match"], 0.0)  # was 5.0: "capacity" and "kg" matched
        self.assertEqual(result["unmatched_requirements"], ["minimum capacity 120 kg"])

    def test_numeric_and_keyword_requirements_combine(self):
        result = self.analyse("minimum capacity 120 kg, armrests", "Load capacity 150 kg. Padded armrests.")
        self.assertEqual(result["requirement_match"], 10.0)
        self.assertEqual(result["matched_requirements"], ["minimum capacity 120 kg", "armrests"])

    def test_conflicting_listing_is_not_met(self):
        result = self.analyse("capacity 120 kg", "Capacity 120 kg. Capacity 100 kg when reclined.")
        # Conflicting values: never met, and not scored as a failure either.
        self.assertEqual(result["matched_requirements"], [])
        self.assertIsNone(result["requirement_match"])
        self.assertEqual(result["requirement_summary"]["status"], "insufficient_evidence")

    def test_response_shape_and_non_numeric_scores_unchanged(self):
        result = self.analyse("gaming camera battery", "Gaming phone with camera")
        # "battery" is unverified, so it is excluded: 2 of 2 evaluated (was 6.7).
        self.assertEqual(result["requirement_match"], 10.0)
        self.assertEqual(result["requirement_summary"]["unverified"], 1)
        self.assertEqual(result["matched_requirements"], ["gaming", "camera"])
        self.assertEqual(result["requirement_method"], "lexical")


class ComparisonWorkflowTests(unittest.TestCase):
    def test_numeric_requirement_uses_values_from_specifications(self):
        low = {"title": "Chair A", "specifications": {"Capacity": "100 kg", "Weight": "8 kg"},
               "requirements": ["minimum capacity 120 kg"]}
        high = {"title": "Chair B", "specifications": {"Capacity": "150 kg", "Weight": "8 kg"},
                "requirements": ["minimum capacity 120 kg"]}
        self.assertEqual(_requirement_match(low)["score"], 0.0)
        self.assertEqual(_requirement_match(high)["score"], 1.0)

    def test_missing_and_incompatible_values_do_not_match(self):
        for specs in ({"Frame": "Steel"}, {"Seat height": "120 cm"}):
            product = {"title": "Chair", "specifications": specs, "requirements": ["minimum capacity 120 kg"]}
            # Unknown, as in single-product analysis; it used to score 0 here.
            self.assertIsNone(_requirement_match(product)["score"])

    def test_comparison_requirement_dimension_reflects_numeric_result(self):
        base = {"price": 100, "price_currency": "INR", "rating": 4.2, "review_count": 500,
                "requirements": ["minimum capacity 120 kg"]}
        a = {**base, "title": "Chair A", "specifications": {"Capacity": "100 kg"}}
        b = {**base, "title": "Chair B", "specifications": {"Capacity": "150 kg"}}
        result = compare_products(a, b)
        self.assertEqual(result["dimension_winners"]["requirements_winner"], "Chair B")


if __name__ == "__main__":
    unittest.main()


class McpPathTests(unittest.TestCase):
    def test_mcp_compare_uses_numeric_matching(self):
        import asyncio

        from app import mcp_server
        from app.core.rate_limit import SlidingWindowLimiter

        mcp_server._compare_limiter = SlidingWindowLimiter("t_num", limit=10, window_seconds=60)
        base = {"price": 100, "price_currency": "INR", "rating": 4.2, "review_count": 500,
                "requirements": "minimum capacity 120 kg"}
        args = {"product_a": {**base, "title": "Chair A", "specifications": {"Capacity": "100 kg"}},
                "product_b": {**base, "title": "Chair B", "specifications": {"Capacity": "150 kg"}}}
        result = asyncio.run(mcp_server.server.call_tool("compare_products", args)).model_dump()
        self.assertEqual(result["structured_content"]["dimension_winners"]["requirements_winner"], "Chair B")


class AIValidationNumericTests(unittest.TestCase):
    """With AI enabled, the model's status for a numeric requirement must agree
    with the deterministic check; otherwise it is sanitised to 'unknown'."""

    def evidence(self, status, quotes):
        from app.ai.schemas import ProductEvidence
        from tests.ai_helpers import q, valid_payload

        empty = {"value": None, "status": "not_found", "quotes": []}
        return ProductEvidence.model_validate(valid_payload(
            requirements=[{"requirement": "minimum capacity 120 kg", "status": status,
                           "quotes": [q(t) for t in quotes], "rationale": ""}],
            features=[], specifications=[], title=empty, brand=empty, rating=empty, review_count=empty,
            price={"amount": None, "currency": None, "status": "not_found", "quotes": []}))

    def doc(self, text):
        from app.ai.validation import SourceDocument

        return SourceDocument(title="Chair", structured_data_text="", spec_table_text="", page_text=text)

    def test_model_met_against_a_lower_stated_value_is_rejected(self):
        from app.ai.validation import sanitize_evidence

        doc = self.doc("Load capacity 100 kg.")
        clean, final, _ = sanitize_evidence(self.evidence("met", ["Load capacity 100 kg."]), doc)
        self.assertEqual(clean.requirements[0].status, "unknown")
        self.assertTrue(final.passed)

    def test_model_status_agreeing_with_the_values_is_kept(self):
        from app.ai.validation import validate_evidence

        self.assertTrue(validate_evidence(self.evidence("not_met", ["Load capacity 100 kg."]),
                                          self.doc("Load capacity 100 kg.")).passed)
        self.assertTrue(validate_evidence(self.evidence("met", ["Load capacity 150 kg."]),
                                          self.doc("Load capacity 150 kg.")).passed)

    def test_model_met_with_conflicting_values_is_rejected(self):
        from app.ai.validation import validate_evidence

        doc = self.doc("Load capacity 150 kg. Load capacity 100 kg when reclined.")
        self.assertFalse(validate_evidence(self.evidence("met", ["Load capacity 150 kg."]), doc).passed)

    def test_missing_numeric_evidence_leaves_model_met_unknown(self):
        from app.ai.validation import sanitize_evidence

        clean, final, _ = sanitize_evidence(self.evidence("met", ["Sturdy steel frame."]),
                                            self.doc("Sturdy steel frame."))
        self.assertEqual(clean.requirements[0].status, "unknown")
        self.assertTrue(final.passed)


if __name__ == "__main__":
    unittest.main()
