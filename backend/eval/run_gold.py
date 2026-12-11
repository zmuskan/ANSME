"""
Score ANSME on the reviewed gold subset (``dataset/gold.jsonl``).

    python -m eval.run_gold                          # deterministic only (free)
    python -m eval.run_gold --ai --max-cost-usd 5    # also AI-assisted (billed)

Gold labels were reviewed by the assistant against each snapshot's visible
text, JSON-LD and meta tags; they are not yet confirmed by a human (see the
``reviewer`` field). Excluded rows (non-physical items, category pages) are
listed but not scored.

Both extractors are scored by the same function on the same records:

* Fields, over rows where the field is labelled: correct / wrong / missing.
  Missing means nothing was returned for a value the page has (unknown);
  wrong means a non-matching value was returned (confidently incorrect),
  including any value for a field labelled absent (``null``).
  precision = correct / returned, recall = correct / labelled present.
* Specifications: recall over labelled specs; precision only on rows whose
  specs are labelled exhaustively.
* Requirements: status confusion, precision/recall for met and not_met,
  unknown rate, confidently wrong (any non-unknown status that differs).

Deterministic requirement statuses use the production path
(``assess_requirement``: numeric constraints, phrases and keywords over the
title, description and extracted specifications). AI statuses are
the validated AI assessments, which is what ``/analyze`` uses when AI is on.

The AI run (``--ai``) uses the metered client of ``eval.budget`` (cap checked
before every call, server-side fallback disabled) and adds quote validity,
unsupported-claim rate, explanation grounding, latency and cost. The
side-by-side comparison scores the deterministic extractor on exactly the
rows the AI run completed.

Writes ``eval/results/gold/deterministic.json`` and ``REPORT.md``; an AI run
writes ``eval/results/gold/ai/comparison.json`` and ``REPORT.md`` instead. The
baseline files in ``eval/results/`` are never touched.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import platform
import sys
import time
from collections import Counter, defaultdict
from datetime import datetime, timezone
from typing import Any

from app.services.analysis_engine import assess_requirement
from app.services.product_extractor import _parse_product_page
from eval.common import DATASET_DIR, EVAL_DIR, RESULTS_DIR, field_correct, norm_text, percentile, read_jsonl, sha256_text
from eval.run_eval import _commit

GOLD_MANIFEST = DATASET_DIR / "gold.jsonl"
GOLD_RESULTS = RESULTS_DIR / "gold"
FIELDS = ("title", "brand", "price", "price_currency")


def _empty(value: Any) -> bool:
    return value in (None, "", [])


def _matches(field: str, predicted: Any, expected: Any) -> bool:
    if isinstance(expected, list):  # accepted variants
        return any(field_correct(field, predicted, e) for e in expected)
    return field_correct(field, predicted, expected)


def requirement_status(parsed: dict, requirement: str) -> str:
    """The production deterministic status (numeric, phrase and keyword matching
    over title, description and specifications)."""
    return assess_requirement(requirement, title=parsed.get("title"), description=parsed.get("description"),
                              specifications=parsed.get("specifications"))["status"]


# --------------------------------------------------------------------------- loading
def load_gold(rows: list[dict]) -> tuple[list[dict], list[dict]]:
    """Scorable rows (with ``det``: the parsed page and deterministic prediction) and skipped rows."""
    scorable, skipped = [], []
    for row in rows:
        row = dict(row)
        if "labels" not in row:
            skipped.append({"id": row["id"], "reason": row.get("exclude_reason")})
            continue
        if row.get("status") != "ok":
            skipped.append({"id": row["id"], "reason": f"snapshot {row.get('status')}"})
            continue
        path = EVAL_DIR / row["file"]
        if not path.exists():
            skipped.append({"id": row["id"], "reason": "snapshot missing (snapshots are git-ignored)"})
            continue
        html = path.read_bytes().decode("utf-8")
        if sha256_text(html) != row.get("sha256"):
            skipped.append({"id": row["id"], "reason": "snapshot hash mismatch"})
            continue
        started = time.perf_counter()
        parsed = _parse_product_page(html, row["url"])
        latency_ms = (time.perf_counter() - started) * 1000
        row["det"] = {
            "_parsed": parsed,
            "fields": {f: parsed.get(f) for f in FIELDS},
            "specifications": parsed.get("specifications") or {},
            "requirements": {r: requirement_status(parsed, r)
                             for r in (row["labels"].get("requirements") or {})},
            "latency_ms": latency_ms,
        }
        scorable.append(row)
    return scorable, skipped


# --------------------------------------------------------------------------- scoring
def _prf(correct: int, returned: int, present: int) -> dict:
    p = correct / returned if returned else None
    r = correct / present if present else None
    f1 = 2 * p * r / (p + r) if p and r else (0.0 if p is not None and r is not None else None)
    return {"precision": p, "recall": r, "f1": f1}


def score_gold(rows: list[dict], key: str) -> dict:
    """Metrics for the predictions stored under ``row[key]`` (``fields``,
    ``specifications``, ``requirements``). Rows without that key are skipped."""
    fields = {f: Counter() for f in FIELDS}
    spec = Counter()
    req: dict[str, Counter] = defaultdict(Counter)  # label -> predicted
    per_row = []
    for row in rows:
        prediction = row.get(key)
        if not prediction:
            continue
        labels = row["labels"]
        detail: dict[str, Any] = {"id": row["id"], "source": row.get("source"), "category": row.get("category")}
        for f in FIELDS:
            if f not in labels:
                continue
            expected, got = labels[f], prediction["fields"].get(f)
            c = fields[f]
            if expected is None:
                c["labelled_absent"] += 1
                outcome = "correct_absent" if _empty(got) else "wrong"
            else:
                c["labelled_present"] += 1
                outcome = "missing" if _empty(got) else ("correct" if _matches(f, got, expected) else "wrong")
            if not _empty(got):
                c["returned"] += 1
            c[outcome] += 1
            if outcome in ("wrong", "missing"):
                error = {"outcome": outcome, "predicted": got, "expected": expected}
                # Still wrong against the canonical label, but flagged when it is the
                # raw value the page itself declares (e.g. a Shopify vendor account name).
                source_value = (row.get("source_values") or {}).get(f)
                if outcome == "wrong" and source_value is not None and _matches(f, got, source_value):
                    error["matches_raw_source_value"] = True
                    c["wrong_raw_source_value"] += 1
                detail.setdefault("errors", {})[f] = error
        if "specifications" in labels:
            expected = {norm_text(k): norm_text(v) for k, v in labels["specifications"].items()}
            predicted = {norm_text(k): norm_text(v) for k, v in (prediction.get("specifications") or {}).items()}
            found = sum(1 for k, v in expected.items() if k in predicted and v in predicted[k])
            spec["labelled"] += len(expected)
            spec["found"] += found
            if labels.get("specifications_complete"):
                spec["complete_rows"] += 1
                spec["returned_on_complete"] += len(predicted)
                spec["correct_on_complete"] += sum(1 for k, v in predicted.items()
                                                   if k in expected and expected[k] in v)
            detail["specs"] = {"found": found, "labelled": len(expected), "returned": len(predicted),
                               "returned_names": list(predicted)[:10]}
        reqs = {}
        for requirement, expected in (labels.get("requirements") or {}).items():
            got = (prediction.get("requirements") or {}).get(requirement, "unknown")
            req[expected][got] += 1
            reqs[requirement] = {"expected": expected, "predicted": got}
        if reqs:
            detail["requirements"] = reqs
        per_row.append(detail)

    field_metrics = {}
    for f, c in fields.items():
        labelled = c["labelled_present"] + c["labelled_absent"]
        correct = c["correct"] + c["correct_absent"]
        field_metrics[f] = {
            "labelled_present": c["labelled_present"], "labelled_absent": c["labelled_absent"],
            "correct": correct, "wrong": c["wrong"], "missing": c["missing"],
            "wrong_raw_source_value": c["wrong_raw_source_value"],
            "accuracy": correct / labelled if labelled else None,
            "unknown_rate": c["missing"] / c["labelled_present"] if c["labelled_present"] else None,
            "confidently_wrong_rate": c["wrong"] / labelled if labelled else None,
            **_prf(c["correct"], c["returned"], c["labelled_present"]),
        }
    spec_metrics = {
        "labelled": spec["labelled"], "found": spec["found"],
        "recall": spec["found"] / spec["labelled"] if spec["labelled"] else None,
        "complete_rows": spec["complete_rows"],
        "returned_on_complete_rows": spec["returned_on_complete"],
        "precision_on_complete_rows": (spec["correct_on_complete"] / spec["returned_on_complete"]
                                       if spec["returned_on_complete"] else None),
    }
    total = sum(sum(v.values()) for v in req.values())
    req_metrics: dict[str, Any] = {
        "confusion": {k: dict(v) for k, v in req.items()},
        "total": total,
        "accuracy": sum(req[s][s] for s in list(req)) / total if total else None,
        "unknown_rate": sum(req[e]["unknown"] for e in req) / total if total else None,
        "confidently_wrong": sum(n for e in req for p, n in req[e].items() if p != "unknown" and p != e),
    }
    for s in ("met", "not_met"):
        predicted = sum(req[e][s] for e in req)
        req_metrics[s] = {"labelled": sum(req[s].values()), "predicted": predicted,
                          **_prf(req[s][s], predicted, sum(req[s].values()))}
    return {"scored_rows": len(per_row), "fields": field_metrics, "specifications": spec_metrics,
            "requirements": req_metrics, "per_row": per_row}


def ai_only_metrics(rows: list[dict]) -> dict:
    """Quote validity, unsupported claims, explanation grounding, latency, cost."""
    ai = [r["ai"] for r in rows if r.get("ai")]
    q_total = sum(a.get("quotes_total", 0) for a in ai)
    c_total = sum(a.get("claims_total", 0) for a in ai)
    explanation_ms = [a["explanation_latency_ms"] for a in ai if a.get("explanation_latency_ms") is not None]
    costs = [a["cost_usd"] for a in ai if a.get("cost_usd") is not None]
    return {
        "pages": len(ai),
        "workflow_outcomes": dict(Counter(a["outcome"] for a in ai)),
        "quotes": {"valid": sum(a.get("quotes_valid", 0) for a in ai), "total": q_total,
                   "validity": sum(a.get("quotes_valid", 0) for a in ai) / q_total if q_total else None},
        "claims": {"unsupported": sum(a.get("claims_unsupported", 0) for a in ai), "total": c_total,
                   "unsupported_rate": (sum(a.get("claims_unsupported", 0) for a in ai) / c_total
                                        if c_total else None)},
        "explanation": dict(Counter(a.get("explanation", "not_run") for a in ai)),
        "latency_ms": {
            "total_p50": percentile([a["latency_ms"] for a in ai], 50),
            "total_p95": percentile([a["latency_ms"] for a in ai], 95),
            "extraction_p50": percentile([a["extraction_latency_ms"] for a in ai], 50),
            "explanation_p50": percentile(explanation_ms, 50),
            "explanation_p95": percentile(explanation_ms, 95),
        },
        "cost_usd_scored_pages": round(sum(costs), 6) if costs else None,
        "pages_with_model_substitution": sum(bool(a.get("substituted")) for a in ai),
    }


# --------------------------------------------------------------------------- report
def _pct(v: float | None) -> str:
    return "n/a" if v is None else f"{v * 100:.1f}%"


def _ms(v: float | None) -> str:
    return "n/a" if v is None else f"{v:.0f}"


def _confusion_table(confusion: dict) -> list[str]:
    statuses = [s for s in ("met", "not_met", "contradicted", "unknown")
                if s in confusion or any(s in v for v in confusion.values())]
    lines = ["Confusion matrix (rows: label, columns: predicted):", "",
             "| label \\ predicted | " + " | ".join(statuses) + " | total |",
             "|---|" + "---|" * (len(statuses) + 1)]
    for label in statuses:
        row = confusion.get(label, {})
        if not row:
            continue
        lines.append(f"| {label} | " + " | ".join(str(row.get(p, 0)) for p in statuses)
                     + f" | {sum(row.values())} |")
    return lines


def _errors_section(per_row: list[dict]) -> list[str]:
    lines = []
    for row in per_row:
        bits = [f"{f}: {e['outcome']} (got {e['predicted']!r}"
                + (", the page's raw declared value)" if e.get("matches_raw_source_value") else ")")
                for f, e in (row.get("errors") or {}).items()]
        bits += [f"req '{q}': {v['expected']}→{v['predicted']}" for q, v in (row.get("requirements") or {}).items()
                 if v["expected"] != v["predicted"]]
        if bits:
            lines.append(f"- `{row['id']}`: " + "; ".join(bits))
    return lines


CAVEATS = {
    "gold": ("Labels: reviewed by the assistant (Claude) against snapshot text, JSON-LD and meta tags; "
             "**not yet confirmed by a human**. This is a small set (see counts); treat rates as indicative. "
             "Fixes evaluated here were developed while looking at these pages, so this is not an "
             "independent benchmark."),
    "synthetic": ("Labels: correct by construction (each fictional page is rendered from its labels). "
                  "These pages test purpose-built layouts and adversarial cases; they do not measure "
                  "accuracy on real retailers."),
}
HEADER = [CAVEATS["gold"], ""]


def _header(results: dict) -> list[str]:
    return [CAVEATS.get(results.get("dataset", "gold"), CAVEATS["gold"]), ""]


def render(results: dict) -> str:
    dataset = results.get("dataset", "gold")
    lines = [f"# ANSME {dataset} evaluation (deterministic extractor)", "",
             f"Generated {results['generated_at']} at commit `{results['commit']}`"
             + (" plus uncommitted changes" if results.get("dirty") else "") + ".", "", *_header(results),
             f"Scored pages: {results['scored_rows']}. Skipped/excluded: {len(results['skipped'])}.", "",
             "## Fields", "",
             "| Field | Labelled (present/absent) | Correct | Wrong (confident) | Missing (unknown) | Accuracy | "
             "Precision | Recall | F1 | Unknown rate |",
             "|---|---|---|---|---|---|---|---|---|---|"]
    for f, m in results["fields"].items():
        if not m["labelled_present"] + m["labelled_absent"]:
            continue
        lines.append(f"| {f} | {m['labelled_present']}/{m['labelled_absent']} | {m['correct']} | {m['wrong']} | "
                     f"{m['missing']} | {_pct(m['accuracy'])} | {_pct(m['precision'])} | {_pct(m['recall'])} | "
                     f"{_pct(m['f1'])} | {_pct(m['unknown_rate'])} |")
    raw = {f: m.get("wrong_raw_source_value", 0) for f, m in results["fields"].items() if m.get("wrong_raw_source_value")}
    if raw:
        lines += ["", "Wrong values that equal the page's raw declared value (still counted as wrong against "
                  f"the canonical label): {json.dumps(raw)}."]
    s = results["specifications"]
    lines += ["", "## Specifications", "",
              f"- Recall: {s['found']}/{s['labelled']} labelled specs found ({_pct(s['recall'])}).",
              f"- Precision, only on {s['complete_rows']} rows labelled exhaustively: "
              f"{_pct(s['precision_on_complete_rows'])} of {s['returned_on_complete_rows']} returned specs."]
    r = results["requirements"]
    lines += ["", "## Requirements", "",
              f"- {r['total']} labelled requirements; accuracy {_pct(r['accuracy'])}; "
              f"unknown rate {_pct(r['unknown_rate'])}; confidently wrong: {r['confidently_wrong']}."]
    for st in ("met", "not_met"):
        m = r[st]
        lines.append(f"- `{st}`: labelled {m['labelled']}, predicted {m['predicted']}, precision "
                     f"{_pct(m['precision'])}, recall {_pct(m['recall'])}, F1 {_pct(m['f1'])}.")
    lines += ["", *_confusion_table(r["confusion"])]
    lines += ["", "## Errors by page", "", *_errors_section(results["per_row"])]
    lines += ["", "## Skipped", ""] + [f"- `{x['id']}`: {x['reason']}" for x in results["skipped"]]
    return "\n".join(lines) + "\n"


def render_comparison(results: dict) -> str:
    det, ai, extra, budget = results["deterministic"], results["ai"], results["ai_only"], results["budget"]
    HEADER = _header(results)  # noqa: N806 (dataset-specific caveat)
    lines = ["# ANSME gold subset: deterministic vs AI-assisted", "",
             f"Generated {results['generated_at']} at commit `{results['commit']}`; model requested "
             f"`{results['model_requested']}`; "
             + ("**local inference** (OpenAI-compatible server on this machine; no API spend). "
                "Local-model results are not Anthropic results."
                if results.get("mode") == "local" else "Anthropic API, server-side fallback disabled.")
             + "", "", *HEADER,
             f"Paired pages (AI run completed, both scored on the same records): {ai['scored_rows']}. "
             f"AI not run: {len(results['ai_not_run'])}. Skipped/excluded: {len(results['skipped'])}.", "",
             "## 1. Extraction accuracy", "",
             "| Field | Det. precision | AI precision | Det. recall | AI recall | Det. F1 | AI F1 | "
             "Det. unknown | AI unknown | Det. wrong | AI wrong |",
             "|---|---|---|---|---|---|---|---|---|---|---|"]
    for f in FIELDS:
        d, a = det["fields"][f], ai["fields"][f]
        lines.append(f"| {f} | {_pct(d['precision'])} | {_pct(a['precision'])} | {_pct(d['recall'])} | "
                     f"{_pct(a['recall'])} | {_pct(d['f1'])} | {_pct(a['f1'])} | {_pct(d['unknown_rate'])} | "
                     f"{_pct(a['unknown_rate'])} | {d['wrong']} | {a['wrong']} |")
    ds, as_ = det["specifications"], ai["specifications"]
    lines += [f"| specifications | {_pct(ds['precision_on_complete_rows'])} | {_pct(as_['precision_on_complete_rows'])} | "
              f"{_pct(ds['recall'])} | {_pct(as_['recall'])} | | | | | | |",
              "", "Spec precision is measured only on rows labelled exhaustively.", "",
              "## 2. Requirement accuracy", "",
              "| Metric | Deterministic | AI-assisted |", "|---|---|---|"]
    dr, ar = det["requirements"], ai["requirements"]
    lines += [f"| labelled | {dr['total']} | {ar['total']} |",
              f"| accuracy | {_pct(dr['accuracy'])} | {_pct(ar['accuracy'])} |",
              f"| unknown rate | {_pct(dr['unknown_rate'])} | {_pct(ar['unknown_rate'])} |",
              f"| confidently wrong | {dr['confidently_wrong']} | {ar['confidently_wrong']} |"]
    for st in ("met", "not_met"):
        lines.append(f"| `{st}` precision / recall | {_pct(dr[st]['precision'])} / {_pct(dr[st]['recall'])} | "
                     f"{_pct(ar[st]['precision'])} / {_pct(ar[st]['recall'])} |")
    lines += [f"| confusion (label → predicted) | `{json.dumps(dr['confusion'])}` | `{json.dumps(ar['confusion'])}` |",
              "", "The AI column is the model's own validated assessments. On pages where AI extraction failed, "
              "every requirement counts as unknown; in production `/analyze` falls back to the deterministic "
              "matcher on those pages, so this column measures the model, not the combined system.",
              "", "## 3. Quote validity (AI only; the deterministic extractor makes no quotes)", "",
              f"- Valid quotes: {extra['quotes']['valid']}/{extra['quotes']['total']} ({_pct(extra['quotes']['validity'])}), "
              "measured before invalid claims are removed.",
              f"- Unsupported claims: {extra['claims']['unsupported']}/{extra['claims']['total']} "
              f"({_pct(extra['claims']['unsupported_rate'])}).",
              f"- Workflow outcomes: {extra['workflow_outcomes']}.",
              "", "## 4. Explanation grounding (AI only)", "",
              f"- Outcomes: {extra['explanation']}.",
              "- `accepted`: passed the grounding check first time; `accepted_after_retry`: after one retry; "
              "`grounding_failed`: every call returned but no draft passed; `provider_error:<code>`: a call "
              "failed and no draft was checked; `not_attempted`: no evidence to cite; `not_run`: extraction "
              "produced no evidence record.",
              "", "## Latency and cost", "",
              f"- AI latency per page p50/p95 (extraction + explanation): {_ms(extra['latency_ms']['total_p50'])} / "
              f"{_ms(extra['latency_ms']['total_p95'])} ms; extraction p50 {_ms(extra['latency_ms']['extraction_p50'])} ms; "
              f"explanation p50/p95 {_ms(extra['latency_ms']['explanation_p50'])} / {_ms(extra['latency_ms']['explanation_p95'])} ms.",
              f"- Spend: ${budget['spent_usd']:.4f} of a ${budget['cap_usd']:.2f} cap "
              f"(${budget['assumed_worst_case_usd']:.4f} of it charged at worst case for calls without usage); "
              f"calls sent {budget['calls']}, refused before sending {budget['blocked_calls']}; "
              f"stop reason: {budget['stop_reason'] or 'none'}.",
              "- By phase: " + "; ".join(f"{p} {v['calls']} calls ${v['cost_usd']:.4f}"
                                         for p, v in budget["by_phase"].items()),
              f"- Models returned: {', '.join(budget['models_returned']) or 'none'}; "
              f"substitutions: {len(budget['substitutions'])}.",
              "", "## AI errors by page", "", *_errors_section(ai["per_row"]),
              "", "## AI not run", ""] + [f"- `{x['id']}`: {x['reason']}" for x in results["ai_not_run"]]
    lines += ["", *_diagnostics_section(results.get("diagnostics") or {})]
    lines += ["", "## Skipped", ""] + [f"- `{x['id']}`: {x['reason']}" for x in results["skipped"]]
    return "\n".join(lines) + "\n"


def _diagnostics_section(diagnostics: dict) -> list[str]:
    """Schema and validation failures per page and attempt (field paths and
    Pydantic messages; no page text)."""
    import re as _re

    lines = ["## Schema and validation diagnostics (AI)", ""]
    if not diagnostics:
        return lines + ["No diagnostics recorded."]
    paths: Counter = Counter()
    for diag in diagnostics.values():
        for attempt in diag.get("attempts", []):
            for error in attempt.get("schema_errors") or []:
                paths[_re.sub(r"\.\d+", ".*", error)] += 1
    lines += ["Most frequent schema errors (all pages and attempts; list indices shown as `*`):", ""]
    lines += [f"- {n} × `{error}`" for error, n in paths.most_common(15)] or ["- none"]
    lines += ["", "Per page (attempt: schema valid / evidence valid; first errors):", ""]
    for page, diag in diagnostics.items():
        parts = []
        for a in diag.get("attempts", []):
            bits = [f"attempt {a.get('attempt')}"]
            if a.get("provider_error"):
                bits.append(f"provider_error={a['provider_error']}")
            else:
                bits.append(f"schema={'ok' if a.get('schema_valid') else 'invalid'}")
                if a.get("schema_errors"):
                    bits.append(f"{a.get('schema_error_count')} errors, e.g. " + "; ".join(
                        f"`{e}`" for e in a["schema_errors"][:3]))
                if a.get("evidence_valid") is not None:
                    bits.append(f"evidence={'ok' if a['evidence_valid'] else 'issues: ' + ', '.join(a.get('issue_codes', [])[:3])}")
            parts.append(" ".join(bits))
        lines.append(f"- `{page}`: " + " | ".join(parts) if parts else f"- `{page}`: no model call")
    return lines


# --------------------------------------------------------------------------- main
def _dirty() -> bool:
    import subprocess

    try:
        out = subprocess.run(["git", "status", "--porcelain", "--untracked-files=no"], cwd=EVAL_DIR,
                             capture_output=True, text=True, timeout=10).stdout
    except (OSError, subprocess.SubprocessError):
        return False
    return bool(out.strip())


def _meta() -> dict:
    return {"generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "commit": _commit(), "dirty": _dirty(), "python": platform.python_version()}


def _write(path_dir, name: str, results: dict, report: str, *, overwrite: bool = False) -> None:
    # Earlier reports are baselines: never replace one unless asked to.
    for existing in (path_dir / name, path_dir / "REPORT.md"):
        if existing.exists() and not overwrite:
            sys.exit(f"{existing} exists; choose a new --out-dir (or pass --overwrite).")
    path_dir.mkdir(parents=True, exist_ok=True)
    (path_dir / name).write_text(json.dumps(results, indent=2, default=str, ensure_ascii=False) + "\n",
                                 encoding="utf-8", newline="\n")
    (path_dir / "REPORT.md").write_text(report, encoding="utf-8", newline="\n")
    sys.stdout.buffer.write(report.encode("utf-8"))


async def compare_with_ai(rows: list[dict], skipped: list[dict], provider: Any, ledger: Any, *,
                          model: str, explain: bool = True, limit: int = 0) -> dict:
    """Run the AI extractor on the gold rows and score both extractors on the
    rows the AI run completed."""
    from eval.run_eval import run_ai_rows

    status = await run_ai_rows(rows, provider, ledger, limit=limit, explain=explain)
    paired = [r for r in rows if r.get("ai")]
    return {
        **_meta(), "model_requested": model, "mode": ledger.mode, "ai_status": status, "skipped": skipped,
        "ai_not_run": [{"id": r["id"], "reason": r["ai_not_run"]} for r in rows if r.get("ai_not_run")],
        "deterministic": score_gold(paired, "det"),
        "ai": score_gold(paired, "ai"),
        "ai_only": ai_only_metrics(paired),
        "diagnostics": {r["id"]: r["ai"].get("diagnostics") for r in paired if r["ai"].get("diagnostics")},
        "budget": ledger.summary(),
        "calls": ledger.records(),
    }


MANIFESTS = {"gold": GOLD_MANIFEST, "synthetic": DATASET_DIR / "synthetic.jsonl"}


async def main_async(args: argparse.Namespace) -> None:
    rows, skipped = load_gold(read_jsonl(MANIFESTS[args.dataset]))
    base = RESULTS_DIR / args.out_dir if args.out_dir else GOLD_RESULTS
    if not args.ai:
        results = {**_meta(), "dataset": args.dataset, **score_gold(rows, "det"), "scored_rows": len(rows),
                   "skipped": skipped}
        _write(base, "deterministic.json", results, render(results), overwrite=args.overwrite)
        return

    from app.ai.providers import ProviderError
    from app.core.config import get_settings
    from eval.budget import BudgetLedger, build_eval_provider

    settings = get_settings()
    ledger = BudgetLedger(cap_usd=args.max_cost_usd)
    try:
        provider = build_eval_provider(settings, ledger)
    except ProviderError as error:
        sys.exit(str(error))
    model = settings.ai_model if ledger.mode != "local" else settings.openai_compat_model
    results = await compare_with_ai(rows, skipped, provider, ledger, model=model,
                                    explain=settings.ai_explanations_enabled, limit=args.limit)
    results["dataset"] = args.dataset
    out_dir = base / ("local" if ledger.mode == "local" else "ai")
    _write(out_dir, "comparison.json", results, render_comparison(results), overwrite=args.overwrite)


def main() -> None:
    parser = argparse.ArgumentParser(description="Score ANSME on the reviewed gold subset.")
    parser.add_argument("--ai", action="store_true", help="also run the AI-assisted extractor (billed)")
    parser.add_argument("--max-cost-usd", type=float, default=2.0, help="hard cap on estimated AI spend")
    parser.add_argument("--limit", type=int, default=0, help="AI-run at most this many pages")
    parser.add_argument("--dataset", choices=sorted(MANIFESTS), default="gold", help="manifest to score")
    parser.add_argument("--out-dir", default="", help="directory under eval/results/ (default: gold/)")
    parser.add_argument("--overwrite", action="store_true", help="replace existing report files")
    asyncio.run(main_async(parser.parse_args()))


if __name__ == "__main__":
    main()
