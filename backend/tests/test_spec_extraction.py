"""Specification extraction: commercial rows, list items and name normalisation.

The fixtures are small hand-written pages that reproduce the *structure* of
four real retailers seen in the evaluation snapshots (Adafruit, SparkFun,
IKEA, books.toscrape). No retailer HTML is committed, so these are minimal
re-creations with placeholder text, not copies of the pages; the same holds
for the synthetic pages in ``tests/fixtures/retail/``.
"""

from __future__ import annotations

import os
import unittest

os.environ.setdefault("DATABASE_URL", "sqlite://")

from bs4 import BeautifulSoup

from app.services.product_extractor import (
    _collect_specifications,
    _normalize_spec_name,
    _parse_product_page,
    _table_specifications,
)

# Adafruit-style: a quantity-discount table is the only table on the page;
# real specs are "Name: value" list items under "Technical Details".
ADAFRUIT = """<html><head><title>Kit</title></head><body><h1>Example Kit</h1>
<table class="quantityDiscount">
  <tr><th class="discount-header">Qty</th><th class="discount-header">Discount</th></tr>
  <tr class="discount-row"><td>1-4</td><td>$12.50</td></tr>
  <tr class="discount-row"><td>5-9</td><td>$11.88</td></tr>
  <tr class="discount-row"><td>10+</td><td>$11.25</td></tr>
</table>
<section class="prod-accordion-content-tech"><h3>Technical Details</h3>
  <ul><li>PCB Dimensions: 19mm x 32mm x 5mm</li><li>Weight: 2.5g</li><li>Design files on GitHub</li></ul>
</section></body></html>"""

# SparkFun-style: specs in a plain list; a "Product includes" list without
# colons; a navigation menu whose item contains a colon ("micro:bit").
SPARKFUN = """<html><head><title>Third hand</title></head><body>
<nav><ul class="level0"><li>micro:bit</li><li>Boards: Arduino</li><li>Sensors: All</li></ul></nav>
<h1>Example Third-Hand Kit</h1>
<h3>Product includes:</h3><ul><li>1x Iron Base</li><li>4x Board Clips</li></ul>
<div><ul><li>Base Material: Iron</li><li>Base Size: 230mm x 150mm</li></ul></div>
<ul><li>Call us: 555 0100</li><li>Free returns</li></ul>
<ul><li>Wall Mountable: Optimise your space with a wall-mountable design that blends seamlessly into any modern setup, perfect for sleek and minimal living rooms.</li>
<li>Dynamic LEDs: Add a touch of style to your sound system with vibrant LEDs that create a stunning visual ambience whether you host a party or relax with a movie.</li></ul>
</body></html>"""

# IKEA-style: definition lists with a trailing colon in the term, plus a
# package-measurement list that must not be read as the product's size.
IKEA = """<html><head><title>Laud</title></head><body><h1>Example Laud</h1>
<div class="pipf-product-details-tab__container">
  <dl class="pipf-product-details-tab__section"><dt>Põhiosa:</dt><dd>polüetüleenplast</dd></dl>
  <dl class="pipf-product-details-tab__section"><dt>Köis:</dt><dd>polüpropüleenplast</dd></dl>
</div>
<div class="pipf-measurements-tab__package">
  <ul class="pipf-measurements-tab__package-measurement-list">
    <li>Laius: 41 cm</li><li>Kõrgus: 6 cm</li><li>Kaal: 8.94 kg</li></ul>
</div></body></html>"""

# books.toscrape-style: one product table mixing real attributes with price,
# tax and review-count rows.
TOSCRAPE = """<html><head><title>Book</title></head><body><h1>Example Book</h1>
<p class="price_color">£51.77</p>
<table class="table table-striped">
  <tr><th>UPC</th><td>a897fe39b1053632</td></tr>
  <tr><th>Product Type</th><td>Books</td></tr>
  <tr><th>Price (excl. tax)</th><td>£51.77</td></tr>
  <tr><th>Price (incl. tax)</th><td>£51.77</td></tr>
  <tr><th>Tax</th><td>£0.00</td></tr>
  <tr><th>Availability</th><td>In stock (22 available)</td></tr>
  <tr><th>Number of reviews</th><td>0</td></tr>
</table></body></html>"""


def specs(html: str) -> dict[str, str]:
    return _parse_product_page(html, "https://shop.example/p/1")["specifications"]


