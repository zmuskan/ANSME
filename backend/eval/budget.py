"""
Spend metering for the billed AI evaluation run (evaluation harness only).

The production provider (``app.ai.providers.AnthropicProvider``) turns a
refused, truncated or malformed response into ``ProviderError`` and drops its
usage, and the SDK retries some failures internally. To account for every
billed attempt the evaluation does not trust either: it gives the provider a
**metered client** that

* is built with ``max_retries=0``, so every HTTP attempt passes through it;
* **before each call** reserves the call's worst-case cost (UTF-8 bytes of the
  request as an upper bound on input tokens, plus ``max_tokens`` of output at
  the requested model's price) and refuses the call with
  ``ProviderError(code="budget_exhausted")`` if spent + reserved would exceed
  the cap;
* **after each call** records the response's real usage and model *before* the
  provider inspects the stop reason, so refusals, truncations and invalid JSON
  are all charged;
* charges a call that fails without a usable response (timeout, connection
  drop, 5xx, cancellation) at its worst-case reservation, because it may have
  been billed; 4xx rejections (400/401/403/404/413/429) are charged $0, since
  the API does not bill requests it rejects;
* **disables server-side model fallback** (drops ``fallbacks`` and the
  fallback beta from every request). A fallback model is chosen by the server
  after the call starts, so its price cannot be checked beforehand; with the
  fallback off, the only model a call can bill is the requested one, whose
  price is checked before the call. Evaluation therefore measures refusals as
  refusals, where production would retry them on the fallback model;
* refuses every call (``unknown_pricing``) when the requested model has no
  entry in ``MODEL_PRICES``;
* records every response's model. A response from any other model should be
  impossible with fallback off, so it fails closed: the call is charged (at its
  worst-case reservation if that model is unpriced) and the run stops
  (``model_substitution``).

Extraction, repair and explanation calls share one ledger, so one cap covers
them all.
"""

from __future__ import annotations

import json
import time
from dataclasses import asdict, dataclass, field
from typing import Any

from app.ai.providers import MODEL_PRICES, AnthropicProvider, LLMResult, ProviderError, estimate_cost_usd

#: HTTP statuses the API rejects without billing.
UNBILLED_STATUSES = {400, 401, 403, 404, 413, 429}


@dataclass
class CallRecord:
    page: str | None
    phase: str  # extraction | repair | explanation | explanation_retry | other
    requested_model: str
    returned_model: str | None
    outcome: str  # ok | refusal | truncated | blocked:<reason> | error:<type>
    cost_usd: float | None  # None = unknown (unpriced model)
    cost_basis: str  # usage | worst_case_assumed | not_billed | not_sent
    reserved_usd: float
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_tokens: int = 0
    cache_write_tokens: int = 0
    stop_reason: str | None = None
    latency_ms: int = 0

    @property
    def substituted(self) -> bool:
        return self.returned_model is not None and self.returned_model != self.requested_model


