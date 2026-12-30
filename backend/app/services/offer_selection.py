"""
Which product on the page, which offer for that product, and at what price.

A product page's JSON-LD often describes several things: the product, its
variants, accessories and recommendations, each with several offers. These
functions pick the node that matches the page and the offer that matches the
requested URL, and say so when that choice is not certain. Pure Python on
parsed JSON-LD; no I/O.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from typing import Any
from urllib.parse import parse_qsl, urljoin, urlsplit

__all__ = ["availability_status", "choose_product_node", "is_reference_price", "iter_offers",
           "requested_ids", "select_offers"]

#: Query parameters that name one variant of a product.
_VARIANT_KEYS = {"variant", "variantid", "variation", "variationid", "sku", "skuid", "pid", "productid",
                 "item", "itemid", "style", "styleid", "dwvar", "model"}
_ID_FIELDS = ("sku", "productID", "mpn", "gtin", "gtin8", "gtin12", "gtin13", "gtin14")
#: JSON-LD links from a product to *other* products.
_OTHER_PRODUCT_KEYS = {"isrelatedto", "issimilarto", "isaccessoryorsparepartfor", "isconsumablefor"}
_REFERENCE_PRICE_RE = re.compile(r"list|msrp|srp|strikethrough|regular|suggested|minimumadvertised", re.IGNORECASE)

_IN_STOCK = {"instock", "limitedavailability", "onlineonly", "instoreonly"}
_LATER = {"preorder", "presale", "backorder", "madetoorder"}
_OUT = {"outofstock", "soldout", "discontinued", "oos"}


def availability_status(value: Any) -> str | None:
    """``in_stock``, ``preorder``, ``out_of_stock``, or ``None`` when not stated."""
    key = re.sub(r"[^a-z]", "", str(value or "").rsplit("/", 1)[-1].lower())
    if key in _IN_STOCK:
        return "in_stock"
    if key in _LATER:
        return "preorder"
    return "out_of_stock" if key in _OUT else None


def _norm(value: Any) -> str:
    return re.sub(r"[^\w]+", " ", str(value or "").casefold()).strip()


def _as_dicts(value: Any) -> list[dict]:
    return [item for item in (value if isinstance(value, list) else [value]) if isinstance(item, dict)]


def _path(url: Any, base_url: str) -> str:
    if not isinstance(url, str) or not url.strip():
        return ""
    try:
        return urlsplit(urljoin(base_url, url.strip())).path.rstrip("/").casefold()
    except ValueError:
        return ""


def _other_product_ids(nodes: list[dict]) -> set[int]:
    """``id()`` of every node reached through a related/accessory link."""
    found: set[int] = set()

    def mark(value: Any) -> None:
        for node in _as_dicts(value):
            found.add(id(node))

    for node in nodes:
        for key, value in node.items():
            if key.casefold() in _OTHER_PRODUCT_KEYS:
                mark(value)
    return found


def choose_product_node(
    candidates: list[dict], *, headings: list[str], page_titles: list[str], base_url: str
) -> tuple[dict | None, bool]:
    """
    Return ``(node, confirmed)``: the Product node that is about this page.

    A name equal to the main heading is the strongest signal, then the page
    URL, then a name equal to or contained in the page title. With no signal
    at all the first node is used, as before, and ``confirmed`` is False.
    """
    if not candidates:
        return None, False
    others = _other_product_ids(candidates)
    pool = [node for node in candidates if id(node) not in others] or candidates
    heads = {_norm(text) for text in headings if _norm(text)}
    titles = [_norm(text) for text in page_titles if _norm(text)]
    page_path = _path(base_url, base_url)

    def score(node: dict) -> int:
        name = _norm(node.get("name"))
        points = 0
        if name and name in heads:
            points += 8
        if page_path and page_path in {
            _path(node.get("url"), base_url), *(_path(o.get("url"), base_url) for o in _as_dicts(node.get("offers")))
        }:
            points += 4
        if name and name in titles:
            points += 3
        elif len(name) >= 8 and any(f" {name} " in f" {title} " for title in [*titles, *heads]):
            points += 2
        return points

    best = max(pool, key=score)  # ``max`` keeps document order between equals
    return best, score(best) > 0


def requested_ids(url: str) -> set[str]:
    """Variant identifiers named in the requested URL's query string."""
    try:
        query = parse_qsl(urlsplit(url).query)
    except ValueError:
        return set()
    return {value.casefold() for key, value in query
            if re.sub(r"[^a-z]", "", key.casefold()) in _VARIANT_KEYS and value.strip()}


def iter_offers(product: dict) -> Iterator[tuple[dict, dict]]:
    """``(offer, owner)`` for the product, nested offers and group variants."""
    for offer in _as_dicts(product.get("offers")):
        nested = _as_dicts(offer.get("offers"))
        if nested and offer.get("price") in (None, ""):
            for item in nested:
                yield {"priceCurrency": offer.get("priceCurrency"), **item}, product
            continue
        yield offer, product
    for variant in _as_dicts(product.get("hasVariant")):
        for offer in _as_dicts(variant.get("offers")):
            yield offer, variant


def _offer_ids(offer: dict, owner: dict, product: dict) -> set[str]:
    ids = requested_ids(str(offer.get("url") or offer.get("@id") or ""))
    nodes = [offer, *_as_dicts(offer.get("itemOffered"))]
    if owner is not product:
        nodes.append(owner)
        ids |= requested_ids(str(owner.get("url") or owner.get("@id") or ""))
    for node in nodes:
        ids |= {str(node[key]).strip().casefold() for key in _ID_FIELDS
                if isinstance(node.get(key), (str, int)) and str(node[key]).strip()}
    return ids


def select_offers(product: dict, url: str) -> tuple[list[dict], str, str | None]:
    """
    Offers for the variant named in ``url``: ``(offers, status, variant name)``.

    Status is ``matched`` (the URL names a variant and an offer carries it),
    ``unverified`` (the URL names one that no offer carries) or
    ``not_specified``.
    """
    pairs = list(iter_offers(product))
    wanted = requested_ids(url)
    if not wanted:
        return [offer for offer, _ in pairs], "not_specified", None
    matched = [(offer, owner) for offer, owner in pairs if wanted & _offer_ids(offer, owner, product)]
    if not matched:
        return [offer for offer, _ in pairs], "unverified", None
    offer, owner = matched[0]
    name = offer.get("name") or (owner.get("name") if owner is not product else None)
    return [item for item, _ in matched], "matched", str(name)[:200] if name else None


def is_reference_price(spec: dict) -> bool:
    """A list/strikethrough price or an instalment, not what the buyer pays."""
    if _REFERENCE_PRICE_RE.search(str(spec.get("priceType") or "").rsplit("/", 1)[-1]):
        return True
    return any(spec.get(key) for key in ("billingDuration", "billingIncrement", "numberOfPayments"))