class RetailerStructureTests(unittest.TestCase):
    def test_adafruit_quantity_discount_table_is_not_a_specification(self) -> None:
        result = specs(ADAFRUIT)
        for name in ("Qty", "1-4", "5-9", "10+"):
            self.assertNotIn(name, result)
        self.assertEqual(result, {"PCB Dimensions": "19mm x 32mm x 5mm", "Weight": "2.5g"})

    def test_sparkfun_list_item_specifications_are_extracted(self) -> None:
        result = specs(SPARKFUN)
        self.assertEqual(result, {"Base Material": "Iron", "Base Size": "230mm x 150mm"})

    def test_navigation_and_single_colon_items_are_ignored(self) -> None:
        result = specs(SPARKFUN)
        self.assertNotIn("Boards", result)   # inside <nav>
        self.assertNotIn("micro", result)    # "micro:bit" has no space after the colon
        self.assertNotIn("Call us", result)  # the only "Name: value" item of its list
        self.assertNotIn("Wall Mountable", result)  # marketing sentence, not a spec value

    def test_ikea_trailing_colons_are_removed_and_package_sizes_ignored(self) -> None:
        result = specs(IKEA)
        self.assertEqual(result, {"Põhiosa": "polüetüleenplast", "Köis": "polüpropüleenplast"})

    def test_toscrape_commercial_rows_are_excluded(self) -> None:
        result = specs(TOSCRAPE)
        self.assertEqual(result, {"UPC": "a897fe39b1053632", "Product Type": "Books",
                                  "Availability": "In stock (22 available)"})


class SourceTextTests(unittest.TestCase):
    def test_table_source_text_for_quote_validation_is_unchanged(self) -> None:
        # spec_table_text keeps every raw table row (commercial ones too), exactly
        # as before, so AI quotes are validated against the same text.
        for html in (ADAFRUIT, TOSCRAPE, IKEA):
            parsed = _parse_product_page(html, "https://shop.example/p/1")
            raw = "\n".join(f"{n}: {v}" for n, v in _table_specifications(BeautifulSoup(html, "lxml")))
            self.assertTrue(parsed["spec_table_text"].startswith(raw))
        self.assertIn("Tax: £0.00", _parse_product_page(TOSCRAPE, "https://x.example/p")["spec_table_text"])
        self.assertIn("Põhiosa:: polüetüleenplast", _parse_product_page(IKEA, "https://x.example/p")["spec_table_text"])

    def test_list_specifications_are_appended_verbatim(self) -> None:
        text = _parse_product_page(SPARKFUN, "https://x.example/p")["spec_table_text"]
        self.assertEqual(text, "Base Material: Iron\nBase Size: 230mm x 150mm")


class FilterTests(unittest.TestCase):
    def test_name_normalisation(self) -> None:
        self.assertEqual(_normalize_spec_name("Põhiosa:"), "Põhiosa")
        self.assertEqual(_normalize_spec_name(" • Material – "), "Material")
        self.assertEqual(_normalize_spec_name("Lauaplaat/ Riiul/ Jalg:"), "Lauaplaat/ Riiul/ Jalg")

    def test_genuine_specs_with_commercial_looking_words_are_kept(self) -> None:
        pairs = [("IP rating", "IP67"), ("Shipping weight", "1.2 kg"), ("Energy rating", "A++"),
                 ("Total weight", "3 kg"), ("Pack quantity", "3 pieces")]
        self.assertEqual(_collect_specifications(None, pairs), dict(pairs))

    def test_commercial_names_and_money_values_are_dropped(self) -> None:
        pairs = [("MRP", "₹999"), ("Shipping", "Free"), ("Delivery charges", "₹40"), ("Discount", "10%"),
                 ("Customer reviews", "4.2 out of 5"), ("Rating", "4.5"), ("Qty", "1"), ("Seller", "X Retail"),
                 ("Best Sellers Rank", "#12 in Kitchen"), ("Handling fee", "$2.00"), ("10+", "$11.25")]
        self.assertEqual(_collect_specifications(None, pairs), {})

    def test_duplicate_names_after_normalisation_keep_the_first(self) -> None:
        self.assertEqual(_collect_specifications(None, [("Colour:", "Red"), ("colour", "Blue")]),
                         {"Colour": "Red"})

    def test_json_ld_properties_still_win(self) -> None:
        product = {"additionalProperty": [{"name": "Capacity", "value": "750", "unitText": "ml"}]}
        self.assertEqual(_collect_specifications(product, [("Capacity", "500 ml")]), {"Capacity": "750 ml"})


if __name__ == "__main__":
    unittest.main()
