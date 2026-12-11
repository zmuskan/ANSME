"""Evidence schema, wire schema and mechanical validation (pure, no I/O)."""

from __future__ import annotations

import json
import os
import unittest

os.environ.setdefault("DATABASE_URL", "sqlite://")

from pydantic import ValidationError

from app.ai.schemas import ProductEvidence, to_wire_schema
from app.ai.validation import sanitize_evidence, validate_evidence
from tests.ai_helpers import q, source, valid_payload


def evidence(**overrides) -> ProductEvidence:
    return ProductEvidence.model_validate(valid_payload(**overrides))


def codes(report) -> set[tuple[str, str]]:
    return {(i.path.split(".")[0], i.code) for i in report.errors()}


class WireSchemaTests(unittest.TestCase):
    def test_wire_schema_is_closed_inlined_and_constraint_free(self) -> None:
        schema = to_wire_schema(ProductEvidence)
        text = json.dumps(schema)
        self.assertNotIn("$ref", text)
        for keyword in ("maxLength", "minItems", "maxItems", "minimum"):
            self.assertNotIn(keyword, text)
        # Regression: the stripper once removed the *property* named "title".
        self.assertIn("title", schema["properties"])
        self.assertIn("title", schema["required"])
        self.assertEqual(sorted(schema["required"]), sorted(ProductEvidence.model_fields))

        def walk(node, is_properties=False):
            if isinstance(node, dict):
                if not is_properties:
                    self.assertNotIn("title", node)  # annotation keyword stripped
                if node.get("type") == "object" and "properties" in node:
                    self.assertIs(node["additionalProperties"], False)
                    self.assertEqual(sorted(node["required"]), sorted(node["properties"]))
                for key, value in node.items():
                    if key == "properties":
                        for sub in value.values():
                            walk(sub)
                    else:
                        walk(value)
            elif isinstance(node, list):
                for value in node:
                    walk(value)

        walk(schema)

    def test_pydantic_still_enforces_the_stripped_bounds(self) -> None:
        too_many = [{"text": f"f{i}", "polarity": "present", "quotes": [q("Leak-proof lid.")]}
                    for i in range(41)]
        with self.assertRaises(ValidationError):
            evidence(features=too_many)
        with self.assertRaises(ValidationError):
            ProductEvidence.model_validate({**valid_payload(), "unexpected": 1})
        with self.assertRaises(ValidationError):
            evidence(uncertainties=["x"] * 11)


class GroundingTests(unittest.TestCase):
    def test_valid_evidence_passes(self) -> None:
        report = validate_evidence(evidence(), source())
        self.assertTrue(report.passed, report.errors())
        self.assertEqual(report.quote_validity, 1.0)
        self.assertEqual(report.unsupported_claim_rate, 0.0)

    def test_fabricated_quote_is_rejected(self) -> None:
        payload = valid_payload()
        payload["specifications"].append({"name": "Battery", "value": "5000 mAh", "unit": None,
                                          "quotes": [q("Battery: 5000 mAh")]})
        report = validate_evidence(ProductEvidence.model_validate(payload), source())
        self.assertIn(("specifications[1]", "quote_not_found"), codes(report))
        self.assertIn(("specifications[1]", "unsupported_claim"), codes(report))

    def test_whitespace_case_and_typographic_differences_are_tolerated(self) -> None:
        payload = valid_payload()
        payload["features"][0]["quotes"] = [q("  LEAK-PROOF\n lid. ")]
        self.assertTrue(validate_evidence(ProductEvidence.model_validate(payload),
                                          source()).passed)

    def test_structured_location_must_be_in_structured_data(self) -> None:
        payload = valid_payload()
        # Text is on the page, but not in the JSON-LD block.
        payload["rating"]["quotes"] = [q("Rated 4.3 out of 5", "structured_data")]
        report = validate_evidence(ProductEvidence.model_validate(payload), source())
        self.assertIn(("rating", "quote_not_found"), codes(report))

    def test_price_must_appear_in_its_quote(self) -> None:
        payload = valid_payload()
        payload["price"]["amount"] = 799.0
        report = validate_evidence(ProductEvidence.model_validate(payload), source())
        self.assertIn(("price", "unsupported_claim"), codes(report))

    def test_formatted_numbers_match(self) -> None:
        payload = valid_payload()
        payload["review_count"]["quotes"] = [q("by 1,287 buyers")]
        self.assertTrue(validate_evidence(ProductEvidence.model_validate(payload),
                                          source()).passed)

    def test_currency_contradicting_quote_is_flagged(self) -> None:
        payload = valid_payload()
        payload["price"]["currency"] = "USD"
        report = validate_evidence(ProductEvidence.model_validate(payload), source())
        self.assertIn(("price", "currency_mismatch"), codes(report))

    def test_out_of_range_rating_is_rejected_even_if_quoted(self) -> None:
        payload = valid_payload()
        payload["rating"] = {"value": 24.0, "status": "stated",
                             "quotes": [q("Keeps drinks cold for 24 hours.")]}
        report = validate_evidence(ProductEvidence.model_validate(payload), source())
        self.assertIn(("rating", "unsupported_claim"), codes(report))

    def test_not_found_with_a_value_is_rejected(self) -> None:
        payload = valid_payload()
        payload["brand"] = {"value": "AquaMax", "status": "not_found", "quotes": []}
        report = validate_evidence(ProductEvidence.model_validate(payload), source())
        self.assertIn(("brand", "value_without_evidence"), codes(report))


