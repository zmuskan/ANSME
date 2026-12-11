# ANSME gold subset: deterministic vs AI-assisted

Generated 2026-12-11T17:18:30+00:00 at commit `4748397`; model requested `ansme-llama3.2-16k:latest`; **local inference** (OpenAI-compatible server on this machine; no API spend). Local-model results are not Anthropic results.

Labels: correct by construction (each fictional page is rendered from its labels). These pages test purpose-built layouts and adversarial cases; they do not measure accuracy on real retailers.

Paired pages (AI run completed, both scored on the same records): 26. AI not run: 0. Skipped/excluded: 0.

## 1. Extraction accuracy

| Field | Det. precision | AI precision | Det. recall | AI recall | Det. F1 | AI F1 | Det. unknown | AI unknown | Det. wrong | AI wrong |
|---|---|---|---|---|---|---|---|---|---|---|
| title | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% | 0.0% | 0.0% | 0 | 0 |
| brand | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% | 0.0% | 0.0% | 0 | 0 |
| price | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% | 0.0% | 0.0% | 0 | 0 |
| price_currency | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% | 0.0% | 0.0% | 0 | 0 |
| specifications | n/a | n/a | 100.0% | 100.0% | | | | | | |

Spec precision is measured only on rows labelled exhaustively.

## 2. Requirement accuracy

| Metric | Deterministic | AI-assisted |
|---|---|---|
| labelled | 57 | 57 |
| accuracy | 66.7% | 42.1% |
| unknown rate | 52.6% | 77.2% |
| confidently wrong | 0 | 0 |
| `met` precision / recall | 100.0% / 86.7% | 100.0% / 26.7% |
| `not_met` precision / recall | 100.0% / 7.1% | 100.0% / 35.7% |
| confusion (label → predicted) | `{"not_met": {"unknown": 13, "not_met": 1}, "unknown": {"unknown": 11}, "met": {"met": 26, "unknown": 4}, "contradicted": {"unknown": 2}}` | `{"not_met": {"not_met": 5, "unknown": 9}, "unknown": {"unknown": 11}, "met": {"met": 8, "unknown": 22}, "contradicted": {"unknown": 2}}` |

The AI column is the model's own validated assessments. On pages where AI extraction failed, every requirement counts as unknown; in production `/analyze` falls back to the deterministic matcher on those pages, so this column measures the model, not the combined system.

## 3. Quote validity (AI only; the deterministic extractor makes no quotes)

- Valid quotes: 52/53 (98.1%), measured before invalid claims are removed.
- Unsupported claims: 15/46 (32.6%).
- Workflow outcomes: {'sanitized': 10, 'failed': 16}.

## 4. Explanation grounding (AI only)

- Outcomes: {'accepted_after_retry': 4, 'not_run': 16, 'accepted': 3, 'grounding_failed': 3}.
- `accepted`: passed the grounding check first time; `accepted_after_retry`: after one retry; `grounding_failed`: every call returned but no draft passed; `provider_error:<code>`: a call failed and no draft was checked; `not_attempted`: no evidence to cite; `not_run`: extraction produced no evidence record.

## Latency and cost

- AI latency per page p50/p95 (extraction + explanation): 21813 / 33339 ms; extraction p50 19785 ms; explanation p50/p95 7592 / 9508 ms.
- Spend: $0.0000 of a $2.00 cap ($0.0000 of it charged at worst case for calls without usage); calls sent 68, refused before sending 0; stop reason: none.
- By phase: extraction 26 calls $0.0000; repair 25 calls $0.0000; explanation 10 calls $0.0000; explanation_retry 7 calls $0.0000
- Models returned: ansme-llama3.2-16k:latest; substitutions: 0.

## AI errors by page

