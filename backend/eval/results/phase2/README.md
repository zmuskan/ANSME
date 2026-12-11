# Phase 2 verification results (2026-12-11)

This folder holds the before and after evaluation of the Phase 2 extractor and matcher changes, plus a real-retailer smoke test. The committed baselines in `eval/results/` (`REPORT.md`, `latest.json`, `after-numeric-fix.*`, `gold/*`) are **not modified**.

| Path | What it is |
|---|---|
| `before/gold-*`, `before/synthetic-*` | Code at commit `4748397` (HEAD before Phase 2), run in a temporary git worktree against the **current** datasets and snapshots, so label corrections apply to both sides. The HEAD renderer titles the synthetic report "gold-subset"; it is the synthetic set. |
| `after/gold/`, `after/synthetic/` | Working tree (Phase 2 changes, uncommitted at generation time), deterministic extractor and `assess_requirement` matcher. |
| `after/*/local/` | Local Ollama model (`ansme-llama3.2-16k`, llama3.2 3B, 16k context) paired with deterministic results; no paid API calls. Includes per-page workflow diagnostics (schema errors by field path, evidence-validation issue codes). |
| `retailers/` | 11 live retailer pages, fetched once; raw HTML is not stored (sha256 recorded). |

Reports are written with an overwrite guard: `run_gold` refuses to replace an existing output unless `--overwrite` is passed.

## Datasets and caveats

- **Gold:** 34 scored pages (5 skipped or excluded), 18 labelled requirements. Labels were written by Claude against snapshot text, JSON-LD and meta tags, and were **not confirmed by a human**. The Phase 2 fixes were developed while looking at these pages. **This is not an independent benchmark**: rates are indicative, and a single page moves a requirement rate by about 5.6 points.
- **Synthetic:** 26 hand-built fixtures. They test specific behaviours and do not represent real pages.
- **Label changes approved by the project owner:**
  - syn-10 "120 hz" changed from `unknown` to `not_met`;
  - boAt canonical brand `boAt`, with the raw value `boAtlifestylein` kept in `source_values`;
  - `extra-adafruit-02` specifications added (PCB Dimensions, Weight).

  The Adafruit change is partly circular: the values were surfaced by the new extractor before the label changed.

## Headline deterministic results (gold, 34 pages)

| Metric | Before (`4748397`) | After |
|---|---|---|
| Brand F1 | 66.7% | 92.0% (P 95.8%, R 88.5%; 1 wrong = raw page value, 2 missing) |
| Price / currency F1 | 96.7% | 96.7% (unchanged) |
| Spec recall | 9/13 | 13/13 |
| Spec precision (exhaustively labelled rows) | 14.3% (2/14) | 100% (4/4 returned specs on 4 rows) |
| Requirement accuracy (n=18) | 61.1% | 72.2% |
| Requirement unknown rate | 38.9% | 27.8% |
| Confidently wrong requirements | 0 | 0 |

**Synthetic results (26 fixtures):**
- Requirement accuracy went from 61.4% to 66.7%, with 0 confidently wrong after the change.
- Brand recall went from 76% to 100%.

See the individual `REPORT.md` files for the confusion matrices.

## Local AI evaluation

See `after/gold/local/REPORT.md` and `after/synthetic/local/REPORT.md`. Every AI attempt records the following:
- whether the provider call failed (e.g. `truncated`);
- whether the output passed the `ProductEvidence` schema (with error paths only, no model text);
- the evidence-validation issue codes.

### Results (llama3.2 3B, local; 2026-12-11)

| Requirement metric | Gold det. | Gold AI only | Gold merged* | Synthetic det. | Synthetic AI only | Synthetic merged* |
|---|---|---|---|---|---|---|
| n | 18 | 18 | 18 | 57 | 57 | 57 |
| Accuracy | 72.2% | 0.0% | 72.2% | 66.7% | 42.1% | 75.4% |
| Unknown rate | 27.8% | 100% | 27.8% | 52.6% | 77.2% | 43.9% |
| Confidently wrong | 0 | 0 | 0 | 0 | 0 | 0 |

\* **Merged** is the production per-requirement rule, applied offline to the statuses recorded in `comparison.json`:
- AI unknown: keep the deterministic status.
- Deterministic unknown: use the AI status.
- Both definite and different: unknown.

On the synthetic set it changed 5 requirements, each from unknown to a correct `not_met`. On the gold set it changed nothing.

**Workflow outcomes:**
- Gold: 24 of 34 pages failed and 10 were sanitized.
- Synthetic: 16 of 26 failed and 10 were sanitized.
- Valid quotes: 92.7% (gold) and 98.1% (synthetic).

**Dominant schema errors:**
- On gold, 128 errors were `specifications.*.quotes` empty and 107 were `features.*.quotes` empty. The model emits claims without the required quotes.
- On pages that passed the schema, the evidence validator most often reported `value_without_evidence` on title, brand and price.

This is a model limitation; the validators are behaving as designed. The extraction rows in the AI column equal the deterministic rows because AI values only fill fields the deterministic extractor left empty, and only after validation. Identical numbers mean the model added nothing that passed validation.

The synthetic AI report's title reads "gold subset". That is a cosmetic renderer issue; the dataset line underneath is correct.

## Final sprint (2026-12-11, later the same day)

| Path | What it is |
|---|---|
| `final/gold/`, `final/synthetic/` | Deterministic re-run after the retailer fixes, the comparison-evidence change and the new requirement scoring. |
| `final/keyword-baseline/` | `run_eval` (the keyword baseline on the older 54-page set), redirected here so the committed `eval/results/REPORT.md` and `latest.json` were not overwritten (checked by sha256). |
| `retailers/REPORT.md` | Now includes the post-fix results, and a correction to the earlier price count (5/11, not 6/11). |
| `LIVE_UI_CHECKLIST.md` | Manual browser walkthrough. **Not yet run.** |

What changed on the evaluation sets:
- **Gold and synthetic:** `final/*/REPORT.md` is identical to `after/*/REPORT.md` apart from the header. None of these pages has the retailer patterns that were fixed, and the evaluation scores per-requirement status, which the new score formula does not change.
- **Requirement score formula:** it changed from `met / total` to `met / (met + not_met)`, with "insufficient evidence" when nothing is evaluable (see `SCORING.md`). This changes the 0–10 `requirement_match` shown to users, not the per-requirement statuses scored here.
- **Local AI results:** the AI-only and merged columns above are statuses and do not change either. The local model was not re-run.
- **Keyword baseline vs the committed December report:**
  - Synthetic brand accuracy rose from 76.9% to 100%, and live brand accuracy from 64.3% to 89.3%.
  - One live "wrong" brand is boAt-03. On that older, unreviewed label set the label is the raw `boAtlifestylein`, while the extractor returns the canonical `boAt`.
  - The requirement confusion changes come from the approved syn-10 label correction.

**Extraction latency:** in a controlled run over the 28 live snapshots in one process, HEAD (`4748397`) took ~125 ms at p50 and the current code ~150 ms, with p95 unchanged at ~450–490 ms. The harness's own latency columns vary with machine load and should not be compared across runs.
