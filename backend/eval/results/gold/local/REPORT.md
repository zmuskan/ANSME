# ANSME gold subset: deterministic vs AI-assisted

Generated 2026-12-11T01:54:22+00:00 at commit `3649278`; model requested `ansme-llama3.2-16k:latest`; **local inference** (OpenAI-compatible server on this machine; no API spend). Local-model results are not Anthropic results.

Labels: reviewed by the assistant (Claude) against snapshot text, JSON-LD and meta tags; **not yet confirmed by a human**. This is a small set (see counts); treat rates as indicative.

Paired pages (AI run completed, both scored on the same records): 34. AI not run: 0. Skipped/excluded: 5.

## 1. Extraction accuracy

| Field | Det. precision | AI precision | Det. recall | AI recall | Det. F1 | AI F1 | Det. unknown | AI unknown | Det. wrong | AI wrong |
|---|---|---|---|---|---|---|---|---|---|---|
| title | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% | 0.0% | 0.0% | 0 | 0 |
| brand | 87.5% | 87.5% | 53.8% | 53.8% | 66.7% | 66.7% | 38.5% | 38.5% | 2 | 2 |
| price | 100.0% | 100.0% | 93.5% | 93.5% | 96.7% | 96.7% | 6.5% | 6.5% | 0 | 0 |
| price_currency | 100.0% | 100.0% | 93.5% | 93.5% | 96.7% | 96.7% | 6.5% | 6.5% | 0 | 0 |
| specifications | 14.3% | 11.8% | 81.8% | 81.8% | | | | | | |

Spec precision is measured only on rows labelled exhaustively.

## 2. Requirement accuracy

| Metric | Deterministic | AI-assisted |
|---|---|---|
| labelled | 18 | 18 |
| accuracy | 61.1% | 11.1% |
| unknown rate | 38.9% | 88.9% |
| confidently wrong | 0 | 0 |
| `met` precision / recall | 100.0% / 64.7% | 100.0% / 11.8% |
| `not_met` precision / recall | n/a / 0.0% | n/a / 0.0% |
| confusion (label → predicted) | `{"met": {"met": 11, "unknown": 6}, "not_met": {"unknown": 1}}` | `{"met": {"unknown": 15, "met": 2}, "not_met": {"unknown": 1}}` |

The AI column is the model's own validated assessments. On pages where AI extraction failed, every requirement counts as unknown; in production `/analyze` falls back to the deterministic matcher on those pages, so this column measures the model, not the combined system.

## 3. Quote validity (AI only; the deterministic extractor makes no quotes)

- Valid quotes: 43/47 (91.5%), measured before invalid claims are removed.
- Unsupported claims: 15/41 (36.6%).
- Workflow outcomes: {'failed': 20, 'sanitized': 14}.

## 4. Explanation grounding (AI only)

- Outcomes: {'not_run': 20, 'accepted': 8, 'grounding_failed': 5, 'accepted_after_retry': 1}.
- `accepted`: passed the grounding check first time; `accepted_after_retry`: after one retry; `grounding_failed`: every call returned but no draft passed; `provider_error:<code>`: a call failed and no draft was checked; `not_attempted`: no evidence to cite; `not_run`: extraction produced no evidence record.

## Latency and cost

- AI latency per page p50/p95 (extraction + explanation): 29029 / 221383 ms; extraction p50 28728 ms; explanation p50/p95 3867 / 17472 ms.
- Spend: $0.0000 of a $2.00 cap ($0.0000 of it charged at worst case for calls without usage); calls sent 88, refused before sending 0; stop reason: none.
- By phase: extraction 34 calls $0.0000; repair 34 calls $0.0000; explanation 14 calls $0.0000; explanation_retry 6 calls $0.0000
- Models returned: ansme-llama3.2-16k:latest; substitutions: 0.

## AI errors by page

- `live-allbirds-01`: req 'wool': met→unknown
- `live-boat-01`: brand: missing (got None)
- `live-boat-02`: brand: missing (got None)
- `live-boat-03`: brand: wrong (got 'boAtlifestylein'); req 'battery at least 30 days': met→unknown; req 'display at least 1.8 inch': met→unknown
- `live-boat-04`: brand: wrong (got 'boAtlifestylein'); req 'at least 400 w': met→unknown; req 'wall mountable': met→unknown
- `live-deathwish-01`: req 'keurig compatible': met→unknown
- `live-tentree-04`: price: missing (got None); price_currency: missing (got None)
- `live-colourpop-01`: brand: missing (got None)
- `live-colourpop-02`: brand: missing (got None)
- `live-colourpop-03`: brand: missing (got None)
- `live-colourpop-04`: brand: missing (got None)
- `live-brooklinen-01`: brand: missing (got None)
- `live-brooklinen-02`: brand: missing (got None)
- `live-brooklinen-03`: brand: missing (got None)
- `live-brooklinen-04`: brand: missing (got None); price: missing (got None); price_currency: missing (got None)
- `extra-adafruit-02`: req '5 v output': met→unknown
- `extra-adafruit-03`: req '10000 mah': not_met→unknown; req 'at least 5000 mah': met→unknown; req 'two usb outputs': met→unknown
- `extra-sparkfun-02`: req 'iron base': met→unknown
- `extra-sparkfun-03`: req '6 coin types': met→unknown; req 'standby current under 100 ma': met→unknown
- `extra-ikea-03`: req 'max load at least 10 kg': met→unknown; req 'width 40 cm': met→unknown
- `extra-toscrape-01`: req 'in stock': met→unknown

## AI not run


## Skipped

- `live-beardbrand-01`: non-physical: membership
- `live-tentree-01`: non-physical: e-gift code
- `live-tentree-02`: non-physical: tree-planting package
- `live-tentree-03`: non-physical: tree-planting package
- `extra-sparkfun-01`: category listing page, not a product page