class NegationTests(unittest.TestCase):
    def test_met_backed_only_by_a_negated_quote_is_rejected(self) -> None:
        payload = valid_payload()
        payload["requirements"][1]["status"] = "met"  # "not dishwasher safe"
        report = validate_evidence(ProductEvidence.model_validate(payload), source())
        self.assertIn(("requirements[1]", "unsupported_claim"), codes(report))

    def test_not_met_requires_an_explicit_negation(self) -> None:
        payload = valid_payload()
        payload["requirements"][0]["status"] = "not_met"  # "Keeps drinks cold"
        report = validate_evidence(ProductEvidence.model_validate(payload), source())
        self.assertIn(("requirements[0]", "unsupported_claim"), codes(report))

    def test_feature_polarity_is_checked(self) -> None:
        payload = valid_payload()
        payload["features"][1]["polarity"] = "present"
        report = validate_evidence(ProductEvidence.model_validate(payload), source())
        self.assertIn(("features[1]", "unsupported_claim"), codes(report))

    def test_negation_of_another_term_does_not_cancel_the_requirement(self) -> None:
        from app.ai.validation import SourceDocument

        doc = SourceDocument(title="Watch", structured_data_text="", spec_table_text="",
                             page_text="Water resistant, not waterproof.")
        payload = valid_payload(requirements=[{
            "requirement": "water resistant", "status": "met",
            "quotes": [q("Water resistant, not waterproof.")], "rationale": "",
        }], features=[], specifications=[], title={"value": None, "status": "not_found",
                                                   "quotes": []},
            brand={"value": None, "status": "not_found", "quotes": []},
            price={"amount": None, "currency": None, "status": "not_found", "quotes": []},
            rating={"value": None, "status": "not_found", "quotes": []},
            review_count={"value": None, "status": "not_found", "quotes": []})
        self.assertTrue(validate_evidence(ProductEvidence.model_validate(payload), doc).passed)

    def _requirement_only(self, requirement: dict) -> ProductEvidence:
        empty = {"value": None, "status": "not_found", "quotes": []}
        return ProductEvidence.model_validate(valid_payload(
            requirements=[requirement], features=[], specifications=[], title=empty, brand=empty,
            price={"amount": None, "currency": None, "status": "not_found", "quotes": []},
            rating=empty, review_count=empty))

    def test_met_is_rejected_when_another_sentence_denies_it(self) -> None:
        from app.ai.validation import SourceDocument

        doc = SourceDocument(title="Shell", structured_data_text="", spec_table_text="",
                             page_text="Bluetooth headset with great range. "
                                       "Bluetooth calling is not supported on older phones.")
        evidence = self._requirement_only({
            "requirement": "bluetooth calling", "status": "met",
            "quotes": [q("Bluetooth headset with great range.")], "rationale": "cherry-picked"})
        report = validate_evidence(evidence, doc)
        self.assertIn(("requirements[0]", "unsupported_claim"), codes(report))
        clean, final, _ = sanitize_evidence(evidence, doc)
        self.assertEqual(clean.requirements[0].status, "unknown")
        self.assertTrue(final.passed)

    def test_trailing_negation_counts_for_not_met(self) -> None:
        from app.ai.validation import SourceDocument

        doc = SourceDocument(title="Cam", structured_data_text="", spec_table_text="",
                             page_text="Night vision isn't included with the base model.")
        evidence = self._requirement_only({
            "requirement": "night vision", "status": "not_met",
            "quotes": [q("Night vision isn't included with the base model.")], "rationale": ""})
        self.assertTrue(validate_evidence(evidence, doc).passed)

    def test_contradiction_needs_two_distinct_verified_quotes(self) -> None:
        payload = valid_payload(contradictions=[{
            "topic": "capacity", "description": "x",
            "quotes": [q("Capacity: 750 ml"), q("Capacity: 750 ml")],
        }])
        report = validate_evidence(ProductEvidence.model_validate(payload), source())
        self.assertIn(("contradictions[0]", "unsupported_claim"), codes(report))


class SanitizeTests(unittest.TestCase):
    def test_failed_claims_are_removed_and_result_passes(self) -> None:
        payload = valid_payload()
        payload["price"]["amount"] = 1.0  # unsupported
        payload["requirements"][0]["quotes"] = [q("Keeps drinks frozen forever.")]
        payload["specifications"].append({"name": "Battery", "value": "5000 mAh", "unit": None,
                                          "quotes": [q("Battery: 5000 mAh")]})
        clean, final, removed = sanitize_evidence(ProductEvidence.model_validate(payload),
                                                  source())
        self.assertTrue(final.passed, final.errors())
        self.assertIsNone(clean.price.amount)
        self.assertEqual(clean.price.status, "uncertain")
        self.assertEqual(clean.requirements[0].status, "unknown")  # unknown, not negative
        self.assertEqual([s.name for s in clean.specifications], ["Capacity"])
        self.assertIn("price", removed)
        self.assertIn("specifications[1]", removed)


if __name__ == "__main__":
    unittest.main()
