"""
MCP server exposing ANSME's analysis and comparison capabilities.

Run locally over stdio (the only transport offered)::

    python -m app.mcp_server

Tools:

* ``analyze_product_url`` – the same pipeline as ``POST /analyze`` for one URL
  (SSRF-safe fetching, deterministic verdict, optional AI evidence when
  ``AI_PROVIDER`` is set). Nothing is written to the database.
* ``compare_products`` – the deterministic multi-factor comparison engine.

Security model: stdio runs with the trust of the local user who started it,
so there is no authentication layer. Network transports are deliberately not
offered because they would need authentication (and per-user rate limits)
that this server does not implement. Inputs are validated with the same
schemas and limits as the HTTP API, and a process-wide rate limit applies.
"""

from __future__ import annotations

import asyncio
from typing import Any

from fastapi import HTTPException
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import ValidationError

from app.api.analyze import _process_url
from app.core.config import get_settings
from app.core.rate_limit import SlidingWindowLimiter
from app.schemas.analyze import AnalyzeRequest, CompareRequest
from app.services.comparison_engine import compare_products as _compare

__all__ = ["server"]

server = MCPServer(
    name="ansme",
    instructions=(
        "ANSME analyses retailer product pages. Verdicts and comparison winners come from "
        "deterministic engines; AI evidence, when present, is quote-validated. Review "
        "sentiment is never assessed because review text is not collected."
    ),
)

_analyze_limiter = SlidingWindowLimiter("mcp_analyze", limit=10, window_seconds=60)
_compare_limiter = SlidingWindowLimiter("mcp_compare", limit=60, window_seconds=60)
_KEY = "mcp-stdio"


def _limit(limiter: SlidingWindowLimiter) -> None:
    try:
        limiter.hit(_KEY)
    except HTTPException as error:
        raise ToolError("Rate limit exceeded; try again shortly.") from error


def _validation_message(error: ValidationError) -> str:
    first = error.errors()[0]
    return f"Invalid input at {'.'.join(str(p) for p in first['loc'])}: {first['msg']}"


@server.tool(
    name="analyze_product_url",
    description=(
        "Analyse one public product page URL. Returns extracted product data, the "
        "deterministic verdict (WORTH IT / CONSIDER / SKIP), score breakdown, requirement "
        "match and, if AI is enabled, quote-validated evidence. Optional: free-text "
        "requirements, a budget and its ISO currency."
    ),
)
async def analyze_product_url(
    url: str,
    requirements: str | None = None,
    budget: float | None = None,
    budget_currency: str | None = None,
) -> dict[str, Any]:
    payload: dict[str, Any] = {"urls": [url], "requirements": requirements, "budget": budget}
    if budget_currency is not None:
        payload["budget_currency"] = budget_currency
    try:
        request = AnalyzeRequest.model_validate(payload)
    except ValidationError as error:
        raise ToolError(_validation_message(error)) from error
    _limit(_analyze_limiter)
    semaphore = asyncio.Semaphore(get_settings().scrape_per_request_concurrency)
    return await _process_url(
        request.urls[0].strip(), request.budget, semaphore, request.requirements,
        request.budget_currency, "budget_currency" in request.model_fields_set,
    )


@server.tool(
    name="compare_products",
    description=(
        "Compare two already-analysed products (objects as returned by "
        "analyze_product_url) with ANSME's deterministic multi-factor model. Optional "
        "context: {budget, budget_currency}. Returns the winner, the rule that decided it, "
        "per-dimension scores, confidence and warnings."
    ),
)
def compare_products(
    product_a: dict[str, Any],
    product_b: dict[str, Any],
    context: dict[str, Any] | None = None,
) -> dict[str, Any]:
    try:
        request = CompareRequest.model_validate(
            {"product_a": product_a, "product_b": product_b, "context": context})
    except ValidationError as error:
        raise ToolError(_validation_message(error)) from error
    _limit(_compare_limiter)
    ctx = request.context.model_dump(exclude_none=True) if request.context else None
    return _compare(request.product_a.model_dump(exclude_none=True),
                    request.product_b.model_dump(exclude_none=True), ctx)


def main() -> None:
    server.run("stdio")


if __name__ == "__main__":
    main()
