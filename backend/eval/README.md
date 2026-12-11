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
- It requires `AI_PROVIDER`, plus credentials (`ant auth login`, or set `ANTHROPIC_API_KEY`).
- It calls the production `enrich_product` path.
- It stops at the cost cap.
- Pages it did not reach are reported as not run.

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

## Results history

All runs use the same 54 pages. Improvements below were found and checked on this set, so they are not independent validation.

| File | Code | Deterministic requirement confusion (synthetic) |
|---|---|---|
| [results/REPORT.md](results/REPORT.md), [latest.json](results/latest.json) (baseline) | commit `3518cba` (price-threshold and negation fixes already applied) | contradicted → met 1, → unknown 1 |
| [results/after-numeric-fix.md](results/after-numeric-fix.md), [.json](results/after-numeric-fix.json) | numeric requirement matching on top of `5407942` | contradicted → unknown 2 |

The numeric change alters no extraction field metric. The keyword baseline only outputs `met`/`unknown`, so the number of correct `not_met` results it produces is not visible in this table.

## Not measured

- **Review sentiment.** ANSME collects no review text, so no sentiment claim is evaluated or made.
- Rating, review count, specifications and requirements on live pages, which are unlabelled.
