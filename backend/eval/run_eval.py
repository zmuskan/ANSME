"""
Score ANSME's extractors against the labelled evaluation set.

    python -m eval.run_eval                      # deterministic extractor only
    python -m eval.run_eval --ai --max-cost-usd 5 # also the AI-assisted extractor (billed)

The deterministic run re-parses stored HTML with the production parser
(``_parse_product_page``) and the production lexical requirement matcher.
The AI run calls the production ``enrich_product`` and explanation paths with
the Anthropic provider through a metered client (``eval.budget``): every call,
including repairs, explanations, refusals and failures, is charged against
``--max-cost-usd``, and the cap is checked before each call. Rows the AI run
did not reach are reported as not run, never estimated.

Outputs ``eval/results/latest.json`` and ``REPORT.md`` (deterministic only), or
``eval/results/ai/latest.json`` and ``REPORT.md`` for an ``--ai`` run.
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
    # "Every keyword found", from the counts: a score of 10 alone no longer
    # implies it, because unverified keywords are excluded from the score.
    summary = result.get("requirement_summary") or {}
    return "met" if summary.get("total") and summary.get("met") == summary.get("total") else "unknown"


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


async def run_ai(row: dict, parsed: dict, provider: Any, explain: bool = True) -> dict:
    from app.ai.pipeline import enrich_product

    from app.ai.tracing import RecordingTracer

    requirements = list((row.get("labels", {}).get("requirements") or {}).keys())
    tracer = RecordingTracer()
    started = time.perf_counter()
    enrichment = await enrich_product(dict(parsed), ", ".join(requirements) or None, provider=provider,
                                      tracer=tracer)
    extraction_ms = (time.perf_counter() - started) * 1000
    explanation_status, explanation_ms = "not_run", 0.0
    if explain and enrichment.record is not None:
        started = time.perf_counter()
        explanation_status = await _run_explanation(enrichment, requirements, provider)
        explanation_ms = (time.perf_counter() - started) * 1000
    latency_ms = extraction_ms + explanation_ms
    product, record = enrichment.product, enrichment.record
    statuses = {r: "unknown" for r in requirements}
    out: dict[str, Any] = {"outcome": enrichment.outcome, "latency_ms": latency_ms,
                           "extraction_latency_ms": extraction_ms,
                           "explanation_latency_ms": explanation_ms if explanation_status != "not_run" else None,
                           "fields": {f: product.get(f) for f in SCALAR_FIELDS},
                           "specifications": product.get("specifications") or {},
                           "explanation": explanation_status,
                           "diagnostics": workflow_diagnostics(tracer)}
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


def workflow_diagnostics(tracer: Any) -> dict[str, Any]:
    """Per-attempt schema and validation outcome of one page's evidence workflow,
    from the spans it recorded: field paths, messages and issue codes, no page text."""
    attempts = []
    for span in tracer.spans:
        if span.name == "llm.extract":
            attempts.append({"attempt": span.metadata.get("attempt"),
                             "provider_error": span.updates.get("error_code")})
        elif span.name == "validate.schema" and attempts:
            attempts[-1].update(schema_valid=span.updates.get("passed"),
                                schema_error_count=span.updates.get("error_count"),
                                schema_errors=span.updates.get("schema_errors") or [])
        elif span.name == "validate.evidence" and attempts:
            attempts[-1].update(evidence_valid=span.updates.get("passed"),
                                issue_codes=span.updates.get("issue_codes") or [])
    final = next((s.updates.get("error_code") for s in tracer.spans
                  if s.name == "workflow.evidence" and s.updates.get("error_code")), None)
    return {"attempts": attempts, "workflow_error": final}


async def _run_explanation(enrichment: Any, requirements: list[str], provider: Any) -> str:
    """The production explanation step on the deterministic decision, as /analyze
    runs it. 'accepted' means the draft passed the grounding check; 'fallback'
    means it failed it (or the call failed) and the deterministic text is kept."""
    from app.ai.pipeline import explain_decision
    from app.api.analyze import _merge_product_and_verdict
    from app.services.verdict_engine import compute_verdict

    product = enrichment.product
    analysis = analyze_product(
        product.get("title"), product.get("description"), product.get("price"), product.get("rating"),
        requirements=", ".join(requirements) or None, price_currency=product.get("price_currency"),
        requirement_override=enrichment.requirements, specifications=product.get("specifications"),
    )
    result = _merge_product_and_verdict(
        product, compute_verdict(price=product.get("price"), rating=product.get("rating"), budget=None))
    result["analysis"] = analysis
    explanation = await explain_decision(record=enrichment.record, product=result, provider=provider)
    if explanation:
        return "accepted" if explanation.get("attempts", 1) == 1 else "accepted_after_retry"
    return "fallback"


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
            models_returned=sorted({m for r in ai_rows for m in r.get("models_returned", [])}),
            pages_with_model_substitution=sum(bool(r.get("substituted")) for r in ai_rows),
            explanation=dict(Counter(r.get("explanation", "not_run") for r in ai_rows)),
            explanation_latency_ms={
                "p50": _r(percentile([r["explanation_latency_ms"] for r in ai_rows
                                      if r.get("explanation_latency_ms") is not None], 50)),
                "p95": _r(percentile([r["explanation_latency_ms"] for r in ai_rows
                                      if r.get("explanation_latency_ms") is not None], 95))},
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
    budget = results["ai"].get("budget")
    if budget:
        lines += ["## AI spend", "",
                  f"- Cap ${budget['cap_usd']:.2f}; estimated spend ${budget['spent_usd']:.4f}"
                  + ("" if budget["cost_complete"] else " (**lower bound**: some calls used an unpriced model)")
                  + f"; of which ${budget['assumed_worst_case_usd']:.4f} is worst-case for calls that failed without usage.",
                  f"- Calls sent: {budget['calls']}; refused by the cap or pricing check: {budget['blocked_calls']}; "
                  f"stop reason: {budget['stop_reason'] or 'none'}.",
                  "- By phase: " + "; ".join(f"{p} {v['calls']} calls ${v['cost_usd']:.4f}"
                                             for p, v in budget["by_phase"].items()),
                  f"- Models returned: {', '.join(budget['models_returned']) or 'none'}; "
                  f"substitutions: {len(budget['substitutions'])}.",
                  f"- Pages not run: {len(results['ai'].get('not_run', []))}.", ""]
        for split in ("synthetic", "live"):
            a = results["ai"].get(split) or {}
            if a.get("explanation"):
                lines.append(f"- {split} explanation outcomes (accepted = passed the grounding check; "
                             f"grounding_failed = returned but failed it; provider_error = call failed): "
                             f"{a['explanation']}; explanation latency p50/p95 "
                             f"{a['explanation_latency_ms']['p50']} / {a['explanation_latency_ms']['p95']} ms")
        lines.append("")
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
    ledger = None
    if args.ai:
        from app.ai.providers import ProviderError
        from app.core.config import get_settings
        from eval.budget import BudgetLedger, build_eval_provider

        settings = get_settings()
        ledger = BudgetLedger(cap_usd=args.max_cost_usd)
        try:
            provider = build_eval_provider(settings, ledger)
        except ProviderError as error:
            sys.exit(str(error))
        ai_status = await run_ai_rows(rows, provider, ledger, limit=args.limit,
                                      explain=settings.ai_explanations_enabled)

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
    out_dir = RESULTS_DIR
    if ledger is not None:
        results["ai"].update({k: score(v, "ai") for k, v in splits.items()})
        results["ai"]["budget"] = ledger.summary()
        results["ai"]["calls"] = ledger.records()
        results["ai"]["not_run"] = [{"id": r["id"], "reason": r["ai_not_run"]} for r in rows if r.get("ai_not_run")]
        # An AI run never overwrites the deterministic baseline; local-model results stay apart.
        out_dir = RESULTS_DIR / ("local" if ledger.mode == "local" else "ai")
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "latest.json").write_text(json.dumps(results, indent=2, ensure_ascii=False) + "\n",
                                         encoding="utf-8", newline="\n")
    (out_dir / "REPORT.md").write_text(render_report(results), encoding="utf-8", newline="\n")
    summary = {k: results[k] for k in ("dataset",)} | {"ai": {k: v for k, v in results["ai"].items()
                                                             if k in ("status", "budget", "not_run")}}
    print(json.dumps(summary, indent=2))


def classify_explanation_fallback(calls: list, error_codes: list[str]) -> str:
    """Why the deterministic explanation was kept:

    * ``provider_error:<code>``: a call failed (API error, refusal, truncation,
      invalid JSON); the draft was never checked.
    * ``grounding_failed``: every call returned, but no draft passed the
      schema and grounding check within the retry.
    * ``not_attempted``: no explanation call was made (no evidence items).
    """
    if error_codes:
        return f"provider_error:{error_codes[-1]}"
    if calls:
        return "grounding_failed"
    return "not_attempted"


async def run_ai_rows(rows: list[dict], provider: Any, ledger: Any, *, limit: int = 0,
                      explain: bool = True) -> str:
    """Run the AI extractor row by row under ``ledger``'s cap.

    A row whose calls were cut off by the cap (or by unknown pricing) is not
    scored: its partial result is dropped and it is listed as not run, like
    every row after it.
    """
    ran = 0
    for row in rows:
        if "det" not in row:
            continue
        if limit and ran >= limit:
            row["ai_not_run"] = "limit"
            continue
        if ledger.stopped:
            row["ai_not_run"] = ledger.stop_reason
            continue
        ledger.page = row["id"]
        before, errors_before = len(ledger.calls), len(ledger.errors)
        result = await run_ai(row, row["det"]["_parsed"], provider, explain=explain)
        page_calls = ledger.calls[before:]
        blocked = [c for c in page_calls if c.cost_basis == "not_sent"]
        if any(c.substituted for c in page_calls):
            # Fail closed: output from a model other than the requested one is never scored.
            row["ai_not_run"] = "model_substitution (page dropped)"
            print(row["id"], "stopped: model_substitution", f"${ledger.spent_usd:.4f}")
            continue
        if blocked:
            row["ai_not_run"] = f"{blocked[0].outcome} (partial page dropped)"
            print(row["id"], "stopped:", ledger.stop_reason, f"${ledger.spent_usd:.4f}")
            continue
        if result["explanation"] == "fallback":
            result["explanation"] = classify_explanation_fallback(
                [c for c in page_calls if c.phase.startswith("explanation")],
                [code for page, phase, code in ledger.errors[errors_before:] if phase.startswith("explanation")])
        costs = [c.cost_usd for c in page_calls]
        result["cost_usd"] = None if any(c is None for c in costs) else round(sum(costs), 6)
        result["models_returned"] = sorted({c.returned_model for c in page_calls if c.returned_model})
        result["substituted"] = any(c.substituted for c in page_calls)
        result["calls"] = len(page_calls)
        row["ai"] = result
        ran += 1
        print(row["id"], result["outcome"], f"explanation={result['explanation']}",
              f"${ledger.spent_usd:.4f}", "SUBSTITUTED" if result["substituted"] else "")
    return f"run on {ran} pages" + (f"; stopped: {ledger.stop_reason}" if ledger.stopped else "")


def main() -> None:
    parser = argparse.ArgumentParser(description="Score ANSME extractors on the evaluation set.")
    parser.add_argument("--ai", action="store_true", help="also run the AI-assisted extractor (billed)")
    parser.add_argument("--max-cost-usd", type=float, default=2.0, help="stop the AI run at this estimated spend")
    parser.add_argument("--limit", type=int, default=0, help="AI-run at most this many pages")
    asyncio.run(main_async(parser.parse_args()))


if __name__ == "__main__":
    main()
