# ANSME extraction evaluation

This compares the deterministic extractor with the AI-assisted extractor on
labelled product pages. The latest results are in [results/REPORT.md](results/REPORT.md),
and the raw numbers are in [results/latest.json](results/latest.json).

## Dataset (54 pages)

| Split | Pages | Source of the HTML | Source of the labels | What is labelled |
|---|---|---|---|---|
| synthetic | 26 | `fixtures/synthetic/*.html`, committed and fictional, each marked `<meta name="ansme-eval" content="synthetic">` | Constructed: the page is rendered from the labels | title, brand, price, currency, rating, review count, specifications, requirement statuses |
| live | 28 (7 Shopify stores × 4) | `snapshots/`, **git-ignored**; only the URL and SHA-256 are committed | The store's own Shopify product JSON (`<product>.js`, `/meta.json`), independent of ANSME's parser | title, brand (`vendor`), price (first available variant), currency |

The synthetic pages vary the layout (JSON-LD, microdata, Open Graph only, and text only). They also contain adversarial cases:
- negation ("not dishwasher safe");
- contradictions;
- missing or unavailable prices;
- strike-through MRP prices;
- European number formats;
- mixed currencies;
- prompt injection in visible text and in HTML comments;
- seller claims such as "Our customers rated us 5 stars!", where the correct rating label is *absent*.

They test behaviour on purpose-built cases. They do not measure accuracy on real retailers.

**Label rules.** A field missing from `labels` is unlabelled and is not scored. A field set to `null` means "absent from the page", and the extractor is correct only if it also returns nothing.

**Label corrections (2026-12-11, approved by the project owner).**
- `syn-10-table-specs`, requirement "120 hz": `unknown` → `not_met`. The page states "Refresh rate 60 Hz". The keyword-only matcher could never output `not_met`, so the wrong label went unnoticed until numeric matching was added.
- boAt gold rows keep the canonical brand `boAt` as the label. The page's raw declared value (`boAtlifestylein`, the Shopify vendor account) is recorded in `source_values`. An extractor that returns it is still scored **wrong**, but the report flags it as "the page's raw declared value".
- `extra-adafruit-02` (gold), `specifications`: `{}` → `PCB Dimensions` and `Weight`. They are listed under the page's "Technical Details". The original label assumed specs only come from tables. The change is recorded in the row's `annotation_changes`. **Caveat:** these values were found by the new list extractor before the label was changed, so this row's spec precision is partly circular.

**Live labels are unreviewed drafts** (`label_status: needs_human_review`). Known label noise:
- Shopify `vendor` is sometimes an internal account name (`boAtlifestylein`) rather than the visible brand.
- Some JSON titles include the colourway while the page heading does not (allbirds).
- The sample includes non-physical items (gift codes, a membership, tree-planting) because products were sampled evenly across each sitemap.

Review a sample before relying on the live numbers.

## Running

From `backend/`:

```sh
python -m eval.build_synthetic       # regenerate synthetic fixtures + manifest
python -m eval.fetch_snapshots       # re-snapshot live pages (robots.txt, 1 req/s)
python -m eval.run_eval              # deterministic only (free)
python -m eval.run_eval --ai --max-cost-usd 5   # also AI-assisted (billed)
```

`fetch_snapshots` behaves as follows:
- It uses ANSME's production SSRF-safe fetcher and honest user agent.
- It checks robots.txt for each page and label URL.
- It records a page that is blocked, disallowed or fails with that status instead of skipping it silently.

A fresh fetch produces new SHA-256s. Pages change, so live numbers are only comparable when run against the same snapshots.

