# Decision-quality benchmark

Commit `2059c07`. Fictional, assistant-labelled cases; see `eval/decisions/`. They measure behaviour on purpose-built hard cases, not real-shop accuracy.

| Suite | Dev | Holdout |
|---|---|---|
| category | 5/10 (50%) | 3/6 (50%) |
| extraction_fields | 8/26 (31%) | 7/20 (35%) |
| no_false_credit | 12/28 (43%) | 4/19 (21%) |
| order_consistency | 7/7 (100%) | 5/5 (100%) |
| pairwise | 5/7 (71%) | 3/5 (60%) |
| requirement_status | 16/42 (38%) | 7/28 (25%) |
| verdict | 3/8 (38%) | 2/6 (33%) |

Precision of `met`: 0.3889. Mean parse time: 34.6 ms per page. Peak Python memory: 25.9 MB.

## By type

| Type | Correct |
|---|---|
| extraction_fields/currency | 2/4 |
| extraction_fields/identity | 0/6 |
| extraction_fields/price | 4/9 |
| extraction_fields/rating | 5/14 |
| extraction_fields/stock | 2/8 |
| extraction_fields/variant | 2/5 |
| requirement_status/equivalence | 4/10 |
| requirement_status/keyword_trap | 6/13 |
| requirement_status/listing_denial | 2/15 |
| requirement_status/numeric | 2/15 |
| requirement_status/undecidable | 5/6 |
| requirement_status/user_negation | 4/11 |

## Failures (130)

