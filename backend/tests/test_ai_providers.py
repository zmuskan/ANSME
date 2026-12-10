"""Provider adapters: request shape, response handling, error mapping, cost."""

from __future__ import annotations

import asyncio
import json
import os
import unittest
from dataclasses import replace
from types import SimpleNamespace

os.environ.setdefault("DATABASE_URL", "sqlite://")

import anthropic
import httpx
import httpx2

from app.ai.providers import (
    AnthropicProvider,
    OpenAICompatibleProvider,
    ProviderError,
    build_provider,
    estimate_cost_usd,
)
from app.core.config import get_settings

SCHEMA = {"type": "object", "properties": {"a": {"type": "integer"}},
          "required": ["a"], "additionalProperties": False}


def settings(**overrides):
    return replace(get_settings(), **overrides)


class FakeMessages:
    def __init__(self, outcome):
        self.outcome = outcome
        self.kwargs = None

    async def create(self, **kwargs):
        self.kwargs = kwargs
        if isinstance(self.outcome, Exception):
            raise self.outcome
        return self.outcome


def fake_client(outcome):
    messages = FakeMessages(outcome)
    return SimpleNamespace(beta=SimpleNamespace(messages=messages)), messages


def response(text='{"a": 1}', stop_reason="end_turn"):
    return SimpleNamespace(
        model="claude-opus-5-5", stop_reason=stop_reason,
        content=[SimpleNamespace(type="thinking", thinking=""),
                 SimpleNamespace(type="text", text=text)],
        usage=SimpleNamespace(input_tokens=1000, output_tokens=200,
                              cache_read_input_tokens=0, cache_creation_input_tokens=0),
    )


def api_error(cls, status):
    request = httpx2.Request("POST", "https://api.anthropic.com/v1/messages")
    return cls("boom", response=httpx2.Response(status, request=request), body=None)


def call(provider):
    return asyncio.run(provider.generate_json(system="s", user="u", schema=SCHEMA,
                                              schema_name="t"))


class AnthropicProviderTests(unittest.TestCase):
    def test_request_uses_structured_output_adaptive_thinking_effort_and_fallbacks(self) -> None:
        client, messages = fake_client(response())
        provider = AnthropicProvider(settings(ai_model="claude-opus-5-5", ai_effort="medium"),
                                     client=client)
        result = call(provider)
        kwargs = messages.kwargs
        self.assertEqual(kwargs["model"], "claude-opus-5-5")
        self.assertEqual(kwargs["thinking"], {"type": "adaptive"})
        self.assertEqual(kwargs["output_config"]["effort"], "medium")
        self.assertEqual(kwargs["output_config"]["format"],
                         {"type": "json_schema", "schema": SCHEMA})
        self.assertEqual(kwargs["fallbacks"], "default")
        self.assertIn("server-side-fallback-2026-07-01", kwargs["betas"])
        self.assertNotIn("temperature", kwargs)
        self.assertEqual(result.data, {"a": 1})
        # 1000 * $4/M + 200 * $20/M
        self.assertAlmostEqual(result.cost_usd, 0.008)

    def test_refusal_and_truncation_are_errors_not_data(self) -> None:
        for stop, code in (("refusal", "refusal"), ("max_tokens", "truncated")):
            client, _ = fake_client(response(stop_reason=stop))
            with self.subTest(stop=stop), self.assertRaises(ProviderError) as ctx:
                call(AnthropicProvider(settings(), client=client))
            self.assertEqual(ctx.exception.code, code)

    def test_invalid_json_is_an_error(self) -> None:
        client, _ = fake_client(response(text="not json"))
        with self.assertRaises(ProviderError) as ctx:
            call(AnthropicProvider(settings(), client=client))
        self.assertEqual(ctx.exception.code, "invalid_json")

    def test_sdk_errors_are_mapped(self) -> None:
        cases = [
            (api_error(anthropic.RateLimitError, 429), "rate_limited", True),
            (api_error(anthropic.AuthenticationError, 401), "auth", False),
            (api_error(anthropic.BadRequestError, 400), "bad_request", False),
            (api_error(anthropic.InternalServerError, 500), "api_error", True),
        ]
        for error, code, retryable in cases:
            client, _ = fake_client(error)
            with self.subTest(code=code), self.assertRaises(ProviderError) as ctx:
                call(AnthropicProvider(settings(), client=client))
            self.assertEqual((ctx.exception.code, ctx.exception.retryable), (code, retryable))


class OpenAICompatibleProviderTests(unittest.TestCase):
    def make(self, handler):
        transport = httpx.MockTransport(handler)
        return OpenAICompatibleProvider(
            settings(openai_compat_base_url="http://127.0.0.1:8001/v1",
                     openai_compat_model="local-model", openai_compat_api_key="k"),
            transport=transport)

    def test_request_shape_and_parsing(self) -> None:
        seen = {}

        def handler(request: httpx.Request) -> httpx.Response:
            seen["url"] = str(request.url)
            seen["auth"] = request.headers.get("authorization")
            seen["body"] = json.loads(request.content)
            return httpx.Response(200, json={
                "model": "local-model",
                "choices": [{"message": {"content": '{"a": 2}'}, "finish_reason": "stop"}],
                "usage": {"prompt_tokens": 10, "completion_tokens": 5}})

        result = call(self.make(handler))
        self.assertEqual(seen["url"], "http://127.0.0.1:8001/v1/chat/completions")
        self.assertEqual(seen["auth"], "Bearer k")
        rf = seen["body"]["response_format"]
        self.assertEqual(rf["type"], "json_schema")
        self.assertTrue(rf["json_schema"]["strict"])
        self.assertEqual(result.data, {"a": 2})
        self.assertIsNone(result.cost_usd)  # no list price for local models

    def test_errors(self) -> None:
        truncated = lambda r: httpx.Response(200, json={  # noqa: E731
            "choices": [{"message": {"content": "{"}, "finish_reason": "length"}]})
        for handler, code in (
            (lambda r: httpx.Response(503), "api_error"),
            (truncated, "truncated"),
            (lambda r: httpx.Response(200, json={"choices": []}), "invalid_json"),
            (lambda r: httpx.Response(302, headers={"location": "http://evil"}), "api_error"),
        ):
            with self.subTest(code=code), self.assertRaises(ProviderError) as ctx:
                call(self.make(handler))
            self.assertEqual(ctx.exception.code, code)

    def test_requires_configuration(self) -> None:
        with self.assertRaises(ProviderError):
            OpenAICompatibleProvider(settings(openai_compat_base_url="", openai_compat_model=""))


class FactoryAndCostTests(unittest.TestCase):
    def test_ai_is_off_by_default(self) -> None:
        self.assertIsNone(build_provider(settings(ai_provider="none")))
        with self.assertRaises(ProviderError):
            build_provider(settings(ai_provider="mystery"))

    def test_cost_estimates(self) -> None:
        self.assertAlmostEqual(estimate_cost_usd("claude-opus-5-5", 1_000_000, 0), 4.0)
        self.assertAlmostEqual(estimate_cost_usd("claude-sonnet-5-5", 0, 1_000_000), 10.0)
        self.assertIsNone(estimate_cost_usd("unknown-model", 1, 1))


if __name__ == "__main__":
    unittest.main()
