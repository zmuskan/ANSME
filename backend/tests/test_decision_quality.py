"""Decision quality: the labelled benchmark as a regression gate, plus the
parsing, policy and insight behaviour the benchmark does not label."""

from __future__ import annotations

import asyncio
import json
import os
import unittest
from unittest.mock import patch
from uuid import uuid4

os.environ.setdefault("DATABASE_URL", "sqlite://")

import httpx
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.auth import get_current_user_id
from app.core.rate_limit import reset_all_limiters
from app.db.database import Base
from app.main import app as production_app, fastapi_app
from app.models.analysis import Analysis
from app.repositories.analysis_repository import AnalysisRepository
from app.repositories.price_history_repository import PriceHistoryRepository
from app.schemas.analyze import CompareRequest
from app.services import product_extractor
from app.services.analysis_engine import analyze_product
from app.services.comparison_engine import compare_products
from app.services.passages import closest_passage, page_passages
from app.services.product_extractor import _parse_product_page
from app.services.requirement_language import parse_request
from app.services.verdict_engine import compute_verdict
from eval import export_examples
from eval.run_decisions import analyse, run

#: Labelled cases the rules are known to get wrong. Listed so a fix or a new
#: failure both show up. "Something that lasts" is matched by "Built to last".
KNOWN_FAILURES = {("requirement_status", "f-42"), ("no_false_credit", "f-42")}


class BenchmarkGate(unittest.TestCase):
    def test_no_labelled_case_regresses(self) -> None:
        failures = {(f["suite"], f["case"]) for f in run()["failures"]}
        self.assertEqual(failures, KNOWN_FAILURES)


class RequestParsingTests(unittest.TestCase):
    def labels(self, text: str) -> list[tuple[str, str, bool, bool]]:
        return [(r.label, r.kind, r.avoid, r.preferred) for r in parse_request(text)]

    def test_required_preferred_and_avoided(self) -> None:
        self.assertEqual(self.labels("must have usb-c, ideally red, no leather"), [
            ("usb-c", "feature", False, False), ("red", "feature", False, True), ("no leather", "feature", True, True)])
        self.assertEqual(self.labels("I need a headrest; armrests if possible"), [
            ("headrest", "feature", False, False), ("armrests", "feature", False, True)])

    def test_product_words_and_limits_are_separate_requirements(self) -> None:
        self.assertEqual([r[:2] for r in self.labels("gaming laptop under 2 kg with at least 16GB RAM and below $1500")], [
            ("gaming laptop", "feature"), ("under 2 kg", "numeric"), ("at least 16gb ram", "numeric"), ("below $1500", "price")])
        self.assertEqual([r[:2] for r in self.labels("gaming laptop under 2 kg")],
                         [("gaming laptop", "feature"), ("under 2 kg", "numeric")])
        self.assertEqual([r[:2] for r in self.labels("gaming laptop under $1500")],
                         [("gaming laptop", "feature"), ("under $1500", "price")])

    def test_unanswerable_requirements_carry_a_reason(self) -> None:
        for text, kind in (("if it is wireless, it needs usb-c", "conditional"), ("lighter than my old one", "comparative"),
                           ("under 1500", "unspecified"), ("not too heavy", "unspecified")):
            (item,) = parse_request(text)
            self.assertEqual(item.kind, kind, text)
            self.assertTrue(item.note, text)

    def test_contradictory_request_is_flagged_not_scored(self) -> None:
        result = analyze_product("Laptop", "", 1, 4, requirements="under 2 kg, over 3 kg", specifications={"Weight": "2.5 kg"})
        self.assertIsNone(result["requirement_match"])
        self.assertTrue(all("contradict" in a["note"] for a in result["requirement_assessments"]))

    def test_empty_and_filler_only(self) -> None:
        for text in (None, "", "  ", "something good please", ",,;"):
            self.assertEqual(parse_request(text), [], text)

    def test_a_preference_counts_half(self) -> None:
        result = analyze_product("Case", "USB-C port. Not waterproof.", 1, 4, requirements="usb-c, ideally waterproof")
        self.assertEqual(result["requirement_match"], 6.7)      # 1 / (1 + 0.5)
        self.assertEqual(result["requirement_summary"]["required_not_met"], 0)

    def test_long_hostile_input_is_fast(self) -> None:
        import time
        start = time.perf_counter()
        for text in ("no " * 330, "a-" * 500, "under " * 160 + "2 kg", "1 x " * 250, "free of " * 120, "(" * 1000):
            analyze_product("T " * 200, ("not " * 5 + "a. ") * 250, 1, 4, requirements=text)
        self.assertLess(time.perf_counter() - start, 5)