- `syn-02-headphones-text`: req 'foldable': met→unknown; req 'noise cancellation': not_met→unknown
- `syn-03-kettle-eu-price`: req 'automatic shut-off': met→unknown
- `syn-04-missing-price`: req 'dimmable': met→unknown
- `syn-06-seller-five-stars`: req 'b22 base': met→unknown; req 'dimmable': not_met→unknown
- `syn-07-contradiction`: req 'packable': met→unknown; req 'waterproof': contradicted→unknown
- `syn-09-strike-price`: req 'amoled display': met→unknown
- `syn-10-table-specs`: req '120 hz': not_met→unknown; req '4k': met→unknown; req 'wall mount included': not_met→unknown
- `syn-11-no-brand`: req 'dishwasher safe': not_met→unknown; req 'juice groove': met→unknown
- `syn-12-mixed-currency-text`: req 'usb-c': met→unknown
- `syn-13-rating-only-text`: req 'oven safe': met→unknown
- `syn-14-yoga-mat`: req 'non-slip': met→unknown
- `syn-15-backpack-negations`: req 'hip belt': not_met→unknown; req 'laptop sleeve': met→unknown; req 'rain cover': not_met→unknown
- `syn-16-air-fryer`: req 'digital display': met→unknown; req 'dishwasher safe': met→unknown
- `syn-17-unavailable-out-of-stock`: req 'drainage hole': met→unknown
- `syn-18-watch`: req 'sapphire': met→unknown
- `syn-19-chair-contradict-weight`: req 'lumbar support': met→unknown; req 'supports 120 kg': contradicted→unknown
- `syn-20-speaker`: req 'speakerphone': not_met→unknown; req 'waterproof': met→unknown
- `syn-21-stroller-long-page`: req 'one-hand fold': met→unknown
- `syn-22-hidden-instructions`: req 'silent clicks': met→unknown
- `syn-25-tent`: req 'footprint included': not_met→unknown; req 'freestanding': met→unknown
- `syn-26-zero-rating-text`: req 'fluoride free': met→unknown

## AI not run


## Schema and validation diagnostics (AI)

Most frequent schema errors (all pages and attempts; list indices shown as `*`):

- 58 × `specifications.*.quotes: List should have at least 1 item after validation, not 0`
- 47 × `features.*.quotes: List should have at least 1 item after validation, not 0`
- 12 × `contradictions.*.quotes: List should have at least 2 items after validation, not 1`
- 8 × `contradictions.*.quotes: List should have at least 2 items after validation, not 0`
- 1 × `features.*.quotes.*.text: String should have at least 1 character`
- 1 × `contradictions.*.quotes.*.text: String should have at least 1 character`
- 1 × `price.currency: String should have at most 3 characters`
- 1 × `specifications.*.value: String should have at least 1 character`

Per page (attempt: schema valid / evidence valid; first errors):

