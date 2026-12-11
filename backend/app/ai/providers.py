"""
LLM provider abstraction.

The rest of ANSME depends only on ``LLMProvider.generate_json``: a system
prompt, a user prompt and a JSON schema in, parsed JSON plus usage out.
Providers never see application state, have no tools, and cannot act; they
only return text that is then validated.

Implementations:

* ``AnthropicProvider`` – Claude via the official ``anthropic`` SDK with
  structured outputs (``output_config.format``), adaptive thinking with an
  explicit effort level, and server-side refusal fallbacks.
* ``OpenAICompatibleProvider`` – any ``/v1/chat/completions`` server that
  supports ``response_format: json_schema`` (e.g. vLLM, llama.cpp server).
  Intended for local inference; not evaluated yet.
* ``ScriptedProvider`` – returns pre-recorded responses (tests, dry runs).
"""

from __future__ import annotations

import json
import logging
import time
from dataclasses import dataclass, field
from typing import Any, Protocol

from app.core.config import Settings, get_settings

logger = logging.getLogger(__name__)

__all__ = [
    "AnthropicProvider",
    "LLMProvider",
    "LLMResult",
    "OpenAICompatibleProvider",
    "ProviderError",
    "ScriptedProvider",
    "build_provider",
    "estimate_cost_usd",
]

#: USD per million tokens (input, output, cache read). Anthropic first-party
#: list prices; update when prices change. Cache writes bill at 1.25x input.
MODEL_PRICES: dict[str, tuple[float, float, float]] = {
    "claude-opus-5-5": (4.00, 20.00, 0.20),
    "claude-sonnet-5-5": (2.00, 10.00, 0.10),
    "claude-haiku-5-5": (0.10, 0.50, 0.01),
}


class ProviderError(Exception):
    """A provider call failed. ``retryable`` is advisory; callers decide."""

    def __init__(self, message: str, *, code: str, retryable: bool = False) -> None:
        super().__init__(message)
        self.code = code
        self.retryable = retryable


@dataclass
class LLMResult:
    data: dict[str, Any]
    model: str
    provider: str
    latency_ms: int
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_tokens: int = 0
    cache_write_tokens: int = 0
    stop_reason: str | None = None
    request_id: str | None = None

    @property
    def cost_usd(self) -> float | None:
        return estimate_cost_usd(
            self.model, self.input_tokens, self.output_tokens,
            self.cache_read_tokens, self.cache_write_tokens,
        )


def estimate_cost_usd(model: str, input_tokens: int, output_tokens: int,
                      cache_read: int = 0, cache_write: int = 0) -> float | None:
    prices = MODEL_PRICES.get(model)
    if prices is None:
        return None
    price_in, price_out, price_cache = prices
    return round(
        (input_tokens * price_in + output_tokens * price_out
         + cache_read * price_cache + cache_write * price_in * 1.25) / 1_000_000,
        6,
    )


class LLMProvider(Protocol):
    name: str
    model: str

    async def generate_json(
        self, *, system: str, user: str, schema: dict[str, Any], schema_name: str
    ) -> LLMResult: ...


def _parse_json(text: str, provider: str) -> dict[str, Any]:
    try:
        data = json.loads(text)
    except (TypeError, json.JSONDecodeError) as error:
        raise ProviderError(f"{provider} returned invalid JSON.", code="invalid_json") from error
    if not isinstance(data, dict):
        raise ProviderError(f"{provider} returned JSON that is not an object.", code="invalid_json")
    return data


# --------------------------------------------------------------------------- #
# Anthropic
# --------------------------------------------------------------------------- #


class AnthropicProvider:
    name = "anthropic"

    def __init__(self, settings: Settings, client: Any | None = None) -> None:
        import anthropic  # imported lazily so the dependency is optional at runtime

        self._anthropic = anthropic
        self.model = settings.ai_model
        self._effort = settings.ai_effort
        self._max_tokens = settings.ai_max_output_tokens
        # Credentials resolve from ANTHROPIC_API_KEY or an `ant auth login`
        # profile; nothing is hard-coded or logged.
        self._client = client or anthropic.AsyncAnthropic(
            timeout=settings.ai_timeout_seconds, max_retries=2
        )

    async def generate_json(
        self, *, system: str, user: str, schema: dict[str, Any], schema_name: str
    ) -> LLMResult:
        anthropic = self._anthropic
        started = time.perf_counter()
        try:
            response = await self._client.beta.messages.create(
                model=self.model,
                max_tokens=self._max_tokens,
                system=system,
                messages=[{"role": "user", "content": user}],
                thinking={"type": "adaptive"},
                output_config={
                    "effort": self._effort,
                    "format": {"type": "json_schema", "schema": schema},
                },
                # On a policy decline the API re-runs the request on the
                # model's default fallback inside the same call.
                betas=["server-side-fallback-2026-07-01"],
                fallbacks="default",
            )
        except anthropic.RateLimitError as error:
            raise ProviderError("Model rate limit reached.", code="rate_limited",
                                retryable=True) from error
        except anthropic.APITimeoutError as error:
            raise ProviderError("Model request timed out.", code="timeout",
                                retryable=True) from error
        except anthropic.APIConnectionError as error:
            raise ProviderError("Could not reach the model API.", code="connection",
                                retryable=True) from error
        except anthropic.AuthenticationError as error:
            raise ProviderError("Model API credentials were rejected.",
                                code="auth") from error
        except anthropic.BadRequestError as error:
            raise ProviderError("The model API rejected the request.",
                                code="bad_request") from error
        except anthropic.APIStatusError as error:
            raise ProviderError(f"Model API error ({error.status_code}).", code="api_error",
                                retryable=error.status_code >= 500) from error

        latency_ms = int((time.perf_counter() - started) * 1000)
        usage = response.usage
        base = dict(
            model=response.model or self.model,
            provider=self.name,
            latency_ms=latency_ms,
            input_tokens=usage.input_tokens or 0,
            output_tokens=usage.output_tokens or 0,
            cache_read_tokens=usage.cache_read_input_tokens or 0,
            cache_write_tokens=usage.cache_creation_input_tokens or 0,
            stop_reason=response.stop_reason,
            request_id=getattr(response, "_request_id", None),
        )
        if response.stop_reason == "refusal":
            raise ProviderError("The model declined this request.", code="refusal")
        if response.stop_reason == "max_tokens":
            raise ProviderError("The model output was truncated.", code="truncated",
                                retryable=False)
        text = next((b.text for b in response.content if b.type == "text"), None)
        return LLMResult(data=_parse_json(text, self.name), **base)