class GateTests(unittest.TestCase):
    def test_gates_explain_and_contributions_still_add_up(self) -> None:
        result = compute_verdict(price=125, rating=4.8, budget=100, review_count=900)
        self.assertEqual(result["verdict"], "CONSIDER")
        self.assertEqual([g["code"] for g in result["decision_gates"]], ["over_budget"])
        self.assertGreater(result["score_before_gates"], result["overall_score"])
        self.assertAlmostEqual(sum(result["contributions"].values()), result["overall_score"], delta=0.02)

    def test_unknowns_never_trigger_a_gate(self) -> None:
        result = compute_verdict(price=90, rating=4.8, budget=100, review_count=None, availability=None,
                                 requirement_summary={"required_met": 0, "required_not_met": 0, "unverified": 4})
        self.assertEqual((result["verdict"], result["decision_gates"]), ("WORTH IT", []))

    def test_a_missed_preference_is_not_a_gate(self) -> None:
        product = {"title": "Case", "description": "USB-C port. Not waterproof.", "price": 50.0, "price_currency": "USD",
                   "rating": 4.8, "review_count": 900}
        self.assertEqual(analyse(product, 60, "usb-c, ideally waterproof")["verdict"], "WORTH IT")
        self.assertEqual(analyse(product, 60, "usb-c, waterproof")["verdict"], "SKIP")

    def test_reason_is_kept_in_the_saved_explanation(self) -> None:
        result = analyse({"title": "A", "description": "x", "price": 10.0, "price_currency": "USD", "rating": 5.0,
                          "review_count": 2}, None, None)
        self.assertIn("rests on only 2 reviews", result["analysis"]["explanation"])


class InsightTests(unittest.TestCase):
    base = {"price": 100.0, "price_currency": "USD", "rating": 4.6, "review_count": 800}

    def compare(self, a: dict, b: dict, requirements: str | None = None, **context) -> dict:
        budget = context.get("budget")
        sides = [analyse({**self.base, **p}, budget, requirements) for p in (a, b)]
        if budget:
            context["budget_currency"] = "USD"
        request = CompareRequest.model_validate({"product_a": sides[0], "product_b": sides[1], "context": context or None})
        return compare_products(request.product_a.model_dump(exclude_none=True), request.product_b.model_dump(exclude_none=True),
                                request.context.model_dump(exclude_none=True) if request.context else None)

    def test_matrix_carries_evidence_through_the_api_schema(self) -> None:
        result = self.compare({"title": "A", "description": "Waterproof."}, {"title": "B", "description": "Not waterproof."}, "waterproof")
        (row,) = result["requirement_matrix"]
        self.assertEqual((row["product_a"]["status"], row["product_b"]["status"], row["advantage"]), ("met", "not_met", "product_a"))
        self.assertEqual(row["product_b"]["evidence"][0]["text"], "Not waterproof.")
        self.assertEqual(result["decision"]["rule"], "only_feasible_option")
        self.assertIn("rules it out", " ".join(t["text"] for t in result["trade_offs"]))

    def test_priority_changes_the_winner_and_is_reported(self) -> None:
        cheap, good = {"title": "Cheap", "price": 100.0, "rating": 4.0}, {"title": "Good", "price": 160.0, "rating": 4.7}
        self.assertEqual(self.compare(cheap, good, priority="value")["winning_key"], "product_a")
        result = self.compare(cheap, good, priority="quality")
        self.assertEqual(result["winning_key"], "product_b")
        self.assertEqual(result["decision_policy"]["priority"], "quality")
        self.assertAlmostEqual(sum(result["decision_policy"]["weights"].values()), 1, places=3)

    def test_robustness_and_break_even_price(self) -> None:
        clear = self.compare({"title": "A", "price": 80.0}, {"title": "B", "price": 200.0, "rating": 3.6})
        self.assertEqual((clear["winning_key"], clear["robustness"]["label"]), ("product_a", "robust"))
        close = self.compare({"title": "A", "price": 100.0, "rating": 4.0}, {"title": "B", "price": 160.0, "rating": 4.7})
        self.assertEqual(close["robustness"]["label"], "sensitive")
        change = self.compare({"title": "A", "price": 100.0}, {"title": "B", "price": 150.0})["robustness"]["price_to_change"]
        self.assertEqual(change["product"], "product_b")
        flipped = self.compare({"title": "A", "price": 100.0}, {"title": "B", "price": change["price"]})
        self.assertEqual(flipped["winning_key"], "product_b")

    def test_identical_products_tie_without_a_break_even_price(self) -> None:
        result = self.compare({"title": "A"}, {"title": "B"})
        self.assertEqual((result["winning_key"], result["robustness"]["label"]), ("tie", "tie"))
        self.assertIsNone(result["robustness"]["price_to_change"])

    def test_scenarios_and_checks(self) -> None:
        result = analyse({**self.base, "title": "Phone", "description": "Bright.", "availability": "out_of_stock",
                          "data_conflicts": [{"field": "price", "used": 100.0, "other": 120.0}]}, None, "wireless charging")
        self.assertEqual(result["decision_gates"][0]["code"], "out_of_stock")
        self.assertIn("SKIP", {s["verdict"] for s in result["scenarios"]})
        topics = [c["topic"] for c in result["checks_before_buying"]]
        self.assertEqual(topics, ["conflict", "availability", "requirement"])
        self.assertEqual(result["decision_confidence"]["level"], "medium")

    def test_complete_evidence_is_high_confidence_with_nothing_to_check(self) -> None:
        result = analyse({**self.base, "title": "Lamp", "description": "Dimmable."}, 200, "dimmable")
        self.assertEqual(result["decision_confidence"], {"level": "high", "reasons": []})
        self.assertEqual(result["checks_before_buying"], [])

    def test_disputed_specification_is_not_a_confirmed_requirement(self) -> None:
        html = ("<html><title>Laptop X</title><h1>Laptop X</h1><p class='price'>$10</p><table><tr><th>Weight</th><td>1.4 kg</td></tr></table>"
                "<dl><dt>Weight</dt><dd>2.3 kg</dd></dl></html>")
        parsed = _parse_product_page(html, "https://shop.example/x")
        self.assertEqual(parsed["data_conflicts"][0]["field"], "specifications.Weight")
        keys = ("title", "description", "specifications", "price", "price_currency", "rating", "review_count", "data_conflicts")
        result = analyse({k: parsed[k] for k in keys}, None, "under 2 kg")
        self.assertEqual(result["analysis"]["requirement_assessments"][0]["status"], "unknown")


