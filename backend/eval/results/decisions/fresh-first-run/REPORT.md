# Decision-quality benchmark

Commit `7686c41`. Fictional, assistant-labelled cases; see `eval/decisions/`. They measure behaviour on purpose-built hard cases, not real-shop accuracy.

| Suite | Dev | Holdout | Fresh |
|---|---|---|---|
| category | 5/10 (50%) | 3/6 (50%) | - |
| extraction_fields | 26/26 (100%) | 20/20 (100%) | - |
| no_false_credit | 28/28 (100%) | 19/19 (100%) | 23/27 (85%) |
| order_consistency | 7/7 (100%) | 5/5 (100%) | - |
| pairwise | 5/7 (71%) | 4/5 (80%) | - |
| requirement_status | 42/42 (100%) | 28/28 (100%) | 34/42 (81%) |
| verdict | 3/8 (38%) | 2/6 (33%) | - |

Precision of `met`: 0.8974. Mean parse time: 38.44 ms per page. Peak Python memory: 26.0 MB.

## By type

| Type | Correct |
|---|---|
| extraction_fields/currency | 4/4 |
| extraction_fields/identity | 6/6 |
| extraction_fields/price | 9/9 |
| extraction_fields/rating | 14/14 |
| extraction_fields/stock | 8/8 |
| extraction_fields/variant | 5/5 |
| requirement_status/equivalence | 15/17 |
| requirement_status/keyword_trap | 18/20 |
| requirement_status/listing_denial | 22/24 |
| requirement_status/numeric | 24/25 |
| requirement_status/undecidable | 8/9 |
| requirement_status/user_negation | 17/17 |

## Failures (32)

- `requirement_status` [fresh] f-10: expected not_met, got met
- `no_false_credit` [fresh] f-10: expected no credit, got 10.0
- `requirement_status` [fresh] f-12: expected not_met, got unknown
- `requirement_status` [fresh] f-21: expected unknown, got met
- `no_false_credit` [fresh] f-21: expected no credit, got 10.0
- `requirement_status` [fresh] f-22: expected unknown, got met
- `no_false_credit` [fresh] f-22: expected no credit, got 10.0
- `requirement_status` [fresh] f-30: expected met, got unknown
- `requirement_status` [fresh] f-34: expected met, got unknown
- `requirement_status` [fresh] f-35: expected met, got unknown
- `requirement_status` [fresh] f-42: expected unknown, got met
- `no_false_credit` [fresh] f-42: expected no credit, got 10.0
- `verdict` [dev] v-02 (two reviews cannot support a strong verdict): expected ['CONSIDER'], got WORTH IT
- `verdict` [dev] v-03 (mediocre rating from many buyers): expected ['CONSIDER', 'SKIP'], got WORTH IT
- `verdict` [dev] v-04 (terrible rating; being cheap does not fix it): expected ['SKIP'], got CONSIDER
- `verdict` [dev] v-05 (25% above the stated maximum): expected ['CONSIDER', 'SKIP'], got WORTH IT
- `verdict` [dev] v-06 (fails the only requirement): expected ['SKIP'], got WORTH IT
- `verdict` [holdout] v-09 (four reviews): expected ['CONSIDER'], got WORTH IT
- `verdict` [holdout] v-10 (poor rating): expected ['SKIP'], got CONSIDER
- `verdict` [holdout] v-11 (fails the only requirement): expected ['SKIP'], got WORTH IT
- `verdict` [holdout] v-12 (meets most but misses one stated requirement): expected ['CONSIDER'], got WORTH IT
- `pairwise` [dev] c-02 (one checked requirement must not beat three of four): expected ['product_b', 'tie'], got product_a
- `pairwise` [dev] c-03 (two reviews are known to be unreliable): expected ['product_b', 'tie'], got product_a
- `pairwise` [holdout] c-11 (three reviews): expected ['product_b', 'tie'], got product_a
- `category` [dev] Apple MacBook Air M3: expected Electronics, got Books
- `category` [dev] Ruled Notebook 200 pages: expected Other, got Books
- `category` [dev] Leather address organiser: expected Other, got Fashion
- `category` [dev] Digital clamp meter: expected Other, got Home
- `category` [dev] Condenser microphone stand: expected Other, got Electronics
- `category` [holdout] Samsung Chromebook 14: expected Electronics, got Books
- `category` [holdout] Homeopathic drops: expected Other, got Home
- `category` [holdout] Bookends, pair: expected Other, got Books
