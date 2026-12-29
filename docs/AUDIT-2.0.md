# ANSME engineering audit

> Describes the code at `2059c07`, before the 2.0 decision work. Bugs 1 to 19 are fixed and covered by tests; results are in `backend/eval/results/decisions/`.

Audited at commit `2059c07`. Every defect below was reproduced by running the code, and the ones marked with a case id are in the [decision benchmark](../backend/eval/decisions/). Baseline numbers: [`eval/results/decisions/baseline`](../backend/eval/results/decisions/baseline/REPORT.md).

## Lifecycle and where wrong information enters

| Stage | Code | How it can go wrong today |
|---|---|---|
| Request | `schemas/analyze.py` | Requirements are one free-text string. Nothing marks a must-have, a preference or something the buyer does not want. |
| Fetch | `product_extractor._fetch_html`, `url_safety` | Sound: address pinning, redirect re-checks, size and time limits. No retry on a brief network failure. |
| Identification | `_choose_schema_product` | Outside Amazon the first JSON-LD product wins, even when it is an accessory (`id-01`–`id-03`). |
| Variant | `_schema_price_details` | The variant in the URL is ignored, so another variant's price is used (`var-01`). `ProductGroup` prices are lost (`var-02`). |
| Extraction | `_extract_price_details`, `_to_rating`, `_to_count` | See correctness bugs 3–7. |
| Requirement matching | `analysis_engine` | See bugs 8–12. |
| Verdict | `verdict_engine` | Requirements never reach it. See bugs 13–15. |
| Comparison | `comparison_engine` | A product that fails every requirement can win. See bugs 16–17. |
| Evidence | `analysis_engine`, `ai/validation.py` | Requirement excerpts are traceable. Price, rating and brand carry no source, and disagreements between a page's own sources are not detected. |
| Persistence | `repositories/` | Price history is looked up by analysis id, so it always holds exactly one point (bug 18). |

## Strengths worth keeping

- Decisions are deterministic, and the AI layer is optional, quote-validated and never sets a verdict.
- Unknown data is treated as unknown, not zero.
- Strong request-forgery protection, rate limits, bounded inputs, idempotent migrations.
- Numeric requirements are compared by value, with unit conversion.
- 389 backend tests pass. They cover security and the AI layer well, but no labelled decision-quality cases existed.

## Correctness bugs

| # | Defect | Effect | Cases |
|---|---|---|---|
| 1 | First JSON-LD product is used | Wrong title, price and rating | `id-*` |
| 2 | URL variant ignored; `ProductGroup` unsupported | Wrong or missing price | `var-*` |
| 3 | Out-of-stock offers are dropped, then page-wide text is searched | A related product's price is used. Stock status is never reported. | `oos-*` |
| 4 | Monthly instalments and list prices are read as the price | Price wrong by 20 times or more | `pr-01`, `pr-02`, `pr-06` |
| 5 | Related-product blocks are searched for prices | Accessory price is used | `pr-03`, `pr-08` |
| 6 | Any Amazon domain defaults to INR | amazon.com prices become rupees | `pr-04`, `pr-07` |
| 7 | `bestRating` ignored; `4,2`, `1.234`, `1.2K` misread; 0 reviews gives a 0.0 rating | 4.2 out of 10 becomes 4.2 stars | `rt-*` |
| 8 | "no camera" is split into "no" and "camera" | Buyer gets 10/10 for the thing they excluded | `neg-*` |
| 9 | An explicit denial is only "unknown" | "Not waterproof" does not count against a waterproof requirement | `deny-*` |
| 10 | Broad synonyms and word-by-word matching | "gaming laptop" is satisfied by a board game | `kw-*` |
| 11 | Missing units (inch mark, MP, dB, rpm, years); shipping weight mixed with weight | Checkable requirements stay unverified or match a stray word | `num-*` |
| 12 | Conditional, comparative and contradictory requirements are matched as keywords | Credit for questions one listing cannot answer | `und-*` |
| 13 | Verdict ignores requirements | WORTH IT for a product that fails the only requirement | `v-06`, `v-11` |
| 14 | Verdict ignores review count | 5.0 from two reviews is WORTH IT | `v-02` |
| 15 | Weighted sum lets one factor hide another | A 1.2-star product is CONSIDER, and 25% over budget is WORTH IT | `v-03`–`v-05` |
| 16 | No feasibility check in comparison | The winner can fail every requirement | `c-01`, `c-08` |
| 17 | Review count ignored if either is unknown | 5.0 from two reviews beats 4.6 | `c-03` |
| 18 | Price history keyed by analysis | The price-history panel can never show a change | test |
| 19 | Category uses substring search | MacBook is a Book, "address" is Fashion, which changes comparison weights | `category` |

## Architecture, coverage and reliability

- **There is no retrieval layer.** Matching reads the title, meta description and specification rows. Text that appears only in the page body is not searched, deliberately, because it may describe other products.
- User priorities do not influence scoring. Weights depend only on category.
- Review text is not collected, so review sentiment is correctly reported as unavailable.
- Pages that need JavaScript or block automated requests cannot be read. Existing results record HTTP 403s.
- No CI is configured, so nothing runs the tests on a pull request.
- `lib/ansme.tsx` holds every frontend screen in one 1,142-line file.

## Technology decisions

| Candidate | Decision | Reason |
|---|---|---|
| Pydantic, LangGraph, OpenTelemetry-style JSON logs, Langfuse | Keep as they are | Already used; Langfuse is optional |
| BM25 with character trigrams | Added as "closest text" for unverified requirements | Written without a dependency |
| BGE or E5 embeddings | Tested, not added | bge-small ranks better (P@1 0.89 against 0.75, 36 queries) but costs 133 MB and about 90 ms per query, for a pointer that decides nothing. See `backend/eval/results/decisions/retrieval.md` |
| FAISS, Qdrant, ColBERT | No | One page has tens of passages, so an index or service adds nothing |
| Instructor, DSPy | No | The strict schema, validation and repair loop already do this |
| Ragas, DeepEval | No | They mainly score generated text, often with an LLM judge. Decisions here are deterministic and can be checked exactly. |
| Ollama, llama.cpp | Keep optional | Already supported through the OpenAI-compatible provider |

## Prioritised plan

Effort is relative: S, M or L.

| Order | Work | Effort | Accept when |
|---|---|---|---|
| 1 | Benchmark and baseline | S | Committed before engine changes |
| 2 | Extraction: identity, variant, price, rating, stock, provenance | M | Page cases ≥ 95%; the 26-page synthetic set does not regress |
| 3 | Requirements: polarity, denial, phrases, units, preferences, undecidable | L | Status ≥ 90%; false credit ≤ 5% |
| 4 | Verdict and comparison policy | M | All labelled verdicts and pairs pass; swapping products never changes the winner |
| 5 | Features: robustness, trade-offs, what to check, priorities, real price history | M | Each has tests and stated limits |
| 6 | Reliability: retry, CI | S | Tests cover them |
| 7 | Frontend redesign | L | Starts only after 1–6 pass |

**Not planned:** alternative product discovery (no free, reliable catalogue source) and review sentiment (no review text). Building either now would mean inventing data.