`run_eval --ai` behaves as follows:
- It requires `AI_PROVIDER=anthropic`, plus credentials (`ant auth login`, or set `ANTHROPIC_API_KEY`). Other providers are refused because their calls cannot be metered against the cap.
- It calls the production `enrich_product` path, then the production explanation step (`explain_decision`) on the deterministic verdict, as `/analyze` does.
- It writes to `results/ai/`, so it never overwrites the deterministic baseline in `results/`.
- Every model call goes through a metered client (`eval/budget.py`). Extraction, repair and explanation calls all count against the one `--max-cost-usd` cap:
  - SDK retries are off, so each HTTP attempt is metered.
  - Before each call, its worst case is reserved: request bytes stand in for input tokens, plus `max_tokens` of output. The call is refused if the cap could be exceeded.
  - After each call, the response's real usage is charged before its stop reason is checked. Refusals, truncations and invalid JSON are all counted.
  - A call that fails without a response (timeout, connection drop, 5xx) is charged its worst case. Requests rejected with a 4xx are charged $0.
  - Server-side model fallback is removed from every request. A fallback model is picked by the server after the call starts, so its price could not be checked in advance. With fallback off, a call can only bill the requested model, and that model's price is checked before the run starts (an unpriced model refuses to start). Refusals are therefore measured as refusals, whereas production would retry them on the fallback model.
  - The model in every response is recorded. A response from any other model fails closed: the call is charged (at its worst case if that model has no price) and the run stops (`model_substitution`).
- A page that the cap cuts off part-way is dropped and listed as not run, along with every page after it.

## Metrics

| Metric | Definition |
|---|---|
| field accuracy | exact match after normalisation; price to the cent, rating within 0.05 |
| wrong value | confident wrong answers (non-empty and incorrect). A missing value is safer, because the verdict treats it as unknown |
| title token F1 | partial credit for titles |
| price matches any variant | live only: the price equals some variant's price |
| specification recall | labelled specs found with a matching name and containing the value |
| requirement status accuracy | per requirement, against `met`/`not_met`/`contradicted`/`unknown`. The lexical matcher can only output `met` or `unknown` |
| quote validity | AI only: valid quotes / quotes returned, before sanitising |
| unsupported-claim rate | AI only: claims that failed grounding / all claims, before sanitising |
| latency | deterministic: parse time only, with no network. AI: the full workflow, including repairs |
| cost | AI only: estimated from token usage and the price table in `app/ai/providers.py` |

## Decision-quality benchmark

`python -m eval.run_decisions [--out results/decisions/NAME]` scores extraction choices, requirement status, verdicts and winners on fictional labelled cases in `eval/decisions/`. `baseline/` is the code before the 2.0 decision work, `fresh-first-run/` is the first run on cases written after the rules, and `final/` is the current code. Dev and holdout cases were visible while the rules were written.

`python -m eval.run_retrieval [--model DIR]` compares ways of finding the closest passage. `--model` needs `onnxruntime`, `tokenizers`, `numpy` and an ONNX copy of bge-small-en-v1.5, none of which the app uses.

## Results history

All runs use the same 54 pages. Improvements below were found and checked on this set, so they are not independent validation.

| File | Code | Deterministic requirement confusion (synthetic) |
|---|---|---|
| [results/REPORT.md](results/REPORT.md), [latest.json](results/latest.json) (baseline) | commit `3518cba` (price-threshold and negation fixes already applied) | contradicted → met 1, → unknown 1 |
| [results/after-numeric-fix.md](results/after-numeric-fix.md), [.json](results/after-numeric-fix.json) | numeric requirement matching on top of `5407942` | contradicted → unknown 2 |

The numeric change alters no extraction field metric. The keyword baseline only outputs `met`/`unknown`, so the number of correct `not_met` results it produces is not visible in this table.

## Reviewed gold subset

`dataset/gold.jsonl` holds 39 rows: 34 scored product pages from 11 stores and 5 excluded rows (a membership, a gift code, two tree-planting packages, a category page).

- 24 pages come from the live Shopify set. The draft labels were corrected: the brand "boAtlifestylein" became "boAt", colourway and base titles are both accepted, and prices that are not in the static HTML are noted.
- 10 pages come from four non-Shopify stores: Adafruit, SparkFun, IKEA Estonia and books.toscrape.com.
- `fetch_extra.py` snapshots the non-Shopify pages into `dataset/extra.jsonl`. Three Decathlon pages returned HTTP 403 and are recorded as failures.
- **The labels were reviewed by the assistant (Claude) against each snapshot and are not yet confirmed by a human.**

```bash
python -m eval.fetch_extra   # snapshot the non-Shopify pages (needs network)
python -m eval.run_gold      # writes results/gold/deterministic.json and REPORT.md
python -m eval.run_gold --ai --max-cost-usd 5   # billed: writes results/gold/ai/comparison.json and REPORT.md
```

