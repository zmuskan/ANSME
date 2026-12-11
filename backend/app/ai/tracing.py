"""
Tracing for AI workflows.

``get_tracer()`` returns a Langfuse-backed tracer when ``LANGFUSE_PUBLIC_KEY``
and ``LANGFUSE_SECRET_KEY`` are set, otherwise a no-op tracer. Traces carry
metadata only: content hashes and sizes, model, token usage, cost, latency and
validation counts. Page text, prompts and model outputs are never sent, so a
trace backend never receives third-party content or user requirements.
"""

from __future__ import annotations

import contextlib
import logging
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Any, Iterator, Protocol

from app.core.config import get_settings

logger = logging.getLogger(__name__)

__all__ = ["NoopTracer", "RecordingTracer", "Span", "Tracer", "get_tracer"]


class Span(Protocol):
    def update(self, **fields: Any) -> None: ...


class Tracer(Protocol):
    def span(self, name: str, *, kind: str = "span",
             metadata: dict[str, Any] | None = None) -> contextlib.AbstractContextManager[Span]: ...

    def flush(self) -> None: ...


class _NoopSpan:
    def update(self, **fields: Any) -> None:
        return None


class NoopTracer:
    @contextlib.contextmanager
    def span(self, name: str, *, kind: str = "span",
             metadata: dict[str, Any] | None = None) -> Iterator[Span]:
        yield _NoopSpan()

    def flush(self) -> None:
        return None


@dataclass
class _RecordedSpan:
    name: str
    kind: str
    metadata: dict[str, Any]
    updates: dict[str, Any] = field(default_factory=dict)

    def update(self, **fields: Any) -> None:
        self.updates.update(fields)


class RecordingTracer:
    """In-memory tracer for tests."""

    def __init__(self) -> None:
        self.spans: list[_RecordedSpan] = []

    @contextlib.contextmanager
    def span(self, name: str, *, kind: str = "span",
             metadata: dict[str, Any] | None = None) -> Iterator[Span]:
        recorded = _RecordedSpan(name, kind, dict(metadata or {}))
        self.spans.append(recorded)
        yield recorded

    def flush(self) -> None:
        return None


class _LangfuseSpan:
    def __init__(self, observation: Any) -> None:
        self._observation = observation

    def update(self, **fields: Any) -> None:
        usage = fields.pop("usage_details", None)
        cost = fields.pop("cost_details", None)
        level = fields.pop("level", None)
        kwargs: dict[str, Any] = {"metadata": fields} if fields else {}
        if usage:
            kwargs["usage_details"] = usage
        if cost:
            kwargs["cost_details"] = cost
        if level:
            kwargs["level"] = level
        try:
            self._observation.update(**kwargs)
        except Exception:  # tracing must never break the workflow
            logger.debug("Langfuse span update failed", exc_info=True)


_LANGFUSE_KINDS = {"span", "generation", "chain", "tool", "evaluator", "guardrail", "agent"}


class LangfuseTracer:
    def __init__(self, client: Any) -> None:
        self._client = client

    @contextlib.contextmanager
    def span(self, name: str, *, kind: str = "span",
             metadata: dict[str, Any] | None = None) -> Iterator[Span]:
        as_type = kind if kind in _LANGFUSE_KINDS else "span"
        try:
            manager = self._client.start_as_current_observation(
                name=name, as_type=as_type, metadata=metadata or {}
            )
        except Exception:
            logger.debug("Langfuse span start failed", exc_info=True)
            yield _NoopSpan()
            return
        with manager as observation:
            yield _LangfuseSpan(observation)

    def flush(self) -> None:
        try:
            self._client.flush()
        except Exception:
            logger.debug("Langfuse flush failed", exc_info=True)


@lru_cache(maxsize=1)
def get_tracer() -> Tracer:
    settings = get_settings()
    if not (settings.langfuse_public_key and settings.langfuse_secret_key):
        return NoopTracer()
    try:
        from langfuse import Langfuse

        kwargs: dict[str, Any] = {
            "public_key": settings.langfuse_public_key,
            "secret_key": settings.langfuse_secret_key,
            "environment": settings.environment,
        }
        if settings.langfuse_host:
            kwargs["base_url"] = settings.langfuse_host
        return LangfuseTracer(Langfuse(**kwargs))
    except Exception:
        logger.warning("Langfuse is configured but could not be initialised; tracing is off.")
        return NoopTracer()
