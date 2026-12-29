"""
Decision-quality benchmark: requirements, extraction edge cases, verdicts,
pairwise choices and categories, all through the production code path.

    python -m eval.run_decisions                       # print the summary
    python -m eval.run_decisions --out results/decisions/after

Deterministic, offline and free. Products are run through ``_process_url``
(only the network fetch is replaced) and pairs through ``CompareRequest``, so
anything the API schema drops is dropped here too.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import subprocess
import time
import tracemalloc
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any
from unittest.mock import patch

os.environ.setdefault("DATABASE_URL", "sqlite://")
os.environ["AI_PROVIDER"] = "none"

from app.api import analyze as api
from app.schemas.analyze import CompareRequest
from app.services.comparison_engine import compare_products
from app.services.product_extractor import _parse_product_page
from eval.common import EVAL_DIR, field_correct
from eval.decisions.decision_cases import CATEGORIES, PAIRS, VERDICTS
from eval.decisions.fresh_cases import CASES as FRESH
from eval.decisions.page_cases import CASES as PAGES
from eval.decisions.requirement_cases import CASES as REQUIREMENTS


def analyse(product: dict, budget: float | None, requirements: str | None) -> dict:
    async def fake(_url: str) -> dict:
        return {"status": "success", "url": "https://shop.example/p/x", **product}

    async def go() -> dict:
        return await api._process_url("https://shop.example/p/x", budget, asyncio.Semaphore(1), requirements,
                                      product.get("price_currency") if budget else None, budget is not None)

    with patch.object(api, "extract_product_data", fake):
        return asyncio.run(go())


def requirement_status(result: dict) -> str:
    """Overall status of a one-requirement request from its assessed items."""
    statuses = {a["status"] for a in result["analysis"].get("requirement_assessments", [])}
    if "not_met" in statuses:
        return "not_met"
    return "met" if statuses == {"met"} else "unknown"


def run() -> dict[str, Any]:
    out: dict[str, Any] = {"suites": {}, "failures": [], "confusion": {}, "tags": {}}
    tally: dict[tuple[str, str], list[int]] = defaultdict(lambda: [0, 0])
    tags: dict[str, list[int]] = defaultdict(lambda: [0, 0])

    def record(suite: str, split: str, ok: bool, case: str, expected: Any, got: Any, tag: str | None = None) -> None:
        tally[suite, split][0] += ok
        tally[suite, split][1] += 1
        if tag:
            tags[f"{suite}/{tag}"][0] += ok
            tags[f"{suite}/{tag}"][1] += 1
        if not ok:
            out["failures"].append({"suite": suite, "split": split, "case": case,
                                    "expected": expected, "got": got})

    confusion: dict[str, Counter] = defaultdict(Counter)
    for cid, split, tag, requirement, title, desc, specs, label in [*REQUIREMENTS, *FRESH]:
        result = analyse({"title": title, "description": desc, "specifications": specs, "price": 699.0,
                          "price_currency": "USD", "rating": 4.4, "review_count": 300}, None, requirement)
        got = requirement_status(result)
        confusion[split][f"{label}->{got}"] += 1
        record("requirement_status", split, got == label, cid, label, got, tag)
        # Credit: any positive requirement score for a requirement that is not met.
        if label != "met":
            credit = (result["analysis"].get("requirement_match") or 0) > 0
            record("no_false_credit", split, not credit, cid, "no credit", result["analysis"].get("requirement_match"))
    out["confusion"] = {k: dict(sorted(v.items())) for k, v in confusion.items()}

    latencies: list[float] = []
    for cid, split, tag, url, html, labels in PAGES:
        start = time.perf_counter()
        parsed = _parse_product_page(html, url)
        latencies.append((time.perf_counter() - start) * 1000)
        for field, expected in labels.items():
            got = parsed.get(field)
            ok = got == expected if field == "availability" else field_correct(field, got, expected)
            record("extraction_fields", split, ok, f"{cid}.{field}", expected, got, tag)

    for cid, split, product, budget, requirements, accepted, why in VERDICTS:
        got = analyse(product, budget, requirements)["verdict"]
        record("verdict", split, got in accepted, f"{cid} ({why})", sorted(accepted), got)

    flip = {"product_a": "product_b", "product_b": "product_a", "tie": "tie"}
    for cid, split, a, b, budget, requirements, accepted, why in PAIRS:
        ra, rb = analyse(a, budget, requirements), analyse(b, budget, requirements)
        context = {"budget": budget, "budget_currency": "USD"} if budget else None

        def winner(x: dict, y: dict) -> str:
            request = CompareRequest.model_validate({"product_a": x, "product_b": y, "context": context})
            return compare_products(request.product_a.model_dump(exclude_none=True),
                                    request.product_b.model_dump(exclude_none=True), context)["winning_key"]

        got = winner(ra, rb)
        record("pairwise", split, got in accepted, f"{cid} ({why})", sorted(accepted), got)
        record("order_consistency", split, winner(rb, ra) == flip[got], cid, flip[got], "changed with order")

    for split, title, expected in CATEGORIES:
        got = api._classify_category(title)
        record("category", split, got == expected, title, expected, got)

    for (suite, split), (ok, total) in sorted(tally.items()):
        out["suites"].setdefault(suite, {})[split] = {"correct": ok, "total": total}
    out["tags"] = {k: {"correct": v[0], "total": v[1]} for k, v in sorted(tags.items())}
    met_p = [sum(c[f"{x}->met"] for c in confusion.values()) for x in ("met", "not_met", "unknown")]
    out["requirement_met_precision"] = round(met_p[0] / sum(met_p), 4) if sum(met_p) else None
    out["parse_ms_mean"] = round(sum(latencies) / len(latencies), 2)
    return out


def render(result: dict[str, Any]) -> str:
    lines = ["# Decision-quality benchmark", "", f"Commit `{result['commit']}`. Fictional, assistant-labelled cases; "
             "see `eval/decisions/`. They measure behaviour on purpose-built hard cases, not real-shop accuracy.", "",
             "| Suite | Dev | Holdout | Fresh |", "|---|---|---|---|"]
    for suite, splits in result["suites"].items():
        cells = [f"{s['correct']}/{s['total']} ({100 * s['correct'] / s['total']:.0f}%)" if s else "-"
                 for s in (splits.get("dev"), splits.get("holdout"), splits.get("fresh"))]
        lines.append(f"| {suite} | {cells[0]} | {cells[1]} | {cells[2]} |")
    lines += ["", f"Precision of `met`: {result['requirement_met_precision']}. Mean parse time: "
              f"{result['parse_ms_mean']} ms per page. Peak Python memory: {result['peak_mb']} MB.", "",
              "## By type", "", "| Type | Correct |", "|---|---|"]
    lines += [f"| {k} | {v['correct']}/{v['total']} |" for k, v in result["tags"].items()]
    lines += ["", f"## Failures ({len(result['failures'])})", ""]
    lines += [f"- `{f['suite']}` [{f['split']}] {f['case']}: expected {f['expected']}, got {f['got']}"
              for f in result["failures"]]
    return "\n".join(lines) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", help="directory (under eval/) for REPORT.md and results.json")
    args = parser.parse_args()
    tracemalloc.start()
    result = run()
    result["peak_mb"] = round(tracemalloc.get_traced_memory()[1] / 1e6, 1)
    result["commit"] = subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True).stdout.strip()
    report = render(result)
    print(report)
    if args.out:
        out = EVAL_DIR / Path(args.out)
        out.mkdir(parents=True, exist_ok=True)
        (out / "REPORT.md").write_text(report, encoding="utf-8")
        (out / "results.json").write_text(json.dumps(result, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
