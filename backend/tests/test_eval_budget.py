"""Spend metering for the billed AI evaluation (eval/budget.py, run_eval.run_ai_rows).

No real API calls: every test drives a scripted fake Anthropic client.
"""

from __future__ import annotations

import asyncio
import json
import os
import unittest
from dataclasses import replace
from types import SimpleNamespace
from unittest import mock

os.environ.setdefault("DATABASE_URL", "sqlite://")

import anthropic
import httpx2

from app.ai.providers import ProviderError, estimate_cost_usd
from app.core.config import get_settings
from eval.budget import BudgetLedger, build_metered_provider
from eval.run_eval import run_ai_rows
from tests.ai_helpers import PAGE_TEXT, PAGE_TITLE, REQUIREMENTS, SPEC_TABLE, STRUCTURED, q, valid_payload

OPUS = "claude-opus-5-5"
USAGE_COST = estimate_cost_usd(OPUS, 1000, 200)  # cost of one scripted response
EXPLANATION = {"sentences": [{"text": "This is a steel bottle.", "evidence_ids": ["E1"]},
                             {"text": "The listing states a leak-proof lid.", "evidence_ids": ["E1"]}]}


def response(data=None, *, text=None, stop_reason="end_turn", model=OPUS, output_tokens=200):
    body = text if text is not None else json.dumps(data)
    return SimpleNamespace(
        model=model, stop_reason=stop_reason,
        content=[SimpleNamespace(type="text", text=body)],
        usage=SimpleNamespace(input_tokens=1000, output_tokens=output_tokens,
                              cache_read_input_tokens=0, cache_creation_input_tokens=0),
    )


def api_error(cls, status):
    request = httpx2.Request("POST", "https://api.anthropic.com/v1/messages")
    return cls("boom", response=httpx2.Response(status, request=request), body=None)


class ScriptedMessages:
    def __init__(self, script):
        self.script = list(script)
        self.sent = 0

    async def create(self, **kwargs):
        self.sent += 1
        if not self.script:
            raise AssertionError("unexpected extra model call")
        item = self.script.pop(0)
        if isinstance(item, BaseException):
            raise item
        return item


def client(script):
    messages = ScriptedMessages(script)
    return SimpleNamespace(beta=SimpleNamespace(messages=messages)), messages


def row(row_id="p1"):
    parsed = {"title": PAGE_TITLE, "structured_data_text": STRUCTURED, "spec_table_text": SPEC_TABLE,
              "cleaned_content": PAGE_TEXT, "description": PAGE_TEXT}
    return {"id": row_id, "kind": "synthetic", "labels": {"requirements": {r: "unknown" for r in REQUIREMENTS}},
            "det": {"_parsed": parsed}}


def run(rows, script, cap=5.0, model=OPUS):
    settings = replace(get_settings(), ai_model=model, ai_max_output_tokens=16000, ai_max_repair_attempts=1)
    ledger = BudgetLedger(cap_usd=cap)
    fake, messages = client(script)
    provider = build_metered_provider(settings, ledger, client=fake)
    with mock.patch("app.ai.pipeline.get_settings", return_value=settings):
        status = asyncio.run(run_ai_rows(rows, provider, ledger))
    return ledger, messages, status


