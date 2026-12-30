# ANSME scoring and comparison logic

ANSME produces two different, deterministic judgements. Neither uses an LLM.

| Question | Engine | Output |
|---|---|---|
| "Is this one product worth buying?" | `app/services/verdict_engine.py` | `overall_score` (0–10) and `WORTH IT` / `CONSIDER` / `SKIP` |
| "Which of these two products is better for me?" | `app/services/comparison_engine.py` | `winning_key` plus a `decision` block |

The verdict engine keeps its original weights (0.45 value, 0.45 rating, 0.10 confidence) and thresholds. Its rules are documented in the module docstring. The first change in ANSME 2.0: a missing price or rating is now unknown, not an invented score.

- Previously a missing rating scored 5.0, the same as a real 2.5-star rating, and the UI showed it as a measured rating.
- Now the unknown metric is `null` and its weight is redistributed over the known metrics.
- When price or rating is unknown, the overall score is capped at 7.9, so `WORTH IT` always needs both a verified price and a rating.
- `missing_inputs` lists what was unknown. Products with complete data score exactly as before.
- Stored analyses created before this change keep their original scores.

### Decision gates

A weighted sum lets one strong factor hide a fatal one: a 1.2-star product within budget scored CONSIDER. Gates cap the score and never raise it. Each one that applies is returned in `decision_gates` with its reason, next to `score_before_gates`.

| Cap | Gates |
|---|---|
| 7.9 (not WORTH IT) | `few_reviews` (known count below 20), `low_rating` (adjusted rating below 3.5), `over_budget`, `requirement_not_met`, `out_of_stock` |
| 5.9 (SKIP) | `poor_rating` (adjusted rating below 2.5), `requirements_mostly_not_met` |

An unknown review count, stock status or requirement never triggers a gate. When the review count is known, the rating used is the adjusted one, `(n·r + 20·3.5)/(n + 20)`. The gate reasons are added to the saved `explanation`, so history shows them without a new column.

### Confidence, checks and scenarios

`app/services/decision_insights.py` adds three outputs. None changes a score.

- `decision_confidence`: high, medium or low, with the reasons.
- `checks_before_buying`: open questions such as an unverified requirement or an unconfirmed variant.
- `scenarios`: the verdict recomputed by the same engine under one changed assumption.

## Pairwise comparison: `weighted_multi_factor_v2`

### Evidence comes first

A winner is named only when its own listing supports it. This applies when the buyer stated required requirements and both listings were checked against the same number of them. A product has **sufficient fit** when its listing:

- confirms at least half of the required requirements (`decision_policy.minimum_verified_share`, 0.5), and at least one,
- contradicts none of them, and
- is not priced more than 10% above the stated maximum.

| Listings with sufficient fit | Result | `decision_state` |
|---|---|---|
| Both | The weighted model below decides | `winner` or `tie` |
| One | It wins: `only_feasible_option` if the other breaks a stated limit, otherwise `only_supported_option`. If it is rated below 2.5 it is not recommended, and the "neither" rows apply | `winner` |
| Neither, and both break a stated limit | No winner | `no_fit` |
| Neither, otherwise | No winner | `insufficient_evidence` |

- **Unknown is not failed.** A silent listing stays `unknown`, never `not_met`. It isn't proof either, so it doesn't count as confirmed.
- **Preferences are not mandatory.** They never count for or against sufficient fit. If only preferences were stated, a winner can still be named, with a warning when its listing confirms none of them.
- **Requirements no listing can settle** (comparative, conditional or without a value) are left out of the share, but they prove nothing.
- **No required requirements.** Price and rating decide as usual, after ruling out a product more than 10% over budget when the other is not.
- **Price and rating are always reported** in `comparison`, whether or not there is a winner. `decision.reason` says what each listing confirmed, and `decision.required_fit` has the counts.

The half threshold is a policy choice, not a measured optimum. It is one constant, `MINIMUM_VERIFIED_SHARE`.

**Compatibility.** `decision_state` is an added field. `winning_key` stays `tie` when no winner is named, so older clients never show a false one. Saved analyses without per-requirement counts are compared with the weighted model as before, and the frontend reads responses without `decision_state` from `winning_key`.

`tests/test_evidence_policy.py` covers eight buyer scenarios, edge cases and compatibility, with the products in both orders.

### Buyer priority

`context.priority` (`balanced`, `value`, `quality` or `requirements`) doubles the weight of that dimension, and the weights are renormalised. `robustness.winner_by_priority` shows who wins under each choice.

### Why it changed

The previous engine ranked lexicographically, with **price first**. A product one rupee cheaper won outright, even if it was rated 2★ against 4.8★. No single field now decides the winner.

### Dimensions (each normalised to 0–1)

