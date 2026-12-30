"""Requirement scoring: UNKNOWN is not NOT MET.

score = met / (met + not_met) * 10. Unknown and contradicted requirements are
"unverified": reported, but excluded from the score. When nothing can be
evaluated the score is None with status "insufficient_evidence" (never 0/10).
Also: per-requirement evidence excerpts, AI quotes in the merged view,
comparison handling, and persistence in history (with old rows still readable).
"""

from __future__ import annotations

import os
import unittest
from unittest.mock import AsyncMock, patch
from uuid import uuid4

os.environ.setdefault("DATABASE_URL", "sqlite://")

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.api import analyze as analyze_module
from app.api.history import router as history_router
from app.auth import get_current_user_id
from app.core.rate_limit import reset_all_limiters
from app.db.database import Base, get_db
from app.models.analysis import Analysis
from app.services.analysis_engine import (
    analyze_product,
    merge_requirement_assessments,
    summarize_requirement_statuses,
)
from app.services.comparison_engine import _requirement_match, compare_products


class SummaryTests(unittest.TestCase):
    def test_no_requirements(self):
        summary = summarize_requirement_statuses([])
        self.assertEqual((summary["status"], summary["score"]), ("not_requested", None))

    def test_all_unknown_is_insufficient_evidence_not_zero(self):
        summary = summarize_requirement_statuses(["unknown", "unknown", "contradicted"])
        self.assertEqual(summary["status"], "insufficient_evidence")
        self.assertIsNone(summary["score"])
        self.assertEqual((summary["met"], summary["not_met"], summary["unverified"]), (0, 0, 3))

    def test_unknown_is_excluded_not_counted_as_failure(self):
        self.assertEqual(summarize_requirement_statuses(["met", "unknown"])["score"], 10.0)
        self.assertEqual(summarize_requirement_statuses(["met", "not_met", "unknown"])["score"], 5.0)

    def test_all_not_met_is_a_real_zero(self):
        summary = summarize_requirement_statuses(["not_met", "not_met"])
        self.assertEqual((summary["status"], summary["score"]), ("assessed", 0.0))

    def test_rounding(self):
        self.assertEqual(summarize_requirement_statuses(["met", "met", "not_met"])["score"], 6.7)


class AnalyzeProductTests(unittest.TestCase):
    def test_no_requirements_has_no_summary(self):
        result = analyze_product("Mug", "A mug.", None, None)
        self.assertIsNone(result["requirement_match"])
        self.assertNotIn("requirement_summary", result)
        self.assertFalse(result["requirements_assessed"])

    def test_nothing_verifiable_reports_insufficient_evidence(self):
        # The live case from the verification run: "under 1500" matched nothing.
        result = analyze_product("Running shoes", "Lightweight mesh.", None, None, requirements="under 1500")
        self.assertIsNone(result["requirement_match"])
        self.assertFalse(result["requirements_assessed"])
        self.assertEqual(result["requirement_summary"]["status"], "insufficient_evidence")
        self.assertIn("not enough evidence", result["explanation"])
        self.assertTrue(all(a["status"] == "unknown" for a in result["requirement_assessments"]))

    def test_numeric_not_met_scores_zero_with_evidence(self):
        result = analyze_product("Chair", "Office chair.", None, None, requirements="minimum capacity 120 kg",
                                 specifications={"Max load capacity": "100 kg"})
        self.assertEqual(result["requirement_match"], 0.0)
        item = result["requirement_assessments"][0]
        self.assertEqual(item["status"], "not_met")
        self.assertEqual(item["evidence"], [{"source": "specifications", "text": "Max load capacity: 100 kg"}])
        self.assertIn("do not meet minimum capacity 120 kg", result["explanation"])

    def test_mixed_statuses_and_explanation(self):
        result = analyze_product("Chair", "Padded armrests. Breathable mesh back.", None, None,
                                 requirements="minimum capacity 120 kg, armrests, headrest",
                                 specifications={"Capacity": "100 kg"})
        summary = result["requirement_summary"]
        self.assertEqual((summary["met"], summary["not_met"], summary["unverified"]), (1, 1, 1))
        self.assertEqual(result["requirement_match"], 5.0)
        self.assertIn("not counted for or against it", result["explanation"])

    def test_evidence_excerpt_is_the_matching_sentence(self):
        result = analyze_product("Trail shoe", "Grippy outsole. The upper is fully waterproof. Weighs 300 g.",
                                 None, None, requirements="waterproof")
        self.assertEqual(result["requirement_assessments"][0]["evidence"],
                         [{"source": "description", "text": "The upper is fully waterproof."}])

    def test_long_excerpts_are_clipped(self):
        long = "Waterproof " + "x" * 400
        result = analyze_product("Shoe", long, None, None, requirements="waterproof")
        self.assertLessEqual(len(result["requirement_assessments"][0]["evidence"][0]["text"]), 200)