class MeteredRunTests(unittest.TestCase):
    def test_extraction_and_explanation_share_the_budget(self) -> None:
        rows = [row()]
        ledger, messages, _ = run(rows, [response(valid_payload()), response(EXPLANATION)])
        self.assertEqual(messages.sent, 2)
        self.assertEqual([c.phase for c in ledger.calls], ["extraction", "explanation"])
        self.assertAlmostEqual(ledger.spent_usd, 2 * USAGE_COST)
        self.assertEqual(rows[0]["ai"]["explanation"], "accepted")
        self.assertAlmostEqual(rows[0]["ai"]["cost_usd"], 2 * USAGE_COST)
        self.assertFalse(ledger.stopped)

    def test_repair_call_is_metered_as_repair(self) -> None:
        bad = valid_payload(brand={"value": "Fake", "status": "stated", "quotes": [q("not on the page")]})
        ledger, messages, _ = run([row()], [response(bad), response(valid_payload()), response(EXPLANATION)])
        self.assertEqual([c.phase for c in ledger.calls], ["extraction", "repair", "explanation"])
        self.assertAlmostEqual(ledger.spent_usd, 3 * USAGE_COST)

    def test_refused_truncated_and_invalid_json_calls_are_charged(self) -> None:
        for reply, outcome in ((response(valid_payload(), stop_reason="refusal"), "refusal"),
                               (response(valid_payload(), stop_reason="max_tokens"), "truncated"),
                               (response(text="not json"), "ok")):
            with self.subTest(outcome=outcome):
                rows = [row()]
                ledger, _, _ = run(rows, [reply])
                self.assertEqual(len(ledger.calls), 1)
                self.assertEqual(ledger.calls[0].outcome, outcome)
                self.assertEqual(ledger.calls[0].cost_basis, "usage")
                self.assertAlmostEqual(ledger.spent_usd, USAGE_COST)
                self.assertEqual(rows[0]["ai"]["outcome"], "failed")
                self.assertAlmostEqual(rows[0]["ai"]["cost_usd"], USAGE_COST)

    def test_failure_without_response_is_charged_worst_case_and_4xx_is_not(self) -> None:
        ledger, _, _ = run([row()], [api_error(anthropic.InternalServerError, 500)])
        call = ledger.calls[0]
        self.assertEqual(call.cost_basis, "worst_case_assumed")
        self.assertGreater(call.cost_usd, 16000 * 20 / 1_000_000)  # max_tokens of output at least
        self.assertEqual(call.cost_usd, call.reserved_usd)

        ledger, _, _ = run([row()], [api_error(anthropic.RateLimitError, 429)])
        self.assertEqual(ledger.calls[0].cost_basis, "not_billed")
        self.assertEqual(ledger.spent_usd, 0.0)

    def test_budget_is_checked_before_every_call(self) -> None:
        # Cap fits nothing: the first call is never sent and no row runs.
        rows = [row("p1"), row("p2")]
        ledger, messages, status = run(rows, [], cap=0.05)
        self.assertEqual(messages.sent, 0)
        self.assertEqual(ledger.stop_reason, "budget_exhausted")
        self.assertNotIn("ai", rows[0])
        self.assertIn("budget_exhausted", rows[0]["ai_not_run"])
        self.assertEqual(rows[1]["ai_not_run"], "budget_exhausted")
        self.assertIn("stopped: budget_exhausted", status)

    def test_cap_reached_mid_page_drops_the_partial_page(self) -> None:
        # The extraction is sent (its worst case fits) but really costs most of the
        # cap, so the explanation's worst case no longer fits and is never sent.
        cap = 0.40
        rows = [row("p1"), row("p2")]
        expensive = response(valid_payload(), output_tokens=15000)  # ~$0.304
        ledger, messages, _ = run(rows, [expensive], cap=cap)
        self.assertEqual(messages.sent, 1)
        self.assertEqual([c.phase for c in ledger.calls], ["extraction", "explanation"])
        self.assertEqual(ledger.calls[-1].outcome, "blocked:budget_exhausted")
        self.assertNotIn("ai", rows[0])
        self.assertIn("partial page dropped", rows[0]["ai_not_run"])
        self.assertEqual(rows[1]["ai_not_run"], "budget_exhausted")
        self.assertLessEqual(ledger.spent_usd, cap)

    def test_spend_never_exceeds_cap_even_if_every_call_costs_worst_case(self) -> None:
        cap = 1.0
        failures = [api_error(anthropic.InternalServerError, 500) for _ in range(20)]
        ledger, _, _ = run([row(f"p{i}") for i in range(10)], failures, cap=cap)
        self.assertLessEqual(ledger.spent_usd, cap)
        self.assertEqual(ledger.stop_reason, "budget_exhausted")

    def test_unknown_configured_model_price_refuses_to_start(self) -> None:
        settings = replace(get_settings(), ai_model="claude-unpriced-1")
        with self.assertRaises(ProviderError) as ctx:
            build_metered_provider(settings, BudgetLedger(cap_usd=5), client=client([])[0])
        self.assertEqual(ctx.exception.code, "unknown_pricing")

    def test_unexpected_substitution_fails_closed(self) -> None:
        # With fallback disabled a different model should never answer; if one
        # does, the call is charged and the run stops before any further call.
        for returned in ("claude-sonnet-5-5", "claude-mystery-9"):
            with self.subTest(returned=returned):
                rows = [row("p1"), row("p2")]
                ledger, messages, status = run(rows, [response(valid_payload(), model=returned)])
                self.assertEqual(messages.sent, 1)
                self.assertEqual(ledger.stop_reason, "model_substitution")
                self.assertTrue(ledger.calls[0].substituted)
                self.assertEqual(ledger.calls[1].outcome, "blocked:model_substitution")
                self.assertNotIn("ai", rows[0])
                self.assertEqual(rows[1]["ai_not_run"], "model_substitution")
                self.assertEqual(ledger.summary()["substitutions"][0]["returned"], returned)
                self.assertIn("stopped: model_substitution", status)
        # Priced substitute: real usage at its price. Unpriced: charged at the
        # worst-case reservation, never $0.
        ledger, _, _ = run([row()], [response(valid_payload(), model="claude-sonnet-5-5")])
        self.assertAlmostEqual(ledger.calls[0].cost_usd, estimate_cost_usd("claude-sonnet-5-5", 1000, 200))
        ledger, _, _ = run([row()], [response(valid_payload(), model="claude-mystery-9")])
        self.assertEqual(ledger.calls[0].cost_basis, "worst_case_assumed")
        self.assertEqual(ledger.calls[0].cost_usd, ledger.calls[0].reserved_usd)
        self.assertGreater(ledger.calls[0].cost_usd, 0.3)

    def test_substituted_page_is_dropped_even_without_a_later_call(self) -> None:
        # The substituted reply is the page's last call (a refusal ends extraction),
        # so no blocked call follows; the page must still not be scored.
        rows = [row("p1"), row("p2")]
        ledger, messages, _ = run(rows, [response(valid_payload(), stop_reason="refusal",
                                                  model="claude-sonnet-5-5")])
        self.assertEqual(messages.sent, 1)
        self.assertNotIn("ai", rows[0])
        self.assertEqual(rows[0]["ai_not_run"], "model_substitution (page dropped)")
        self.assertEqual(rows[1]["ai_not_run"], "model_substitution")

    def test_server_side_fallback_is_removed_from_every_request(self) -> None:
        sent = []

        class Recording(ScriptedMessages):
            async def create(self, **kwargs):
                sent.append(kwargs)
                return await super().create(**kwargs)

        settings = replace(get_settings(), ai_model=OPUS)
        ledger = BudgetLedger(cap_usd=5)
        messages = Recording([response(valid_payload()), response(EXPLANATION)])
        provider = build_metered_provider(settings, ledger,
                                          client=SimpleNamespace(beta=SimpleNamespace(messages=messages)))
        with mock.patch("app.ai.pipeline.get_settings", return_value=settings):
            asyncio.run(run_ai_rows([row()], provider, ledger))
        self.assertEqual(len(sent), 2)
        for kwargs in sent:
            self.assertNotIn("fallbacks", kwargs)
            self.assertFalse(any(str(b).startswith("server-side-fallback") for b in kwargs.get("betas", [])))
            self.assertEqual(kwargs["model"], OPUS)

    def test_production_provider_still_requests_fallback(self) -> None:
        # The eval strips fallback in its own client; app behaviour is unchanged.
        from app.ai.providers import AnthropicProvider

        sent = {}

        class Recording(ScriptedMessages):
            async def create(self, **kwargs):
                sent.update(kwargs)
                return await super().create(**kwargs)

        messages = Recording([response(valid_payload())])
        provider = AnthropicProvider(replace(get_settings(), ai_model=OPUS),
                                     client=SimpleNamespace(beta=SimpleNamespace(messages=messages)))
        asyncio.run(provider.generate_json(system="s", user="u", schema={"type": "object"}, schema_name="t"))
        self.assertEqual(sent["fallbacks"], "default")

    def test_default_client_disables_sdk_retries(self) -> None:
        settings = replace(get_settings(), ai_model=OPUS)
        with mock.patch.dict(os.environ, {"ANTHROPIC_API_KEY": "test-not-a-key"}):
            provider = build_metered_provider(settings, BudgetLedger(cap_usd=1))
        inner = provider._inner._client.beta.messages._inner
        self.assertEqual(inner._client.max_retries, 0)


if __name__ == "__main__":
    unittest.main()