Deterministic requirement statuses in `run_gold` come from the production function `analysis_engine.assess_requirement`. It reads the title, the description and the extracted specifications (not the general page body, which also carries other products). `run_eval.py` keeps the original keyword-only baseline, so its committed reports remain comparable with each other. Since the requirement score changed to `met / (met + not_met)` (2026-12-11), the baseline decides "met" from the counts (`requirement_summary.met == total`), not from a score of 10, so it still means "every keyword found". Note that `run_eval.py` writes to `eval/results/` directly; the Phase 2 re-run was redirected to `results/phase2/final/keyword-baseline/` to keep the committed report.

The gold scorer reports, per field:

- precision, recall and F1;
- unknown rate (no value returned);
- confidently wrong (a wrong value returned).

It also reports:

- spec recall, and spec precision on rows labelled exhaustively;
- requirement status precision and recall through the production numeric and keyword path.

`run_gold --ai` runs the same metered AI extractor and explanation step on the gold pages. It then scores both extractors with the same function, on exactly the pages the AI run completed.

The report has four separate sections:
1. Extraction accuracy.
2. Requirement accuracy.
3. Quote validity and unsupported claims (AI only).
4. Explanation grounding (AI only).

Explanation outcomes are reported as one of:
- `accepted`;
- `accepted_after_retry`;
- `grounding_failed` (the call returned, but no draft passed the check);
- `provider_error:<code>` (the call failed, so no draft was checked);
- `not_attempted`.

Explanation latency is reported separately, and it is also included in each page's AI latency.

## Local-model results (not Anthropic)

To measure without API spend, `--ai` also accepts `AI_PROVIDER=openai_compatible`, but only on a loopback base URL; a remote endpoint is refused because it could bill without being metered. Calls are recorded at $0 with the same phase tags, error codes and model-substitution check. Results go to `results/local/` and `results/gold/local/`, separate from the Anthropic folders (`results/ai/`, `results/gold/ai/`).

Run on 2026-12-11 ([results/gold/local/REPORT.md](results/gold/local/REPORT.md)):

| | |
|---|---|
| Model | `llama3.2` 3.2B, Q4_K_M (GGUF), served by Ollama 0.40.21 as `ansme-llama3.2-16k` (`num_ctx` 16384) |
| Hardware | Laptop: Intel i7-13620H, 16 GB RAM, NVIDIA RTX 3050 6 GB (model and context use about 4 GB of VRAM) |
| Settings | `AI_MAX_CONTENT_CHARS=24000`, `AI_MAX_OUTPUT_TOKENS=4096`, `AI_TIMEOUT_SECONDS=300`, one repair round |
| Gold pages | 34, all completed; 88 calls; 46 minutes |

Gold-subset results:

- **Workflow:** 20 of 34 extractions **failed**: no schema-valid output, even after the repair round. Every page needed a repair round.
- **Fields:** with so many failures, the fields the AI may fill (it fills gaps only) came out identical to the deterministic extractor. Spec precision on the exhaustively labelled rows was 11.8%, against 14.3% deterministic.
- **Quotes:** 43 of 47 quotes were verbatim (91.5%). 15 of 41 claims were unsupported (36.6%) and were removed before use.
- **Requirements:** the model's own assessments were 11.1% accurate (88.9% unknown), against 61.1% for the deterministic matcher. Failed pages count as unknown here, whereas production would fall back to the deterministic matcher on them.
- **Confidently wrong requirement statuses:** 0.
- **Explanations:** 14 attempted. 8 were accepted first time and 1 after a retry. 5 failed the grounding check and the deterministic text was kept.
- **Latency per page:** p50 29 s, p95 221 s.

A 3B quantised model is too small for this strict evidence schema. Validation did its job (nothing ungrounded reached a verdict), but the model adds little here. These numbers say nothing about Claude's performance; the Anthropic evaluation has not been run.

## Not measured

- **Review sentiment.** ANSME collects no review text, so no sentiment claim is evaluated or made.
- Rating, review count, specifications and requirements on live pages, which are unlabelled.
