# ANSME gold-subset evaluation (deterministic extractor)

Generated 2026-12-11T00:59:39+00:00 at commit `3649278`.

Labels: reviewed by the assistant (Claude) against snapshot text, JSON-LD and meta tags; **not yet confirmed by a human**. This is a small set (see counts); treat rates as indicative.

Scored pages: 34. Skipped/excluded: 5.

## Fields

| Field | Labelled (present/absent) | Correct | Wrong (confident) | Missing (unknown) | Precision | Recall | F1 | Unknown rate |
|---|---|---|---|---|---|---|---|---|
| title | 34/0 | 34 | 0 | 0 | 100.0% | 100.0% | 100.0% | 0.0% |
| brand | 26/2 | 16 | 2 | 10 | 87.5% | 53.8% | 66.7% | 38.5% |
| price | 31/0 | 29 | 0 | 2 | 100.0% | 93.5% | 96.7% | 6.5% |
| price_currency | 31/0 | 29 | 0 | 2 | 100.0% | 93.5% | 96.7% | 6.5% |

## Specifications

- Recall: 9/11 labelled specs found (81.8%).
- Precision, only on 4 rows labelled exhaustively: 14.3% of 14 returned specs.

## Requirements

- 18 labelled requirements; accuracy 61.1%; unknown rate 38.9%; confidently wrong: 0.
- `met`: labelled 17, predicted 11, precision 100.0%, recall 64.7%.
- `not_met`: labelled 1, predicted 0, precision n/a, recall 0.0%.
- Confusion (label → predicted): `{"met": {"met": 11, "unknown": 6}, "not_met": {"unknown": 1}}`

## Errors by page

- `live-boat-01`: brand: missing (got None)
- `live-boat-02`: brand: missing (got None)
- `live-boat-03`: brand: wrong (got 'boAtlifestylein'); req 'battery at least 30 days': met→unknown
- `live-boat-04`: brand: wrong (got 'boAtlifestylein')
- `live-tentree-04`: price: missing (got None); price_currency: missing (got None)
- `live-colourpop-01`: brand: missing (got None)
- `live-colourpop-02`: brand: missing (got None)
- `live-colourpop-03`: brand: missing (got None)
- `live-colourpop-04`: brand: missing (got None)
- `live-brooklinen-01`: brand: missing (got None)
- `live-brooklinen-02`: brand: missing (got None)
- `live-brooklinen-03`: brand: missing (got None)
- `live-brooklinen-04`: brand: missing (got None); price: missing (got None); price_currency: missing (got None)
- `extra-adafruit-03`: req '10000 mah': not_met→unknown
- `extra-sparkfun-02`: req 'iron base': met→unknown
- `extra-sparkfun-03`: req 'standby current under 100 ma': met→unknown
- `extra-ikea-03`: req 'max load at least 10 kg': met→unknown; req 'width 40 cm': met→unknown
- `extra-toscrape-01`: req 'in stock': met→unknown

## Skipped

- `live-beardbrand-01`: non-physical: membership
- `live-tentree-01`: non-physical: e-gift code
- `live-tentree-02`: non-physical: tree-planting package
- `live-tentree-03`: non-physical: tree-planting package
- `extra-sparkfun-01`: category listing page, not a product page
