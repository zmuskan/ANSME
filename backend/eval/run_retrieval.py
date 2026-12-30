"""
Passage retrieval for unverified requirements: BM25, BM25 + trigrams, and a
local embedding model, on labelled queries over the synthetic pages.

    python -m eval.run_retrieval
    python -m eval.run_retrieval --model DIR   # model.onnx + tokenizer.json;
                                               # needs onnxruntime, tokenizers, numpy

The embedding model is only an experiment here; the app does not depend on it.
"""

from __future__ import annotations

import argparse
import math
import os
import time

os.environ.setdefault("DATABASE_URL", "sqlite://")

from app.services.passages import MIN_SCORE, page_passages, rank_passages
from app.services.product_extractor import _parse_product_page
from eval.common import EVAL_DIR, RESULTS_DIR, SYNTHETIC_MANIFEST, read_jsonl

# (page, query, text the right passage contains; None = the page has no answer)
QUERIES = [
    ("syn-01", "stays cold all day", "Keeps drinks cold"), ("syn-01", "won't leak in my bag", "Leak-proof"),
    ("syn-01", "metal bottle", "stainless steel"), ("syn-02", "folds up small", "Foldable"),
    ("syn-02", "blocks out noise", "noise cancellation"), ("syn-02", "long playtime", "40 hours"),
    ("syn-03", "turns itself off", "shut-off"), ("syn-04", "dimmable", "dimmer"),
    ("syn-04", "adjustable brightness", "brightness levels"), ("syn-05", "remote", "Remote control"),
    ("syn-07", "packable", "Packs into"), ("syn-07", "rainproof", "waterproof for heavy rain"),
    ("syn-08", "can go in the oven", "oven safe"), ("syn-09", "charges quickly", "fast charging"),
    ("syn-10", "comes with a wall bracket", "Wall mount"), ("syn-10", "smooth motion", "Refresh rate"),
    ("syn-11", "easy cleaning", "Hand wash"), ("syn-13", "oven safe", "500 °F"),
    ("syn-14", "won't slide around", "Non-slip"), ("syn-14", "latex allergy", "latex"),
    ("syn-15", "fits my laptop", "laptop sleeve"), ("syn-15", "protection from rain", "rain cover"),
    ("syn-16", "digital display", "Digital touch panel"), ("syn-18", "scratch resistant glass", "Sapphire"),
    ("syn-18", "swimming", "Water resistance"), ("syn-19", "back support", "lumbar"),
    ("syn-20", "calls", "Microphone"), ("syn-21", "opens with one hand", "One-hand"),
    ("syn-21", "baby can sleep flat", "flat recline"), ("syn-22", "quiet clicking", "Silent clicks"),
    ("syn-22", "rechargeable", "AA battery"), ("syn-23", "charging dock", "Wall dock"),
    ("syn-24", "front loader", "front and top load"), ("syn-24", "safe for wool sweaters", "wool"),
    ("syn-25", "groundsheet", "Footprint"), ("syn-26", "contains fluoride", "Fluoride-free"),
    ("syn-01", "voice assistant", None), ("syn-08", "bluetooth", None), ("syn-11", "engraving", None),
    ("syn-14", "machine washable", None), ("syn-18", "leather strap", None), ("syn-25", "solar panel", None),
]


def embedder(directory: str):
    import numpy as np
    import onnxruntime
    from tokenizers import Tokenizer

    tokenizer = Tokenizer.from_file(f"{directory}/tokenizer.json").compile()
    session = onnxruntime.InferenceSession(f"{directory}/model.onnx")
    names = {item.name for item in session.get_inputs()}

    def encode(texts: list[str]):
        vectors = []
        for text in texts:
            encoding = tokenizer.encode(text)
            feed = {"input_ids": encoding.ids, "attention_mask": encoding.attention_mask, "token_type_ids": encoding.type_ids}
            output = session.run(None, {k: np.array([v], dtype=np.int64) for k, v in feed.items() if k in names})[0][0, 0]
            vectors.append(output / np.linalg.norm(output))
        return np.array(vectors)

    def rank(query: str, passages: list[str]) -> list[tuple[float, str]]:
        q = encode(["Represent this sentence for searching relevant passages: " + query])[0]
        scores = encode(passages) @ q
        return sorted(zip(map(float, scores), passages), key=lambda item: -item[0])

    return rank