class MergedViewTests(unittest.TestCase):
    TITLE, DESCRIPTION = "Office chair", "Mesh back."

    def merged(self, *pairs, quotes=None):
        override = {"ai_assessments": [
            {"requirement": r, "status": s, "quotes": (quotes or {}).get(r, [])} for r, s in pairs]}
        return merge_requirement_assessments(override, title=self.TITLE, description=self.DESCRIPTION,
                                             specifications={"Capacity": "150 kg"})

    def test_ai_quote_is_shown_when_the_ai_status_is_used(self):
        quote = [{"text": "Adjustable lumbar support.", "location": "page_text"}]
        match, extra = self.merged(("lumbar support", "met"), quotes={"lumbar support": quote})
        row = extra["requirement_assessments"][0]
        self.assertEqual((row["status"], row["decided_by"], row["method"]), ("met", "ai", "ai_validated"))
        self.assertEqual(row["evidence"], [{"source": "page_text", "text": "Adjustable lumbar support.", "origin": "ai"}])
        self.assertEqual(match.score, 10.0)

    def test_deterministic_evidence_is_kept_when_the_ai_is_unknown(self):
        _, extra = self.merged(("supports at least 100 kg", "unknown"),
                               quotes={"supports at least 100 kg": [{"text": "ignored", "location": "page_text"}]})
        row = extra["requirement_assessments"][0]
        self.assertEqual((row["status"], row["decided_by"]), ("met", "deterministic"))
        self.assertEqual(row["evidence"], [{"source": "specifications", "text": "Capacity: 150 kg", "origin": "deterministic"}])

    def test_conflict_is_unverified_and_shows_both_sides(self):
        quote = [{"text": "Max load 80 kg.", "location": "page_text"}]
        match, extra = self.merged(("supports at least 100 kg", "not_met"),
                                   quotes={"supports at least 100 kg": quote})
        row = extra["requirement_assessments"][0]
        self.assertEqual((row["status"], row["decided_by"]), ("unknown", "conflict"))
        self.assertEqual({e["origin"] for e in row["evidence"]}, {"deterministic", "ai"})
        self.assertIsNone(match.score)
        self.assertEqual(match.summary["status"], "insufficient_evidence")

    def test_merged_summary_is_reported(self):
        result = analyze_product(self.TITLE, self.DESCRIPTION, None, None,
                                 requirement_override={"ai_assessments": [
                                     {"requirement": "headrest", "status": "not_met", "quotes": []},
                                     {"requirement": "wheels", "status": "unknown", "quotes": []}]},
                                 specifications={"Capacity": "150 kg"})
        self.assertEqual(result["requirement_summary"]["not_met"], 1)
        self.assertEqual(result["requirement_summary"]["unverified"], 1)
        self.assertEqual(result["requirement_match"], 0.0)


