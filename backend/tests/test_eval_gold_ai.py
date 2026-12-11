"""Gold-subset AI comparison, explanation outcome classes and explanation latency.

No real API calls: a scripted fake Anthropic client drives the metered provider.
"""

from __future__ import annotations

import asyncio
import json
import os
import unittest
from dataclasses import replace
from unittest import mock

os.environ.setdefault("DATABASE_URL", "sqlite://")

from app.core.config import get_settings
from eval.budget import BudgetLedger, build_metered_provider
from eval.run_eval import classify_explanation_fallback, run_ai_rows
from eval.run_gold import FIELDS, compare_with_ai, render_comparison, requirement_status, score_gold
from tests.ai_helpers import PAGE_TEXT, PAGE_TITLE, REQUIREMENTS, SPEC_TABLE, STRUCTURED, valid_payload
from tests.test_eval_budget import EXPLANATION, OPUS, client, response, row

UNGROUNDED = {"sentences": [{"text": "It costs 12345 rupees.", "evidence_ids": ["E1"]},
                            {"text": "It is a bottle.", "evidence_ids": ["E1"]}]}


def gold_row(row_id: str) -> dict:
    parsed = {"title": PAGE_TITLE, "structured_data_text": STRUCTURED, "spec_table_text": SPEC_TABLE,
              "cleaned_content": PAGE_TEXT, "description": PAGE_TEXT}  # no brand or price: AI may fill them
    labels = {"title": [PAGE_TITLE], "brand": ["AquaMax"], "price": 899.0, "price_currency": "INR",
              "requirements": {"keeps drinks cold": "met", "dishwasher safe": "not_met",
                               "insulated straw": "unknown"}}
    return {"id": row_id, "source": "test", "category": "test", "labels": labels,
            "det": {"_parsed": parsed, "fields": {f: parsed.get(f) for f in FIELDS}, "specifications": {},
                    "requirements": {r: requirement_status(parsed, r) for r in labels["requirements"]},
                    "latency_ms": 1.0}}


def setup(script, cap=5.0):
    settings = replace(get_settings(), ai_model=OPUS, ai_max_output_tokens=16000, ai_max_repair_attempts=1)
    ledger = BudgetLedger(cap_usd=cap)
    fake, messages = client(script)
    return settings, ledger, build_metered_provider(settings, ledger, client=fake), messages


def run_rows(rows, script, cap=5.0):
    settings, ledger, provider, messages = setup(script, cap)
    with mock.patch("app.ai.pipeline.get_settings", return_value=settings):
        asyncio.run(run_ai_rows(rows, provider, ledger))
    return ledger, messages


class ExplanationOutcomeTests(unittest.TestCase):
    def outcome(self, script):
        rows = [row()]
        run_rows(rows, [response(valid_payload()), *script])
        return rows[0]["ai"]

    def test_accepted_first_time_and_after_retry(self) -> None:
        self.assertEqual(self.outcome([response(EXPLANATION)])["explanation"], "accepted")
        self.assertEqual(self.outcome([response(UNGROUNDED), response(EXPLANATION)])["explanation"],
                         "accepted_after_retry")

    def test_grounding_failure_is_not_a_provider_error(self) -> None:
        self.assertEqual(self.outcome([response(UNGROUNDED), response(UNGROUNDED)])["explanation"],
                         "grounding_failed")

    def test_provider_errors_are_reported_with_their_code(self) -> None:
        self.assertEqual(self.outcome([response(EXPLANATION, stop_reason="refusal")])["explanation"],
                         "provider_error:refusal")
        self.assertEqual(self.outcome([response(text="not json")])["explanation"],
                         "provider_error:invalid_json")
        # Grounding failed first, then the retry call failed: the provider error wins.
        self.assertEqual(self.outcome([response(UNGROUNDED), response(EXPLANATION, stop_reason="max_tokens")])
                         ["explanation"], "provider_error:truncated")

    def test_no_explanation_call_is_not_attempted(self) -> None:
        self.assertEqual(classify_explanation_fallback([], []), "not_attempted")

    def test_explanation_latency_is_included_in_page_latency(self) -> None:
        ai = self.outcome([response(EXPLANATION)])
        self.assertIsNotNone(ai["explanation_latency_ms"])
        self.assertAlmostEqual(ai["latency_ms"], ai["extraction_latency_ms"] + ai["explanation_latency_ms"])

    def test_no_explanation_latency_when_extraction_failed(self) -> None:
        rows = [row()]
        run_rows(rows, [response(valid_payload(), stop_reason="refusal")])
        ai = rows[0]["ai"]
        self.assertEqual(ai["explanation"], "not_run")
        self.assertIsNone(ai["explanation_latency_ms"])
        self.assertEqual(ai["latency_ms"], ai["extraction_latency_ms"])