class ClosestTextTests(unittest.TestCase):
    def test_unverified_requirement_points_at_page_text_without_changing_anything(self) -> None:
        page = {"title": "Desk lamp", "price": 40.0, "price_currency": "USD", "cleaned_content": "Desk lamp. Brightness has five levels, set by touch."}
        result = analyse(page, None, "adjustable brightness")
        (item,) = result["analysis"]["requirement_assessments"]
        self.assertEqual((item["status"], item["closest_text"]), ("unknown", "Brightness has five levels, set by touch."))
        self.assertFalse(item.get("evidence"))
        without = analyse({**page, "cleaned_content": "Desk lamp."}, None, "adjustable brightness")
        self.assertEqual(result["overall_score"], without["overall_score"])

    def test_nothing_is_shown_when_nothing_is_close_or_it_is_about_another_product(self) -> None:
        self.assertIsNone(closest_passage("solar panel", ["Touch dimmer with five levels."]))
        self.assertEqual(page_passages("Recommended maximum weight: 100 kg. You may also like\nLeather strap."),
                         ["Recommended maximum weight: 100 kg."])


class PreviewTests(unittest.TestCase):
    def setUp(self) -> None:
        self.client = TestClient(production_app)
        reset_all_limiters()
        self.addCleanup(fastapi_app.dependency_overrides.clear)

    def test_preview_matches_what_analysis_will_check(self) -> None:
        fastapi_app.dependency_overrides[get_current_user_id] = uuid4
        text = "under 2 kg, no leather, lighter than my old one, ideally red"
        response = self.client.post("/requirements/preview", json={"requirements": text})
        self.assertEqual(response.status_code, 200)
        items = response.json()["requirements"]
        self.assertEqual([i["label"] for i in items], [r.label for r in parse_request(text)])
        self.assertEqual([i["checkable"] for i in items], [True, True, False, True])
        self.assertEqual((items[1]["avoid"], items[3]["priority"]), (True, "preferred"))
        self.assertTrue(items[2]["note"])

    def test_preview_needs_sign_in_and_bounds_its_input(self) -> None:
        self.assertEqual(self.client.post("/requirements/preview", json={"requirements": "red"}).status_code, 401)
        fastapi_app.dependency_overrides[get_current_user_id] = uuid4
        self.assertEqual(self.client.post("/requirements/preview", json={"requirements": "x" * 5000}).status_code, 422)


