# ANSME synthetic evaluation (deterministic extractor)

Generated 2026-12-11T17:55:53+00:00 at commit `4748397` plus uncommitted changes.

Labels: correct by construction (each fictional page is rendered from its labels). These pages test purpose-built layouts and adversarial cases; they do not measure accuracy on real retailers.

Scored pages: 26. Skipped/excluded: 0.

## Fields

| Field | Labelled (present/absent) | Correct | Wrong (confident) | Missing (unknown) | Accuracy | Precision | Recall | F1 | Unknown rate |
|---|---|---|---|---|---|---|---|---|---|
| title | 26/0 | 26 | 0 | 0 | 100.0% | 100.0% | 100.0% | 100.0% | 0.0% |
| brand | 25/1 | 26 | 0 | 0 | 100.0% | 100.0% | 100.0% | 100.0% | 0.0% |
| price | 25/1 | 26 | 0 | 0 | 100.0% | 100.0% | 100.0% | 100.0% | 0.0% |
| price_currency | 25/1 | 26 | 0 | 0 | 100.0% | 100.0% | 100.0% | 100.0% | 0.0% |

## Specifications

- Recall: 45/45 labelled specs found (100.0%).
- Precision, only on 0 rows labelled exhaustively: n/a of 0 returned specs.

## Requirements

- 57 labelled requirements; accuracy 66.7%; unknown rate 52.6%; confidently wrong: 0.
- `met`: labelled 30, predicted 26, precision 100.0%, recall 86.7%, F1 92.9%.
- `not_met`: labelled 14, predicted 1, precision 100.0%, recall 7.1%, F1 13.3%.

Confusion matrix (rows: label, columns: predicted):

| label \ predicted | met | not_met | contradicted | unknown | total |
|---|---|---|---|---|---|
| met | 26 | 0 | 0 | 4 | 30 |
| not_met | 0 | 1 | 0 | 13 | 14 |
| contradicted | 0 | 0 | 0 | 2 | 2 |
| unknown | 0 | 0 | 0 | 11 | 11 |

## Errors by page

- `syn-01-bottle-jsonld`: req 'dishwasher safe': not_met→unknown
- `syn-02-headphones-text`: req 'noise cancellation': not_met→unknown
- `syn-04-missing-price`: req 'dimmable': met→unknown
- `syn-06-seller-five-stars`: req 'dimmable': not_met→unknown
- `syn-07-contradiction`: req 'packable': met→unknown; req 'waterproof': contradicted→unknown
- `syn-08-meta-only`: req 'dishwasher safe': not_met→unknown
- `syn-09-strike-price`: req 'headphone jack': not_met→unknown
- `syn-10-table-specs`: req 'wall mount included': not_met→unknown
- `syn-11-no-brand`: req 'dishwasher safe': not_met→unknown
- `syn-13-rating-only-text`: req 'oven safe': met→unknown
- `syn-15-backpack-negations`: req 'hip belt': not_met→unknown; req 'rain cover': not_met→unknown
- `syn-16-air-fryer`: req 'digital display': met→unknown
- `syn-18-watch`: req 'smart notifications': not_met→unknown
- `syn-19-chair-contradict-weight`: req 'supports 120 kg': contradicted→unknown
- `syn-20-speaker`: req 'speakerphone': not_met→unknown
- `syn-24-detergent`: req 'wool safe': not_met→unknown
- `syn-25-tent`: req 'footprint included': not_met→unknown

## Skipped