class GoldComparisonTests(unittest.TestCase):
    def compare(self, rows, script, cap=5.0):
        settings, ledger, provider, messages = setup(script, cap)
        with mock.patch("app.ai.pipeline.get_settings", return_value=settings):
            results = asyncio.run(compare_with_ai(rows, [{"id": "x", "reason": "excluded"}], provider, ledger,
                                                  model=OPUS))
        return results, messages

    def test_both_extractors_scored_on_the_same_records_with_the_same_metrics(self) -> None:
        rows = [gold_row("g1"), gold_row("g2")]
        script = [response(valid_payload()), response(EXPLANATION)] * 2
        results, _ = self.compare(rows, script)
        det, ai = results["deterministic"], results["ai"]
        self.assertEqual([r["id"] for r in det["per_row"]], [r["id"] for r in ai["per_row"]])
        self.assertEqual(det.keys(), ai.keys())
        self.assertEqual(det["fields"].keys(), ai["fields"].keys())
        # Same labels -> same denominators.
        for f in FIELDS:
            self.assertEqual(det["fields"][f]["labelled_present"], ai["fields"][f]["labelled_present"])
        self.assertEqual(det["requirements"]["total"], ai["requirements"]["total"])
        # The deterministic parse had no brand/price; the AI filled them from quotes.
        self.assertEqual(det["fields"]["brand"]["missing"], 2)
        self.assertEqual(ai["fields"]["brand"]["correct"], 2)
        self.assertEqual(ai["fields"]["price"]["correct"], 2)
        self.assertEqual(ai["requirements"]["accuracy"], 1.0)

    def test_ai_only_metrics_are_separate(self) -> None:
        results, _ = self.compare([gold_row("g1")], [response(valid_payload()), response(EXPLANATION)])
        extra = results["ai_only"]
        self.assertEqual(extra["quotes"]["validity"], 1.0)
        self.assertEqual(extra["claims"]["unsupported"], 0)
        self.assertEqual(extra["explanation"], {"accepted": 1})
        self.assertIsNotNone(extra["latency_ms"]["explanation_p50"])
        report = render_comparison(results)
        for heading in ("## 1. Extraction accuracy", "## 2. Requirement accuracy", "## 3. Quote validity",
                        "## 4. Explanation grounding", "server-side fallback disabled"):
            self.assertIn(heading, report)

    def test_rows_the_ai_did_not_complete_are_excluded_from_both_sides(self) -> None:
        # The cap allows one page; the second page is not run and not scored for either extractor.
        rows = [gold_row("g1"), gold_row("g2")]
        # Extraction worst case is ~$0.356 and each real call costs $0.008, so page 1's
        # two calls fit and page 2's extraction (0.016 spent + 0.356) does not.
        cap = 0.365
        results, messages = self.compare(rows, [response(valid_payload()), response(EXPLANATION)], cap=cap)
        self.assertEqual(messages.sent, 2)
        self.assertEqual(results["ai"]["scored_rows"], 1)
        self.assertEqual(results["deterministic"]["scored_rows"], 1)
        self.assertEqual([x["id"] for x in results["ai_not_run"]], ["g2"])
        self.assertLessEqual(results["budget"]["spent_usd"], cap)

    def test_deterministic_only_scoring_unchanged_by_ai_fields(self) -> None:
        rows = [gold_row("g1")]
        before = json.dumps(score_gold(rows, "det"), sort_keys=True)
        rows[0]["ai"] = {"fields": {"title": "x"}, "requirements": {}}
        self.assertEqual(json.dumps(score_gold(rows, "det"), sort_keys=True), before)


if __name__ == "__main__":
    unittest.main()


