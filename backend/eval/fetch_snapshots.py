"""
Snapshot live retailer product pages for the evaluation and draft their labels.

* Product URLs are discovered from each store's public sitemap.
* robots.txt is checked (for ANSME's user agent) before every page and JSON URL.
* Pages are fetched with ANSME's own SSRF-safe fetcher and honest user agent,
  sequentially, at most one request per second.
* HTML is written to ``eval/snapshots/`` (git-ignored). Only the URL, the
  SHA-256 of the snapshot, the outcome and the labels are committed.
* Pages that fail, block or are disallowed are recorded with that status;
  nothing is substituted or invented for them.

Labels come from the store's own Shopify product JSON (``<product>.js``) and
store metadata (``/meta.json``), not from ANSME's extractor, so the labels are
independent of the code under test. Only title, brand (vendor), price
(the first available variant, which Shopify themes show by default) and
currency are labelled; rating, review count, specifications and requirements
are left unlabelled for live pages. Every live label is marked
``needs_human_review``.

Run from ``backend/``:  python -m eval.fetch_snapshots [--per-store 4]
"""

from __future__ import annotations

import argparse
import asyncio
import json
import re
import time
import urllib.robotparser
from datetime import datetime, timezone
from html import unescape
from typing import Any
from urllib.parse import urlsplit

import httpx

from app.services import product_extractor as px
from app.services.url_safety import resolve_public_target
from eval.common import LIVE_MANIFEST, SNAPSHOT_DIR, sha256_text, write_jsonl

STORES = [
    ("allbirds", "www.allbirds.com"),
    ("boat", "www.boat-lifestyle.com"),
    ("deathwish", "www.deathwishcoffee.com"),
    ("beardbrand", "www.beardbrand.com"),
    ("tentree", "www.tentree.com"),
    ("colourpop", "colourpop.com"),
    ("brooklinen", "www.brooklinen.com"),
]
ROBOTS_AGENT = "ANSME"
MIN_INTERVAL_SECONDS = 1.0
_last_request = 0.0


async def _pace() -> None:
    global _last_request
    wait = _last_request + MIN_INTERVAL_SECONDS - time.monotonic()
    if wait > 0:
        await asyncio.sleep(wait)
    _last_request = time.monotonic()


async def fetch_text(url: str) -> str:
    """HTML/XML/text through ANSME's production fetcher."""
    await _pace()
    html, _ = await px._fetch_html(url)
    return html


async def fetch_json(url: str) -> Any:
    """JSON through the same IP pinning and headers; redirects are not followed."""
    await _pace()
    target = await resolve_public_target(url)
    headers = {**px.REQUEST_HEADERS, "Accept": "application/json", "Host": target.host_header}
    async with httpx.AsyncClient(timeout=px.REQUEST_TIMEOUT, follow_redirects=False, trust_env=False) as client:
        request = client.build_request("GET", target.pinned_url, headers=headers,
                                       extensions={"sni_hostname": target.hostname})
        response = await client.send(request)
        response.raise_for_status()
        if len(response.content) > 2_000_000:
            raise ValueError("JSON response too large")
        return response.json()


async def robots_for(host: str) -> urllib.robotparser.RobotFileParser:
    parser = urllib.robotparser.RobotFileParser()
    try:
        parser.parse((await fetch_text(f"https://{host}/robots.txt")).splitlines())
    except httpx.HTTPStatusError as error:
        # RFC 9309: 4xx means no restrictions; 5xx means assume full disallow.
        parser.parse([] if error.response.status_code < 500 else ["User-agent: *", "Disallow: /"])
    return parser


def _locs(xml: str) -> list[str]:
    return [unescape(loc).strip() for loc in re.findall(r"<loc>([^<]+)</loc>", xml)]


def _pick(urls: list[str], count: int) -> list[str]:
    products = [u for u in urls if "/products/" in urlsplit(u).path]
    if len(products) <= count:
        return products
    step = len(products) / count  # spread across the catalogue, deterministically
    return [products[int(i * step)] for i in range(count)]


def _labels(product: dict, currency: str | None) -> tuple[dict, list[float]]:
    variants = product.get("variants") or []
    default = next((v for v in variants if v.get("available")), variants[0] if variants else None)
    prices = sorted({round(v["price"] / 100, 2) for v in variants if isinstance(v.get("price"), int)})
    labels: dict[str, Any] = {"title": product.get("title"), "brand": product.get("vendor") or None}
    if default and isinstance(default.get("price"), int):
        labels["price"] = round(default["price"] / 100, 2)
    if currency:
        labels["price_currency"] = currency
    return labels, prices


async def snapshot_store(name: str, host: str, per_store: int) -> list[dict]:
    rows: list[dict] = []
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    robots = await robots_for(host)
    try:
        index = _locs(await fetch_text(f"https://{host}/sitemap.xml"))
        product_maps = [u for u in index if "sitemap_products" in u]
        urls = _pick(_locs(await fetch_text(product_maps[0])), per_store) if product_maps else []
    except Exception as error:  # record and move on
        return [{"id": f"live-{name}-sitemap", "kind": "live", "retailer": host, "url": f"https://{host}/sitemap.xml",
                 "status": "fetch_error", "error": type(error).__name__, "fetched_at": now}]
    try:
        currency = (await fetch_json(f"https://{host}/meta.json")).get("currency")
    except Exception:
        currency = None

    for position, url in enumerate(urls, 1):
        row: dict[str, Any] = {"id": f"live-{name}-{position:02d}", "kind": "live", "retailer": host,
                               "url": url, "fetched_at": now, "label_source": "shopify_product_json",
                               "label_status": "needs_human_review"}
        rows.append(row)
        if not (robots.can_fetch(ROBOTS_AGENT, url) and robots.can_fetch(ROBOTS_AGENT, url + ".js")):
            row["status"] = "robots_disallowed"
            continue
        try:
            html = await fetch_text(url)
        except httpx.HTTPStatusError as error:
            row.update(status="fetch_error", error=f"http_{error.response.status_code}")
            continue
        except Exception as error:
            row.update(status="fetch_error", error=type(error).__name__)
            continue
        parsed = await asyncio.to_thread(px._parse_product_page, html, url)
        if parsed["is_blocked_page"]:
            row["status"] = "blocked"
            continue
        SNAPSHOT_DIR.mkdir(parents=True, exist_ok=True)
        (SNAPSHOT_DIR / f"{row['id']}.html").write_bytes(html.encode("utf-8"))  # bytes: no newline translation
        row.update(status="ok", sha256=sha256_text(html), file=f"snapshots/{row['id']}.html")
        try:
            row["labels"], row["acceptable_prices"] = _labels(await fetch_json(url + ".js"), currency)
        except Exception as error:
            row.update(label_status="unlabelled", label_error=type(error).__name__)
    return rows


async def main_async(per_store: int) -> None:
    rows: list[dict] = []
    for name, host in STORES:
        store_rows = await snapshot_store(name, host, per_store)
        print(host, {r["status"] for r in store_rows}, len(store_rows))
        rows.extend(store_rows)
    write_jsonl(LIVE_MANIFEST, rows)
    print(f"wrote {len(rows)} live rows to {LIVE_MANIFEST}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--per-store", type=int, default=4)
    asyncio.run(main_async(parser.parse_args().per_store))


if __name__ == "__main__":
    main()
