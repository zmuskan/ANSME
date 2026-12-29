# Decision-quality benchmark

Commit `be7adb6`. Fictional, assistant-labelled cases; see `eval/decisions/`. They measure behaviour on purpose-built hard cases, not real-shop accuracy.

| Suite | Dev | Holdout | Fresh |
|---|---|---|---|
| category | 10/10 (100%) | 6/6 (100%) | - |
| extraction_fields | 26/26 (100%) | 20/20 (100%) | - |
| no_false_credit | 28/28 (100%) | 19/19 (100%) | 26/27 (96%) |
| order_consistency | 7/7 (100%) | 5/5 (100%) | - |
| pairwise | 7/7 (100%) | 5/5 (100%) | - |
| requirement_status | 42/42 (100%) | 28/28 (100%) | 41/42 (98%) |
| verdict | 8/8 (100%) | 6/6 (100%) | - |

Precision of `met`: 0.9744. Mean parse time: 46.62 ms per page. Peak Python memory: 26.0 MB.

## By type

| Type | Correct |
|---|---|
| extraction_fields/currency | 4/4 |
| extraction_fields/identity | 6/6 |
| extraction_fields/price | 9/9 |
| extraction_fields/rating | 14/14 |
| extraction_fields/stock | 8/8 |
| extraction_fields/variant | 5/5 |
| requirement_status/equivalence | 17/17 |
| requirement_status/keyword_trap | 20/20 |
| requirement_status/listing_denial | 24/24 |
| requirement_status/numeric | 25/25 |
| requirement_status/undecidable | 8/9 |
| requirement_status/user_negation | 17/17 |

## Failures (2)

- `requirement_status` [fresh] f-42: expected unknown, got met
- `no_false_credit` [fresh] f-42: expected no credit, got 10.0
