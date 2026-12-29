"""Deterministic requirement matching over title, description and specifications.

Covers: specifications as an evidence source with provenance, day/week and
current units, compound negation prefixes ("non-slip"), equivalent phrases,
comparator stop words, and conservative UNKNOWN on ambiguous evidence.
"""

from __future__ import annotations

import os
import unittest

os.environ.setdefault("DATABASE_URL", "sqlite://")

from app.services.analysis_engine import _parse_requirements, analyze_product, assess_requirement
from app.services.normalization import contains_affirmed_only
from app.services.numeric_requirements import evaluate_requirement


def status(requirement: str, title: str = "", description: str = "", specifications=None) -> str:
    return assess_requirement(requirement, title=title, description=description,
                              specifications=specifications)["status"]


class SpecificationSourceTests(unittest.TestCase):
    def test_keywords_found_only_in_specifications_are_met_with_provenance(self) -> None:
        result = assess_requirement("iron base", title="Third-Hand Kit", description="Helping hands.",
                                    specifications={"Base Material": "Iron", "Base Size": "230mm x 150mm"})
        self.assertEqual(result["status"], "met")
        self.assertEqual(result["sources"], ["specifications"])

    def test_numeric_value_in_specifications(self) -> None:
        specs = {"Refresh rate": "60 Hz"}
        self.assertEqual(status("120 hz", "55 inch TV", specifications=specs), "not_met")
        self.assertEqual(status("at least 50 hz", "55 inch TV", specifications=specs), "met")

    def test_conflict_between_sources_stays_unknown_and_lists_both(self) -> None:
        result = assess_requirement("supports 120 kg", title="Chair, supports 120 kg", description="",
                                    specifications={"Max load": "100 kg"})
        self.assertEqual(result["status"], "unknown")
        self.assertEqual(result["sources"], ["title", "specifications"])

    def test_a_denial_in_the_description_cancels_a_spec_affirmation(self) -> None:
        self.assertEqual(status("waterproof", "Jacket", "Not waterproof.", {"Waterproof": "Yes"}), "unknown")

    def test_without_specifications_the_score_is_unchanged(self) -> None:
        result = analyze_product("Gaming laptop", "Great camera.", None, None, requirements="gaming camera")
        self.assertEqual(result["requirement_match"], 10.0)
        self.assertEqual(result["matched_requirements"], ["gaming", "camera"])

    def test_analysis_reports_per_item_assessments(self) -> None:
        result = analyze_product("Book", "A classic.", None, None, requirements="in stock",
                                 specifications={"Availability": "In stock (22 available)"})
        self.assertEqual(result["requirement_match"], 10.0)
        self.assertEqual(result["requirement_assessments"],
                         [{"requirement": "in stock", "method": "phrase", "status": "met",
                           "sources": ["specifications"],
                           "evidence": [{"source": "specifications",
                                         "text": "Availability: In stock (22 available)"}]}])


class UnitTests(unittest.TestCase):
    def test_days_and_weeks(self) -> None:
        self.assertEqual(evaluate_requirement("battery at least 30 days", "30 days battery"), "met")
        self.assertEqual(evaluate_requirement("battery at least 30 days", "battery lasts 2 weeks"), "not_met")
        self.assertEqual(evaluate_requirement("battery at least 14 days", "battery lasts 2 weeks"), "met")

    def test_conflicting_durations_are_unknown(self) -> None:
        text = "Battery up to 30 days on standby. Battery 5-7 days on heavy use."
        self.assertEqual(evaluate_requirement("battery at least 30 days", text), "unknown")

    def test_3d_is_not_a_duration(self) -> None:
        self.assertIsNone(evaluate_requirement("3d printer", "3D printer"))

    def test_current_in_milliamps_and_amps(self) -> None:
        self.assertEqual(evaluate_requirement("standby current under 100 ma", "Draws 50mA @ 12VDC standby"), "met")
        self.assertEqual(evaluate_requirement("standby current under 100 ma", "Standby current 0.2 A"), "not_met")
        self.assertEqual(evaluate_requirement("output at least 2 a", "Output: 2.1 A"), "met")
        self.assertEqual(evaluate_requirement("output at least 2 a", "USB output 2.1A"), "met")

    def test_article_a_is_not_amperes(self) -> None:
        self.assertEqual(evaluate_requirement("at least 2 a", "Take 2 a day."), "unknown")

    def test_mah_is_still_charge_not_current(self) -> None:
        self.assertEqual(evaluate_requirement("at least 5000 mah", "5000mAh battery"), "met")


