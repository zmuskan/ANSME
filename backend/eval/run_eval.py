"""
Score ANSME's extractors against the labelled evaluation set.

    python -m eval.run_eval                      # deterministic extractor only
    python -m eval.run_eval --ai --max-cost-usd 5 # also the AI-assisted extractor (billed)

The deterministic run re-parses stored HTML with the production parser
(``_parse_product_page``) and the production lexical requirement matcher.
The AI run calls the production ``enrich_product`` path with the configured
provider (``AI_PROVIDER``); it refuses to start without one and stops when
the running cost estimate reaches ``--max-cost-usd``. Rows the AI run did not
reach are reported as not run, never estimated.

Outputs ``eval/results/latest.json`` and ``eval/results/REPORT.md``.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import platform
import subprocess
import sys
import time
from collections import Counter, defaultdict
from datetime import datetime, timezone
from typing import Any

from app.services.analysis_engine import analyze_product
from app.services.product_extractor import _parse_product_page
from eval.common import (
    EVAL_DIR, LIVE_MANIFEST, RESULTS_DIR, SCALAR_FIELDS, SYNTHETIC_MANIFEST,
    field_correct, norm_text, percentile, read_jsonl, sha256_text, spec_recall, token_f1,
)

REQUIREMENT_STATUSES = ("met", "not_met", "contradicted", "unknown")


# --------------------------------------------------------------------------- loading
def load_rows() -> list[dict]:
    rows = []
    for row in read_jsonl(SYNTHETIC_MANIFEST) + read_jsonl(LIVE_MANIFEST):
        row = dict(row)
        if row.get("status") == "ok":
            path = EVAL_DIR / row["file"]
            if not path.exists():
                row["status"] = "snapshot_missing"
            else:
                html = path.read_bytes().decode("utf-8")
                if sha256_text(html) != row.get("sha256"):
                    row["status"] = "hash_mismatch"
                else:
                    row["html"] = html
        rows.append(row)
    return rows


# --------------------------------------------------------------------------- extractors
def lexical_requirement_status(title: str | None, description: str | None, requirement: str) -> str:
    """The lexical matcher scores keywords; it can only say "met" (every keyword
    found) or nothing. It never concludes not_met or contradicted."""
    result = analyze_product(title, description, None, None, requirements=requirement)
    return "met" if result.get("requirement_match") == 10 else "unknown"


def run_deterministic(row: dict) -> dict:
    started = time.perf_counter()
    parsed = _parse_product_page(row["html"], row["url"])
    latency_ms = (time.perf_counter() - started) * 1000
    requirements = row.get("labels", {}).get("requirements") or {}
    return {
        "fields": {f: parsed.get(f) for f in SCALAR_FIELDS},
        "specifications": parsed.get("specifications") or {},
        "requirements": {r: lexical_requirement_status(parsed.get("title"), parsed.get("description"), r)
                         for r in requirements},
        "latency_ms": latency_ms,
        "_parsed": parsed,
    }


async def run_ai(row: dict, parsed: dict, provider: Any) -> dict:
    from app.ai.pipeline import enrich_product

    requirements = list((row.get("labels", {}).get("requirements") or {}).keys())
    started = time.perf_counter()
    enrichment = await enrich_product(dict(parsed), ", ".join(requirements) or None, provider=provider)
    latency_ms = (time.perf_counter() - started) * 1000
    product, record = enrichment.product, enrichment.record
    statuses = {r: "unknown" for r in requirements}
    out: dict[str, Any] = {"outcome": enrichment.outcome, "latency_ms": latency_ms,
                           "fields": {f: product.get(f) for f in SCALAR_FIELDS},
                           "specifications": product.get("specifications") or {}}
    if record is not None:
        by_norm = {norm_text(r): r for r in requirements}
        for item in record.evidence.requirements:
            key = by_norm.get(norm_text(item.requirement))
            if key:
                statuses[key] = item.status
        raw = record.raw_validation
        out.update(quotes_total=raw.quotes_total, quotes_valid=raw.quotes_valid,
                   claims_total=raw.claims_total, claims_unsupported=raw.claims_unsupported,
                   cost_usd=record.provenance.estimated_cost_usd,
                   input_tokens=record.provenance.input_tokens, output_tokens=record.provenance.output_tokens,
                   attempts=record.provenance.attempts, model=record.provenance.model)
    out["requirements"] = statuses
    return out


# --------------------------------------------------------------------------- scoring
def score(rows: list[dict], key: str) -> dict:
    """Aggregate metrics for predictions stored under ``row[key]``."""
    fields: dict[str, list[int]] = defaultdict(lambda: [0, 0, 0])  # correct, labelled, wrong non-empty
    title_f1: list[float] = []
    spec_found = spec_total = 0
    req_correct = req_total = 0
    confusion: dict[str, Counter] = defaultdict(Counter)
    any_variant = [0, 0]
    latencies: list[float] = []
    per_row = []
    for row in rows:
        prediction = row.get(key)
        if not prediction:
            continue
        labels = row.get("labels") or {}
        latencies.append(prediction["latency_ms"])
        detail: dict[str, Any] = {"id": row["id"]}
        for field in SCALAR_FIELDS:
            if field not in labels:
                continue
            ok = field_correct(field, prediction["fields"].get(field), labels[field])
            fields[field][0] += ok
            fields[field][1] += 1
            if not ok and prediction["fields"].get(field) not in (None, ""):
                fields[field][2] += 1
            if not ok:
                detail.setdefault("wrong", {})[field] = {"expected": labels[field],
                                                         "got": prediction["fields"].get(field)}
        if "title" in labels and labels["title"]:
            title_f1.append(token_f1(prediction["fields"].get("title"), labels["title"]))
        if row.get("acceptable_prices"):
            got = prediction["fields"].get("price")
            any_variant[1] += 1
            any_variant[0] += any(field_correct("price", got, p) for p in row["acceptable_prices"])
        if labels.get("specifications"):
            found, total = spec_recall(prediction.get("specifications"), labels["specifications"])
            spec_found += found
            spec_total += total
        for requirement, expected in (labels.get("requirements") or {}).items():
            got = prediction["requirements"].get(requirement, "unknown")
            confusion[expected][got] += 1
            req_total += 1
            req_correct += got == expected
        per_row.append(detail)

    def rate(a: int, b: int) -> float | None:
        return round(a / b, 4) if b else None

    result: dict[str, Any] = {
        "pages_scored": len(latencies),
        "field_accuracy": {f: {"correct": c, "labelled": n, "accuracy": rate(c, n), "wrong_value": w}
                           for f, (c, n, w) in fields.items()},
        "title_token_f1_mean": round(sum(title_f1) / len(title_f1), 4) if title_f1 else None,
        "price_matches_any_variant": {"correct": any_variant[0], "labelled": any_variant[1],
                                      "accuracy": rate(*any_variant)} if any_variant[1] else None,
        "specification_recall": {"found": spec_found, "labelled": spec_total, "recall": rate(spec_found, spec_total)},
        "requirement_status": {"correct": req_correct, "labelled": req_total, "accuracy": rate(req_correct, req_total),
                               "confusion": {e: dict(c) for e, c in confusion.items()}},
        "latency_ms": {"p50": _r(percentile(latencies, 50)), "p95": _r(percentile(latencies, 95))},
        "errors": [d for d in per_row if d.get("wrong")],
    }
    ai_rows = [row[key] for row in rows if row.get(key) and "outcome" in row[key]]
    if ai_rows:
        q_total = sum(r.get("quotes_total", 0) for r in ai_rows)
        c_total = sum(r.get("claims_total", 0) for r in ai_rows)
        costs = [r["cost_usd"] for r in ai_rows if r.get("cost_usd") is not None]
        result.update(
            outcomes=dict(Counter(r["outcome"] for r in ai_rows)),
            quote_validity=rate(sum(r.get("quotes_valid", 0) for r in ai_rows), q_total),
            unsupported_claim_rate=rate(sum(r.get("claims_unsupported", 0) for r in ai_rows), c_total),
            cost_usd_total=round(sum(costs), 4) if costs else None,
            cost_usd_per_page_mean=round(sum(costs) / len(costs), 5) if costs else None,
            models=sorted({r["model"] for r in ai_rows if r.get("model")}),
        )
    return result


def _r(value: float | None) -> float | None:
    return round(value, 1) if value is not None else None


# --------------------------------------------------------------------------- report
def _pct(value: float | None) -> str:
    return "n/a" if value is None else f"{value * 100:.1f}%"


def render_report(results: dict) -> str:
    lines = ["# ANSME extraction evaluation", "",
             f"Generated {results['generated_at']} at commit `{results['git_commit']}`.", "",
             "Labels: synthetic pages are correct by construction; live labels come from each store's",
             "Shopify product JSON and are **unreviewed drafts** (`needs_human_review`). Live pages",
             "label only title, brand (Shopify `vendor`), price (first available variant) and currency.", "",
             "\"wrong value\" counts confident wrong answers; a missing value is not counted there because",
             "ANSME's verdict treats a missing field as unknown, while a wrong one silently skews it.", ""]
    lines += ["## Dataset", "", "| | synthetic | live |", "|---|---|---|"]
    for status in sorted({s for d in results["dataset"].values() for s in d}):
        lines.append(f"| {status} | {results['dataset']['synthetic'].get(status, 0)} | "
                     f"{results['dataset']['live'].get(status, 0)} |")
    lines.append("")
    for split in ("synthetic", "live"):
        lines += [f"## {split.title()} pages", ""]
        det, ai = results["deterministic"][split], results["ai"].get(split)
        lines += ["| metric | deterministic | AI-assisted |", "|---|---|---|"]
        ai_cell = (lambda f: f(ai)) if isinstance(ai, dict) else (lambda f: results["ai"]["status"])
        lines.append(f"| pages scored | {det['pages_scored']} | {ai_cell(lambda a: a['pages_scored'])} |")
        for field in SCALAR_FIELDS:
            d = det["field_accuracy"].get(field)
            if not d:
                continue
            lines.append(f"| {field} accuracy | {_pct(d['accuracy'])} ({d['correct']}/{d['labelled']}; "
                         f"{d['wrong_value']} wrong value) | "
                         f"{ai_cell(lambda a: _pct(a['field_accuracy'].get(field, {}).get('accuracy')))} |")
        lines.append(f"| title token F1 (mean) | {det['title_token_f1_mean']} | {ai_cell(lambda a: a['title_token_f1_mean'])} |")
        if det.get("price_matches_any_variant"):
            v = det["price_matches_any_variant"]
            lines.append(f"| price matches any variant | {_pct(v['accuracy'])} ({v['correct']}/{v['labelled']}) | "
                         f"{ai_cell(lambda a: _pct((a.get('price_matches_any_variant') or {}).get('accuracy')))} |")
        s = det["specification_recall"]
        if s["labelled"]:
            lines.append(f"| specification recall | {_pct(s['recall'])} ({s['found']}/{s['labelled']}) | "
                         f"{ai_cell(lambda a: _pct(a['specification_recall']['recall']))} |")
        r = det["requirement_status"]
        if r["labelled"]:
            lines.append(f"| requirement status accuracy | {_pct(r['accuracy'])} ({r['correct']}/{r['labelled']}) | "
                         f"{ai_cell(lambda a: _pct(a['requirement_status']['accuracy']))} |")
        lines.append(f"| quote validity | n/a (no quotes) | {ai_cell(lambda a: _pct(a.get('quote_validity')))} |")
        lines.append(f"| unsupported-claim rate | n/a | {ai_cell(lambda a: _pct(a.get('unsupported_claim_rate')))} |")
        lines.append(f"| latency p50 / p95 (ms) | {det['latency_ms']['p50']} / {det['latency_ms']['p95']} | "
                     f"{ai_cell(lambda a: str(a['latency_ms']['p50']) + ' / ' + str(a['latency_ms']['p95']))} |")
        lines.append(f"| model cost (USD, total) | 0 | {ai_cell(lambda a: a.get('cost_usd_total'))} |")
        lines.append("")
        if r["labelled"]:
            lines += ["Deterministic requirement confusion (expected → predicted): "
                      + "; ".join(f"{e}: {dict(c)}" for e, c in r["confusion"].items()), ""]
        if det["errors"]:
            lines += ["<details><summary>Deterministic field errors</summary>", ""]
            for err in det["errors"]:
                lines.append(f"- `{err['id']}`: " + "; ".join(
                    f"{f} expected {json.dumps(v['expected'], ensure_ascii=False)}, got "
                    f"{json.dumps(v['got'], ensure_ascii=False)}" for f, v in err["wrong"].items()))
            lines += ["", "</details>", ""]
    lines += ["## Not measured", "",
              "- Review sentiment: ANSME does not collect review text, so nothing about sentiment is evaluated.",
              "- Rating, review count, specifications and requirements on live pages (unlabelled).", ""]
    return "\n".join(lines)


# --------------------------------------------------------------------------- main
def _commit() -> str:
    try:
        return subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True,
                              cwd=EVAL_DIR).stdout.strip() or "unknown"
    except OSError:
        return "unknown"


async def main_async(args: argparse.Namespace) -> None:
    rows = load_rows()
    for row in rows:
        if "html" in row:
            row["det"] = run_deterministic(row)

    ai_status = "not run (no --ai flag)"
    if args.ai:
        from app.ai.pipeline import get_provider

        provider = get_provider()
        if provider is None:
            sys.exit("--ai needs AI_PROVIDER configured with working credentials.")
        spent, ran = 0.0, 0
        for row in rows:
            if "det" not in row or (args.limit and ran >= args.limit):
                continue
            if spent >= args.max_cost_usd:
                print(f"budget reached (${spent:.2f}); remaining rows not run")
                break
            row["ai"] = await run_ai(row, row["det"]["_parsed"], provider)
            spent += row["ai"].get("cost_usd") or 0.0
            ran += 1
            print(row["id"], row["ai"]["outcome"], f"${spent:.3f}")
        ai_status = f"run on {ran} pages"

    splits = {"synthetic": [r for r in rows if r["kind"] == "synthetic"],
              "live": [r for r in rows if r["kind"] == "live"]}
    results = {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "git_commit": _commit(),
        "python": platform.python_version(),
        "dataset": {k: dict(Counter(r["status"] for r in v)) for k, v in splits.items()},
        "deterministic": {k: score(v, "det") for k, v in splits.items()},
        "ai": {"status": ai_status},
    }
    if args.ai:
        results["ai"].update({k: score(v, "ai") for k, v in splits.items()})
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    (RESULTS_DIR / "latest.json").write_text(json.dumps(results, indent=2, ensure_ascii=False) + "\n",
                                             encoding="utf-8", newline="\n")
    (RESULTS_DIR / "REPORT.md").write_text(render_report(results), encoding="utf-8", newline="\n")
    print(json.dumps({k: results[k] for k in ("dataset", "ai")}, indent=2))


def main() -> None:
    parser = argparse.ArgumentParser(description="Score ANSME extractors on the evaluation set.")
    parser.add_argument("--ai", action="store_true", help="also run the AI-assisted extractor (billed)")
    parser.add_argument("--max-cost-usd", type=float, default=2.0, help="stop the AI run at this estimated spend")
    parser.add_argument("--limit", type=int, default=0, help="AI-run at most this many pages")
    asyncio.run(main_async(parser.parse_args()))


if __name__ == "__main__":
    main()
