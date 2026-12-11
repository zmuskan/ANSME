# Real-retailer extraction check (2026-12-11)

11 public product pages, 5 retailers, fetched once each with the production extractor (`extract_product_data`), robots.txt checked for user-agent `ANSME`, 3 s pacing, no cookies, no login, no CAPTCHA/anti-bot workaround. Raw HTML is **not** stored here (sha256 in `retailers.json`).

**This is a smoke test, not a benchmark**: 11 pages, chosen by the developer, verified by Claude against the HTML actually received (not by a human, not against the JS-rendered page). Results reflect one fetch from one location (Bengaluru delivery address shown by Amazon) on one date.

| # | Retailer | Category | HTTP | Blocked | Title | Brand | Price | Rating / reviews | Specs | Verdict | Incorrect fields |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | Amazon India | electronics | 200 | no | boAt Rockerz 450/450R, 15 HRS Battery, 40m… | boAt | missing | 4.0 / 122303 | 58 | partial | — |
| 2 | Amazon India | appliance | 200 | no | Prestige 1.5L PKOSS Stainless Steel Electr… | Prestige | missing | 3.9 / 81027 | 34 | partial | — |
| 3 | Amazon India | footwear | 200 | no | Puma Men's Argus DP Puma Black, Puma Silve… | PUMA | missing | 5.0 / None | 4 | partial | rating, specification names |
| 4 | Myntra | clothing | 200 | no | The Roadster Lifestyle Co Men White Solid … | Roadster | 293 INR | missing | 0 | success | — |
| 5 | Myntra | clothing | 200 | no | Roadster Men White Pure Cotton T-shirt | Roadster | 399 INR | missing | 0 | success | — |
| 6 | Croma | appliance | 200 | no | Buy PHILIPS 2000 Series 6.2L 1700 Watt Dig… | missing | missing | missing | 6 | partial | title |
| 7 | Croma | appliance | 200 | no | Buy Prestige Nutrifry 4.5L 1200 Watt Digit… | missing | missing | missing | 6 | partial | title |
| 8 | Campus Shoes | footwear | 200 | no | PORT Black Men's Running Shoes | Campus Shoes | 889 INR | 4.5 / 87 | 0 | success | — |
| 9 | Campus Shoes | footwear | 200 | no | NORTH PLUS Black Men's Running Shoes | Campus Shoes | 1199 INR | 4.5 / 87 | 0 | success | — |
| 10 | Snitch | clothing | 200 | no | Oversized Crushed Seersucker Shirt | SNITCH | 1219 INR | 4.6 / 113 | 3 | success | — |
| 11 | Snitch | clothing | 200 | no | Knitted Oversized Shirt | SNITCH | missing | missing | 0 | partial | — |

## Per-page notes

1. **Amazon India (electronics)**: https://www.amazon.in/Rockerz-450-Wireless-Bluetooth-Headphone/dp/B07PR1CL3S  
   Price absent is correct: received HTML shows 'Currently unavailable' and no buy box; the only ₹ amounts on the page belong to carousel products and were (correctly) not used. Title/brand/rating 4.0/reviews 122,303 match #acrPopover/#acrCustomerReviewText.  
   *Cause:* page: no offer (item unavailable)
2. **Amazon India (appliance)**: https://www.amazon.in/Prestige-Electric-Kettle-PKOSS-1500watts/dp/B01MQZ7J8K  
   Price absent is correct: buy box says 'See All Buying Options' / 'No featured offers'; no core price block. Carousel prices correctly ignored. Rating 3.9 / 81,027 reviews match the page.  
   *Cause:* page: no featured offer
