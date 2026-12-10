"""Shared paths, manifest I/O and scoring helpers for the ANSME evaluation."""

from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from pathlib import Path
from typing import Any, Iterable

EVAL_DIR = Path(__file__).resolve().parent
DATASET_DIR = EVAL_DIR / "dataset"
SYNTHETIC_DIR = EVAL_DIR / "fixtures" / "synthetic"
SNAPSHOT_DIR = EVAL_DIR / "snapshots"  # git-ignored: live retailer HTML is never committed
RESULTS_DIR = EVAL_DIR / "results"

SYNTHETIC_MANIFEST = DATASET_DIR / "synthetic.jsonl"
LIVE_MANIFEST = DATASET_DIR / "live.jsonl"

# Label convention: a key that is *missing* from ``labels`` is unlabelled and
# is not scored. A key whose value is ``null`` is labelled "absent from the
# page"; an extractor scores correctly on it only by also returning nothing.
SCALAR_FIELDS = ("title", "brand", "price", "price_currency", "rating", "review_count")


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def write_jsonl(path: Path, rows: Iterable[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = "".join(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n" for row in rows)
    path.write_text(text, encoding="utf-8", newline="\n")


def norm_text(value: Any) -> str:
    text = unicodedata.normalize("NFKC", str(value or "")).casefold()
    text = re.sub(r"[‘’“”\"'`]", "", text)
    return re.sub(r"[^\w]+", " ", text).strip()


def token_f1(predicted: Any, expected: Any) -> float:
    p, e = norm_text(predicted).split(), norm_text(expected).split()
    if not p or not e:
        return float(p == e)
    common = 0
    remaining = list(e)
    for token in p:
        if token in remaining:
            remaining.remove(token)
            common += 1
    if not common:
        return 0.0
    precision, recall = common / len(p), common / len(e)
    return 2 * precision * recall / (precision + recall)


def field_correct(field: str, predicted: Any, expected: Any) -> bool:
    """Exact-match rule per field. ``expected is None`` means absent on the page."""
    if expected is None:
        return predicted in (None, "", [])
    if predicted in (None, ""):
        return False
    if field in ("price", "rating"):
        try:
            p, e = float(predicted), float(expected)
        except (TypeError, ValueError):
            return False
        return abs(p - e) <= (0.011 if field == "price" else 0.051)  # to the cent / 0.05 star
    if field == "review_count":
        try:
            return int(predicted) == int(expected)
        except (TypeError, ValueError):
            return False
    if field == "price_currency":
        return str(predicted).upper() == str(expected).upper()
    return norm_text(predicted) == norm_text(expected)


def spec_recall(predicted: dict[str, str] | None, expected: dict[str, str]) -> tuple[int, int]:
    """(found, total): a labelled spec counts as found when a predicted spec with
    the same normalized name has the normalized expected value inside it."""
    predicted = {norm_text(k): norm_text(v) for k, v in (predicted or {}).items()}
    found = 0
    for name, value in expected.items():
        got = predicted.get(norm_text(name))
        if got is not None and norm_text(value) in got:
            found += 1
    return found, len(expected)


def percentile(values: list[float], q: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    index = min(len(ordered) - 1, max(0, round(q / 100 * (len(ordered) - 1))))
    return ordered[index]