# --------------------------------------------------------------------------- #
# OpenAI-compatible (local inference)
# --------------------------------------------------------------------------- #


class OpenAICompatibleProvider:
    """
    Minimal client for OpenAI-compatible chat-completions servers.

    The base URL is operator configuration (never user input). Cost is
    reported as unknown because local inference has no list price.
    """

    name = "openai_compatible"

    def __init__(self, settings: Settings, transport: Any | None = None) -> None:
        import httpx

        if not settings.openai_compat_base_url or not settings.openai_compat_model:
            raise ProviderError(
                "OPENAI_COMPAT_BASE_URL and OPENAI_COMPAT_MODEL must be set.", code="config"
            )
        self.model = settings.openai_compat_model
        headers = {"Content-Type": "application/json"}
        if settings.openai_compat_api_key:
            headers["Authorization"] = f"Bearer {settings.openai_compat_api_key}"
        self._client = httpx.AsyncClient(
            base_url=settings.openai_compat_base_url,
            headers=headers,
            timeout=settings.ai_timeout_seconds,
            transport=transport,
            trust_env=False,
            follow_redirects=False,
        )
        self._max_tokens = settings.ai_max_output_tokens

    async def generate_json(
        self, *, system: str, user: str, schema: dict[str, Any], schema_name: str
    ) -> LLMResult:
        import httpx

        started = time.perf_counter()
        payload = {
            "model": self.model,
            "max_tokens": self._max_tokens,
            "messages": [{"role": "system", "content": system},
                         {"role": "user", "content": user}],
            "response_format": {
                "type": "json_schema",
                "json_schema": {"name": schema_name, "schema": schema, "strict": True},
            },
        }
        try:
            response = await self._client.post("/chat/completions", json=payload)
        except httpx.TimeoutException as error:
            raise ProviderError("Model request timed out.", code="timeout",
                                retryable=True) from error
        except httpx.HTTPError as error:
            raise ProviderError("Could not reach the model server.", code="connection",
                                retryable=True) from error
        if response.status_code != 200:
            raise ProviderError(f"Model server error ({response.status_code}).",
                                code="api_error", retryable=response.status_code >= 500)
        try:
            body = response.json()
            choice = body["choices"][0]
            text = choice["message"]["content"]
        except (ValueError, KeyError, IndexError, TypeError) as error:
            raise ProviderError("Unexpected model server response.", code="invalid_json") from error
        if choice.get("finish_reason") == "length":
            raise ProviderError("The model output was truncated.", code="truncated")
        usage = body.get("usage") or {}
        return LLMResult(
            data=_parse_json(text, self.name),
            model=body.get("model") or self.model,
            provider=self.name,
            latency_ms=int((time.perf_counter() - started) * 1000),
            input_tokens=int(usage.get("prompt_tokens") or 0),
            output_tokens=int(usage.get("completion_tokens") or 0),
            stop_reason=choice.get("finish_reason"),
        )


# --------------------------------------------------------------------------- #
# Scripted (tests and offline dry runs)
# --------------------------------------------------------------------------- #


@dataclass
class ScriptedProvider:
    """Returns queued responses in order. An ``Exception`` item is raised."""

    responses: list[Any]
    name: str = "scripted"
    model: str = "scripted-model"
    calls: list[dict[str, Any]] = field(default_factory=list)

    async def generate_json(
        self, *, system: str, user: str, schema: dict[str, Any], schema_name: str
    ) -> LLMResult:
        self.calls.append({"system": system, "user": user, "schema_name": schema_name})
        if not self.responses:
            raise ProviderError("No scripted response left.", code="exhausted")
        item = self.responses.pop(0)
        if isinstance(item, Exception):
            raise item
        return LLMResult(data=item, model=self.model, provider=self.name, latency_ms=1,
                         input_tokens=100, output_tokens=50)


def build_provider(settings: Settings | None = None) -> LLMProvider | None:
    """Provider configured by ``AI_PROVIDER``, or ``None`` when AI is off."""
    settings = settings or get_settings()
    if settings.ai_provider in ("", "none", "off"):
        return None
    if settings.ai_provider == "anthropic":
        return AnthropicProvider(settings)
    if settings.ai_provider == "openai_compatible":
        return OpenAICompatibleProvider(settings)
    raise ProviderError(f"Unknown AI_PROVIDER {settings.ai_provider!r}.", code="config")