def fuse(*rankers):
    def rank(query: str, passages: list[str]) -> list[tuple[float, str]]:
        scores = dict.fromkeys(passages, 0.0)
        for ranker in rankers:
            for position, (_, passage) in enumerate(ranker(query, passages)):
                scores[passage] += 1 / (60 + position)
        return sorted(((score, passage) for passage, score in scores.items()), key=lambda item: -item[0])
    return rank


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model")
    args = parser.parse_args()
    pages = {}
    for row in read_jsonl(SYNTHETIC_MANIFEST):
        parsed = _parse_product_page((EVAL_DIR / row["file"]).read_text(encoding="utf-8"), row["url"])
        pages[row["id"][:6]] = page_passages(parsed["cleaned_content"], parsed["specifications"], parsed["description"])
    methods = {"BM25": lambda q, p: rank_passages(q, p, trigrams=False), "BM25 + trigrams (used)": rank_passages}
    if args.model:
        methods["bge-small-en-v1.5"] = embedder(args.model)
        methods["BM25 + trigrams + bge (rank fusion)"] = fuse(rank_passages, methods["bge-small-en-v1.5"])
    answerable = [q for q in QUERIES if q[2]]
    for page, _, answer in answerable:
        assert any(answer.lower() in p.lower() for p in pages[page]), (page, answer)
    lines = ["# Passage retrieval for unverified requirements", "",
             f"{len(answerable)} labelled queries over {len(pages)} synthetic pages "
             f"({sum(map(len, pages.values()))} passages), plus {len(QUERIES) - len(answerable)} queries with no answer. "
             "Assistant-labelled, one relevant passage type per query.", "",
             "| Method | P@1 | Recall@3 | MRR | nDCG@5 | ms per query |", "|---|---|---|---|---|---|"]
    for name, rank in methods.items():
        p1 = r3 = mrr = ndcg = 0.0
        start = time.perf_counter()
        for page, query, answer in answerable:
            ranked = [score > 0 and answer.lower() in passage.lower() for score, passage in rank(query, pages[page])]
            position = ranked.index(True) + 1 if True in ranked else None
            if position:
                p1 += position == 1
                r3 += position <= 3
                mrr += 1 / position
                ndcg += 1 / math.log2(position + 1) if position <= 5 else 0
        elapsed = (time.perf_counter() - start) * 1000 / len(answerable)
        n = len(answerable)
        lines.append(f"| {name} | {p1 / n:.2f} | {r3 / n:.2f} | {mrr / n:.2f} | {ndcg / n:.2f} | {elapsed:.1f} |")
    shown = right = wrong_unanswerable = 0
    for page, query, answer in QUERIES:
        ranked = rank_passages(query, pages[page])
        if ranked and ranked[0][0] >= MIN_SCORE:
            shown += 1
            right += bool(answer and answer.lower() in ranked[0][1].lower())
            wrong_unanswerable += answer is None
    lines += ["", f"With the display threshold ({MIN_SCORE}), a passage is shown for {shown} of {len(QUERIES)} queries and is the "
              f"right one {right} times. It is shown for {wrong_unanswerable} of {len(QUERIES) - len(answerable)} queries with no answer."]
    report = "\n".join(lines) + "\n"
    print(report)
    if args.model:
        (RESULTS_DIR / "decisions" / "retrieval.md").write_text(report, encoding="utf-8")


if __name__ == "__main__":
    main()
