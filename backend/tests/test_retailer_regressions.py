"""Regressions found in the 2026-12-11 real-retailer check.

``tests/fixtures/retail/`` holds synthetic pages. Each one copies the DOM or
JSON-LD structure of a real page seen in that check, but every brand, product,
text, price, id and URL is invented; no retailer HTML is committed. Each
fixture reproduces its bug with the extractor from before the fix.

1. Amazon India: the only "5.0 out of 5" on the page is one customer's
   review, and it was reported as the product rating.
2. Croma (two air fryer pages): the Product JSON-LD has raw newlines inside a
   string and a surplus closing brace, so it was dropped. Title, brand and
   price were then missing, and the title fell back to "Buy ... Online - Croma".
3. Amazon spec names kept invisible right-to-left marks ("ASIN \\u200f").
"""

from __future__ import annotations

import os
import unittest
from pathlib import Path

os.environ.setdefault("DATABASE_URL", "sqlite://")

from bs4 import BeautifulSoup

from app.services.product_extractor import (
    _extract_rating,
    _normalize_spec_name,
    _parse_product_page,
    _recover_jsonld,
)

FIXTURES = Path(__file__).parent / "fixtures" / "retail"
AMAZON_LIKE = "amazon_like_review_star.html"
AMAZON_LIKE_URL = "https://retailer.example/Northwind-Trailpace-Running-Shoes/dp/B0SYNTH001"
CROMA_P = "croma_like_p_description.html"
CROMA_P_URL = (
    "https://retailer.example/kestrel-3000-series-5-8l-1650-watt-digital-air-fryer-"
    "with-convection-grey-/p/900101"
)
CROMA_BR = "croma_like_br_description.html"
CROMA_BR_URL = (
    "https://retailer.example/ardent-crispmate-4l-1300-watt-digital-air-fryer-"
    "with-6-preset-menus-white-/p/900202"
)


def fixture(name: str) -> str:
    return (FIXTURES / name).read_text(encoding="utf-8")


def rating_of(body: str) -> float | None:
    return _extract_rating(BeautifulSoup(f"<html><body>{body}</body></html>", "lxml"), None)


def croma_like(script: str, *, title: str = "Buy Acme Air Fryer 4L Black Online - Croma",
               well_formed: str = "") -> str:
    extra = f'<script type="application/ld+json">{well_formed}</script>' if well_formed else ""
    return (f'<html><head><title>{title}</title><meta property="og:title" content="{title}">'
            f'<script type="application/ld+json">{script}</script>{extra}</head><body></body></html>')


# Same faults as Croma: a raw newline inside a string, one surplus "}".
MALFORMED = """{
  "@context": "https://schema.org/", "@type": "Product",
  "name": "Acme Air Fryer 4L Black",
  "description": "<p>Line one
line two</p>",
  "brand": {"@type": "Brand", "name": "Acme"},
  "offers": {"@type": "Offer", "url": "/acme-air-fryer/p/1", "priceCurrency": "INR", "price": "4999.00"}
}
}"""
CROMA_LIKE_URL = "https://www.croma.com/acme-air-fryer/p/1"


