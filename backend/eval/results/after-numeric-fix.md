# ANSME extraction evaluation (after numeric fix)

> **Snapshot, not the baseline.** Run on the uncommitted numeric-requirement change on top of commit `5407942` (the line below names HEAD only). Same dataset as the baseline in [REPORT.md](REPORT.md). The change was partly motivated by case `syn-19`, so this is not independent validation.

Generated 2026-12-11T00:05:48+00:00 at commit `5407942`.

Labels: synthetic pages are correct by construction; live labels come from each store's
Shopify product JSON and are **unreviewed drafts** (`needs_human_review`). Live pages
label only title, brand (Shopify `vendor`), price (first available variant) and currency.

"wrong value" counts confident wrong answers; a missing value is not counted there because
ANSME's verdict treats a missing field as unknown, while a wrong one silently skews it.

## Dataset

| | synthetic | live |
|---|---|---|
| ok | 26 | 28 |

## Synthetic pages

| metric | deterministic | AI-assisted |
|---|---|---|
| pages scored | 26 | not run (no --ai flag) |
| title accuracy | 100.0% (26/26; 0 wrong value) | not run (no --ai flag) |
| brand accuracy | 76.9% (20/26; 0 wrong value) | not run (no --ai flag) |
| price accuracy | 100.0% (26/26; 0 wrong value) | not run (no --ai flag) |
| price_currency accuracy | 100.0% (26/26; 0 wrong value) | not run (no --ai flag) |
| rating accuracy | 100.0% (26/26; 0 wrong value) | not run (no --ai flag) |
| review_count accuracy | 100.0% (26/26; 0 wrong value) | not run (no --ai flag) |
| title token F1 (mean) | 1.0 | not run (no --ai flag) |
| specification recall | 100.0% (45/45) | not run (no --ai flag) |
| requirement status accuracy | 61.4% (35/57) | not run (no --ai flag) |
| quote validity | n/a (no quotes) | not run (no --ai flag) |
| unsupported-claim rate | n/a | not run (no --ai flag) |
| latency p50 / p95 (ms) | 8.0 / 15.0 | not run (no --ai flag) |
| model cost (USD, total) | 0 | not run (no --ai flag) |

Deterministic requirement confusion (expected → predicted): not_met: {'unknown': 13}; unknown: {'unknown': 12}; met: {'met': 23, 'unknown': 7}; contradicted: {'unknown': 2}

<details><summary>Deterministic field errors</summary>

- `syn-02-headphones-text`: brand expected "Nordwave", got null
- `syn-06-seller-five-stars`: brand expected "Brightr", got null
- `syn-12-mixed-currency-text`: brand expected "Orbit", got null
- `syn-13-rating-only-text`: brand expected "Hearthstone", got null
- `syn-19-chair-contradict-weight`: brand expected "Contour", got null
- `syn-26-zero-rating-text`: brand expected "Glowmint", got null

</details>

## Live pages

| metric | deterministic | AI-assisted |
|---|---|---|
| pages scored | 28 | not run (no --ai flag) |
| title accuracy | 85.7% (24/28; 4 wrong value) | not run (no --ai flag) |
| brand accuracy | 64.3% (18/28; 0 wrong value) | not run (no --ai flag) |
| price accuracy | 78.6% (22/28; 0 wrong value) | not run (no --ai flag) |
| price_currency accuracy | 78.6% (22/28; 0 wrong value) | not run (no --ai flag) |
| title token F1 (mean) | 0.9462 | not run (no --ai flag) |
| price matches any variant | 78.6% (22/28) | not run (no --ai flag) |
| quote validity | n/a (no quotes) | not run (no --ai flag) |
| unsupported-claim rate | n/a | not run (no --ai flag) |
| latency p50 / p95 (ms) | 193.2 / 721.6 | not run (no --ai flag) |
| model cost (USD, total) | 0 | not run (no --ai flag) |

<details><summary>Deterministic field errors</summary>

- `live-allbirds-01`: title expected "Men's Wool Runner - Natural Grey (Light Grey Sole)", got "Men's Wool Runner"
- `live-allbirds-02`: title expected "Men's Wool Runner NZ - Medium Grey (Blizzard Sole)", got "Men's Wool Runner NZ"
- `live-allbirds-03`: title expected "Women's Cruiser Canvas - Blizzard (Blizzard Sole)", got "Women's Canvas Cruiser"
- `live-allbirds-04`: title expected "Women's Breezer Mary Jane - Dusty Pink (Dusty Pink Sole)", got "Women's Breezer Mary Jane"
- `live-boat-01`: brand expected "boAtlifestylein", got null
- `live-boat-02`: brand expected "boAtlifestylein", got null
- `live-tentree-01`: price expected 25.0, got null; price_currency expected "USD", got null
- `live-tentree-04`: price expected 46.8, got null; price_currency expected "USD", got null
- `live-colourpop-01`: brand expected "ColourPop", got null
- `live-colourpop-02`: brand expected "ColourPop", got null
- `live-colourpop-03`: brand expected "ColourPop", got null
- `live-colourpop-04`: brand expected "ColourPop", got null
- `live-brooklinen-01`: brand expected "Brooklinen", got null; price expected 169.0, got null; price_currency expected "USD", got null
- `live-brooklinen-02`: brand expected "Brooklinen", got null; price expected 89.0, got null; price_currency expected "USD", got null
- `live-brooklinen-03`: brand expected "Brooklinen", got null; price expected 24.75, got null; price_currency expected "USD", got null
- `live-brooklinen-04`: brand expected "Brooklinen", got null; price expected 89.0, got null; price_currency expected "USD", got null

</details>

## Not measured

- Review sentiment: ANSME does not collect review text, so nothing about sentiment is evaluated.
- Rating, review count, specifications and requirements on live pages (unlabelled).