| Dimension | Needs, for both products | Formula |
|---|---|---|
| `value` | price in one shared, known currency | `relative = min(price)/price`. With a budget in that currency: `0.5·budget_fit + 0.5·relative`, where `budget_fit = 1` if within budget, otherwise `max(0, 1 − overrun/budget)`. Without a budget: `relative`, with the dimension weight × 0.6. |
| `quality` | published rating in (0, 5] | `clamp((rating − 2.5)/2.5)`. If **both** review counts are known, the rating is first shrunk toward a prior: `(n·r + 20·3.5)/(n + 20)`. If only one is known, that rating is shrunk only when it rests on fewer than 20 reviews. |
| `requirements` | at least one requirement evaluable for each product | `(met + 0.5·unverified) / total`. An unverified requirement is neutral, so 1 of 1 checked no longer beats 3 of 4 confirmed. A product with none evaluable makes the dimension unavailable. Negated mentions ("not waterproof", "non-waterproof", "not suitable for gaming") never count as met. |
| `review_sentiment` | real review-text sentiment | positive-review ratio. **Star ratings are never used.** |

### Weights by shared category

| Profile | value | quality | requirements | review_sentiment |
|---|---|---|---|---|
| default | 0.30 | 0.35 | 0.25 | 0.10 |
| Electronics | 0.25 | 0.30 | 0.35 | 0.10 |
| Fashion | 0.35 | 0.35 | 0.15 | 0.15 |
| Beauty | 0.25 | 0.35 | 0.20 | 0.20 |
| Books | 0.30 | 0.45 | 0.15 | 0.10 |
| Home | 0.30 | 0.35 | 0.25 | 0.10 |

A category profile applies only when both products share that category. Otherwise the default profile is used.

### Unknown is unknown

A dimension is used only when it can be assessed for **both** products. Missing data removes the dimension from the comparison and is never scored as 0. The composite is the weighted mean over the dimensions that could be compared.

