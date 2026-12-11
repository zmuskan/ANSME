"""Per-requirement merging of validated AI assessments with deterministic ones.

The AI result no longer replaces the deterministic requirement result
wholesale: each requirement is decided on its own, an AI UNKNOWN never
downgrades deterministic evidence, and a definite disagreement is UNKNOWN.
"""

from __future__ import annotations

import os
import unittest

os.environ.setdefault("DATABASE_URL", "sqlite://")

from app.ai.interpret import requirement_analysis
from app.ai.schemas import ProductEvidence
from app.ai.validation import sanitize_evidence
from app.services.analysis_engine import analyze_product, merge_requirement_assessments
from tests.ai_helpers import source, valid_payload

TITLE = "TrailPro Office Chair, supports 120 kg"
DESCRIPTION = "Breathable mesh back with lumbar support. Not waterproof."
SPECS = {"Max load": "120 kg", "Seat width": "50 cm"}


def ai(*pairs: tuple[str, str]) -> dict:
    return {"requirement_method": "ai_validated",
            "ai_assessments": [{"requirement": r, "status": s} for r, s in pairs]}


def merged(*pairs: tuple[str, str]):
    return merge_requirement_assessments(ai(*pairs), title=TITLE, description=DESCRIPTION,
                                         specifications=SPECS)


def row(extra: dict, requirement: str) -> dict:
    return next(r for r in extra["requirement_assessments"] if r["requirement"] == requirement)


class MergeRuleTests(unittest.TestCase):
    def test_met_by_both(self) -> None:
        match, extra = merged(("lumbar support", "met"))
        self.assertEqual(match.matched, ["lumbar support"])
        self.assertEqual(row(extra, "lumbar support")["decided_by"], "both")

    def test_ai_unknown_does_not_downgrade_deterministic_numeric_met(self) -> None:
        match, extra = merged(("supports at least 100 kg", "unknown"))
        self.assertEqual(match.score, 10.0)
        decision = row(extra, "supports at least 100 kg")
        self.assertEqual((decision["status"], decision["decided_by"]), ("met", "deterministic"))
        self.assertEqual(decision["deterministic"]["method"], "numeric")
        self.assertEqual(decision["deterministic"]["sources"], ["title", "specifications"])

    def test_ai_unknown_does_not_downgrade_deterministic_numeric_not_met(self) -> None:
        match, extra = merged(("supports at least 150 kg", "unknown"))
        self.assertEqual(extra["denied_requirements"], ["supports at least 150 kg"])
        self.assertEqual(match.score, 0.0)

    def test_ai_fills_requirements_the_deterministic_matcher_cannot_decide(self) -> None:
        _, extra = merged(("height adjustable", "met"), ("headrest", "not_met"), ("armrests", "contradicted"))
        self.assertEqual([row(extra, r)["decided_by"] for r in ("height adjustable", "headrest", "armrests")],
                         ["ai", "ai", "ai"])
        self.assertEqual(extra["denied_requirements"], ["headrest"])
        self.assertEqual(extra["contradicted_requirements"], ["armrests"])

    def test_both_unknown_stays_unknown(self) -> None:
        match, extra = merged(("massage function", "unknown"))
        self.assertIsNone(match.score)  # nothing evaluable (was 0.0)
        self.assertEqual(match.summary["status"], "insufficient_evidence")
        self.assertEqual(extra["unknown_requirements"], ["massage function"])
        self.assertEqual(row(extra, "massage function")["decided_by"], "none")

    def test_definite_disagreement_is_unknown_and_recorded(self) -> None:
        # Deterministic numeric says not met (120 kg < 150 kg); a "met" from the AI
        # must not win, and neither side is silently preferred.
        match, extra = merged(("supports at least 150 kg", "met"), ("lumbar support", "not_met"))
        self.assertEqual(match.matched, [])
        self.assertEqual(extra["conflicting_requirements"], ["supports at least 150 kg", "lumbar support"])
        self.assertEqual(extra["unknown_requirements"], ["supports at least 150 kg", "lumbar support"])

    def test_deterministic_negation_is_not_overridden_by_ai_met(self) -> None:
        # "Not waterproof." leaves the keyword matcher at unknown (an absent or
        # denied word is never not_met), so a validated AI status decides.
        _, extra = merged(("waterproof", "not_met"))
        self.assertEqual(row(extra, "waterproof")["status"], "not_met")

    def test_legacy_override_lists_are_still_understood(self) -> None:
        legacy = {"requirement_match": 5.0, "matched_requirements": ["massage function"],
                  "unmatched_requirements": ["supports at least 150 kg"],
                  "denied_requirements": [], "contradicted_requirements": []}
        match, extra = merge_requirement_assessments(legacy, title=TITLE, description=DESCRIPTION,
                                                     specifications=SPECS)
        self.assertEqual(match.matched, ["massage function"])
        self.assertEqual(row(extra, "supports at least 150 kg")["status"], "not_met")