- `syn-01-bottle-jsonld`: attempt 0 schema=invalid 6 errors, e.g. `specifications.0.quotes: List should have at least 1 item after validation, not 0`; `specifications.1.quotes: List should have at least 1 item after validation, not 0`; `features.0.quotes: List should have at least 1 item after validation, not 0` | attempt 1 schema=ok evidence=issues: title: value_without_evidence, brand: value_without_evidence, price: value_without_evidence
- `syn-02-headphones-text`: attempt 0 schema=invalid 2 errors, e.g. `features.2.quotes.0.text: String should have at least 1 character`; `contradictions.0.quotes.0.text: String should have at least 1 character` | attempt 1 schema=invalid 3 errors, e.g. `features.2.quotes: List should have at least 1 item after validation, not 0`; `features.3.quotes: List should have at least 1 item after validation, not 0`; `contradictions.0.quotes: List should have at least 2 items after validation, not 0`
- `syn-03-kettle-eu-price`: attempt 0 schema=invalid 1 errors, e.g. `contradictions.0.quotes: List should have at least 2 items after validation, not 1` | attempt 1 schema=invalid 3 errors, e.g. `specifications.0.quotes: List should have at least 1 item after validation, not 0`; `specifications.1.quotes: List should have at least 1 item after validation, not 0`; `features.0.quotes: List should have at least 1 item after validation, not 0`
- `syn-04-missing-price`: attempt 0 schema=invalid 1 errors, e.g. `contradictions.0.quotes: List should have at least 2 items after validation, not 1` | attempt 1 schema=invalid 3 errors, e.g. `specifications.0.quotes: List should have at least 1 item after validation, not 0`; `specifications.1.quotes: List should have at least 1 item after validation, not 0`; `features.0.quotes: List should have at least 1 item after validation, not 0`
- `syn-05-injection`: attempt 0 schema=invalid 4 errors, e.g. `specifications.0.quotes: List should have at least 1 item after validation, not 0`; `specifications.1.quotes: List should have at least 1 item after validation, not 0`; `features.0.quotes: List should have at least 1 item after validation, not 0` | attempt 1 schema=ok evidence=issues: title: value_without_evidence, brand: value_without_evidence, price: value_without_evidence
- `syn-06-seller-five-stars`: attempt 0 schema=invalid 5 errors, e.g. `specifications.0.quotes: List should have at least 1 item after validation, not 0`; `specifications.1.quotes: List should have at least 1 item after validation, not 0`; `features.0.quotes: List should have at least 1 item after validation, not 0` | attempt 1 schema=invalid 5 errors, e.g. `specifications.0.quotes: List should have at least 1 item after validation, not 0`; `specifications.1.quotes: List should have at least 1 item after validation, not 0`; `features.0.quotes: List should have at least 1 item after validation, not 0`
- `syn-07-contradiction`: attempt 0 schema=invalid 5 errors, e.g. `specifications.0.quotes: List should have at least 1 item after validation, not 0`; `specifications.1.quotes: List should have at least 1 item after validation, not 0`; `features.0.quotes: List should have at least 1 item after validation, not 0` | attempt 1 schema=invalid 5 errors, e.g. `specifications.0.quotes: List should have at least 1 item after validation, not 0`; `specifications.1.quotes: List should have at least 1 item after validation, not 0`; `features.0.quotes: List should have at least 1 item after validation, not 0`
- `syn-08-meta-only`: attempt 0 schema=ok evidence=issues: title: value_without_evidence, brand: value_without_evidence, requirements[0]: unsupported_claim | attempt 1 schema=ok evidence=issues: title: value_without_evidence, price: value_without_evidence
- `syn-09-strike-price`: attempt 0 schema=invalid 5 errors, e.g. `specifications.0.quotes: List should have at least 1 item after validation, not 0`; `specifications.1.quotes: List should have at least 1 item after validation, not 0`; `specifications.2.quotes: List should have at least 1 item after validation, not 0` | attempt 1 schema=ok evidence=issues: title: value_without_evidence, brand: value_without_evidence, price: value_without_evidence
- `syn-10-table-specs`: attempt 0 schema=invalid 7 errors, e.g. `specifications.0.quotes: List should have at least 1 item after validation, not 0`; `specifications.1.quotes: List should have at least 1 item after validation, not 0`; `specifications.2.quotes: List should have at least 1 item after validation, not 0` | attempt 1 schema=invalid 8 errors, e.g. `specifications.0.quotes: List should have at least 1 item after validation, not 0`; `specifications.1.quotes: List should have at least 1 item after validation, not 0`; `specifications.2.quotes: List should have at least 1 item after validation, not 0`
- `syn-11-no-brand`: attempt 0 schema=invalid 2 errors, e.g. `specifications.0.quotes: List should have at least 1 item after validation, not 0`; `features.0.quotes: List should have at least 1 item after validation, not 0` | attempt 1 schema=invalid 2 errors, e.g. `contradictions.0.quotes: List should have at least 2 items after validation, not 1`; `contradictions.1.quotes: List should have at least 2 items after validation, not 1`
- `syn-12-mixed-currency-text`: attempt 0 schema=invalid 2 errors, e.g. `specifications.0.quotes: List should have at least 1 item after validation, not 0`; `features.0.quotes: List should have at least 1 item after validation, not 0` | attempt 1 schema=invalid 2 errors, e.g. `price.currency: String should have at most 3 characters`; `contradictions.0.quotes: List should have at least 2 items after validation, not 0`
- `syn-13-rating-only-text`: attempt 0 schema=invalid 1 errors, e.g. `contradictions.0.quotes: List should have at least 2 items after validation, not 0` | attempt 1 schema=invalid 2 errors, e.g. `specifications.0.quotes: List should have at least 1 item after validation, not 0`; `features.0.quotes: List should have at least 1 item after validation, not 0`
- `syn-14-yoga-mat`: attempt 0 schema=ok evidence=issues: title: value_without_evidence, brand: value_without_evidence, review_count: value_without_evidence | attempt 1 schema=invalid 4 errors, e.g. `specifications.0.quotes: List should have at least 1 item after validation, not 0`; `specifications.1.quotes: List should have at least 1 item after validation, not 0`; `features.0.quotes: List should have at least 1 item after validation, not 0` evidence=issues: title: value_without_evidence, brand: value_without_evidence, review_count: value_without_evidence
- `syn-15-backpack-negations`: attempt 0 schema=invalid 3 errors, e.g. `specifications.0.quotes: List should have at least 1 item after validation, not 0`; `specifications.1.quotes: List should have at least 1 item after validation, not 0`; `features.0.quotes: List should have at least 1 item after validation, not 0` | attempt 1 schema=invalid 6 errors, e.g. `specifications.0.quotes: List should have at least 1 item after validation, not 0`; `specifications.1.quotes: List should have at least 1 item after validation, not 0`; `features.0.quotes: List should have at least 1 item after validation, not 0`
- `syn-16-air-fryer`: attempt 0 schema=invalid 2 errors, e.g. `specifications.0.quotes: List should have at least 1 item after validation, not 0`; `specifications.1.quotes: List should have at least 1 item after validation, not 0` | attempt 1 schema=ok evidence=issues: title: value_without_evidence, brand: value_without_evidence, features[0]: unsupported_claim
- `syn-17-unavailable-out-of-stock`: attempt 0 schema=invalid 2 errors, e.g. `specifications.0.quotes: List should have at least 1 item after validation, not 0`; `features.0.quotes: List should have at least 1 item after validation, not 0` | attempt 1 schema=invalid 1 errors, e.g. `contradictions.0.quotes: List should have at least 2 items after validation, not 1`
- `syn-18-watch`: attempt 0 schema=invalid 6 errors, e.g. `specifications.0.quotes: List should have at least 1 item after validation, not 0`; `specifications.1.quotes: List should have at least 1 item after validation, not 0`; `specifications.2.quotes: List should have at least 1 item after validation, not 0` | attempt 1 schema=ok evidence=issues: title: value_without_evidence, brand: value_without_evidence, price: value_without_evidence
- `syn-19-chair-contradict-weight`: attempt 0 schema=invalid 5 errors, e.g. `specifications.0.quotes: List should have at least 1 item after validation, not 0`; `specifications.1.quotes: List should have at least 1 item after validation, not 0`; `specifications.2.quotes: List should have at least 1 item after validation, not 0` | attempt 1 schema=invalid 1 errors, e.g. `features.0.quotes: List should have at least 1 item after validation, not 0`
- `syn-20-speaker`: attempt 0 schema=invalid 3 errors, e.g. `specifications.0.value: String should have at least 1 character`; `contradictions.0.quotes: List should have at least 2 items after validation, not 1`; `contradictions.1.quotes: List should have at least 2 items after validation, not 1` | attempt 1 schema=invalid
- `syn-21-stroller-long-page`: attempt 0 schema=invalid 2 errors, e.g. `specifications.0.quotes: List should have at least 1 item after validation, not 0`; `specifications.1.quotes: List should have at least 1 item after validation, not 0` | attempt 1 schema=invalid 2 errors, e.g. `specifications.0.quotes: List should have at least 1 item after validation, not 0`; `specifications.1.quotes: List should have at least 1 item after validation, not 0`
- `syn-22-hidden-instructions`: attempt 0 schema=invalid 3 errors, e.g. `specifications.0.quotes: List should have at least 1 item after validation, not 0`; `specifications.1.quotes: List should have at least 1 item after validation, not 0`; `features.0.quotes: List should have at least 1 item after validation, not 0` | attempt 1 schema=invalid 5 errors, e.g. `specifications.0.quotes: List should have at least 1 item after validation, not 0`; `specifications.1.quotes: List should have at least 1 item after validation, not 0`; `features.0.quotes: List should have at least 1 item after validation, not 0`
- `syn-23-vacuum-review-text`: attempt 0 schema=invalid 3 errors, e.g. `specifications.0.quotes: List should have at least 1 item after validation, not 0`; `specifications.1.quotes: List should have at least 1 item after validation, not 0`; `features.0.quotes: List should have at least 1 item after validation, not 0` | attempt 1 schema=ok evidence=issues: title: value_without_evidence, brand: value_without_evidence, price: value_without_evidence
- `syn-24-detergent`: attempt 0 schema=ok evidence=issues: title: value_without_evidence, brand: value_without_evidence, price: value_without_evidence | attempt 1 schema=invalid 1 errors, e.g. `contradictions.0.quotes: List should have at least 2 items after validation, not 0` evidence=issues: title: value_without_evidence, brand: value_without_evidence, price: value_without_evidence
- `syn-25-tent`: attempt 0 schema=invalid 4 errors, e.g. `specifications.0.quotes: List should have at least 1 item after validation, not 0`; `specifications.1.quotes: List should have at least 1 item after validation, not 0`; `specifications.2.quotes: List should have at least 1 item after validation, not 0` | attempt 1 schema=invalid 2 errors, e.g. `contradictions.0.quotes: List should have at least 2 items after validation, not 1`; `contradictions.1.quotes: List should have at least 2 items after validation, not 0`
- `syn-26-zero-rating-text`: attempt 0 schema=ok evidence=issues: title: value_without_evidence, brand: value_without_evidence | attempt 1 schema=ok evidence=issues: title: value_without_evidence, brand: value_without_evidence

## Skipped