@dataclass
class BudgetLedger:
    cap_usd: float
    calls: list[CallRecord] = field(default_factory=list)
    stop_reason: str | None = None
    reserved_usd: float = 0.0
    page: str | None = None
    phase: str = "other"
    mode: str = "anthropic"  # anthropic (metered, billed) | local (no spend)
    #: ProviderError codes raised to the workflows, as (page, phase, code).
    errors: list[tuple[str | None, str, str]] = field(default_factory=list)

    @property
    def spent_usd(self) -> float:
        return round(sum(c.cost_usd or 0.0 for c in self.calls), 6)

    @property
    def stopped(self) -> bool:
        return self.stop_reason is not None

    @property
    def cost_complete(self) -> bool:
        """False when some call's cost is unknown: spent_usd is then a lower bound."""
        return all(c.cost_usd is not None for c in self.calls)

    def worst_case_usd(self, model: str, request: dict[str, Any]) -> float | None:
        if model not in MODEL_PRICES:
            return None
        payload = {k: request.get(k) for k in ("system", "messages", "output_config")}
        input_upper = len(json.dumps(payload, ensure_ascii=False).encode("utf-8"))
        return estimate_cost_usd(model, input_upper, int(request.get("max_tokens") or 0))

    def _blocked(self, model: str, reason: str, reserved: float = 0.0) -> ProviderError:
        self.calls.append(CallRecord(self.page, self.phase, model, None, f"blocked:{reason}",
                                     0.0, "not_sent", reserved))
        return ProviderError(f"Evaluation stopped: {reason}.", code=reason)

    def reserve(self, model: str, request: dict[str, Any]) -> float:
        if self.stopped:
            raise self._blocked(model, self.stop_reason or "stopped")
        worst = self.worst_case_usd(model, request)
        if worst is None:
            self.stop_reason = "unknown_pricing"
            raise self._blocked(model, "unknown_pricing")
        if self.spent_usd + self.reserved_usd + worst > self.cap_usd:
            self.stop_reason = "budget_exhausted"
            raise self._blocked(model, "budget_exhausted", worst)
        self.reserved_usd += worst
        return worst

    def settle_response(self, model: str, reserved: float, response: Any, latency_ms: int) -> None:
        self.reserved_usd -= reserved
        usage = getattr(response, "usage", None)
        returned = getattr(response, "model", None) or None
        tokens = dict(
            input_tokens=getattr(usage, "input_tokens", 0) or 0,
            output_tokens=getattr(usage, "output_tokens", 0) or 0,
            cache_read_tokens=getattr(usage, "cache_read_input_tokens", 0) or 0,
            cache_write_tokens=getattr(usage, "cache_creation_input_tokens", 0) or 0,
        )
        priced_model = returned or model
        cost = estimate_cost_usd(priced_model, tokens["input_tokens"], tokens["output_tokens"],
                                 tokens["cache_read_tokens"], tokens["cache_write_tokens"])
        basis = "usage"
        if cost is None:  # only reachable through an unexpected substitution
            cost, basis = reserved, "worst_case_assumed"
        stop = getattr(response, "stop_reason", None)
        outcome = {"refusal": "refusal", "max_tokens": "truncated"}.get(stop, "ok")
        self.calls.append(CallRecord(self.page, self.phase, model, returned, outcome, cost,
                                     basis, reserved, stop_reason=stop, latency_ms=latency_ms, **tokens))
        if returned is not None and returned != model:
            self.stop_reason = "model_substitution"

    def settle_failure(self, model: str, reserved: float, error: BaseException, latency_ms: int) -> None:
        self.reserved_usd -= reserved
        status = getattr(error, "status_code", None)
        if status in UNBILLED_STATUSES:
            cost, basis = 0.0, "not_billed"
        else:  # timeout, connection drop, 5xx, cancellation: may have been billed
            cost, basis = reserved, "worst_case_assumed"
        self.calls.append(CallRecord(self.page, self.phase, model, None,
                                     f"error:{type(error).__name__}" + (f":{status}" if status else ""),
                                     cost, basis, reserved, latency_ms=latency_ms))

    def summary(self) -> dict[str, Any]:
        by_phase: dict[str, dict[str, Any]] = {}
        for c in self.calls:
            p = by_phase.setdefault(c.phase, {"calls": 0, "cost_usd": 0.0})
            p["calls"] += 1
            p["cost_usd"] = round(p["cost_usd"] + (c.cost_usd or 0.0), 6)
        return {
            "mode": self.mode,
            "cap_usd": self.cap_usd,
            "spent_usd": self.spent_usd,
            "cost_complete": self.cost_complete,
            "assumed_worst_case_usd": round(sum(c.cost_usd or 0.0 for c in self.calls
                                                if c.cost_basis == "worst_case_assumed"), 6),
            "stop_reason": self.stop_reason,
            "calls": len([c for c in self.calls if c.cost_basis != "not_sent"]),
            "blocked_calls": len([c for c in self.calls if c.cost_basis == "not_sent"]),
            "by_phase": by_phase,
            "models_returned": sorted({c.returned_model for c in self.calls if c.returned_model}),
            "substitutions": [{"page": c.page, "phase": c.phase, "requested": c.requested_model,
                               "returned": c.returned_model} for c in self.calls if c.substituted],
        }

    def records(self) -> list[dict[str, Any]]:
        return [asdict(c) | {"substituted": c.substituted} for c in self.calls]


FALLBACK_BETA_PREFIX = "server-side-fallback"


def without_fallback(kwargs: dict[str, Any]) -> dict[str, Any]:
    """The request with server-side model fallback removed."""
    kwargs = dict(kwargs)
    kwargs.pop("fallbacks", None)
    betas = [b for b in kwargs.pop("betas", None) or [] if not str(b).startswith(FALLBACK_BETA_PREFIX)]
    if betas:
        kwargs["betas"] = betas
    return kwargs


class _MeteredMessages:
    def __init__(self, inner: Any, ledger: BudgetLedger) -> None:
        self._inner, self._ledger = inner, ledger

    async def create(self, **kwargs: Any) -> Any:
        kwargs = without_fallback(kwargs)
        model = kwargs.get("model", "")
        reserved = self._ledger.reserve(model, kwargs)
        started = time.perf_counter()
        try:
            response = await self._inner.create(**kwargs)
        except BaseException as error:  # includes cancellation by a workflow timeout
            self._ledger.settle_failure(model, reserved, error,
                                        int((time.perf_counter() - started) * 1000))
            raise
        self._ledger.settle_response(model, reserved, response,
                                     int((time.perf_counter() - started) * 1000))
        return response


class MeteredClient:
    """Stands in for ``AsyncAnthropic``: only ``beta.messages.create`` is used."""

    def __init__(self, inner: Any, ledger: BudgetLedger) -> None:
        self.beta = type("Beta", (), {})()
        self.beta.messages = _MeteredMessages(inner.beta.messages, ledger)