Specific cases:
- An unknown review count is never penalised, and a known count of 20 or more is not rewarded over an unknown one.
- A rating backed by fewer than 20 reviews (`LOW_REVIEW_COUNT`) always gets a warning in `decision.warnings`, even when the adjustment above cannot be applied.
- Negation handling is a deterministic heuristic. A negator (not, no, non, without, isn't, …) up to three words before the match, in the same clause, cancels it, and so does a trailing denial within six words in the same clause ("is not supported", "not included", "not available"). A requirement whose words are both affirmed and denied in the listing does not count as matched. It does not understand language.
- A requirement score of 5.0 stored by older analyses as a "neutral" placeholder is ignored.
- When the AI evidence layer is enabled (`AI_PROVIDER`), validated AI assessments are merged with the deterministic ones **per requirement** (`merge_requirement_assessments`). The result is marked `requirement_method: "ai_validated"`, and `"lexical"` otherwise.
  - A requirement counts as `met` only with an affirming quote from the page.
  - `not_met` needs a denying quote, and `contradicted` needs two conflicting quotes.
  - Anything unproven is `unknown`. Absence of a mention is never `not_met`.
  - An AI `unknown` never overrides a deterministic `met`/`not_met`. A deterministic `unknown` takes the AI status. Two different definite statuses become `unknown` (a conflict).
  - The score is computed exactly as below, after the merge.
  - Weights and the verdict rules are unchanged. See [ARCHITECTURE.md](ARCHITECTURE.md).
- On the synthetic evaluation set, the lexical matcher first marked 1 `not_met` requirement (a trailing "is not supported") and 2 `contradicted` requirements as `met`. The trailing-denial and conflicting-text rules above fixed 2 of the 3. They were found on that same set, so treat the improvement as unconfirmed on new pages. The remaining case, a numeric conflict, is handled by numeric matching (below). That rule was also motivated by this case. See [eval/README.md § Results history](eval/README.md#results-history).
- **Numeric requirements** ("minimum capacity 120 kg", "under 2 kg", "100-120 kg") are compared by value, not by keyword (`app/services/numeric_requirements.py`), in single-product analysis, comparison and AI validation.
  - Units are converted within one dimension only.
  - A requirement is matched only when every relevant stated value satisfies it.
  - Missing, incompatible, ambiguous or conflicting values leave it unmatched (`unknown`). A value that contradicts it is `not_met`.
  - When the requirement names a subject ("capacity"), only values in clauses mentioning that subject are used.
  - With AI enabled, the model's status for a numeric requirement must agree with this deterministic result, or it is reset to `unknown`.
  - Each numeric clause counts as one requirement item. Requirements without numbers are scored exactly as before.
- Evidence completeness is reported, but it never breaks a tie. Using it would turn missing data into negative evidence.

### Requirement score

Each stated requirement item (a keyword, a phrase such as "in stock", or a numeric clause such as "minimum capacity 120 kg") gets one status:

| Status | Meaning | Counted as |
|---|---|---|
| `met` | the title, description or specifications state it (numeric: every relevant stated value satisfies it) | satisfied |
| `not_met` | a stated value contradicts it, or the listing denies it ("not waterproof", "sold separately"), or validated AI evidence quotes a denial | unsatisfied |
| `unknown` | not stated or ambiguous, or conflicting values, or deterministic and AI evidence disagree | unverified |
| `contradicted` | the page states both (AI evidence with two conflicting quotes) | unverified |

```
requirement_match = met / (met + not_met) × 10     (one decimal; a preference counts half)
```

`app/services/requirement_language.py` reads the request:

- **Required or preferred.** "Ideally", "if possible" and similar words make an item `preferred`. A preference never triggers a gate or rules a product out.
- **Avoided.** "No leather" is met by a denial and not met by a mention.
- **Limits.** Prices and units become numeric checks. "Under $1500" is checked against the price.
- **Not checkable.** Comparative ("lighter than my old one"), conditional and vague items stay `unknown` with a `note`. Contradictory limits are marked, not guessed.
- An unverified item may carry `closest_text`, the nearest passage on the page. It is a pointer for the buyer and no engine reads it.

- Unverified requirements are **excluded**, not counted as failures. An unknown is not a NOT MET.
- If no requirement can be evaluated (`met + not_met = 0`), `requirement_match` is `null` and `requirement_summary.status` is `insufficient_evidence`. The UI shows "Insufficient evidence", never 0/10.
- `requirement_summary` reports `total`, `met`, `not_met`, `unverified`, `evaluated` and `score`.
- **Coverage is always shown with the score.** One checkable requirement that is met scores 10/10 even if the other requirements could not be checked. Wherever the score appears (result page, "Your requirements", comparison table, comparison trade-off sentence) the frontend shows the coverage with it, for example "10/10 from 1 of 4 requirements (1 met · 3 unverified)". When coverage is partial it is highlighted, with a note that the other requirements are not reflected. When compared products were scored on different numbers of checked requirements, the comparison says so.
- The head-to-head ranking does not use this ratio. It counts unverified requirements as neutral, as shown above.
- `requirement_assessments` lists each item with its status, method, the sources that state it (`title`, `description`, `specifications`) and short evidence excerpts (the matching specification line or sentence; validated AI quotes when the AI status was used). They are saved in history as `requirement_results`.
- `requirements_assessed` is `true` only when a score was computed.
- **Change (2026-12-11):** before, the score was `met / total × 10`, so every unverified requirement counted as a failure (a requirement the listing never mentions scored 0/10). Analyses saved before this change keep the score they were given, and have no `requirement_results`. The UI labels them as older scores.

### Close calls

If the composite margin is below **0.03**, or nothing is comparable, the tie-breakers below apply in order. Each one is used only when both values are known and differ:

1. higher (reliability-adjusted) rating, by at least 0.05★
2. better requirements coverage
3. lower verified price
4. higher existing `overall_score`, by more than 0.05, and only when both scores were computed from the same evidence (price known for both or neither, and rating known for both or neither)

If none of them applies, the result is `tie`. `decision.close_call` is set to true whenever a tie-breaker was needed.

### Confidence

`confidence = coverage × (0.5 + 0.5 × min(completeness_a, completeness_b))`

- `coverage` is the share of the profile's weight that could be compared.
- The value is halved for close calls and is 0 when no winner is named.
- A winner that leaves any required requirement unknown is never above medium.
- Labels: ≥ 0.6 high, ≥ 0.35 medium, otherwise low.

### Worked example (regression test)

Product A costs ₹100 at 4.2★. Product B costs ₹150 at 4.7★. No budget, no review counts.

| Dimension | A | B | Weight |
|---|---|---|---|
| value (no budget) | 1.000 | 0.667 | 0.30 × 0.6 = 0.18 |
| quality | 0.680 | 0.880 | 0.35 |
| **composite** | **0.789** | **0.808** | |

B leads by 0.019. That is below the 0.03 margin, so this is a close call. The rating tie-breaker picks **B** with reduced confidence, and the reason is stated in `decision`.

## Evidence completeness

Defined in `app/services/evidence_completeness.py`. It is the weighted share of key listing fields that were extracted: title, price, currency, rating, review count, description, brand, image and specifications. It measures *how much* data was found, not whether that data is good. The UI shows it as "Listing data completeness".

## What was removed as misleading

- **`sentiment_score`** was a piecewise rescaling of the star rating presented as "sentiment". It is no longer computed or returned. Review sentiment is reported as `not_available` until real review text is collected. The legacy database column is kept, so no data is lost, but it is not exposed and new rows store `NULL`.
- **`/analytics/review-analysis`** produced substring-based "sentiment" (for example, "good" matched "goodbye"). It was unused and unauthenticated, so it was removed.
- **"Evidence quality"** had been a mix of rating, review-count and snippet-length points. It is replaced by evidence completeness.
- Keyword "pros/cons" are now worded as listing mentions ("Listing mentions battery features"), not as verified strengths.
