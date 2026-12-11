# ANSME gold evaluation (deterministic extractor)

Generated 2026-12-11T16:04:40+00:00 at commit `4748397` plus uncommitted changes.

Labels: reviewed by the assistant (Claude) against snapshot text, JSON-LD and meta tags; **not yet confirmed by a human**. This is a small set (see counts); treat rates as indicative. Fixes evaluated here were developed while looking at these pages, so this is not an independent benchmark.

Scored pages: 34. Skipped/excluded: 5.

## Fields

| Field | Labelled (present/absent) | Correct | Wrong (confident) | Missing (unknown) | Accuracy | Precision | Recall | F1 | Unknown rate |
|---|---|---|---|---|---|---|---|---|---|
| title | 34/0 | 34 | 0 | 0 | 100.0% | 100.0% | 100.0% | 100.0% | 0.0% |
| brand | 26/2 | 25 | 1 | 2 | 89.3% | 95.8% | 88.5% | 92.0% | 7.7% |
| price | 31/0 | 29 | 0 | 2 | 93.5% | 100.0% | 93.5% | 96.7% | 6.5% |
| price_currency | 31/0 | 29 | 0 | 2 | 93.5% | 100.0% | 93.5% | 96.7% | 6.5% |

Wrong values that equal the page's raw declared value (still counted as wrong against the canonical label): {"brand": 1}.

## Specifications

- Recall: 13/13 labelled specs found (100.0%).
- Precision, only on 4 rows labelled exhaustively: 100.0% of 4 returned specs.

## Requirements

- 18 labelled requirements; accuracy 72.2%; unknown rate 27.8%; confidently wrong: 0.
- `met`: labelled 17, predicted 13, precision 100.0%, recall 76.5%, F1 86.7%.
- `not_met`: labelled 1, predicted 0, precision n/a, recall 0.0%, F1 n/a.

Confusion matrix (rows: label, columns: predicted):

| label \ predicted | met | not_met | unknown | total |
|---|---|---|---|---|
| met | 13 | 0 | 4 | 17 |
| not_met | 0 | 0 | 1 | 1 |

## Errors by page

- `live-boat-01`: brand: missing (got None)
- `live-boat-02`: brand: missing (got None)
- `live-boat-03`: req 'battery at least 30 days': met→unknown
- `live-boat-04`: brand: wrong (got 'boAtlifestylein', the page's raw declared value)
- `live-tentree-04`: price: missing (got None); price_currency: missing (got None)
- `live-brooklinen-04`: price: missing (got None); price_currency: missing (got None)
- `extra-adafruit-03`: req '10000 mah': not_met→unknown
- `extra-sparkfun-03`: req 'standby current under 100 ma': met→unknown
- `extra-ikea-03`: req 'max load at least 10 kg': met→unknown; req 'width 40 cm': met→unknown

## Skipped

- `live-beardbrand-01`: non-physical: membership
- `live-tentree-01`: non-physical: e-gift code
- `live-tentree-02`: non-physical: tree-planting package
- `live-tentree-03`: non-physical: tree-planting package
- `extra-sparkfun-01`: category listing page, not a product page