class NegationPrefixTests(unittest.TestCase):
    def test_non_slip_requirement_is_one_item_and_matches(self) -> None:
        self.assertEqual(_parse_requirements("non-slip yoga mat"), ["non-slip", "yoga", "mat"])
        self.assertEqual(status("non-slip", "Yoga Mat", "Non-slip textured surface."), "met")
        self.assertEqual(status("non slip", "Yoga Mat", "Anti-slip base."), "met")

    def test_non_waterproof_is_still_a_negation(self) -> None:
        self.assertFalse(contains_affirmed_only(r"\bwaterproof\b", "non-waterproof case"))
        self.assertEqual(status("waterproof", "Phone case", "Non-waterproof case."), "unknown")

    def test_other_negation_prefixed_compounds(self) -> None:
        self.assertEqual(_parse_requirements("anti-glare"), ["anti-glare"])
        self.assertEqual(status("non-stick pan", "Frying pan", "Non stick coating."), "met")
        self.assertEqual(status("non-stick pan", "Frying pan", "Stick-resistant coating."), "unknown")
        self.assertEqual(status("non-stick", "Frying pan", "Non stick coating."), "met")


class PhraseTests(unittest.TestCase):
    def test_comparators_are_not_keywords(self) -> None:
        self.assertEqual(_parse_requirements("battery at least 30 days"), ["battery", "30", "days"])

    def test_in_stock(self) -> None:
        self.assertEqual(status("in stock", specifications={"Availability": "In stock (22 available)"}), "met")
        for text in ("Out of stock", "Sold out"):
            self.assertEqual(status("in stock", specifications={"Availability": text}), "not_met", text)
        self.assertEqual(status("in stock", specifications={"Availability": "Currently unavailable. In stock soon."}), "unknown")

    def test_water_resistant_equivalents(self) -> None:
        self.assertEqual(status("water resistant", specifications={"Water resistance": "100 m"}), "met")
        self.assertEqual(status("water resistant", "Watch", "Water-resistant to 50 m."), "met")
        self.assertEqual(status("water resistant", "Watch", "Not water resistant."), "not_met")

    def test_dishwasher_and_oven_safe(self) -> None:
        self.assertEqual(status("dishwasher safe", "Bowl", "Safe in the dishwasher."), "met")
        self.assertEqual(status("dishwasher safe", "Bowl", "Dishwasher safe. Hand wash only."), "unknown")
        self.assertEqual(status("oven safe", "Dish", "Oven-proof stoneware."), "met")

    def test_wall_mountable_is_not_wall_mount_sold_separately(self) -> None:
        self.assertEqual(status("wall mountable", "TV", "Wall-mountable design."), "met")
        self.assertEqual(status("wall mount included", "TV", "Wall mount sold separately."), "unknown")
        self.assertEqual(status("wall mountable", "TV", "Wall mount sold separately."), "unknown")

    def test_paraphrases_without_a_clear_equivalent_stay_unknown(self) -> None:
        self.assertEqual(status("dimmable", "Desk lamp", "Touch dimmer with five brightness levels."), "unknown")
        self.assertEqual(status("packable", "Jacket", "Packs into its own pocket."), "unknown")


if __name__ == "__main__":
    unittest.main()
