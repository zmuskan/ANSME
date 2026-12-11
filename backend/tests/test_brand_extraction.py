"""Direct tests of brand extraction (``product_extractor._extract_brand``).

Fixtures are small hand-written pages reproducing structures seen in the
evaluation snapshots (several JSON-LD Product blocks, Shopify storefront
metadata, visible "Brand:" labels). They are not copies of real pages.
"""

from __future__ import annotations

import json
import os
import unittest

os.environ.setdefault("DATABASE_URL", "sqlite://")

from app.services.product_extractor import _parse_product_page

URL = "https://shop.example/products/bae-eyeshadow"


def jsonld(*nodes: dict) -> str:
    return "".join(f'<script type="application/ld+json">{json.dumps(n)}</script>' for n in nodes)


def shopify_meta(vendor: str) -> str:
    meta = {"product": {"id": 1, "vendor": vendor, "type": "Shoes", "variants": []}}
    return f"<script>window.ShopifyAnalytics = {{}}; var meta = {json.dumps(meta)};\nfor (var attr in meta) {{}}</script>"


def page(head: str = "", body: str = "", title: str = "Bae Eyeshadow") -> str:
    return (f"<html><head><title>{title}</title>{head}</head>"
            f"<body><h1>{title}</h1>{body}<p>Price: $7.00</p></body></html>")


def brand(html: str, url: str = URL) -> str | None:
    return _parse_product_page(html, url)["brand"]


class JsonLdTests(unittest.TestCase):
    def test_brand_from_a_second_block_for_the_same_product(self) -> None:
        html = page(jsonld({"@type": "Product", "name": "Bae", "url": URL},
                           {"@type": "Product", "name": "Bae", "url": "/products/bae-eyeshadow",
                            "brand": {"@type": "Brand", "name": "ColourPop"}}))
        self.assertEqual(brand(html), "ColourPop")

    def test_same_product_matched_by_sku_or_path(self) -> None:
        html = page(jsonld({"@type": "Product", "name": "Bae", "sku": "SS-1"},
                           {"@type": "Product", "name": "Bae Shadow", "sku": "SS-1", "brand": "ColourPop"}))
        self.assertEqual(brand(html), "ColourPop")

    def test_a_recommended_products_brand_is_never_borrowed(self) -> None:
        html = page(jsonld({"@type": "Product", "name": "Bae", "url": URL},
                           {"@type": "Product", "name": "Other Palette", "url": "/products/other",
                            "brand": "OtherBrand"}))
        self.assertIsNone(brand(html))

    def test_declared_brand_wins_over_a_visible_label(self) -> None:
        html = page(jsonld({"@type": "Product", "name": "Bae", "brand": "ColourPop"}),
                    '<p class="brand">Brand: <span>Something</span></p>')
        self.assertEqual(brand(html), "ColourPop")


class VisibleLabelTests(unittest.TestCase):
    def test_brand_label_in_visible_text(self) -> None:
        html = page(body='<p class="brand">Brand: <span>Nordwave</span></p>', title="NW-40 Headphones")
        self.assertEqual(brand(html), "Nordwave")

    def test_brand_specification_row(self) -> None:
        html = page(body="<table><tr><th>Brand</th><td>boAt</td></tr><tr><th>Colour</th><td>Black</td></tr></table>")
        self.assertEqual(brand(html), "boAt")

    def test_labels_in_navigation_or_footer_and_long_text_are_ignored(self) -> None:
        html = page(body='<nav><ul><li>Brand: Nike</li></ul></nav>'
                         '<footer><p>Brand: Adidas</p></footer>'
                         '<p>Brand: Acme is a family company founded in 1950 that makes things.</p>')
        self.assertIsNone(brand(html))

    def test_no_brand_anywhere_is_none(self) -> None:
        self.assertIsNone(brand(page(body="<p>A bamboo cutting board.</p>")))


class ShopifyTests(unittest.TestCase):
    def test_vendor_confirmed_by_site_name_is_used(self) -> None:
        head = '<meta property="og:site_name" content="Brooklinen">' + shopify_meta("Brooklinen")
        self.assertEqual(brand(page(head, title="Classic Percale Duvet Cover")), "Brooklinen")

    def test_vendor_confirmed_by_the_title_is_used(self) -> None:
        head = '<meta property="og:site_name" content="Shoe Hub">' + shopify_meta("Allbirds")
        self.assertEqual(brand(page(head, title="Allbirds Wool Runner")), "Allbirds")

    def test_unconfirmed_vendor_account_name_is_not_a_brand(self) -> None:
        head = '<meta property="og:site_name" content="boAt Lifestyle">' + shopify_meta("boAtlifestylein")
        self.assertIsNone(brand(page(head, title="Nirvanaa Uno Earphones")))

    def test_visible_brand_wins_over_json_ld_filled_from_an_unconfirmed_vendor(self) -> None:
        head = ('<meta property="og:site_name" content="boAt Lifestyle">' + shopify_meta("boAtlifestylein")
                + jsonld({"@type": "Product", "name": "Wave Fury", "brand": {"name": "boAtlifestylein"}}))
        body = "<table><tr><th>Brand</th><td>boAt</td></tr><tr><th>Model</th><td>Wave Fury</td></tr></table>"
        self.assertEqual(brand(page(head, body, title="Wave Fury")), "boAt")

    def test_json_ld_vendor_brand_is_kept_when_nothing_visible_contradicts_it(self) -> None:
        # The page's own declared value (possibly an account name) is kept rather
        # than dropped; the evaluation flags it as the raw source value.
        head = ('<meta property="og:site_name" content="boAt Lifestyle">' + shopify_meta("boAtlifestylein")
                + jsonld({"@type": "Product", "name": "Aavante Bar", "brand": {"name": "boAtlifestylein"}}))
        self.assertEqual(brand(page(head, title="Aavante Bar")), "boAtlifestylein")

    def test_recommendation_vendors_elsewhere_on_the_page_are_ignored(self) -> None:
        body = '<script>var recs = [{"vendor": "OtherBrand"}, {"vendor": "OtherBrand"}];</script>'
        self.assertIsNone(brand(page(body=body, title="OtherBrand-compatible case")))


class MarketplaceTests(unittest.TestCase):
    def test_site_name_alone_is_never_the_brand(self) -> None:
        head = '<meta property="og:site_name" content="Amazon.in">'
        self.assertIsNone(brand(page(head, title="Stainless Steel Bottle 750 ml"),
                                "https://shop.example/dp/B000000000"))

    def test_amazon_byline_still_works(self) -> None:
        html = page(body='<a id="bylineInfo">Visit the Milton Store</a>', title="Bottle")
        self.assertEqual(brand(html, "https://www.amazon.in/dp/B000000000"), "Milton")


if __name__ == "__main__":
    unittest.main()