class AnalyzeProductMergeTests(unittest.TestCase):
    def test_score_and_lists_come_from_the_merge(self) -> None:
        override = ai(("supports at least 100 kg", "unknown"), ("lumbar support", "met"),
                      ("headrest", "unknown"))
        override["requirement_match"] = 3.3  # the AI-only total is not used
        result = analyze_product(TITLE, DESCRIPTION, None, None, requirements="ignored here",
                                 requirement_override=override, specifications=SPECS)
        # 2 met, headrest unverified: 2 of 2 evaluated (was 6.7).
        self.assertEqual(result["requirement_match"], 10.0)
        self.assertEqual(result["requirement_summary"]["unverified"], 1)
        self.assertEqual(result["matched_requirements"], ["supports at least 100 kg", "lumbar support"])
        self.assertEqual(result["unmatched_requirements"], ["headrest"])
        self.assertEqual(result["requirement_method"], "ai_validated")
        self.assertNotIn("ai_assessments", result)


class ValidatorsStillApplyTests(unittest.TestCase):
    def test_unsupported_ai_met_is_sanitised_before_the_merge(self) -> None:
        # An AI "met" whose quote is not on the page is removed by the existing
        # validator, so only the deterministic evidence can decide.
        payload = valid_payload()
        payload["requirements"][2] = {"requirement": "insulated straw", "status": "met",
                                      "quotes": [{"text": "Includes an insulated straw.",
                                                  "location": "page_text"}],
                                      "rationale": "Invented."}
        clean, _, _ = sanitize_evidence(ProductEvidence.model_validate(payload), source())
        statuses = {r.requirement: r.status for r in clean.requirements}
        self.assertEqual(statuses["insulated straw"], "unknown")
        self.assertEqual(statuses["dishwasher safe"], "not_met")  # validated denial kept

    def test_requirement_analysis_exposes_per_requirement_statuses(self) -> None:
        class Record:  # minimal stand-in: only ``evidence`` is read
            evidence = ProductEvidence.model_validate(valid_payload())
        analysis = requirement_analysis(Record())
        self.assertEqual([{k: a[k] for k in ("requirement", "status")} for a in analysis["ai_assessments"]],
                         [{"requirement": "keeps drinks cold", "status": "met"},
                          {"requirement": "dishwasher safe", "status": "not_met"},
                          {"requirement": "insulated straw", "status": "unknown"}])
        # The validated quotes travel with each assessment (shown as AI evidence).
        expected = {a.requirement: [{"text": q.text, "location": q.location} for q in a.quotes]
                    for a in Record.evidence.requirements}
        for item in analysis["ai_assessments"]:
            self.assertEqual(item["quotes"], expected[item["requirement"]])
        # 1 met, 1 not met, 1 unknown: 5.0 (unknown excluded).
        self.assertEqual(analysis["requirement_match"], 5.0)


if __name__ == "__main__":
    unittest.main()