class PhaseTaggingProvider:
    """Wraps a provider to label each call extraction/repair/explanation."""

    def __init__(self, inner: Any, ledger: BudgetLedger) -> None:
        self._inner, self._ledger = inner, ledger
        self.name, self.model = inner.name, inner.model
        self._seen: dict[tuple[str | None, str], int] = {}

    async def generate_json(self, *, system: str, user: str, schema: dict[str, Any],
                            schema_name: str) -> LLMResult:
        key = (self._ledger.page, schema_name)
        n = self._seen.get(key, 0)
        self._seen[key] = n + 1
        if schema_name == "product_evidence":
            self._ledger.phase = "extraction" if n == 0 else "repair"
        elif schema_name == "explanation":
            self._ledger.phase = "explanation" if n == 0 else "explanation_retry"
        else:
            self._ledger.phase = "other"
        try:
            return await self._inner.generate_json(system=system, user=user, schema=schema,
                                                   schema_name=schema_name)
        except ProviderError as error:
            self._ledger.errors.append((self._ledger.page, self._ledger.phase, error.code))
            raise


def build_metered_provider(settings: Any, ledger: BudgetLedger, client: Any | None = None) -> PhaseTaggingProvider:
    """Anthropic provider whose every attempt is metered against ``ledger``.

    Refuses to build when the configured model has no price (cost could not be
    capped). ``client`` is for tests; by default a real ``AsyncAnthropic`` with
    SDK retries disabled.
    """
    if settings.ai_model not in MODEL_PRICES:
        raise ProviderError(f"No price for model {settings.ai_model!r}; refusing a billed run.",
                            code="unknown_pricing")
    if client is None:
        import anthropic

        client = anthropic.AsyncAnthropic(timeout=settings.ai_timeout_seconds, max_retries=0)
    provider = AnthropicProvider(settings, client=MeteredClient(client, ledger))
    return PhaseTaggingProvider(provider, ledger)


# --------------------------------------------------------------------------- local inference
LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "::1"}


class _LocalMeter:
    """Records every call to a local OpenAI-compatible server (no spend: $0)."""

    def __init__(self, inner: Any, ledger: BudgetLedger) -> None:
        self._inner, self._ledger = inner, ledger
        self.name, self.model = inner.name, inner.model

    async def generate_json(self, *, system: str, user: str, schema: dict[str, Any],
                            schema_name: str) -> LLMResult:
        ledger = self._ledger
        if ledger.stopped:
            raise ledger._blocked(self.model, ledger.stop_reason or "stopped")
        started = time.perf_counter()
        try:
            result = await self._inner.generate_json(system=system, user=user, schema=schema,
                                                     schema_name=schema_name)
        except ProviderError as error:
            ledger.calls.append(CallRecord(ledger.page, ledger.phase, self.model, None,
                                           f"error:{error.code}", 0.0, "local", 0.0,
                                           latency_ms=int((time.perf_counter() - started) * 1000)))
            raise
        ledger.calls.append(CallRecord(
            ledger.page, ledger.phase, self.model, result.model, "ok", 0.0, "local", 0.0,
            input_tokens=result.input_tokens, output_tokens=result.output_tokens,
            stop_reason=result.stop_reason, latency_ms=int((time.perf_counter() - started) * 1000)))
        if result.model and result.model != self.model:
            ledger.stop_reason = "model_substitution"
        return result


def build_local_provider(settings: Any, ledger: BudgetLedger, transport: Any | None = None) -> PhaseTaggingProvider:
    """OpenAI-compatible provider for a model served on this machine.

    Refuses any non-loopback base URL: a remote endpoint may bill, and its
    calls could not be metered against the cap.
    """
    from urllib.parse import urlsplit

    from app.ai.providers import OpenAICompatibleProvider

    host = (urlsplit(settings.openai_compat_base_url or "").hostname or "").lower()
    if host not in LOOPBACK_HOSTS:
        raise ProviderError("Local evaluation needs OPENAI_COMPAT_BASE_URL on 127.0.0.1/localhost; "
                            "remote endpoints cannot be metered.", code="not_local")
    ledger.mode = "local"
    inner = OpenAICompatibleProvider(settings, transport=transport)
    return PhaseTaggingProvider(_LocalMeter(inner, ledger), ledger)


def build_eval_provider(settings: Any, ledger: BudgetLedger) -> PhaseTaggingProvider:
    """Metered Anthropic provider, or a local OpenAI-compatible one; anything else is refused."""
    if settings.ai_provider == "anthropic":
        return build_metered_provider(settings, ledger)
    if settings.ai_provider == "openai_compatible":
        return build_local_provider(settings, ledger)
    raise ProviderError("--ai needs AI_PROVIDER=anthropic (metered) or openai_compatible on localhost.",
                        code="config")
