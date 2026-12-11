"""
Snapshot additional, non-Shopify product pages for the reviewed gold subset.

Same rules as ``fetch_snapshots``: robots.txt is checked for ANSME's user agent,
ANSME's production SSRF-safe fetcher and honest user agent are used, one
request per second, HTML goes to the git-ignored ``snapshots/`` folder and only
URL, SHA-256 and outcome are committed (``dataset/extra.jsonl``). Labels for
these pages live in ``dataset/gold.jsonl``.

URLs were discovered from each store's public sitemap (books.toscrape.com is a
public scraping-practice site and has none).

Run from ``backend/``:  python -m eval.fetch_extra
"""

from __future__ import annotations

import asyncio
import urllib.robotparser
from datetime import datetime, timezone
from urllib.parse import urlsplit

import httpx

from app.services import product_extractor as px
from eval.common import DATASET_DIR, SNAPSHOT_DIR, sha256_text, write_jsonl
from eval.fetch_snapshots import ROBOTS_AGENT, fetch_text, robots_for

EXTRA_MANIFEST = DATASET_DIR / "extra.jsonl"

URLS = [
    ("adafruit-01", "https://www.adafruit.com/product/1"),
    ("adafruit-02", "https://www.adafruit.com/product/2190"),
    ("adafruit-03", "https://www.adafruit.com/product/4288"),
    ("sparkfun-01", "https://www.sparkfun.com/gnss.html"),
    ("sparkfun-02", "https://www.sparkfun.com/magnetic-third-hand-kit.html"),
    ("sparkfun-03", "https://www.sparkfun.com/coin-acceptor-programmable-6-coin-types.html"),
    ("decathlon-01", "https://www.decathlon.co.uk/p/women-s-tennis-quick-dry-polo-shirt-essential-100-white/104447/c227m8325142"),
    ("decathlon-02", "https://www.decathlon.co.uk/p/girls-multisport-cotton-shorts-navy-blue/333548/c364c364m8841112"),
    ("decathlon-03", "https://www.decathlon.co.uk/p/weighted-surfcasting-rig-90-g/303484/m8514531"),
    ("ikea-01", "https://www.ikea.com/ee/et/p/abyan-pesukaesn-oranz-roheline-valge-50589460/"),
    ("ikea-02", "https://www.ikea.com/ee/et/p/aelskvaerd-kummiga-lina-korvvoodisse-pilved-taepid-naturaalvalge-60648242/"),
    ("ikea-03", "https://www.ikea.com/ee/et/p/aemmaryd-abilaud-valge-80609126/"),
    ("toscrape-01", "https://books.toscrape.com/catalogue/a-light-in-the-attic_1000/index.html"),
    ("toscrape-02", "https://books.toscrape.com/catalogue/sapiens-a-brief-history-of-humankind_996/index.html"),
]


async def main_async() -> None:
    rows = []
    robots: dict[str, urllib.robotparser.RobotFileParser] = {}
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    for short_id, url in URLS:
        host = urlsplit(url).hostname or ""
        if host not in robots:
            robots[host] = await robots_for(host)
        row = {"id": f"extra-{short_id}", "kind": "extra", "retailer": host, "url": url, "fetched_at": now}
        rows.append(row)
        if not robots[host].can_fetch(ROBOTS_AGENT, url):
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
        if (await asyncio.to_thread(px._parse_product_page, html, url))["is_blocked_page"]:
            row["status"] = "blocked"
            continue
        SNAPSHOT_DIR.mkdir(parents=True, exist_ok=True)
        (SNAPSHOT_DIR / f"{row['id']}.html").write_bytes(html.encode("utf-8"))
        row.update(status="ok", sha256=sha256_text(html), file=f"snapshots/{row['id']}.html")
        print(row["id"], row["status"])
    write_jsonl(EXTRA_MANIFEST, rows)
    print({r["status"] for r in rows}, len(rows))


def main() -> None:
    asyncio.run(main_async())


if __name__ == "__main__":
    main()