class LocalProviderTests(unittest.TestCase):
    """The eval's local (OpenAI-compatible, loopback-only) path, over a mock transport."""

    def settings(self, base_url="http://127.0.0.1:11434/v1", model="local-model"):
        return replace(get_settings(), ai_provider="openai_compatible", openai_compat_base_url=base_url,
                       openai_compat_model=model, ai_max_repair_attempts=1)

    def transport(self, replies, returned_model="local-model"):
        import httpx

        queue = list(replies)

        def handler(request):
            item = queue.pop(0)
            if isinstance(item, int):
                return httpx.Response(item, json={"error": "x"})
            return httpx.Response(200, json={
                "model": returned_model,
                "choices": [{"message": {"content": json.dumps(item)}, "finish_reason": "stop"}],
                "usage": {"prompt_tokens": 500, "completion_tokens": 100}})
        return httpx.MockTransport(handler)

    def test_remote_endpoints_are_refused(self) -> None:
        from app.ai.providers import ProviderError
        from eval.budget import build_local_provider

        for url in ("https://api.example.com/v1", "http://10.0.0.5:11434/v1", ""):
            with self.subTest(url=url), self.assertRaises(ProviderError) as ctx:
                build_local_provider(self.settings(base_url=url), BudgetLedger(cap_usd=1))
            self.assertEqual(ctx.exception.code, "not_local")

    def run_local(self, rows, replies, returned_model="local-model"):
        from eval.budget import build_local_provider

        settings = self.settings()
        ledger = BudgetLedger(cap_usd=0)
        provider = build_local_provider(settings, ledger, transport=self.transport(replies, returned_model))
        with mock.patch("app.ai.pipeline.get_settings", return_value=settings):
            results = asyncio.run(compare_with_ai(rows, [], provider, ledger, model="local-model"))
        return results, ledger

    def test_local_run_is_recorded_free_and_scored_like_anthropic(self) -> None:
        results, ledger = self.run_local([gold_row("g1")], [valid_payload(), EXPLANATION])
        self.assertEqual(results["mode"], "local")
        self.assertEqual([c.phase for c in ledger.calls], ["extraction", "explanation"])
        self.assertTrue(all(c.cost_usd == 0.0 and c.cost_basis == "local" for c in ledger.calls))
        self.assertEqual(results["ai"]["scored_rows"], 1)
        self.assertEqual(results["ai_only"]["explanation"], {"accepted": 1})
        self.assertIn("**local inference**", render_comparison(results))

    def test_local_server_errors_are_classified(self) -> None:
        results, ledger = self.run_local([gold_row("g1")], [valid_payload(), 500])
        self.assertEqual(results["ai_only"]["explanation"], {"provider_error:api_error": 1})
        self.assertEqual(ledger.calls[-1].outcome, "error:api_error")

    def test_local_model_substitution_drops_the_page(self) -> None:
        results, ledger = self.run_local([gold_row("g1"), gold_row("g2")], [valid_payload()],
                                         returned_model="other-model")
        self.assertEqual(ledger.stop_reason, "model_substitution")
        self.assertEqual(results["ai"]["scored_rows"], 0)
        self.assertEqual(len(results["ai_not_run"]), 2)


class RawSourceValueTests(unittest.TestCase):
    """A value equal to the page's raw declared value is flagged, but still wrong."""

    def scored(self, brand, source_values):
        row = gold_row("g1")
        row["det"]["fields"]["brand"] = brand
        if source_values is not None:
            row["source_values"] = source_values
        return score_gold([row], "det")

    def test_raw_source_value_is_flagged_and_still_counted_wrong(self) -> None:
        result = self.scored("AquaMaxStoreIN", {"brand": "AquaMaxStoreIN"})
        self.assertEqual(result["fields"]["brand"]["wrong"], 1)
        self.assertEqual(result["fields"]["brand"]["correct"], 0)
        self.assertEqual(result["fields"]["brand"]["wrong_raw_source_value"], 1)
        self.assertTrue(result["per_row"][0]["errors"]["brand"]["matches_raw_source_value"])

    def test_other_wrong_values_are_not_flagged(self) -> None:
        result = self.scored("SomethingElse", {"brand": "AquaMaxStoreIN"})
        self.assertEqual(result["fields"]["brand"]["wrong_raw_source_value"], 0)
        self.assertNotIn("matches_raw_source_value", result["per_row"][0]["errors"]["brand"])
        self.assertEqual(self.scored("AquaMax", None)["fields"]["brand"]["correct"], 1)
