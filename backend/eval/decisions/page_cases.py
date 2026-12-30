"""Labelled product pages for identification, variant, price, rating and stock errors.

Pages are fictional and rendered here. A label of ``None`` means "the page
does not state it for this product", so returning anything is wrong.
"""

from __future__ import annotations

import json

DEV, HOLD = "dev", "holdout"
URL = "https://shop.example/p/zen-phone"


def _page(*nodes: object, h1: str = "Zen Phone", body: str = "", head: str = "") -> str:
    scripts = "".join(f'<script type="application/ld+json">{json.dumps(n)}</script>' for n in nodes)
    return f"<html><head><title>{h1}</title>{head}{scripts}</head><body><h1>{h1}</h1>{body}</body></html>"


def _offer(price: object, currency: str = "USD", **extra: object) -> dict:
    return {"@type": "Offer", "price": price, "priceCurrency": currency, **extra}


def _product(name: str = "Zen Phone", **extra: object) -> dict:
    return {"@type": "Product", "name": name, **extra}


def _rated(**rating: object) -> dict:
    return _product(offers=_offer(699), aggregateRating={"@type": "AggregateRating", **rating})


_VARIANTS = [_offer(699, url=f"{URL}?variant=1"), _offer(899, url=f"{URL}?variant=2")]
_GROUP = {"@type": "ProductGroup", "name": "Zen Phone", "hasVariant": [
    _product("Zen Phone 128GB", sku="Z128", offers=_offer(699, url=f"{URL}?variant=1")),
    _product("Zen Phone 256GB", sku="Z256", offers=_offer(799, url=f"{URL}?variant=2"))]}
_OOS = "https://schema.org/OutOfStock"

# (id, split, tag, url, html, labels)
CASES = [
    ("id-01", DEV, "identity", URL, _page(_product("Zen Case", offers=_offer(9)), _product(offers=_offer(699))),
     {"title": "Zen Phone", "price": 699}),
    ("id-02", DEV, "identity", URL, _page(_product("Zen Phone Pro", offers=_offer(999)), _product(offers=_offer(699))),
     {"title": "Zen Phone", "price": 699}),
    ("id-03", HOLD, "identity", "https://shop.example/p/kettle",
     _page(_product("Mug Set", url="https://shop.example/p/mug", offers=_offer(12)),
           _product("Steel Kettle 1.7L", url="https://shop.example/p/kettle", offers=_offer(45)), h1="Kettle"),
     {"title": "Steel Kettle 1.7L", "price": 45}),
    ("var-01", DEV, "variant", f"{URL}?variant=2", _page(_product(offers=_VARIANTS)), {"price": 899}),
    ("var-02", DEV, "variant", f"{URL}?variant=2", _page(_GROUP), {"price": 799}),
    ("var-03", DEV, "variant", f"{URL}?variant=1", _page(_product(offers=_VARIANTS)), {"price": 699}),
    ("var-04", HOLD, "variant", f"{URL}?sku=Z256", _page(_GROUP), {"price": 799}),
    ("var-05", HOLD, "variant", f"{URL}?color=red&variant=2", _page(_product(offers=list(reversed(_VARIANTS)))), {"price": 899}),
    ("oos-01", DEV, "stock", URL, _page(_product(offers=_offer(699, availability=_OOS)),
     body='<div class="related"><h2>You may also like</h2><span class="price">$9.99</span></div>'),
     {"price": 699, "availability": "out_of_stock"}),
    ("oos-02", DEV, "stock", URL, _page(_product(offers=_offer(699, availability="https://schema.org/InStock"))),
     {"price": 699, "availability": "in_stock"}),
    ("oos-03", HOLD, "stock", URL, _page(_product(offers=[_offer(650, availability=_OOS), _offer(699, availability="InStock")])),
     {"price": 699, "availability": "in_stock"}),
    ("oos-04", HOLD, "stock", URL, _page(_product(offers=_offer(699, availability="http://schema.org/Discontinued"))),
     {"price": 699, "availability": "out_of_stock"}),
    ("pr-01", DEV, "price", URL, _page(body="<p>From $29.12/month</p><p>Price $699.00</p>"), {"price": 699}),
    ("pr-02", DEV, "price", URL, _page(_product(offers={"@type": "Offer", "priceCurrency": "USD", "priceSpecification": [
        {"priceType": "https://schema.org/ListPrice", "price": 999}, {"price": 699}]})), {"price": 699}),
    ("pr-03", DEV, "price", URL, _page(body='<div class="related-products"><span class="price">$9.99</span></div>'
                                            '<div class="product"><span class="price">$699.00</span></div>'), {"price": 699}),
    ("pr-04", DEV, "currency", "https://www.amazon.com/dp/B0ZENPHONE",
     _page(body='<span id="productTitle">Zen Phone</span><div id="corePrice_feature_div"><span class="a-price">'
                '<span class="a-price-whole">699</span></span></div>'), {"price": 699, "price_currency": "USD"}),
    ("pr-05", DEV, "price", URL, _page(_product(offers=_offer("1,29,999", "INR"))), {"price": 129999, "price_currency": "INR"}),
    ("pr-06", HOLD, "price", URL, _page(body='<p class="price">₹2,999 per month with EMI</p><p class="price">₹35,999</p>'),
     {"price": 35999, "price_currency": "INR"}),
    ("pr-07", HOLD, "currency", "https://www.amazon.de/dp/B0ZENPHONE",
     _page(body='<span id="productTitle">Zen Phone</span><div id="corePrice_feature_div"><span class="a-price">'
                '<span class="a-price-whole">649</span></span></div>'), {"price": 649, "price_currency": "EUR"}),
    ("pr-08", HOLD, "price", URL, _page(body='<section id="recommendations"><span class="price">£15.00</span></section>'
                                             '<main><span class="price">£649.00</span></main>'), {"price": 649, "price_currency": "GBP"}),
    ("rt-01", DEV, "rating", URL, _page(_rated(ratingValue=4.2, bestRating=10, reviewCount=80)), {"rating": 2.1, "review_count": 80}),
    ("rt-02", DEV, "rating", URL, _page(_rated(ratingValue="4,2", reviewCount="1.234")), {"rating": 4.2, "review_count": 1234}),
    ("rt-03", DEV, "rating", URL, _page(_rated(ratingValue=4.2, reviewCount="1.2K")), {"rating": 4.2, "review_count": 1200}),
    ("rt-04", DEV, "rating", URL, _page(_rated(ratingValue=0, reviewCount=0)), {"rating": None, "review_count": None}),
    ("rt-05", HOLD, "rating", URL, _page(_rated(ratingValue="3", bestRating="100", reviewCount="12")), {"rating": 0.15, "review_count": 12}),
    ("rt-06", HOLD, "rating", URL, _page(_product(offers=_offer(699), aggregateRating=[
        {"@type": "AggregateRating", "ratingValue": 4.4, "reviewCount": 51}])), {"rating": 4.4, "review_count": 51}),
    ("rt-07", HOLD, "rating", URL, _page(_rated(ratingValue=4.6, ratingCount="12.5k ratings")), {"rating": 4.6, "review_count": 12500}),
]