class LandingExampleTests(unittest.TestCase):
    def test_landing_page_example_is_current_engine_output(self) -> None:
        if not export_examples.OUTPUT.exists():
            self.skipTest("The frontend is not checked out next to the backend.")
        saved = json.loads(export_examples.OUTPUT.read_text(encoding="utf-8"))
        self.assertEqual(saved, export_examples.build(), "Run python -m eval.export_examples.")


class ProvenanceTests(unittest.TestCase):
    def test_conflicting_and_inferred_values_are_labelled(self) -> None:
        html = ('<html><head><meta property="product:price:amount" content="120"><meta property="product:price:currency" content="USD">'
                '<script type="application/ld+json">{"@type":"Product","name":"Zen Phone","offers":{"price":"100","priceCurrency":"USD"},'
                '"aggregateRating":{"ratingValue":8.4,"bestRating":10,"reviewCount":9}}</script></head><body><h1>Zen Phone</h1></body></html>')
        parsed = _parse_product_page(html, "https://shop.example/x")
        self.assertEqual(parsed["price"], 100)
        self.assertEqual(parsed["field_provenance"]["price"], {"status": "conflicting", "source": "structured_data"})
        self.assertEqual(parsed["field_provenance"]["rating"]["status"], "normalized")
        self.assertEqual(parsed["field_provenance"]["brand"]["status"], "missing")
        self.assertEqual(parsed["data_conflicts"][0]["other"], 120)

    def test_unknown_variant_is_reported(self) -> None:
        html = ('<html><body><h1>Zen Phone</h1><script type="application/ld+json">{"@type":"Product","name":"Zen Phone","offers":['
                '{"price":100,"priceCurrency":"USD","url":"/p?variant=1"},{"price":150,"priceCurrency":"USD","url":"/p?variant=2"}]}'
                '</script></body></html>')
        self.assertEqual(_parse_product_page(html, "https://shop.example/p?variant=9")["variant"]["status"], "unverified")
        plain = _parse_product_page(html, "https://shop.example/p")["variant"]
        self.assertEqual((plain["status"], plain["price_range"]), ("ambiguous", [100.0, 150.0]))


class RetryTests(unittest.TestCase):
    def fetch(self, responses: list) -> tuple[object, int]:
        calls = 0

        async def fake(_url: str) -> tuple[str, str]:
            nonlocal calls
            calls += 1
            item = responses[calls - 1]
            if isinstance(item, int):
                request = httpx.Request("GET", "https://shop.example")
                raise httpx.HTTPStatusError("x", request=request, response=httpx.Response(item, request=request))
            if isinstance(item, Exception):
                raise item
            return item, _url

        with patch.object(product_extractor, "_fetch_html", fake), patch.object(product_extractor, "RETRY_DELAY_SECONDS", 0):
            try:
                return asyncio.run(product_extractor._fetch_with_retry("u"))[0], calls
            except httpx.HTTPError as error:
                return type(error).__name__, calls

    def test_one_retry_for_transient_failures_only(self) -> None:
        self.assertEqual(self.fetch([503, "ok"]), ("ok", 2))
        self.assertEqual(self.fetch([httpx.ConnectError("x"), "ok"]), ("ok", 2))
        self.assertEqual(self.fetch([503, 503]), ("HTTPStatusError", 2))
        for status in (403, 404, 429, 500):
            self.assertEqual(self.fetch([status, "ok"]), ("HTTPStatusError", 1))


class PriceHistoryTests(unittest.TestCase):
    def test_history_follows_the_user_and_url(self) -> None:
        engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
        Base.metadata.create_all(engine)
        me, other = uuid4(), uuid4()
        with sessionmaker(bind=engine)() as db:
            rows = []
            for user, url, price in ((me, "u1", 100), (other, "u1", 1), (me, "u2", 5), (me, "u1", 80)):
                rows.append(AnalysisRepository.create_analysis(
                    db, {"user_id": user, "url": url, "title": "Zen Phone", "overall_score": 7, "verdict": "CONSIDER"}))
                PriceHistoryRepository.create(db, rows[-1].id, price, price_currency="USD")
            latest = PriceHistoryRepository.for_analysis(db, rows[3])
            self.assertEqual([p["price"] for p in latest["history"]], [100, 80])
            self.assertEqual((latest["lowest_seen"], latest["highest_seen"]), (80, 100))
            self.assertEqual([a.url for a in AnalysisRepository.find_similar(db, rows[3], me)], ["u2"])
            self.assertIsInstance(rows[0], Analysis)
        engine.dispose()


if __name__ == "__main__":
    unittest.main()