class ProductRatingTests(unittest.TestCase):
    def test_amazon_review_star_is_not_the_product_rating(self):
        result = _parse_product_page(fixture(AMAZON_LIKE), AMAZON_LIKE_URL)
        self.assertIsNone(result["rating"])
        self.assertIsNone(result["review_count"])

    def test_amazon_aggregate_popover_is_still_used(self):
        self.assertEqual(rating_of('<span id="acrPopover" title="4.1 out of 5 stars">4.1</span>'), 4.1)

    def test_microdata_aggregate_rating_is_used(self):
        body = ('<div itemprop="aggregateRating" itemscope itemtype="https://schema.org/AggregateRating">'
                '<span itemprop="ratingValue">4.3</span></div>')
        self.assertEqual(rating_of(body), 4.3)

    def test_microdata_review_rating_is_ignored(self):
        body = ('<div itemscope itemtype="https://schema.org/Review"><div itemprop="reviewRating" itemscope '
                'itemtype="https://schema.org/Rating"><span itemprop="ratingValue">5</span></div></div>')
        self.assertIsNone(rating_of(body))

    def test_review_inside_an_average_block_is_still_a_review(self):
        # The nearest marker wins: a review card nested in a summary widget.
        body = ('<div class="average-rating-widget"><div class="review-card">'
                '<span class="star-rating">5 out of 5</span></div></div>')
        self.assertIsNone(rating_of(body))

    def test_labelled_average_rating_text_is_used(self):
        self.assertEqual(rating_of('<div class="average-rating">4.2 out of 5</div>'), 4.2)

    def test_judge_me_individual_review_is_ignored(self):
        body = '<div class="jdgm-rev"><span class="jdgm-rev__rating">5 out of 5</span></div>'
        self.assertIsNone(rating_of(body))

    def test_unlabelled_rating_text_needs_aggregate_evidence(self):
        # Before: any element with "rating" in its class and "4 out of 5" text.
        self.assertIsNone(rating_of('<span class="star-rating">4 out of 5</span>'))

    def test_json_ld_aggregate_rating_is_unchanged(self):
        html = ('<html><head><script type="application/ld+json">{"@type": "Product", "name": "Mug", '
                '"aggregateRating": {"@type": "AggregateRating", "ratingValue": "4.4", "reviewCount": "120"}}'
                '</script></head><body><h1>Mug</h1></body></html>')
        result = _parse_product_page(html, "https://shop.example/mug")
        self.assertEqual((result["rating"], result["review_count"]), (4.4, 120))


class CromaRecoveryTests(unittest.TestCase):
    def test_paragraph_description_page(self):
        # Upper-case brand in the product name, as on the first Croma page.
        result = _parse_product_page(fixture(CROMA_P), CROMA_P_URL)
        self.assertEqual(result["title"],
                         "KESTREL 3000 Series 5.8L 1650 Watt Digital Air Fryer with Convection (Grey)")
        self.assertEqual(result["brand"], "Kestrel")
        self.assertEqual((result["price"], result["price_currency"]), (8499.0, "INR"))
        self.assertEqual((result["rating"], result["review_count"]), (4.75, 5))
        self.assertTrue(result["schema_product_found"])

    def test_line_break_description_page(self):
        # "<br />" runs and an en dash before "Croma" in the title, as on the second page.
        result = _parse_product_page(fixture(CROMA_BR), CROMA_BR_URL)
        self.assertEqual(result["title"],
                         "Ardent CrispMate 4L 1300 Watt Digital Air Fryer with 6 Preset Menus (White)")
        self.assertEqual(result["brand"], "Ardent")
        self.assertEqual((result["price"], result["price_currency"]), (3999.0, "INR"))
        self.assertEqual((result["rating"], result["review_count"]), (4.75, 4))

    def test_recovered_description_has_no_markup(self):
        result = _parse_product_page(fixture(CROMA_P), CROMA_P_URL)
        self.assertNotIn("<", result["description"])
        self.assertTrue(result["description"].startswith("Crisp Results with Less Oil"))
        self.assertIn("name: KESTREL 3000 Series", result["structured_data_text"])

    def test_fixture_offer_is_rejected_on_a_different_page(self):
        # Same HTML served at another product's URL: the offer is not this page's.
        result = _parse_product_page(fixture(CROMA_P), CROMA_BR_URL)
        self.assertEqual(result["brand"], "Kestrel")
        self.assertIsNone(result["price"])

    def test_synthetic_croma_shape_is_recovered(self):
        result = _parse_product_page(croma_like(MALFORMED), CROMA_LIKE_URL)
        self.assertEqual((result["title"], result["brand"], result["price"]),
                         ("Acme Air Fryer 4L Black", "Acme", 4999.0))


