"""AI evidence carried through /analytics/compare.

The summary comes from a real /analyze run (scripted provider, so the quote
validation and sanitisation actually ran). It is sent back to the compare
endpoint as the frontend sends it; the endpoint must return a schema-checked
copy, never an echo of what the client sent.
"""

from __future__ import annotations

import copy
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

from app.ai.evidence_transport import sanitize_ai_evidence
from app.ai.providers import ScriptedProvider
from app.api import analyze as analyze_module
from app.api.analytics import router as analytics_router
from app.auth import get_current_user_id
from app.core.rate_limit import reset_all_limiters
from app.db.database import Base, get_db
from app.schemas.analyze import MAX_AI_PAYLOAD_CHARS
from tests.ai_helpers import valid_payload
from tests.test_ai_integration import EXPLANATION, URL, extracted

PLAIN_B = {"title": "Other bottle", "overall_score": 7.0, "rating": 4.0, "price": 950.0, "price_currency": "INR"}


class CompareEvidenceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        reset_all_limiters()
        engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
        Base.metadata.create_all(engine)
        session = sessionmaker(bind=engine, expire_on_commit=False)
        app = FastAPI()
        app.include_router(analyze_module.router)
        app.include_router(analytics_router)

        def db():
            with session() as s:
                yield s

        user = uuid4()
        app.dependency_overrides[get_db] = db
        app.dependency_overrides[get_current_user_id] = lambda: user
        cls.client = TestClient(app)
        provider = ScriptedProvider([valid_payload(), EXPLANATION])
        with patch.object(analyze_module, "extract_product_data", new=AsyncMock(return_value=extracted())), \
             patch.object(analyze_module, "get_provider", return_value=provider):
            response = cls.client.post("/analyze", json={
                "urls": [URL], "requirements": "keeps drinks cold, dishwasher safe", "save_history": False})
        cls.product = response.json()["products"][0]
        assert cls.product["ai_evidence"]["outcome"] == "validated"

    @classmethod
    def tearDownClass(cls) -> None:
        cls.client.close()
        reset_all_limiters()

    def compare(self, product_a, product_b=PLAIN_B):
        reset_all_limiters()
        return self.client.post("/analytics/compare", json={"product_a": product_a, "product_b": product_b})

    def test_validated_evidence_is_returned_for_each_product(self):
        response = self.compare(self.product, self.product)
        self.assertEqual(response.status_code, 200, response.text)
        carried = response.json()["ai_evidence"]
        for key in ("product_a", "product_b"):
            self.assertEqual(carried[key]["outcome"], "validated")
            self.assertEqual(carried[key]["evidence"], self.product["ai_evidence"]["evidence"])
            self.assertEqual(carried[key]["validation"]["final_passed"],
                             self.product["ai_evidence"]["validation"]["final_passed"])
            # The live result carries the explanation beside the summary; it comes back nested.
            self.assertEqual(carried[key]["explanation"]["text"], self.product["ai_explanation"]["text"])

    def test_product_without_ai_evidence_gets_null(self):
        carried = self.compare(self.product).json()["ai_evidence"]
        self.assertIsNone(carried["product_b"])

    def test_ai_fields_do_not_change_the_comparison(self):
        with_ai = self.compare(self.product).json()
        without = {k: v for k, v in self.product.items() if k not in ("ai_evidence", "ai_explanation")}
        plain = self.compare(without).json()
        for result in (with_ai, plain):
            result.pop("ai_evidence")
        self.assertEqual(with_ai, plain)

    def test_failed_outcome_is_carried_without_evidence(self):
        product = dict(self.product, ai_evidence={"outcome": "failed", "evidence": {"title": "smuggled"}})
        self.assertEqual(self.compare(product).json()["ai_evidence"]["product_a"], {"outcome": "failed"})

    def test_unknown_keys_are_dropped_not_echoed(self):
        summary = copy.deepcopy(self.product["ai_evidence"])
        summary["injected"] = "<script>alert(1)</script>"
        summary["provenance"]["content_sha256"] = "leak"
        carried = self.compare(dict(self.product, ai_evidence=summary)).json()["ai_evidence"]["product_a"]
        self.assertNotIn("injected", carried)
        self.assertEqual(set(carried["provenance"]), {"provider", "model"})


class SanitizeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        CompareEvidenceTests.setUpClass()
        cls.validated = copy.deepcopy(CompareEvidenceTests.product["ai_evidence"])
        CompareEvidenceTests.tearDownClass()

    def setUp(self):
        self.summary = copy.deepcopy(self.validated)

    def test_specification_without_quote_rejects_the_whole_summary(self):
        self.summary["evidence"]["specifications"] = [{"name": "Capacity", "value": "2 L", "unit": None, "quotes": []}]
        self.assertIsNone(sanitize_ai_evidence(self.summary))

    def test_extra_field_inside_evidence_rejects_the_whole_summary(self):
        self.summary["evidence"]["title"]["note"] = "trust me"
        self.assertIsNone(sanitize_ai_evidence(self.summary))

    def test_unknown_outcome_is_rejected(self):
        self.summary["outcome"] = "approved"
        self.assertIsNone(sanitize_ai_evidence(self.summary))

    def test_non_object_inputs(self):
        for value in (None, "validated", [], 3):
            self.assertIsNone(sanitize_ai_evidence(value))

    def test_rates_and_lists_are_bounded(self):
        self.summary["validation"]["raw"]["quote_validity"] = 7
        self.summary["validation"]["removed_claims"] = ["x" * 1000] * 500
        out = sanitize_ai_evidence(self.summary)
        self.assertIsNone(out["validation"]["raw"]["quote_validity"])
        self.assertEqual(len(out["validation"]["removed_claims"]), 50)
        self.assertEqual(len(out["validation"]["removed_claims"][0]), 200)


class PayloadLimitTests(unittest.TestCase):
    def test_oversized_ai_payload_is_rejected(self):
        reset_all_limiters()
        app = FastAPI()
        app.include_router(analytics_router)
        app.dependency_overrides[get_current_user_id] = lambda: uuid4()
        with TestClient(app) as client:
            big = {"outcome": "validated", "evidence": {"x": "y" * (MAX_AI_PAYLOAD_CHARS + 10)}}
            response = client.post("/analytics/compare",
                                   json={"product_a": dict(PLAIN_B, ai_evidence=big), "product_b": PLAIN_B})
        self.assertEqual(response.status_code, 422)


if __name__ == "__main__":
    unittest.main()
