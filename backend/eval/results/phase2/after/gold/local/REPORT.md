# ANSME gold subset: deterministic vs AI-assisted

Generated 2026-12-11T16:24:04+00:00 at commit `4748397`; model requested `ansme-llama3.2-16k:latest`; **local inference** (OpenAI-compatible server on this machine; no API spend). Local-model results are not Anthropic results.

Labels: reviewed by the assistant (Claude) against snapshot text, JSON-LD and meta tags; **not yet confirmed by a human**. This is a small set (see counts); treat rates as indicative. Fixes evaluated here were developed while looking at these pages, so this is not an independent benchmark.

Paired pages (AI run completed, both scored on the same records): 34. AI not run: 0. Skipped/excluded: 5.

## 1. Extraction accuracy

| Field | Det. precision | AI precision | Det. recall | AI recall | Det. F1 | AI F1 | Det. unknown | AI unknown | Det. wrong | AI wrong |
|---|---|---|---|---|---|---|---|---|---|---|
| title | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% | 0.0% | 0.0% | 0 | 0 |
| brand | 95.8% | 95.8% | 88.5% | 88.5% | 92.0% | 92.0% | 7.7% | 7.7% | 1 | 1 |
| price | 100.0% | 100.0% | 93.5% | 93.5% | 96.7% | 96.7% | 6.5% | 6.5% | 0 | 0 |
| price_currency | 100.0% | 100.0% | 93.5% | 93.5% | 96.7% | 96.7% | 6.5% | 6.5% | 0 | 0 |
| specifications | 100.0% | 100.0% | 100.0% | 100.0% | | | | | | |

Spec precision is measured only on rows labelled exhaustively.

## 2. Requirement accuracy

| Metric | Deterministic | AI-assisted |
|---|---|---|
| labelled | 18 | 18 |
| accuracy | 72.2% | 0.0% |
| unknown rate | 27.8% | 100.0% |
| confidently wrong | 0 | 0 |
| `met` precision / recall | 100.0% / 76.5% | n/a / 0.0% |
| `not_met` precision / recall | n/a / 0.0% | n/a / 0.0% |
| confusion (label → predicted) | `{"met": {"met": 13, "unknown": 4}, "not_met": {"unknown": 1}}` | `{"met": {"unknown": 17}, "not_met": {"unknown": 1}}` |

The AI column is the model's own validated assessments. On pages where AI extraction failed, every requirement counts as unknown; in production `/analyze` falls back to the deterministic matcher on those pages, so this column measures the model, not the combined system.

## 3. Quote validity (AI only; the deterministic extractor makes no quotes)

- Valid quotes: 38/41 (92.7%), measured before invalid claims are removed.
- Unsupported claims: 16/38 (42.1%).
- Workflow outcomes: {'failed': 24, 'sanitized': 10}.

## 4. Explanation grounding (AI only)

- Outcomes: {'not_run': 24, 'accepted_after_retry': 2, 'accepted': 5, 'grounding_failed': 3}.
- `accepted`: passed the grounding check first time; `accepted_after_retry`: after one retry; `grounding_failed`: every call returned but no draft passed; `provider_error:<code>`: a call failed and no draft was checked; `not_attempted`: no evidence to cite; `not_run`: extraction produced no evidence record.

## Latency and cost

- AI latency per page p50/p95 (extraction + explanation): 25520 / 46608 ms; extraction p50 25520 ms; explanation p50/p95 3723 / 10236 ms.
- Spend: $0.0000 of a $2.00 cap ($0.0000 of it charged at worst case for calls without usage); calls sent 81, refused before sending 0; stop reason: none.
- By phase: extraction 34 calls $0.0000; repair 32 calls $0.0000; explanation 10 calls $0.0000; explanation_retry 5 calls $0.0000
- Models returned: ansme-llama3.2-16k:latest; substitutions: 0.

## AI errors by page

