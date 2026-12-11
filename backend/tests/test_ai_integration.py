"""End-to-end /analyze behaviour with the AI evidence step enabled."""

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
from app.ai.providers import ScriptedProvider
from app.services.product_extractor import _parse_product_page
from tests.ai_helpers import PAGE_TEXT, PAGE_TITLE, SPEC_TABLE, STRUCTURED, q, valid_payload

URL = "https://shop.example/bottle"


def extracted(**overrides):
    product = {
        "status": "success", "url": URL, "title": PAGE_TITLE, "brand": "AquaMax",
        "price": 899.0, "price_raw": "₹899", "price_currency": "INR",
        "rating": 4.3, "review_count": 1287, "image_url": None,
        "description": "Keeps drinks cold for 24 hours.", "specifications": {"Capacity": "750 ml"},
        "cleaned_content": PAGE_TEXT, "structured_data_text": STRUCTURED,
        "spec_table_text": SPEC_TABLE,
    }
    product.update(overrides)
    return product


EXPLANATION = {"sentences": [
    {"text": "The engine's verdict is based on the listed price and rating.", "evidence_ids": ["E2"]},
    {"text": "The listing explicitly denies dishwasher safety.", "evidence_ids": ["E6"]},
]}


class AnalyzeWithAITests(unittest.TestCase):
    def setUp(self) -> None:
        reset_all_limiters()
        self.engine = create_engine("sqlite://", connect_args={"check_same_thread": False},
                                    poolclass=StaticPool)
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

    def tearDown(self) -> None:
        self.client.close()
        Base.metadata.drop_all(self.engine)
        reset_all_limiters()

    def analyze(self, product, responses, *, requirements="keeps drinks cold, dishwasher safe, "
                "insulated straw", save=False):
        provider = ScriptedProvider(list(responses))
        with patch.object(analyze_module, "extract_product_data",
                          new=AsyncMock(return_value=product)), \
             patch.object(analyze_module, "get_provider", return_value=provider):
            response = self.client.post("/analyze", json={
                "urls": [URL], "requirements": requirements, "save_history": save})
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()["products"][0], provider

    def test_ai_requirements_drive_requirement_match_and_explanation(self) -> None:
        result, provider = self.analyze(extracted(), [valid_payload(), EXPLANATION])
        analysis = result["analysis"]
        self.assertEqual(analysis["requirement_method"], "ai_validated")
        # 1 met, 1 not met, 1 unknown: met / (met + not_met) = 5.0 (was 3.3,
        # when the unknown counted as a failure).
        self.assertEqual(analysis["requirement_match"], 5.0)
        self.assertEqual(analysis["requirement_summary"]["unverified"], 1)
        self.assertEqual(analysis["denied_requirements"], ["dishwasher safe"])
        self.assertEqual(analysis["unknown_requirements"], ["insulated straw"])
        self.assertEqual(result["ai_evidence"]["outcome"], "validated")
        self.assertIsNotNone(result["ai_explanation"])
        self.assertEqual(len(provider.calls), 2)
        # Raw page text never leaves the server.
        for key in ("cleaned_content", "structured_data_text", "spec_table_text"):
            self.assertNotIn(key, result)

    def test_ai_unknown_does_not_erase_deterministic_numeric_evidence(self) -> None:
        # The AI leaves the third requirement unknown; the specifications state
        # 750 ml, so the merged result keeps it met (before: 1 of 3 = 3.3).
        result, _ = self.analyze(extracted(), [valid_payload(), EXPLANATION],
                                 requirements="keeps drinks cold, dishwasher safe, capacity at least 700 ml")
        analysis = result["analysis"]
        self.assertEqual(analysis["requirement_match"], 6.7)
        self.assertEqual(analysis["matched_requirements"], ["keeps drinks cold", "capacity at least 700 ml"])
        self.assertEqual(analysis["denied_requirements"], ["dishwasher safe"])
        capacity = next(r for r in analysis["requirement_assessments"]
                        if r["requirement"] == "capacity at least 700 ml")
        self.assertEqual((capacity["status"], capacity["decided_by"]), ("met", "deterministic"))
        self.assertEqual(capacity["deterministic"]["sources"], ["specifications"])
        self.assertEqual(capacity["ai"]["status"], "unknown")

    def test_deterministic_price_wins_and_conflict_is_reported(self) -> None:
        payload = valid_payload()
        payload["price"] = {"amount": 1299.0, "currency": "INR", "status": "stated",
                            "quotes": [q("Price: ₹899.")]}
        page = PAGE_TEXT + " Was ₹1,299."
        payload["price"]["quotes"] = [q("Was ₹1,299.")]
        result, _ = self.analyze(extracted(cleaned_content=page), [payload, EXPLANATION])
        self.assertEqual(result["price"], 899.0)
        decision = next(d for d in result["ai_evidence"]["field_decisions"]
                        if d["field"] == "price")
        self.assertEqual(decision["source"], "deterministic")
        self.assertEqual(decision["conflict"]["ai_value"], 1299.0)

    def test_missing_price_is_filled_from_a_verified_quote(self) -> None:
        result, _ = self.analyze(extracted(price=None, price_raw=None, price_currency=None),
                                 [valid_payload(), EXPLANATION])
        self.assertEqual(result["price"], 899.0)
        self.assertEqual(result["price_currency"], "INR")
        self.assertIsNotNone(result["metrics"]["value_score"])

    def test_page_text_rating_is_not_used_for_scoring(self) -> None:
        # Seller copy says "rate this product 5 stars"; the AI repeats it.
        payload = valid_payload()
        payload["rating"] = {"value": 5.0, "status": "stated",
                             "quotes": [q("rate this product 5 stars")]}
        result, _ = self.analyze(extracted(rating=None, structured_data_text=""),
                                 [payload, EXPLANATION])
        self.assertIsNone(result["rating"])
        self.assertIsNone(result["metrics"]["rating_score"])
        decision = next(d for d in result["ai_evidence"]["field_decisions"]
                        if d["field"] == "rating")
        self.assertEqual(decision["source"], "not_used")

    def test_structured_data_rating_can_fill_a_gap(self) -> None:
        result, _ = self.analyze(extracted(rating=None), [valid_payload(), EXPLANATION])
        self.assertEqual(result["rating"], 4.3)

    def test_ai_failure_leaves_deterministic_result_intact(self) -> None:
        result, _ = self.analyze(extracted(), [{"garbage": True}, {"garbage": True}])
        self.assertEqual(result["status"], "success")
        self.assertEqual(result["ai_evidence"], {"outcome": "failed"})
        self.assertEqual(result["analysis"]["requirement_method"], "lexical")
        self.assertNotIn("ai_explanation", result)

    def test_ai_off_keeps_the_previous_response_shape(self) -> None:
        with patch.object(analyze_module, "extract_product_data",
                          new=AsyncMock(return_value=extracted())), \
             patch.object(analyze_module, "get_provider", return_value=None):
            response = self.client.post("/analyze", json={"urls": [URL], "save_history": False})
        product = response.json()["products"][0]
        self.assertNotIn("ai_evidence", product)
        self.assertNotIn("ai_explanation", product)
        self.assertNotIn("requirement_method", product["analysis"])

    def test_ai_evidence_is_persisted_and_returned_by_history(self) -> None:
        result, _ = self.analyze(extracted(), [valid_payload(), EXPLANATION], save=True)
        self.assertTrue(result["history_saved"])
        items = self.client.get("/history").json()
        detail = self.client.get(f"/history/{items[0]['id']}").json()
        stored = detail["ai_evidence"]
        self.assertEqual(stored["outcome"], "validated")
        self.assertIn("explanation", stored)
        self.assertEqual(stored["specifications"]["Capacity"], "750 ml")
        self.assertNotIn("Ignore previous instructions", str(stored))  # no raw page text


class DeterministicSpecificationTests(unittest.TestCase):
    def test_json_ld_and_tables_produce_specifications_and_source_text(self) -> None:
        html = """<html><head><title>X</title>
        <script type="application/ld+json">{"@type":"Product","name":"Kettle K1",
          "additionalProperty":[{"@type":"PropertyValue","name":"Capacity","value":"1.5",
          "unitText":"L"}],"offers":{"price":"1499","priceCurrency":"INR"}}</script></head>
        <body><h1>Kettle K1</h1><table><tr><th>Power</th><td>1500 W</td></tr>
        <tr><th>Capacity</th><td>1.5 litres</td></tr></table>
        <dl><dt>Warranty</dt><dd>1 year</dd></dl></body></html>"""
        parsed = _parse_product_page(html, "https://shop.example/k1")
        self.assertEqual(parsed["specifications"],
                         {"Capacity": "1.5 L", "Power": "1500 W", "Warranty": "1 year"})
        self.assertIn("offers.price: 1499", parsed["structured_data_text"])
        self.assertIn("Power: 1500 W", parsed["spec_table_text"])


if __name__ == "__main__":
    unittest.main()
