# ANSME gold-subset evaluation (deterministic extractor)

Generated 2026-12-11T16:04:22+00:00 at commit `4748397`.

Labels: reviewed by the assistant (Claude) against snapshot text, JSON-LD and meta tags; **not yet confirmed by a human**. This is a small set (see counts); treat rates as indicative.

Scored pages: 26. Skipped/excluded: 0.

## Fields

| Field | Labelled (present/absent) | Correct | Wrong (confident) | Missing (unknown) | Precision | Recall | F1 | Unknown rate |
|---|---|---|---|---|---|---|---|---|
| title | 26/0 | 26 | 0 | 0 | 100.0% | 100.0% | 100.0% | 0.0% |
| brand | 25/1 | 20 | 0 | 6 | 100.0% | 76.0% | 86.4% | 24.0% |
| price | 25/1 | 26 | 0 | 0 | 100.0% | 100.0% | 100.0% | 0.0% |
| price_currency | 25/1 | 26 | 0 | 0 | 100.0% | 100.0% | 100.0% | 0.0% |

## Specifications

- Recall: 45/45 labelled specs found (100.0%).
- Precision, only on 0 rows labelled exhaustively: n/a of 0 returned specs.

## Requirements

- 57 labelled requirements; accuracy 61.4%; unknown rate 57.9%; confidently wrong: 0.
- `met`: labelled 30, predicted 23, precision 100.0%, recall 76.7%.
- `not_met`: labelled 14, predicted 1, precision 100.0%, recall 7.1%.
- Confusion (label → predicted): `{"not_met": {"unknown": 13, "not_met": 1}, "unknown": {"unknown": 11}, "met": {"met": 23, "unknown": 7}, "contradicted": {"unknown": 2}}`

## Errors by page

- `syn-01-bottle-jsonld`: req 'dishwasher safe': not_met→unknown
- `syn-02-headphones-text`: brand: missing (got None); req 'noise cancellation': not_met→unknown
- `syn-04-missing-price`: req 'dimmable': met→unknown
- `syn-06-seller-five-stars`: brand: missing (got None); req 'b22 base': met→unknown; req 'dimmable': not_met→unknown
- `syn-07-contradiction`: req 'packable': met→unknown; req 'waterproof': contradicted→unknown
- `syn-08-meta-only`: req 'dishwasher safe': not_met→unknown
- `syn-09-strike-price`: req 'headphone jack': not_met→unknown
- `syn-10-table-specs`: req 'wall mount included': not_met→unknown
- `syn-11-no-brand`: req 'dishwasher safe': not_met→unknown
- `syn-12-mixed-currency-text`: brand: missing (got None)
- `syn-13-rating-only-text`: brand: missing (got None); req 'oven safe': met→unknown
- `syn-14-yoga-mat`: req 'non-slip': met→unknown
- `syn-15-backpack-negations`: req 'hip belt': not_met→unknown; req 'rain cover': not_met→unknown
- `syn-16-air-fryer`: req 'digital display': met→unknown
- `syn-18-watch`: req 'smart notifications': not_met→unknown; req 'water resistant': met→unknown
- `syn-19-chair-contradict-weight`: brand: missing (got None); req 'supports 120 kg': contradicted→unknown
- `syn-20-speaker`: req 'speakerphone': not_met→unknown
- `syn-24-detergent`: req 'wool safe': not_met→unknown
- `syn-25-tent`: req 'footprint included': not_met→unknown
- `syn-26-zero-rating-text`: brand: missing (got None)

## Skipped