class ComparisonTests(unittest.TestCase):
    def test_insufficient_evidence_is_unavailable_not_zero(self):
        product = {"title": "A", "requirements": ["waterproof"], "description": "Mesh upper.",
                   "analysis": {"requirements_assessed": False, "requirement_match": None,
                                "requirement_summary": {"status": "insufficient_evidence", "total": 1}}}
        result = _requirement_match(product)
        self.assertEqual((result["score"], result["method"], result["matched"], result["total"]),
                         (None, "insufficient_evidence", None, 1))

    def test_assessed_score_uses_the_evaluated_count(self):
        product = {"title": "A", "analysis": {
            "requirements_assessed": True, "requirement_match": 10.0,
            "matched_requirements": ["a"], "unmatched_requirements": ["b"],
            "requirement_summary": {"status": "assessed", "evaluated": 1, "total": 2}}}
        self.assertEqual(_requirement_match(product)["total"], 1)

    def test_requirements_dimension_is_unavailable_when_one_side_is_unverified(self):
        a = {"title": "A", "overall_score": 7, "analysis": {
            "requirements_assessed": False, "requirement_summary": {"status": "insufficient_evidence", "total": 2}}}
        b = {"title": "B", "overall_score": 7, "analysis": {
            "requirements_assessed": True, "requirement_match": 10.0,
            "requirement_summary": {"status": "assessed", "evaluated": 2, "total": 2}}}
        result = compare_products(a, b)
        self.assertEqual(result["decision"]["dimension_scores"]["requirements"]["status"], "unavailable")


class HistoryPersistenceTests(unittest.TestCase):
    def setUp(self):
        reset_all_limiters()
        self.engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
        Base.metadata.create_all(self.engine)
        self.Session = sessionmaker(bind=self.engine, expire_on_commit=False)
        self.user = uuid4()
        app = FastAPI()
        app.include_router(analyze_module.router)
        app.include_router(history_router)

        def db():
            with self.Session() as session:
                yield session

        app.dependency_overrides[get_db] = db
        app.dependency_overrides[get_current_user_id] = lambda: self.user
        self.client = TestClient(app)

    def tearDown(self):
        self.client.close()
        Base.metadata.drop_all(self.engine)
        reset_all_limiters()

    def test_per_requirement_results_are_saved_and_returned(self):
        product = {"status": "success", "url": "https://shop.example/chair", "title": "Chair",
                   "brand": None, "price": 5000.0, "price_raw": "5000", "price_currency": "INR",
                   "rating": 4.0, "review_count": 10, "image_url": None, "description": "Padded armrests.",
                   "specifications": {"Capacity": "100 kg"}, "cleaned_content": "Padded armrests."}
        with patch.object(analyze_module, "extract_product_data", new=AsyncMock(return_value=product)), \
             patch.object(analyze_module, "get_provider", return_value=None):
            response = self.client.post("/analyze", json={
                "urls": [product["url"]], "requirements": "minimum capacity 120 kg, armrests, headrest"})
        self.assertEqual(response.status_code, 200, response.text)
        live = response.json()["products"][0]["analysis"]
        record = self.client.get("/history").json()[0]
        detail = self.client.get(f"/history/{record['id']}").json()
        stored = detail["requirement_results"]
        self.assertEqual(stored["summary"], live["requirement_summary"])
        self.assertEqual(stored["assessments"], live["requirement_assessments"])
        self.assertEqual([a["status"] for a in stored["assessments"]], ["not_met", "met", "unknown"])
        self.assertEqual(detail["requirement_match"], 5.0)

    def test_rows_saved_before_the_column_still_load(self):
        with self.Session() as session:
            row = Analysis(user_id=self.user, url="https://shop.example/old", title="Old", overall_score=6.0,
                           verdict="CONSIDER", requirement_match=3.3)
            session.add(row)
            session.commit()
            row_id = row.id
        detail = self.client.get(f"/history/{row_id}")
        self.assertEqual(detail.status_code, 200, detail.text)
        self.assertIsNone(detail.json()["requirement_results"])
        self.assertEqual(detail.json()["requirement_match"], 3.3)


if __name__ == "__main__":
    unittest.main()