3. **Amazon India (footwear)**: https://www.amazon.in/Puma-Argus-Black-Silver-Running/dp/B0BXCMG5CC  
   Price absent is correct ('Currently unavailable'). rating=5.0 is WRONG: the page has no aggregate rating (#acrPopover absent); 5.0 came from a single customer review's star icon (class 'cr-lightbox-review-rating') matched by the generic [class*=rating] fallback. Spec names 'Date First Available' and 'ASIN' keep a trailing U+200F (RTL mark).  
   *Cause:* extractor: rating fallback matches an individual review; spec-name normalisation keeps U+200F
4. **Myntra (clothing)**: https://www.myntra.com/tshirts/roadster/the-roadster-lifestyle-co-men-white-solid-round-neck--cotton-t-shirt/10424638/buy  
   Title/brand/price 293 INR all from the page's Product JSON-LD (offers.price '293', priceCurrency INR). No rating, review or spec data in received HTML (client-rendered).  
   *Cause:* page: specs/ratings rendered client-side
5. **Myntra (clothing)**: https://www.myntra.com/tshirts/roadster/roadster-men-white-solid-round-neck-t-shirt/9793513/buy  
   Title/brand/price 399 INR from Product JSON-LD. No rating/specs in received HTML.  
   *Cause:* page: specs/ratings rendered client-side
6. **Croma (appliance)**: https://www.croma.com/philips-2000-series-6-2l-1700-watt-digital-air-fryer-with-rapid-air-technology-black-/p/306892  
   Product JSON-LD is malformed (raw control characters, then extra data) so it fails to parse; that block declares name, price 9299.00 INR and brand. Extractor fell back to og:title, giving the retailer's 'Buy ... Online - Croma' wrapper. 6 genuine key specs extracted.  
   *Cause:* page: malformed JSON-LD; extractor: no lenient JSON-LD recovery, no retailer title-wrapper stripping
7. **Croma (appliance)**: https://www.croma.com/prestige-nutrifry-4-5l-1200-watt-digital-air-fryer-with-8-preset-menus-black-/p/307761  
   Same as the other Croma page: malformed Product JSON-LD declares price 4549.00 INR; extractor missed price/brand and used og:title wrapper.  
   *Cause:* page: malformed JSON-LD; extractor: no lenient JSON-LD recovery
8. **Campus Shoes (footwear)**: https://www.campusshoes.com/products/port-blk-d-gry-mens-running-shoes  
   Price 889 INR matches JSON-LD and visible 'Rs. 889.00' (MRP Rs. 1,119 shown separately; offer price Rs. 800.10 is a coupon). JSON-LD declares availability OutOfStock (not surfaced by extractor). Rating 4.5 / 87 is page-declared JSON-LD aggregateRating, but identical on both Campus products — likely a store-wide figure; flagged as suspicious source data, not an extractor error.  
   *Cause:* page: possibly store-wide aggregateRating
9. **Campus Shoes (footwear)**: https://www.campusshoes.com/products/north-plus-mens-blk-running-shoes  
   Price 1199 INR matches JSON-LD and visible 'Rs. 1,199.00'. Same suspicious 4.5 / 87 aggregateRating as the other Campus page.  
   *Cause:* page: possibly store-wide aggregateRating
10. **Snitch (clothing)**: https://www.snitch.com/men-shirts/textured-oversized-shirt-4mss3902-01/8714014687394/buy  
   Title 'Oversized Crushed Seersucker Shirt', price 1219 INR, rating 4.6 / 113 all come from the page's own Product JSON-LD; the URL slug ('textured-oversized-shirt') differs but the page itself names this product. Delivery/return fees (₹29/₹49/₹25) correctly not used as price.
11. **Snitch (clothing)**: https://www.snitch.co.in/products/textured-oversized-shirt-4mss3772-08  
   No JSON-LD and no visible price in received HTML (page shows sold out). Price only exists in Shopify 'var meta' variants as 140900 (minor units, no currency) — not used; recovering it would require assuming currency/minor units.  
   *Cause:* page: price only in Shopify script data, item sold out

## Summary

- Access: 11/11 HTTP 200, robots allowed, no block/CAPTCHA page detected.
- Title present 11/11; correct 9/11 (Croma ×2 carry the retailer's 'Buy … Online - Croma' wrapper).
- Brand present 9/11, no wrong brand (Croma ×2 missing — in malformed JSON-LD).
- Price present 5/11, no wrong price. (Corrected 2026-12-11: an earlier version of this line said 6/11.) Of the 6 missing: 3 Amazon pages had no offer on the page (correct), Snitch.co.in was sold out with price only in script data, and 2 Croma prices were in malformed JSON-LD (**extractor gap**).
- Rating present 6/11, 1 confidently wrong (Amazon Puma: single-review star used as product rating — **extractor bug**). Campus 4.5/87 is page-declared but identical across products (suspicious source data).
- Specs: Amazon 4–58 rows; Croma 6; Snitch.com 3; Myntra/Campus/Snitch.co.in 0 (not in received HTML). Amazon spec names can keep a U+200F mark (**normalisation bug**).

## After the fixes (2026-12-11, final sprint)

The three extractor issues above were fixed, and re-checked on the **same saved HTML** (no re-fetch). Regression tests (`tests/test_retailer_regressions.py`) use synthetic pages in `tests/fixtures/retail/`: they copy the DOM and JSON-LD structure of the Amazon and two Croma pages, including the review-only star, the right-to-left marks and both JSON-LD faults, but every brand, product, text, price and URL is invented. Each reproduces its bug with the pre-fix extractor (the invisible-mark one with the Phase 2 list extractor, which introduced it). No retailer HTML is committed; the saved pages stay outside the repository.

| Field | Before | After | Notes |
|---|---|---|---|
| Title correct | 9/11 | 11/11 | Croma titles now come from the recovered Product JSON-LD |
| Brand present (none wrong) | 9/11 | 11/11 | Croma: Philips, Prestige |
| Price present (none wrong) | 5/11 | 7/11 | Croma ₹9,299 and ₹4,549. The other 4 missing prices are page limitations (3 Amazon items without an offer, Snitch.co.in sold out) |
| Rating present | 6/11 (1 wrong) | 7/11 (0 wrong) | Puma no longer reports a single review's 5.0. Croma reports its declared aggregate 4.75 |
| Spec names with invisible marks | 1 page | 0 | Amazon `ASIN ‏` → `ASIN` |

How each fix works:
- **Rating:** a rating found by the generic fallback is used only inside markup that names an aggregate (`average`, `aggregate`, `overall`, `summary`, schema.org `AggregateRating`). It is never used inside an individual review (schema.org `Review`, Amazon `cr-`/`data-hook=review`, Judge.me `jdgm-rev__`) or inside a block that wraps reviews. JSON-LD `aggregateRating` and Amazon `#acrPopover` are unchanged.
- **Croma:** only when no well-formed Product JSON-LD exists, a block that failed strict parsing is re-read for exactly two faults: raw control characters inside strings, and at most two surplus closing braces. The recovered product is used only if its name is the page's title. Its brand is kept only if that brand appears in the product name. Its offer is kept only if the offer URL is this page and the price is positive in an ISO currency. Anything else is not repaired.
- **Unicode:** bidi marks, zero-width space, word joiner, BOM and soft hyphen are removed from specification names and values. ZWJ/ZWNJ are kept, because Indic and Persian spelling needs them. `spec_table_text`, the text AI quotes are checked against, keeps the page's exact characters.

The fixed extractor gave identical output on all 34 gold and 26 synthetic snapshots (field-by-field diff); only these retailer pages changed. In a live re-fetch through the Docker image the same day, the Croma Philips page returned Philips, ₹9,299 and a 4.75 rating from 7 reviews.

## Proposed fixes (implemented in the final sprint; see above)

1. Rating fallback: exclude nodes inside individual reviews (e.g. ancestors with review/`cr-` classes, `[data-hook=review]`), or only accept the generic fallback when it is near the product title/buy box. Test: Puma-style fixture must give rating None.
2. Spec-name normalisation: strip Unicode format characters (category Cf: U+200E/U+200F/U+200B) from names.
3. Lenient JSON-LD: retry failed blocks with `json.JSONDecoder(strict=False).raw_decode` (first object only). Would recover Croma name/brand/price; values still go through the existing validators.
4. Optional: surface `offers.availability` (Campus PORT is OutOfStock while a price is shown).