- `live-allbirds-01`: req 'wool': met→unknown
- `live-boat-01`: brand: missing (got None)
- `live-boat-02`: brand: missing (got None); req 'at least 20 w': met→unknown; req 'at least 4 hours playback': met→unknown
- `live-boat-03`: req 'battery at least 30 days': met→unknown; req 'display at least 1.8 inch': met→unknown
- `live-boat-04`: brand: wrong (got 'boAtlifestylein', the page's raw declared value); req 'at least 400 w': met→unknown; req 'wall mountable': met→unknown
- `live-deathwish-01`: req 'keurig compatible': met→unknown
- `live-tentree-04`: price: missing (got None); price_currency: missing (got None)
- `live-brooklinen-04`: price: missing (got None); price_currency: missing (got None)
- `extra-adafruit-02`: req '5 v output': met→unknown
- `extra-adafruit-03`: req '10000 mah': not_met→unknown; req 'at least 5000 mah': met→unknown; req 'two usb outputs': met→unknown
- `extra-sparkfun-02`: req 'iron base': met→unknown
- `extra-sparkfun-03`: req '6 coin types': met→unknown; req 'standby current under 100 ma': met→unknown
- `extra-ikea-03`: req 'max load at least 10 kg': met→unknown; req 'width 40 cm': met→unknown
- `extra-toscrape-01`: req 'in stock': met→unknown

## AI not run


## Schema and validation diagnostics (AI)

Most frequent schema errors (all pages and attempts; list indices shown as `*`):

- 128 × `specifications.*.quotes: List should have at least 1 item after validation, not 0`
- 107 × `features.*.quotes: List should have at least 1 item after validation, not 0`
- 17 × `contradictions.*.quotes: List should have at least 2 items after validation, not 0`
- 7 × `specifications.*.value: String should have at least 1 character`
- 5 × `contradictions.*.quotes.*.text: String should have at least 1 character`
- 5 × `features.*.quotes.*.text: String should have at least 1 character`
- 4 × `contradictions.*.quotes: List should have at least 2 items after validation, not 1`
- 3 × `features.*.text: String should have at least 1 character`
- 2 × `requirements.*.quotes.*.text: String should have at least 1 character`
- 1 × `specifications.*.name: String should have at most 80 characters`
- 1 × `contradictions.*.description: String should have at most 300 characters`
- 1 × `requirements: List should have at most 10 items after validation, not 11`
- 1 × `requirements: List should have at most 10 items after validation, not 13`

Per page (attempt: schema valid / evidence valid; first errors):

- `live-allbirds-01`: attempt 0 schema=invalid 6 errors, e.g. `specifications.0.quotes: List should have at least 1 item after validation, not 0`; `specifications.1.quotes: List should have at least 1 item after validation, not 0`; `features.0.quotes: List should have at least 1 item after validation, not 0` | attempt 1 schema=invalid 9 errors, e.g. `specifications.0.quotes: List should have at least 1 item after validation, not 0`; `specifications.1.quotes: List should have at least 1 item after validation, not 0`; `specifications.2.quotes: List should have at least 1 item after validation, not 0`
- `live-allbirds-02`: attempt 0 provider_error=truncated
- `live-allbirds-03`: attempt 0 schema=invalid 5 errors, e.g. `specifications.0.quotes: List should have at least 1 item after validation, not 0`; `specifications.1.quotes: List should have at least 1 item after validation, not 0`; `specifications.2.quotes: List should have at least 1 item after validation, not 0` | attempt 1 schema=invalid 5 errors, e.g. `specifications.0.quotes: List should have at least 1 item after validation, not 0`; `specifications.1.quotes: List should have at least 1 item after validation, not 0`; `specifications.2.quotes: List should have at least 1 item after validation, not 0`
- `live-allbirds-04`: attempt 0 schema=invalid 2 errors, e.g. `specifications.0.quotes: List should have at least 1 item after validation, not 0`; `features.0.quotes: List should have at least 1 item after validation, not 0` | attempt 1 schema=invalid 2 errors, e.g. `specifications.0.quotes: List should have at least 1 item after validation, not 0`; `features.0.quotes: List should have at least 1 item after validation, not 0`
- `live-boat-01`: attempt 0 schema=invalid 14 errors, e.g. `specifications.0.quotes: List should have at least 1 item after validation, not 0`; `specifications.1.quotes: List should have at least 1 item after validation, not 0`; `specifications.2.quotes: List should have at least 1 item after validation, not 0` | attempt 1 schema=invalid 4 errors, e.g. `requirements.0.quotes.0.text: String should have at least 1 character`; `requirements.1.quotes.0.text: String should have at least 1 character`; `contradictions.0.quotes.0.text: String should have at least 1 character`
- `live-boat-02`: attempt 0 schema=invalid 2 errors, e.g. `features.0.quotes.0.text: String should have at least 1 character`; `features.1.quotes.0.text: String should have at least 1 character` | attempt 1 schema=ok evidence=issues: title: value_without_evidence, brand: value_without_evidence
- `live-boat-03`: attempt 0 schema=invalid 8 errors, e.g. `specifications.0.quotes: List should have at least 1 item after validation, not 0`; `specifications.1.quotes: List should have at least 1 item after validation, not 0`; `specifications.2.quotes: List should have at least 1 item after validation, not 0` | attempt 1 schema=invalid 11 errors, e.g. `specifications.0.quotes: List should have at least 1 item after validation, not 0`; `specifications.1.quotes: List should have at least 1 item after validation, not 0`; `specifications.2.quotes: List should have at least 1 item after validation, not 0`
- `live-boat-04`: attempt 0 schema=invalid 8 errors, e.g. `features.0.quotes: List should have at least 1 item after validation, not 0`; `features.1.quotes: List should have at least 1 item after validation, not 0`; `features.2.quotes: List should have at least 1 item after validation, not 0` | attempt 1 schema=invalid 6 errors, e.g. `features.0.quotes: List should have at least 1 item after validation, not 0`; `features.1.quotes: List should have at least 1 item after validation, not 0`; `features.2.quotes: List should have at least 1 item after validation, not 0`
- `live-deathwish-01`: attempt 0 schema=invalid 3 errors, e.g. `specifications.0.quotes: List should have at least 1 item after validation, not 0`; `specifications.1.quotes: List should have at least 1 item after validation, not 0`; `features.0.quotes: List should have at least 1 item after validation, not 0` | attempt 1 schema=invalid 1 errors, e.g. `contradictions.0.quotes.0.text: String should have at least 1 character`
- `live-deathwish-02`: attempt 0 schema=ok evidence=issues: title: value_without_evidence, brand: value_without_evidence, price: value_without_evidence | attempt 1 schema=invalid 4 errors, e.g. `specifications.0.quotes: List should have at least 1 item after validation, not 0`; `specifications.1.quotes: List should have at least 1 item after validation, not 0`; `features.0.quotes: List should have at least 1 item after validation, not 0` evidence=issues: title: value_without_evidence, brand: value_without_evidence, price: value_without_evidence
- `live-deathwish-03`: attempt 0 schema=invalid 3 errors, e.g. `specifications.0.quotes: List should have at least 1 item after validation, not 0`; `specifications.1.quotes: List should have at least 1 item after validation, not 0`; `features.0.quotes: List should have at least 1 item after validation, not 0` | attempt 1 schema=ok evidence=issues: title: value_without_evidence, brand: value_without_evidence, price: value_without_evidence
- `live-deathwish-04`: attempt 0 schema=ok evidence=issues: title: value_without_evidence, brand: value_without_evidence, price: value_without_evidence | attempt 1 schema=ok evidence=issues: title: value_without_evidence, brand: value_without_evidence, price: value_without_evidence
- `live-beardbrand-02`: attempt 0 schema=invalid 5 errors, e.g. `specifications.0.quotes: List should have at least 1 item after validation, not 0`; `specifications.1.quotes: List should have at least 1 item after validation, not 0`; `features.0.quotes: List should have at least 1 item after validation, not 0` | attempt 1 schema=invalid 5 errors, e.g. `specifications.0.quotes: List should have at least 1 item after validation, not 0`; `specifications.1.quotes: List should have at least 1 item after validation, not 0`; `features.0.quotes: List should have at least 1 item after validation, not 0`
- `live-beardbrand-03`: attempt 0 schema=invalid 5 errors, e.g. `specifications.0.quotes: List should have at least 1 item after validation, not 0`; `specifications.1.quotes: List should have at least 1 item after validation, not 0`; `features.0.quotes: List should have at least 1 item after validation, not 0` | attempt 1 schema=ok evidence=issues: title: value_without_evidence, brand: value_without_evidence, price: value_without_evidence
- `live-beardbrand-04`: attempt 0 schema=invalid 3 errors, e.g. `specifications.0.quotes: List should have at least 1 item after validation, not 0`; `features.0.quotes: List should have at least 1 item after validation, not 0`; `contradictions.0.description: String should have at most 300 characters` | attempt 1 schema=invalid 4 errors, e.g. `specifications.0.quotes: List should have at least 1 item after validation, not 0`; `features.0.quotes: List should have at least 1 item after validation, not 0`; `contradictions.0.quotes: List should have at least 2 items after validation, not 0`
- `live-tentree-04`: attempt 0 schema=ok evidence=issues: title: value_without_evidence, brand: value_without_evidence, price: value_without_evidence | attempt 1 schema=ok evidence=issues: title: value_without_evidence, brand: value_without_evidence, price: value_without_evidence
- `live-colourpop-01`: attempt 0 schema=invalid 11 errors, e.g. `specifications.0.quotes: List should have at least 1 item after validation, not 0`; `specifications.1.quotes: List should have at least 1 item after validation, not 0`; `specifications.2.quotes: List should have at least 1 item after validation, not 0` | attempt 1 schema=invalid 13 errors, e.g. `specifications.0.quotes: List should have at least 1 item after validation, not 0`; `specifications.1.quotes: List should have at least 1 item after validation, not 0`; `specifications.2.quotes: List should have at least 1 item after validation, not 0`
- `live-colourpop-02`: attempt 0 schema=invalid 2 errors, e.g. `specifications.0.quotes: List should have at least 1 item after validation, not 0`; `features.0.quotes: List should have at least 1 item after validation, not 0` | attempt 1 schema=invalid 7 errors, e.g. `specifications.0.quotes: List should have at least 1 item after validation, not 0`; `specifications.1.quotes: List should have at least 1 item after validation, not 0`; `features.0.quotes: List should have at least 1 item after validation, not 0`
- `live-colourpop-03`: attempt 0 schema=invalid 3 errors, e.g. `specifications.0.value: String should have at least 1 character`; `specifications.0.quotes: List should have at least 1 item after validation, not 0`; `features.0.quotes: List should have at least 1 item after validation, not 0` | attempt 1 schema=invalid 3 errors, e.g. `specifications.0.value: String should have at least 1 character`; `specifications.0.quotes: List should have at least 1 item after validation, not 0`; `features.0.quotes: List should have at least 1 item after validation, not 0`
- `live-colourpop-04`: attempt 0 schema=ok evidence=issues: title: value_without_evidence, brand: value_without_evidence, price: value_without_evidence | attempt 1 schema=ok evidence=issues: title: value_without_evidence, brand: value_without_evidence
- `live-brooklinen-01`: attempt 0 schema=ok evidence=issues: title: value_without_evidence | attempt 1 schema=ok evidence=issues: title: value_without_evidence, brand: value_without_evidence, specifications[0]: unsupported_claim
- `live-brooklinen-02`: attempt 0 schema=invalid 13 errors, e.g. `specifications.0.quotes: List should have at least 1 item after validation, not 0`; `specifications.1.quotes: List should have at least 1 item after validation, not 0`; `specifications.2.quotes: List should have at least 1 item after validation, not 0` | attempt 1 schema=invalid 20 errors, e.g. `specifications.0.value: String should have at least 1 character`; `specifications.0.quotes: List should have at least 1 item after validation, not 0`; `specifications.1.value: String should have at least 1 character`
- `live-brooklinen-03`: attempt 0 schema=ok evidence=issues: title: value_without_evidence, brand: value_without_evidence | attempt 1 schema=ok evidence=issues: title: value_without_evidence, brand: value_without_evidence
- `live-brooklinen-04`: attempt 0 schema=invalid 3 errors, e.g. `specifications.0.quotes: List should have at least 1 item after validation, not 0`; `features.0.quotes: List should have at least 1 item after validation, not 0`; `contradictions.0.quotes: List should have at least 2 items after validation, not 0` | attempt 1 schema=invalid 3 errors, e.g. `features.0.text: String should have at least 1 character`; `features.0.quotes.0.text: String should have at least 1 character`; `contradictions.0.quotes.1.text: String should have at least 1 character`
- `extra-adafruit-01`: attempt 0 schema=invalid 2 errors, e.g. `features.0.quotes: List should have at least 1 item after validation, not 0`; `contradictions.0.quotes: List should have at least 2 items after validation, not 1` | attempt 1 schema=invalid 5 errors, e.g. `specifications.0.quotes: List should have at least 1 item after validation, not 0`; `specifications.1.quotes: List should have at least 1 item after validation, not 0`; `specifications.2.quotes: List should have at least 1 item after validation, not 0`
- `extra-adafruit-02`: attempt 0 schema=invalid 2 errors, e.g. `specifications.0.quotes: List should have at least 1 item after validation, not 0`; `features.0.quotes: List should have at least 1 item after validation, not 0` | attempt 1 schema=invalid 4 errors, e.g. `specifications.0.quotes: List should have at least 1 item after validation, not 0`; `specifications.1.quotes: List should have at least 1 item after validation, not 0`; `features.0.quotes: List should have at least 1 item after validation, not 0`
- `extra-adafruit-03`: attempt 0 schema=invalid 3 errors, e.g. `features.0.quotes: List should have at least 1 item after validation, not 0`; `features.1.quotes: List should have at least 1 item after validation, not 0`; `features.2.quotes: List should have at least 1 item after validation, not 0` | attempt 1 schema=invalid 2 errors, e.g. `features.0.quotes.0.text: String should have at least 1 character`; `features.1.quotes.0.text: String should have at least 1 character`
- `extra-sparkfun-02`: attempt 0 schema=invalid 3 errors, e.g. `features.0.quotes: List should have at least 1 item after validation, not 0`; `features.1.quotes: List should have at least 1 item after validation, not 0`; `features.2.quotes: List should have at least 1 item after validation, not 0` | attempt 1 schema=invalid 6 errors, e.g. `specifications.0.quotes: List should have at least 1 item after validation, not 0`; `specifications.1.quotes: List should have at least 1 item after validation, not 0`; `features.0.quotes: List should have at least 1 item after validation, not 0`
- `extra-sparkfun-03`: attempt 0 schema=ok evidence=issues: title: value_without_evidence, brand: value_without_evidence, price: value_without_evidence | attempt 1 schema=invalid 8 errors, e.g. `specifications.1.quotes: List should have at least 1 item after validation, not 0`; `specifications.2.quotes: List should have at least 1 item after validation, not 0`; `features.0.quotes: List should have at least 1 item after validation, not 0` evidence=issues: title: value_without_evidence, brand: value_without_evidence, price: value_without_evidence
- `extra-ikea-01`: attempt 0 schema=invalid 5 errors, e.g. `specifications.0.quotes: List should have at least 1 item after validation, not 0`; `specifications.1.quotes: List should have at least 1 item after validation, not 0`; `specifications.2.quotes: List should have at least 1 item after validation, not 0` | attempt 1 schema=invalid 5 errors, e.g. `specifications.0.quotes: List should have at least 1 item after validation, not 0`; `specifications.1.quotes: List should have at least 1 item after validation, not 0`; `specifications.2.quotes: List should have at least 1 item after validation, not 0`
- `extra-ikea-02`: attempt 0 schema=invalid 7 errors, e.g. `specifications.0.quotes: List should have at least 1 item after validation, not 0`; `specifications.1.quotes: List should have at least 1 item after validation, not 0`; `specifications.2.quotes: List should have at least 1 item after validation, not 0` | attempt 1 schema=invalid 10 errors, e.g. `specifications.0.quotes: List should have at least 1 item after validation, not 0`; `specifications.1.quotes: List should have at least 1 item after validation, not 0`; `specifications.2.quotes: List should have at least 1 item after validation, not 0`
- `extra-ikea-03`: attempt 0 schema=invalid 7 errors, e.g. `specifications.0.quotes: List should have at least 1 item after validation, not 0`; `specifications.1.quotes: List should have at least 1 item after validation, not 0`; `specifications.2.quotes: List should have at least 1 item after validation, not 0` | attempt 1 schema=invalid 3 errors, e.g. `specifications.0.quotes: List should have at least 1 item after validation, not 0`; `specifications.1.quotes: List should have at least 1 item after validation, not 0`; `features.0.quotes: List should have at least 1 item after validation, not 0`
- `extra-toscrape-01`: attempt 0 schema=invalid 8 errors, e.g. `specifications.0.quotes: List should have at least 1 item after validation, not 0`; `specifications.1.quotes: List should have at least 1 item after validation, not 0`; `specifications.2.quotes: List should have at least 1 item after validation, not 0` | attempt 1 schema=invalid 9 errors, e.g. `specifications.0.quotes: List should have at least 1 item after validation, not 0`; `specifications.1.quotes: List should have at least 1 item after validation, not 0`; `specifications.2.quotes: List should have at least 1 item after validation, not 0`
- `extra-toscrape-02`: attempt 0 provider_error=truncated

## Skipped

- `live-beardbrand-01`: non-physical: membership
- `live-tentree-01`: non-physical: e-gift code
- `live-tentree-02`: non-physical: tree-planting package
- `live-tentree-03`: non-physical: tree-planting package
- `extra-sparkfun-01`: category listing page, not a product page