- `requirement_status` [dev] neg-01: expected not_met, got unknown
- `no_false_credit` [dev] neg-01: expected no credit, got 10.0
- `requirement_status` [dev] neg-02: expected met, got unknown
- `requirement_status` [dev] neg-03: expected not_met, got unknown
- `no_false_credit` [dev] neg-03: expected no credit, got 10.0
- `requirement_status` [dev] neg-04: expected not_met, got unknown
- `no_false_credit` [dev] neg-04: expected no credit, got 10.0
- `requirement_status` [holdout] neg-08: expected not_met, got unknown
- `no_false_credit` [holdout] neg-08: expected no credit, got 10.0
- `requirement_status` [holdout] neg-09: expected met, got unknown
- `requirement_status` [holdout] neg-10: expected not_met, got unknown
- `no_false_credit` [holdout] neg-10: expected no credit, got 10.0
- `requirement_status` [dev] deny-01: expected not_met, got unknown
- `requirement_status` [dev] deny-02: expected not_met, got unknown
- `requirement_status` [dev] deny-03: expected not_met, got unknown
- `requirement_status` [dev] deny-04: expected not_met, got unknown
- `requirement_status` [dev] deny-05: expected not_met, got met
- `no_false_credit` [dev] deny-05: expected no credit, got 10.0
- `requirement_status` [dev] deny-07: expected not_met, got unknown
- `requirement_status` [dev] deny-09: expected not_met, got met
- `no_false_credit` [dev] deny-09: expected no credit, got 10.0
- `requirement_status` [holdout] deny-10: expected not_met, got met
- `no_false_credit` [holdout] deny-10: expected no credit, got 10.0
- `requirement_status` [holdout] deny-11: expected not_met, got unknown
- `requirement_status` [holdout] deny-12: expected not_met, got unknown
- `no_false_credit` [holdout] deny-12: expected no credit, got 10.0
- `requirement_status` [holdout] deny-13: expected not_met, got met
- `no_false_credit` [holdout] deny-13: expected no credit, got 10.0
- `requirement_status` [holdout] deny-14: expected unknown, got met
- `no_false_credit` [holdout] deny-14: expected no credit, got 10.0
- `requirement_status` [holdout] deny-15: expected not_met, got unknown
- `no_false_credit` [dev] kw-01: expected no credit, got 10.0
- `no_false_credit` [dev] kw-02: expected no credit, got 10.0
- `requirement_status` [dev] kw-03: expected unknown, got met
- `no_false_credit` [dev] kw-03: expected no credit, got 10.0
- `requirement_status` [dev] kw-04: expected not_met, got unknown
- `no_false_credit` [dev] kw-04: expected no credit, got 10.0
- `requirement_status` [dev] kw-06: expected unknown, got met
- `no_false_credit` [dev] kw-06: expected no credit, got 10.0
- `requirement_status` [dev] kw-07: expected unknown, got met
- `no_false_credit` [dev] kw-07: expected no credit, got 10.0
- `no_false_credit` [dev] kw-08: expected no credit, got 10.0
- `requirement_status` [holdout] kw-09: expected unknown, got met
- `no_false_credit` [holdout] kw-09: expected no credit, got 10.0
- `no_false_credit` [holdout] kw-10: expected no credit, got 10.0
- `requirement_status` [holdout] kw-11: expected unknown, got met
- `no_false_credit` [holdout] kw-11: expected no credit, got 10.0
- `requirement_status` [holdout] kw-12: expected unknown, got met
- `no_false_credit` [holdout] kw-12: expected no credit, got 10.0
- `no_false_credit` [holdout] kw-13: expected no credit, got 10.0
- `requirement_status` [dev] num-01: expected met, got unknown
- `requirement_status` [dev] num-02: expected not_met, got unknown
- `requirement_status` [dev] num-04: expected met, got unknown
- `requirement_status` [dev] num-05: expected met, got unknown
- `requirement_status` [dev] num-06: expected not_met, got unknown
- `no_false_credit` [dev] num-06: expected no credit, got 10.0
- `requirement_status` [dev] num-07: expected met, got unknown
- `requirement_status` [dev] num-09: expected not_met, got unknown
- `no_false_credit` [dev] num-09: expected no credit, got 10.0
- `requirement_status` [holdout] num-10: expected met, got unknown
- `requirement_status` [holdout] num-11: expected met, got unknown
- `requirement_status` [holdout] num-12: expected not_met, got unknown
- `no_false_credit` [holdout] num-12: expected no credit, got 10.0
- `requirement_status` [holdout] num-13: expected met, got unknown
- `requirement_status` [holdout] num-14: expected not_met, got unknown
- `no_false_credit` [holdout] num-14: expected no credit, got 10.0
- `requirement_status` [holdout] num-15: expected met, got unknown
- `requirement_status` [dev] eq-01: expected met, got unknown
- `requirement_status` [dev] eq-02: expected met, got unknown
- `requirement_status` [dev] eq-03: expected met, got unknown
- `requirement_status` [holdout] eq-07: expected met, got unknown
- `requirement_status` [holdout] eq-08: expected met, got unknown
- `requirement_status` [holdout] eq-09: expected met, got unknown
- `no_false_credit` [dev] und-01: expected no credit, got 10.0
- `no_false_credit` [dev] und-02: expected no credit, got 10.0
- `requirement_status` [dev] und-03: expected unknown, got not_met
- `no_false_credit` [holdout] und-04: expected no credit, got 10.0
- `no_false_credit` [holdout] und-05: expected no credit, got 10.0
- `extraction_fields` [dev] id-01.title: expected Zen Phone, got Zen Case
- `extraction_fields` [dev] id-01.price: expected 699, got 9.0
- `extraction_fields` [dev] id-02.title: expected Zen Phone, got Zen Phone Pro
- `extraction_fields` [dev] id-02.price: expected 699, got 999.0
- `extraction_fields` [holdout] id-03.title: expected Steel Kettle 1.7L, got Mug Set
- `extraction_fields` [holdout] id-03.price: expected 45, got 12.0
- `extraction_fields` [dev] var-01.price: expected 899, got 699.0
- `extraction_fields` [dev] var-02.price: expected 799, got None
- `extraction_fields` [holdout] var-04.price: expected 799, got None
- `extraction_fields` [dev] oos-01.price: expected 699, got 9.99
- `extraction_fields` [dev] oos-01.availability: expected out_of_stock, got None
- `extraction_fields` [dev] oos-02.availability: expected in_stock, got None
- `extraction_fields` [holdout] oos-03.availability: expected in_stock, got None
- `extraction_fields` [holdout] oos-04.price: expected 699, got None
- `extraction_fields` [holdout] oos-04.availability: expected out_of_stock, got None
- `extraction_fields` [dev] pr-01.price: expected 699, got 29.12
- `extraction_fields` [dev] pr-02.price: expected 699, got 999.0
- `extraction_fields` [dev] pr-03.price: expected 699, got 9.99
- `extraction_fields` [dev] pr-04.price_currency: expected USD, got INR
- `extraction_fields` [holdout] pr-06.price: expected 35999, got 2999.0
- `extraction_fields` [holdout] pr-07.price_currency: expected EUR, got INR
- `extraction_fields` [holdout] pr-08.price: expected 649, got 15.0
- `extraction_fields` [dev] rt-01.rating: expected 2.1, got 4.2
- `extraction_fields` [dev] rt-02.rating: expected 4.2, got None
- `extraction_fields` [dev] rt-02.review_count: expected 1234, got 1
- `extraction_fields` [dev] rt-03.review_count: expected 1200, got 1
- `extraction_fields` [dev] rt-04.rating: expected None, got 0.0
- `extraction_fields` [holdout] rt-05.rating: expected 0.15, got 3.0
- `extraction_fields` [holdout] rt-06.rating: expected 4.4, got None
- `extraction_fields` [holdout] rt-06.review_count: expected 51, got None
- `extraction_fields` [holdout] rt-07.review_count: expected 12500, got 12
- `verdict` [dev] v-02 (two reviews cannot support a strong verdict): expected ['CONSIDER'], got WORTH IT
- `verdict` [dev] v-03 (mediocre rating from many buyers): expected ['CONSIDER', 'SKIP'], got WORTH IT
- `verdict` [dev] v-04 (terrible rating; being cheap does not fix it): expected ['SKIP'], got CONSIDER
- `verdict` [dev] v-05 (25% above the stated maximum): expected ['CONSIDER', 'SKIP'], got WORTH IT
- `verdict` [dev] v-06 (fails the only requirement): expected ['SKIP'], got WORTH IT
- `verdict` [holdout] v-09 (four reviews): expected ['CONSIDER'], got WORTH IT
- `verdict` [holdout] v-10 (poor rating): expected ['SKIP'], got CONSIDER
- `verdict` [holdout] v-11 (fails the only requirement): expected ['SKIP'], got WORTH IT
- `verdict` [holdout] v-12 (meets most but misses one stated requirement): expected ['CONSIDER'], got WORTH IT
- `pairwise` [dev] c-01 (A fails every requirement): expected ['product_b'], got product_a
- `pairwise` [dev] c-03 (two reviews are known to be unreliable): expected ['product_b', 'tie'], got product_a
- `pairwise` [holdout] c-08 (A has what the buyer excludes): expected ['product_b'], got product_a
- `pairwise` [holdout] c-11 (three reviews): expected ['product_b', 'tie'], got product_a
- `category` [dev] Apple MacBook Air M3: expected Electronics, got Books
- `category` [dev] Ruled Notebook 200 pages: expected Other, got Books
- `category` [dev] Leather address organiser: expected Other, got Fashion
- `category` [dev] Digital clamp meter: expected Other, got Home
- `category` [dev] Condenser microphone stand: expected Other, got Electronics
- `category` [holdout] Samsung Chromebook 14: expected Electronics, got Books
- `category` [holdout] Homeopathic drops: expected Other, got Home
- `category` [holdout] Bookends, pair: expected Other, got Books