class RecoveryScopeTests(unittest.TestCase):
    """Only the Croma faults are repaired; values must match the page."""

    def test_only_control_characters_and_surplus_closers_are_repaired(self):
        self.assertIsNotNone(_recover_jsonld(MALFORMED))
        self.assertIsNone(_recover_jsonld('{"@type": "Product" "name": "x"}'))      # missing comma
        self.assertIsNone(_recover_jsonld("{'@type': 'Product'}"))                  # single quotes
        self.assertIsNone(_recover_jsonld('{"@type": "Product", "name": "x"'))      # truncated
        self.assertIsNone(_recover_jsonld('{"@type": "Product"} {"price": "1"}'))   # second object
        self.assertIsNone(_recover_jsonld('{"@type": "Product"} }}}'))              # too many closers
        self.assertIsNone(_recover_jsonld('"just a string"'))

    def test_product_whose_name_is_not_the_page_title_is_rejected(self):
        result = _parse_product_page(croma_like(MALFORMED, title="Buy Other Kettle 1.5L Online - Croma"),
                                     CROMA_LIKE_URL)
        self.assertFalse(result["schema_product_found"])
        self.assertIsNone(result["brand"])
        self.assertIsNone(result["price"])

    def test_offer_for_another_page_is_dropped(self):
        script = MALFORMED.replace("/acme-air-fryer/p/1", "/different-product/p/2")
        result = _parse_product_page(croma_like(script), CROMA_LIKE_URL)
        self.assertEqual(result["title"], "Acme Air Fryer 4L Black")
        self.assertIsNone(result["price"])

    def test_offer_without_iso_currency_is_dropped(self):
        script = MALFORMED.replace('"priceCurrency": "INR"', '"priceCurrency": "Rs"')
        self.assertIsNone(_parse_product_page(croma_like(script), CROMA_LIKE_URL)["price"])

    def test_brand_not_in_product_name_is_dropped(self):
        script = MALFORMED.replace('"name": "Acme"}', '"name": "Croma"}')
        result = _parse_product_page(croma_like(script), CROMA_LIKE_URL)
        self.assertIsNone(result["brand"])
        self.assertEqual(result["price"], 4999.0)

    def test_well_formed_product_takes_precedence(self):
        good = '{"@type": "Product", "name": "Acme Air Fryer 4L Black", "brand": "Acme", "offers": {"price": "100", "priceCurrency": "INR"}}'
        result = _parse_product_page(croma_like(MALFORMED, well_formed=good), CROMA_LIKE_URL)
        self.assertEqual(result["price"], 100.0)


class InvisibleCharacterTests(unittest.TestCase):
    def test_amazon_rtl_marks_are_removed_from_spec_names_and_values(self):
        result = _parse_product_page(fixture(AMAZON_LIKE), AMAZON_LIKE_URL)
        self.assertEqual(result["specifications"],
                         {"Date First Available": "14 June 2025", "ASIN": "B0SYNTH001"})

    def test_page_text_for_quote_validation_keeps_the_original_characters(self):
        html = ('<html><body><h1>X</h1><table><tr><th>ASIN ‏</th><td>‎ B0TEST</td></tr>'
                '<tr><th>Colour</th><td>Black</td></tr></table></body></html>')
        result = _parse_product_page(html, "https://shop.example/x")
        self.assertIn("‏", result["spec_table_text"])
        self.assertEqual(result["specifications"]["ASIN"], "B0TEST")

    def test_invisible_formatting_characters_are_stripped(self):
        for raw in ("ASIN ‏", "﻿Weight", "Col­our", "Size​", "‪Model‬", "⁦Type⁩"):
            self.assertNotRegex(_normalize_spec_name(raw), "[­​‎‏‪-‮⁦-⁩﻿]")
        self.assertEqual(_normalize_spec_name("ASIN ‏ :"), "ASIN")

    def test_multilingual_names_and_joiners_are_preserved(self):
        for name in ("Põhiosa", "रंग", "ক্ষমতা", "می‌خواهم", "क्‍ष", "容量", "Größe"):
            self.assertEqual(_normalize_spec_name(name), name)

    def test_value_made_only_of_marks_is_dropped(self):
        html = ('<html><body><h1>X</h1><table><tr><th>Model</th><td>‎‏</td></tr>'
                '<tr><th>Colour</th><td>Black</td></tr></table></body></html>')
        self.assertNotIn("Model", _parse_product_page(html, "https://shop.example/x")["specifications"])


if __name__ == "__main__":
    unittest.main()
