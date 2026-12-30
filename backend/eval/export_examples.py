"""
Writes the worked example on the landing page, including the verdict for every
combination of the buyer's needs, so the page can let visitors cross needs out.

    python -m eval.export_examples

The two listings in ``eval/examples/`` are fictional. Everything decided about
them is the unedited output of the production extractor and engines, so the
landing page cannot show a decision ANSME would not make. A test fails when
the saved file no longer matches the engines.
"""

from __future__ import annotations

import asyncio
import json
import os
from itertools import combinations
from pathlib import Path
from typing import Any
from unittest.mock import patch

os.environ.setdefault("DATABASE_URL", "sqlite://")

from app.api import analyze as api
from app.schemas.analyze import CompareRequest
from app.services.comparison_engine import compare_products
from app.services.product_extractor import _parse_product_page

EXAMPLES = Path(__file__).parent / "examples"
OUTPUT = Path(__file__).parents[2] / "frontend" / "src" / "data" / "sample-decision.json"
REQUEST = {
    "budget": 7500.0,
    "budget_currency": "INR",
    "requirements": "At least 800 lumens, dimmable, desk clamp, cable at least 1.5 m, flicker-free",
}
NEEDS = REQUEST["requirements"].split(", ")
PAGES = {
    "https://sample.ansme.invalid/marlo-lamp": "marlo-lamp.html",
    "https://sample.ansme.invalid/pell-lamp": "pell-lamp.html",
}


def build() -> dict[str, Any]:
    async def extract(url: str) -> dict[str, Any]:
        parsed = _parse_product_page((EXAMPLES / PAGES[url]).read_text(encoding="utf-8"), url)
        return {**parsed, "status": "success", "url": url}

    async def analyse(url: str, requirements: str = REQUEST["requirements"]) -> dict[str, Any]:
        result = await api._process_url(
            url, REQUEST["budget"], asyncio.Semaphore(1), requirements, REQUEST["budget_currency"], True
        )
        # Timing differs on every run and says nothing about the decision.
        return {**result, "processing_time_ms": None}

    async def without_some_needs(url: str) -> dict[str, Any]:
        """The verdict for every subset of the needs, keyed by the kept ones ("0,2,4")."""
        verdicts = {}
        for size in range(len(NEEDS) + 1):
            for kept in combinations(range(len(NEEDS)), size):
                result = await analyse(url, ", ".join(NEEDS[i] for i in kept))
                verdicts[",".join(map(str, kept))] = {
                    "verdict": result["verdict"],
                    "overall_score": result["overall_score"],
                    "limits": [gate["reason"] for gate in result.get("decision_gates") or []],
                }
        return verdicts

    async def analyse_all() -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        return [await analyse(url) for url in PAGES], [await without_some_needs(url) for url in PAGES]

    with patch.object(api, "extract_product_data", extract), patch.object(api, "get_provider", lambda: None):
        products, what_if = asyncio.run(analyse_all())
    context = {"budget": REQUEST["budget"], "budget_currency": REQUEST["budget_currency"]}
    request = CompareRequest.model_validate({"product_a": products[0], "product_b": products[1], "context": context})
    comparison = compare_products(
        request.product_a.model_dump(exclude_none=True), request.product_b.model_dump(exclude_none=True), context
    )
    # Round-trip so the result compares equal to the saved file.
    return json.loads(json.dumps({"request": REQUEST, "products": products, "comparison": comparison, "what_if": what_if}))


if __name__ == "__main__":
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(json.dumps(build(), indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"Wrote {OUTPUT}")
