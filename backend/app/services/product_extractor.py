"""
Product extraction service.

Fetches a product page and converts it into a standardized dictionary of raw
product data. This module collects raw data only; it performs no scoring,
verdict generation, LLM calls, database operations, or FastAPI operations.
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
import weakref
from typing import Any, Iterator
from urllib.parse import urljoin, urlparse, urlsplit, urlunsplit

import httpx
import trafilatura
from bs4 import BeautifulSoup

from app.core.config import get_settings
from app.services.normalization import currency_from_text, normalize_currency
from app.services.offer_selection import (
    availability_status, choose_product_node, is_reference_price, select_offers,
)
from app.services.url_safety import UnsafeURLError, resolve_public_target, validate_url_syntax

__all__ = ["extract_product_data", "safe_url_for_logs"]

logger = logging.getLogger(__name__)

REQUEST_TIMEOUT = httpx.Timeout(15.0, connect=8.0)
MIN_IMAGE_DIMENSION = 200
MAX_TITLE_CHARS = 500
MAX_DESCRIPTION_CHARS = 5000
_REDIRECT_STATUSES = {301, 302, 303, 307, 308}

#: Test hook: an ``httpx`` transport to use instead of the network. Never set
#: in production code.
_TRANSPORT: httpx.AsyncBaseTransport | None = None
DESCRIPTION_SNIPPET_CHARS = 300

# Use a descriptive, non-spoofed user agent. Retailers may still block requests.
REQUEST_HEADERS = {
    "User-Agent": "ANSME product research tool (product data extraction)",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-IN,en;q=0.9",
}

_PRICE_PREFIX_RE = re.compile(
    r"(?:₹|Rs\.?|INR|US\$|USD|\$|€|EUR|£|GBP)\s*([\d][\d.,]*)",
    re.IGNORECASE,
)
_PRICE_SUFFIX_RE = re.compile(r"([\d][\d.,]*)\s*(?:€|EUR)", re.IGNORECASE)
_NUMBER_RE = re.compile(r"\d[\d.,]*")
# Words that, right before an amount, mark it as a threshold or saving.
_THRESHOLD_CONTEXT_RE = re.compile(
    r"(?:\b(?:over|above|orders?\s+(?:of|over|above)|spend(?:ing)?|minimum(?:\s+order)?|save|saving)"
    r"|\b(?:free\s+)?(?:shipping|delivery)\b[^.\n$₹€£]{0,20})\s*$",
    re.IGNORECASE,
)
# Words right after an amount that make it an instalment ("$29.12/month").
_INSTALMENT_AFTER_RE = re.compile(
    r"^\s*(?:/|per\b|a\b|p\.?)\s*(?:mo(?:nth)?s?\b|m\b|week\b|wk\b)|^\s*[x×]\s*\d+\b", re.IGNORECASE
)
_INSTALMENT_BEFORE_RE = re.compile(r"\b(?:emi|instal?lments?)\b[^.\n₹$€£\d]{0,20}$", re.IGNORECASE)
# Containers and headings that introduce other products.
_RELATED_RE = re.compile(
    r"related|recommend|similar|upsell|cross-?sell|also[-_ ]?(?:like|bought|viewed)|you[-_ ]?may"
    r"|recently[-_ ]?viewed|sponsored|accessor|frequently[-_ ]?bought", re.IGNORECASE
)
_RELATED_HEADING_RE = re.compile(
    r"^\W*(?:you (?:may|might) also like|related (?:products|items)|similar (?:products|items)"
    r"|recommended (?:for you|products)|(?:customers|people) also (?:bought|viewed|like)"
    r"|frequently bought together|recently viewed)\b", re.IGNORECASE | re.MULTILINE
)
#: Currency of each Amazon marketplace, used when the price shows no currency.
_AMAZON_CURRENCY = {
    "in": "INR", "com": "USD", "co.uk": "GBP", "de": "EUR", "fr": "EUR", "it": "EUR", "es": "EUR",
    "nl": "EUR", "ie": "EUR", "com.be": "EUR", "ca": "CAD", "com.au": "AUD", "co.jp": "JPY", "ae": "AED",
    "sg": "SGD", "sa": "SAR", "com.mx": "MXN", "com.br": "BRL", "se": "SEK", "pl": "PLN", "com.tr": "TRY",
}
#: Countries whose own dollar is written "$".
_DOLLAR_BY_TLD = {"ca": "CAD", "au": "AUD", "nz": "NZD", "sg": "SGD", "hk": "HKD"}
_STALE_PRICE_RE = re.compile(
    r"\b(?:old|was|original|mrp|strike|list|compare|regular|crossed|discount|saving|save)\b",
    re.IGNORECASE,
)
_SKIP_IMAGE_RE = re.compile(
    r"(?:logo|icon|sprite|pixel|avatar|badge|placeholder|spinner|loading|blank|banner|events|g/31)",
    re.IGNORECASE,
)
_PRODUCT_TYPES = {"product", "productgroup", "individualproduct"}


class ProductExtractionError(Exception):
    """Expected extraction failure with a safe, user-facing message."""


class ResponseTooLargeError(ValueError):
    """The product page declared a body larger than the scraping limit."""


# One process-wide cap on simultaneous outbound fetches, independent of how
# many requests/users are active. asyncio primitives bind to an event loop, so
# keep one semaphore per loop (tests run several loops in one process).
_global_fetch_semaphores: "weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, asyncio.Semaphore]" = (
    weakref.WeakKeyDictionary()
)


def _global_fetch_semaphore() -> asyncio.Semaphore:
    loop = asyncio.get_running_loop()
    semaphore = _global_fetch_semaphores.get(loop)
    if semaphore is None:
        semaphore = asyncio.Semaphore(get_settings().scrape_global_concurrency)
        _global_fetch_semaphores[loop] = semaphore
    return semaphore


def safe_url_for_logs(url: Any) -> str:
    """Return ``scheme://host/path`` only; query strings may carry tokens."""
    try:
        parts = urlsplit(str(url))
        host = parts.hostname or ""
        return urlunsplit((parts.scheme, host, parts.path[:200], "", ""))
    except ValueError:
        return "<invalid-url>"


def _error_result(url: str, message: str, *, error_code: str) -> dict[str, Any]:
    return {
        "url": url,
        "status": "error",
        "error": message,
        "error_code": error_code,
    }


async def extract_product_data(url: str) -> dict[str, Any]:
    """
    Fetch a product page and return standardized raw product data.

    The returned keys remain compatible with the existing ANSME pipeline.
    Failed or clearly unusable pages return status="error"; they are not
    reported as successful extractions with empty or misleading product data.
    """
    settings = get_settings()
    log_url = safe_url_for_logs(url)
    try:
        target = _normalize_url(url)
        async with _global_fetch_semaphore():
            html, final_url = await asyncio.wait_for(
                _fetch_with_retry(target), timeout=settings.scrape_total_timeout_seconds
            )
        parsed = await asyncio.to_thread(_parse_product_page, html, final_url)

        if parsed["is_blocked_page"]:
            return _error_result(
                url,
                "The retailer returned a block, CAPTCHA, or verification page. "
                "ANSME could not access reliable product data.",
                error_code="retailer_blocked",
            )

        title = parsed["title"]
        if not title or _is_unusable_title(title):
            return _error_result(
                url,
                "The page did not expose a reliable product title. No analysis was run.",
                error_code="product_data_unavailable",
            )

        # A title alone is insufficient: require at least one additional
        # product-specific signal before claiming extraction succeeded.
        has_product_signal = (
            parsed["price"] is not None
            or parsed["image_url"] is not None
            or parsed["brand"] is not None
            or parsed["rating"] is not None
            or parsed["schema_product_found"]
        )
        if not has_product_signal:
            return _error_result(
                url,
                "The page did not expose enough product-specific information "
                "to extract reliably.",
                error_code="product_data_unavailable",
            )

        description = parsed["description"]
        return {
            "url": url,
            "title": title[:MAX_TITLE_CHARS],
            "brand": (parsed["brand"] or None) and parsed["brand"][:200],
            "price": parsed["price"],
            "price_raw": (parsed["price_raw"] or None) and parsed["price_raw"][:100],
            "price_currency": parsed["price_currency"],
            "availability": parsed["availability"],
            "variant": parsed["variant"],
            "field_provenance": parsed["field_provenance"],
            "data_conflicts": parsed["data_conflicts"],
            "rating": parsed["rating"],
            "review_count": parsed["review_count"],
            "image_url": parsed["image_url"],
            "description": description[:MAX_DESCRIPTION_CHARS] if description else None,
            "specifications": parsed["specifications"] or None,
            # Source text for AI evidence extraction and quote validation.
            # Never returned to clients or stored (see api/analyze.py).
            "cleaned_content": parsed["cleaned_content"],
            "structured_data_text": parsed["structured_data_text"],
            "spec_table_text": parsed["spec_table_text"],
            "status": "success",
        }

    except UnsafeURLError as exc:
        logger.warning("Rejected product URL %s: %s", log_url, exc)
        return _error_result(url, str(exc), error_code="url_not_allowed")
    except ResponseTooLargeError:
        logger.warning("Product page too large for %s", log_url)
        return _error_result(
            url,
            "The product page is larger than ANSME's processing limit.",
            error_code="response_too_large",
        )
    except (asyncio.TimeoutError, TimeoutError):
        logger.warning("Product extraction exceeded the total deadline for %s", log_url)
        return _error_result(
            url,
            "The retailer took too long to respond. Try again later.",
            error_code="request_timeout",
        )

    except httpx.HTTPStatusError as exc:
        status_code = exc.response.status_code
        if status_code == 403:
            message = (
                "Access was blocked by the retailer (HTTP 403). "
                "ANSME cannot extract this page automatically."
            )
            code = "retailer_blocked"
        elif status_code == 404:
            message = "The retailer says this product page was not found (HTTP 404)."
            code = "page_not_found"
        elif status_code in (401, 407, 429):
            message = (
                f"The retailer or network denied the request (HTTP {status_code}). "
                "Try again later or use a retailer-supported data source."
            )
            code = "access_restricted"
        else:
            message = f"The retailer returned HTTP {status_code}; product data could not be retrieved."
            code = "http_error"
        logger.warning("Product extraction failed for %s: HTTP %s", log_url, status_code)
        return _error_result(url, message, error_code=code)

    except httpx.TimeoutException:
        logger.warning("Product extraction timed out for %s", log_url)
        return _error_result(
            url,
            "The retailer took too long to respond. Try again later.",
            error_code="request_timeout",
        )
    except httpx.TooManyRedirects:
        logger.warning("Too many redirects while fetching %s", log_url)
        return _error_result(
            url,
            "The retailer redirected the request too many times.",
            error_code="too_many_redirects",
        )
    except (httpx.RequestError, ValueError) as exc:
        logger.warning("Product extraction could not fetch %s: %s", log_url, type(exc).__name__)
        return _error_result(
            url,
            "The product page could not be retrieved or parsed safely.",
            error_code="fetch_error",
        )
    except Exception:
        logger.exception("Unexpected product extraction failure for %s", log_url)
        return _error_result(
            url,
            "An unexpected extraction error occurred. No reliable product data was returned.",
            error_code="extraction_error",
        )


def _normalize_url(url: str) -> str:
    """Validate URL syntax (scheme, credentials, port, length)."""
    return validate_url_syntax(url, max_length=get_settings().max_url_length)


#: Worth one more try: the shop's edge was briefly unavailable.
_TRANSIENT_STATUSES = {502, 503, 504}
RETRY_DELAY_SECONDS = 0.5


async def _fetch_with_retry(url: str) -> tuple[str, str]:
    """Fetch once more after a dropped connection or a transient gateway error.

    Blocks (403), rate limits (429) and timeouts are not retried: repeating
    those is impolite or already used up the time. The total deadline covers
    both attempts, and every check in ``_fetch_html`` runs again.
    """
    try:
        return await _fetch_html(url)
    except httpx.HTTPStatusError as exc:
        if exc.response.status_code not in _TRANSIENT_STATUSES:
            raise
    except (httpx.ConnectError, httpx.RemoteProtocolError, httpx.ReadError):
        pass
    await asyncio.sleep(RETRY_DELAY_SECONDS)
    return await _fetch_html(url)


async def _fetch_html(url: str) -> tuple[str, str]:
    """
    Fetch ``url`` with SSRF protection and return ``(html, final_url)``.

    Redirects are followed manually so every hop is re-validated and pinned
    to a verified public IP. Proxy environment variables are ignored so the
    pinning cannot be bypassed by an intermediary.
    """
    settings = get_settings()
    current = url
    async with httpx.AsyncClient(
        headers=REQUEST_HEADERS,
        timeout=REQUEST_TIMEOUT,
        follow_redirects=False,
        trust_env=False,
        transport=_TRANSPORT,
    ) as client:
        for _ in range(settings.scrape_max_redirects + 1):
            target = await resolve_public_target(current, max_length=settings.max_url_length)
            extensions = {"sni_hostname": target.hostname} if target.scheme == "https" else {}
            request = client.build_request(
                "GET",
                target.pinned_url,
                headers={"Host": target.host_header},
                extensions=extensions,
            )
            response = await client.send(request, stream=True)
            try:
                if response.status_code in _REDIRECT_STATUSES:
                    location = response.headers.get("location")
                    if not location:
                        raise httpx.HTTPStatusError(
                            "Redirect without a Location header",
                            request=request,
                            response=response,
                        )
                    current = urljoin(target.url, location)
                    continue

                response.raise_for_status()
                content_type = response.headers.get("content-type", "").lower()
                if content_type and not any(
                    item in content_type for item in ("html", "xml", "text/plain")
                ):
                    raise ValueError("Unsupported content type")

                limit = settings.scrape_max_response_bytes
                declared = response.headers.get("content-length", "")
                if declared.isdigit() and int(declared) > limit * 4:
                    raise ResponseTooLargeError("Declared body exceeds the limit")

                # Large pages are truncated at the limit: product metadata is
                # normally near the top of the document.
                body = bytearray()
                async for chunk in response.aiter_bytes():
                    body.extend(chunk[: limit - len(body)])
                    if len(body) >= limit:
                        break
                return _decode_body(bytes(body), response.charset_encoding), target.url
            finally:
                await response.aclose()

    raise httpx.TooManyRedirects("Too many redirects")


def _decode_body(body: bytes, header_charset: str | None) -> str:
    encoding = header_charset
    if not encoding:
        match = re.search(rb"""charset=["']?([\w-]+)""", body[:4096], re.IGNORECASE)
        encoding = match.group(1).decode("ascii", "ignore") if match else "utf-8"
    try:
        return body.decode(encoding, errors="replace")
    except LookupError:
        return body.decode("utf-8", errors="replace")


def _parse_product_page(html: str, base_url: str) -> dict[str, Any]:
    soup = BeautifulSoup(html, "lxml")
    product_nodes = _schema_product_nodes(soup)
    if not product_nodes:
        recovered = _recovered_schema_product(soup, base_url)
        if recovered is not None:
            product_nodes = [recovered]
    product, identity_confirmed = _choose_schema_product(soup, product_nodes, base_url)
    cleaned_content = _extract_cleaned_content(html, base_url)
    if not cleaned_content:
        cleaned_content = _fallback_text(html)

    blocked = _looks_like_block_page(soup, cleaned_content)
    title = _extract_title(soup, product, base_url)
    price = _extract_price_details(soup, product, cleaned_content, base_url)
    table_pairs = _table_specifications(soup)
    list_pairs = _list_specifications(soup)
    specifications = _collect_specifications(product, table_pairs, list_pairs)
    description = _extract_description(soup, product, cleaned_content)
    rating, rating_source = _extract_rating_details(soup, product)
    review_count = _extract_review_count(soup, product)
    brand = _extract_brand(soup, product, product_nodes=product_nodes, specifications=specifications,
                           title=title, description=description)
    conflicts = _price_conflicts(soup, product, price, base_url) + _rating_conflicts(soup, rating, rating_source)
    conflicts += _specification_conflicts([*_schema_specifications(product), *table_pairs, *list_pairs], specifications)
    return {
        "availability": price.get("availability") or _page_availability(soup),
        "variant": _variant_summary(product, price, base_url, identity_confirmed),
        "field_provenance": _field_provenance(price, rating, rating_source, brand, review_count, conflicts),
        "data_conflicts": conflicts,
        "specifications": specifications,
        "structured_data_text": _structured_data_text(product),
        "spec_table_text": _spec_source_text(table_pairs, list_pairs),
        "title": title,
        "brand": brand,
        "price": price["amount"],
        "price_raw": price["raw"],
        "price_currency": price["currency"],
        "rating": rating,
        "review_count": review_count,
        "image_url": _extract_image(soup, product, base_url),
        "description": description,
        "cleaned_content": cleaned_content,
        "schema_product_found": product is not None,
        "is_blocked_page": blocked,
    }


def _clean_text(value: Any) -> str:
    if not isinstance(value, str):
        return ""
    return re.sub(r"\s+", " ", value).strip()


def _meta_content(soup: BeautifulSoup, *keys: str) -> str | None:
    for key in keys:
        for attr in ("property", "name", "itemprop"):
            tag = soup.find("meta", attrs={attr: key})
            if tag:
                content = _clean_text(tag.get("content"))
                if content:
                    return content
    return None


def _absolute_url(base_url: str, candidate: Any) -> str | None:
    if isinstance(candidate, dict):
        candidate = candidate.get("url") or candidate.get("contentUrl")
    if not isinstance(candidate, str):
        return None
    candidate = candidate.strip()
    if not candidate or candidate.startswith("data:"):
        return None
    absolute = urljoin(base_url, candidate)
    parsed = urlparse(absolute)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        return None
    if _SKIP_IMAGE_RE.search(parsed.path):
        return None
    return absolute


def _snippet(text: str, limit: int = DESCRIPTION_SNIPPET_CHARS) -> str | None:
    text = _clean_text(text)
    if not text:
        return None
    if len(text) <= limit:
        return text
    cut = text[:limit].rsplit(" ", 1)[0].rstrip(",.;:- ")
    return f"{cut}..."


def _iter_nodes(node: Any) -> Iterator[dict]:
    if isinstance(node, dict):
        yield node
        for value in node.values():
            if isinstance(value, (dict, list)):
                yield from _iter_nodes(value)
    elif isinstance(node, list):
        for item in node:
            if isinstance(item, (dict, list)):
                yield from _iter_nodes(item)


def _is_product_node(node: dict) -> bool:
    node_type = node.get("@type")
    types = node_type if isinstance(node_type, list) else [node_type]
    return any(
        isinstance(item, str) and item.rsplit("/", 1)[-1].lower() in _PRODUCT_TYPES
        for item in types
    )


def _schema_product_nodes(soup: BeautifulSoup) -> list[dict]:
    """Every Product node in the page's JSON-LD, in document order."""
    candidates: list[dict] = []
    for script in soup.find_all("script", type="application/ld+json"):
        raw = script.string or script.get_text()
        if not raw or not raw.strip():
            continue
        try:
            data = json.loads(raw)
        except (json.JSONDecodeError, ValueError):
            continue
        candidates.extend(node for node in _iter_nodes(data) if _is_product_node(node))
    return candidates


#: What may follow a complete JSON-LD object in the one malformation we repair:
#: whitespace and at most two surplus closing braces/brackets (Croma emits
#: ``{...}\n }``).
_SURPLUS_CLOSERS_RE = re.compile(r"\s*(?:[}\]]\s*){0,2}")


def _recover_jsonld(raw: str) -> Any:
    """
    Parse a JSON-LD block that strict parsing rejected, for exactly two faults
    seen on real retailer pages: raw control characters (e.g. newlines) inside
    string values, and surplus closing braces after the complete object.

    Anything else (missing commas, single quotes, truncated objects, trailing
    content other than closers) is not repaired and returns ``None``.
    """
    text = raw.strip()
    try:
        data, end = json.JSONDecoder(strict=False).raw_decode(text)
    except (json.JSONDecodeError, ValueError):
        return None
    if not isinstance(data, (dict, list)) or not _SURPLUS_CLOSERS_RE.fullmatch(text[end:]):
        return None
    return data


def _normalized_words(value: Any) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^\w.]+", " ", str(value or "").casefold())).strip()


def _recovered_schema_product(soup: BeautifulSoup, base_url: str) -> dict | None:
    """
    A Product node from a malformed JSON-LD block, accepted only when it is
    demonstrably about this page; its brand and offers are kept only when they
    pass their own checks. Used only when no well-formed Product node exists.
    """
    page_titles = [
        _normalized_words(tag.get("content"))
        for tag in soup.select('meta[property="og:title"], meta[name="twitter:title"]')
    ]
    if soup.title:
        page_titles.append(_normalized_words(soup.title.get_text(" ")))
    page_titles.extend(_normalized_words(h1.get_text(" ")) for h1 in soup.find_all("h1")[:3])
    page_titles = [title for title in page_titles if title]

    for script in soup.find_all("script", type="application/ld+json"):
        raw = script.string or script.get_text()
        if not raw or not raw.strip():
            continue
        try:
            json.loads(raw)
            continue  # well-formed blocks were already considered
        except (json.JSONDecodeError, ValueError):
            pass
        data = _recover_jsonld(raw)
        if data is None:
            continue
        for node in _iter_nodes(data):
            if not _is_product_node(node):
                continue
            name = _normalized_words(node.get("name"))
            # Identity: the recovered product's name must be the page's title
            # (or contained in it, as in "Buy <name> Online - Croma").
            if len(name) < 8 or not any(name in title for title in page_titles):
                continue
            return _validated_recovered_product(node, base_url)
    return None


def _validated_recovered_product(node: dict, base_url: str) -> dict:
    product = dict(node)
    description = product.get("description")
    if isinstance(description, str) and "<" in description:
        product["description"] = BeautifulSoup(description, "lxml").get_text(" ")

    brand = _schema_brand(product)
    if brand is not None and (
        not _plausible_brand(brand) or _normalized_words(brand) not in _normalized_words(product.get("name"))
    ):
        product.pop("brand", None)
        product.pop("manufacturer", None)

    if not _recovered_offers_valid(product.get("offers"), base_url):
        product.pop("offers", None)
    return product


def _recovered_offers_valid(offers: Any, base_url: str) -> bool:
    """Every offer must point at this page (when it names a URL) and carry a
    positive price in an ISO 4217 currency."""
    offer_list = offers if isinstance(offers, list) else [offers]
    if not offer_list or not all(isinstance(offer, dict) for offer in offer_list):
        return False
    page_path = urlparse(base_url).path.rstrip("/")
    for offer in offer_list:
        url = offer.get("url")
        if url and urlparse(urljoin(base_url, str(url))).path.rstrip("/") != page_path:
            return False
        currency = str(offer.get("priceCurrency") or "")
        amount = _to_price(offer.get("price"))
        if not re.fullmatch(r"[A-Z]{3}", currency) or amount is None or amount <= 0:
            return False
    return True


def _find_schema_product(soup: BeautifulSoup) -> dict | None:
    return _choose_schema_product(soup, _schema_product_nodes(soup))[0]


def _choose_schema_product(
    soup: BeautifulSoup, candidates: list[dict], base_url: str = ""
) -> tuple[dict | None, bool]:
    """The Product node about this page, and whether the page confirms it."""
    headings = [_clean_text(node.get_text(" ")) for node in
                (*soup.select("#productTitle"), *soup.find_all("h1")[:2])]
    titles = [_clean_text(tag.get("content")) for tag in
              soup.select('meta[property="og:title"], meta[name="twitter:title"]')]
    if soup.title:
        titles.append(_clean_text(soup.title.get_text(" ")))
    return choose_product_node(candidates, headings=headings, page_titles=titles, base_url=base_url)


MAX_SPECIFICATIONS = 60
MAX_SPEC_NAME_CHARS = 80
MAX_SPEC_VALUE_CHARS = 200
MAX_STRUCTURED_TEXT_CHARS = 8000
MAX_LIST_SPEC_VALUE_CHARS = 100
_STRUCTURED_SKIP_KEYS = {"@context", "@id", "image", "url", "sameAs", "logo", "thumbnailUrl"}


def _structured_data_text(product: dict | None) -> str:
    """
    Flatten a JSON-LD Product node into ``path: value`` lines.

    This is the text an AI quote with location ``structured_data`` is
    checked against, so it must contain only what the page itself declared.
    """
    if not product:
        return ""
    lines: list[str] = []

    def walk(node: Any, prefix: str) -> None:
        if len(lines) >= 200:
            return
        if isinstance(node, dict):
            for key, value in node.items():
                if key in _STRUCTURED_SKIP_KEYS:
                    continue
                walk(value, f"{prefix}.{key}" if prefix else str(key))
        elif isinstance(node, list):
            for item in node[:20]:
                walk(item, prefix)
        elif isinstance(node, (str, int, float)) and not isinstance(node, bool):
            text = _clean_text(str(node))
            if text:
                lines.append(f"{prefix}: {text}")

    walk(product, "")
    return "\n".join(lines)[:MAX_STRUCTURED_TEXT_CHARS]


def _schema_specifications(product: dict | None) -> list[tuple[str, str]]:
    """``additionalProperty`` name/value pairs declared in JSON-LD."""
    if not product:
        return []
    properties = product.get("additionalProperty")
    if isinstance(properties, dict):
        properties = [properties]
    pairs: list[tuple[str, str]] = []
    for item in properties if isinstance(properties, list) else []:
        if not isinstance(item, dict):
            continue
        name = _clean_text(str(item.get("name") or ""))
        value = item.get("value")
        value = _clean_text(str(value)) if isinstance(value, (str, int, float)) else ""
        unit = _clean_text(str(item.get("unitText") or ""))
        if name and value:
            pairs.append((name, f"{value} {unit}".strip()))
    return pairs


def _table_specifications(soup: BeautifulSoup) -> list[tuple[str, str]]:
    """
    Every two-column table row and definition-list pair (name, value), unfiltered.

    These raw pairs are the ``spec_table_text`` that AI quotes are validated
    against, so they are kept verbatim. Which of them are product
    specifications is decided later, by ``_collect_specifications``.
    """
    pairs: list[tuple[str, str]] = []
    for row in soup.find_all("tr"):
        cells = row.find_all(["th", "td"], recursive=False)
        if len(cells) == 2:
            name = _clean_text(cells[0].get_text(" "))
            value = _clean_text(cells[1].get_text(" "))
            if name and value:
                pairs.append((name, value))
        if len(pairs) >= MAX_SPECIFICATIONS * 2:
            break
    for dl in soup.find_all("dl"):
        for term in dl.find_all("dt"):
            definition = term.find_next_sibling("dd")
            if definition is None:
                continue
            name = _clean_text(term.get_text(" "))
            value = _clean_text(definition.get_text(" "))
            if name and value:
                pairs.append((name, value))
    return pairs


#: "Name: value" in one list item. A space after the colon is required, so
#: "micro:bit" or "12:30" is not split.
_LIST_SPEC_RE = re.compile(r"^([^:：]{1,60}?)\s*[:：]\s+(\S.*)$")
#: Ancestors whose lists are not the product's own specifications: site chrome
#: (navigation, menus, headers, footers) and package/shipping measurements
#: (a "Width: 41 cm" carton is not a 40 cm wide table).
_CHROME_RE = re.compile(
    r"(?:^|[\s_-])(?:nav|navbar|navigation|menu|megamenu|footer|header|breadcrumbs?"
    r"|package|packages|packaging|parcel|shipping)(?:$|[\s_-])",
    re.IGNORECASE,
)
#: Spec names that are commercial metadata (price, tax, shipping, discounts,
#: reviews), not product properties. "IP rating" or "shipping weight" remain specs.
_COMMERCIAL_SPEC_NAME_RE = re.compile(
    r"\b(?:price|prices|pricing|mrp|msrp|tax|taxes|vat|gst|discounts?|coupons?|offers?|savings?|you\s+save"
    r"|emi|sold\s+by|seller|best\s+sellers?\s+rank|sales\s+rank|(?:number\s+of\s+|customer\s+)?reviews?)\b"
    r"|\b(?:shipping|delivery|postage)\b(?!\s+(?:weight|dimensions?|size))"
    r"|^(?:qty\.?|quantity|(?:customer\s+|average\s+|star\s+|overall\s+)?ratings?)$",
    re.IGNORECASE,
)
#: A value that is only a money amount ("£0.00", "$12.50", "12,50 €").
_MONEY_ONLY_RE = re.compile(
    r"^(?:(?:₹|rs\.?|inr|us\$|usd|\$|€|eur|£|gbp)\s*[\d][\d.,]*|[\d][\d.,]*\s*(?:€|eur))$", re.IGNORECASE
)
_SPEC_NAME_TRAILER_RE = re.compile(r"[\s:：\-–—]+$")
_SPEC_NAME_LEADER_RE = re.compile(r"^[\s•·*\-–—]+")


#: Invisible formatting characters that pages leave around labels (Amazon
#: writes "ASIN \u200f : \u200eB0..."): bidi marks and embeddings/isolates,
#: zero-width space, word joiner, BOM and soft hyphen. ZWJ/ZWNJ (U+200C/D)
#: are kept: they change how Indic and Persian words are spelled.
_INVISIBLE_FORMAT_RE = re.compile("[\u00ad\u061c\u200b\u200e\u200f\u202a-\u202e\u2060\u2066-\u2069\ufeff]")


def _strip_invisible(text: str) -> str:
    return _INVISIBLE_FORMAT_RE.sub("", text)


def _normalize_spec_name(name: str) -> str:
    """'Põhiosa:' -> 'Põhiosa'; '• Material -' -> 'Material'; 'ASIN \u200f' -> 'ASIN'."""
    return _SPEC_NAME_LEADER_RE.sub("", _SPEC_NAME_TRAILER_RE.sub("", _clean_text(_strip_invisible(name))))


def _is_chrome(element: Any) -> bool:
    for parent in element.parents:
        if parent.name in {"nav", "header", "footer", "aside"}:
            return True
        marker = " ".join([*(parent.get("class") or []), parent.get("id") or "", parent.get("role") or ""])
        if marker and _CHROME_RE.search(marker):
            return True
    return False


def _list_specifications(soup: BeautifulSoup) -> list[tuple[str, str]]:
    """
    ``<li>Name: value</li>`` pairs from lists that look like specification lists.

    A list counts only when at least two of its own items have that shape, so a
    stray "Call us: ..." line is not a specification. Lists inside navigation,
    headers and footers, and items with nested lists, are ignored.
    """
    pairs: list[tuple[str, str]] = []
    for listing in soup.find_all(["ul", "ol"]):
        items: list[tuple[str, str]] = []
        for item in listing.find_all("li", recursive=False):
            if item.find(["ul", "ol"]):
                continue
            match = _LIST_SPEC_RE.match(_clean_text(item.get_text(" ")))
            if not match:
                continue
            name, value = match.group(1).strip(), match.group(2).strip()
            # Specs are short values; long sentences are marketing feature bullets
            # ("Wall Mountable: Optimise your space with ...").
            if len(name.split()) > 6 or len(value) > MAX_LIST_SPEC_VALUE_CHARS or "http" in value.casefold():
                continue
            items.append((name, value))
        if len(items) >= 2 and not _is_chrome(listing):
            pairs.extend(items)
        if len(pairs) >= MAX_SPECIFICATIONS:
            break
    return pairs[:MAX_SPECIFICATIONS]


def _spec_source_text(table_pairs: list[tuple[str, str]], list_pairs: list[tuple[str, str]]) -> str:
    """
    Source text for AI quotes located in "specification_table".

    The table part is exactly what it was before list items were supported, so
    quote validation is unchanged for it; list items are appended as written on
    the page ("Base Material: Iron").
    """
    lines = [f"{n}: {v}" for n, v in table_pairs] + [f"{n}: {v}" for n, v in list_pairs]
    return "\n".join(lines)[:20000]


def _usable_spec(name: str, value: str) -> bool:
    return (
        bool(name)
        and len(name) <= MAX_SPEC_NAME_CHARS
        and len(value) <= MAX_SPEC_VALUE_CHARS
        # "1-4", "10+" (quantity-discount tiers) and bare numbers are not names.
        and re.search(r"[^\W\d_]", name) is not None
        and not _COMMERCIAL_SPEC_NAME_RE.search(name)
        and not _MONEY_ONLY_RE.match(value)
    )


def _collect_specifications(
    product: dict | None,
    table_pairs: list[tuple[str, str]],
    list_pairs: list[tuple[str, str]] | None = None,
) -> dict[str, str]:
    """
    JSON-LD properties first, then table rows, then specification list items;
    first value per (normalised) name wins. Commercial metadata (price, tax,
    shipping, quantity discounts, review counts) is excluded.
    """
    specs: dict[str, str] = {}
    seen: set[str] = set()
    for raw_name, value in [*_schema_specifications(product), *table_pairs, *(list_pairs or [])]:
        name = _normalize_spec_name(raw_name)
        # The dict is cleaned; spec_table_text keeps the page's exact characters
        # for quote validation.
        value = _clean_text(_strip_invisible(value))
        if not value or not _usable_spec(name, value) or name.casefold() in seen:
            continue
        specs[name] = value
        seen.add(name.casefold())
        if len(specs) >= MAX_SPECIFICATIONS:
            break
    return specs


def _schema_brand(product: dict) -> str | None:
    for key in ("brand", "manufacturer"):
        value = product.get(key)
        if isinstance(value, list):
            value = value[0] if value else None
        if isinstance(value, dict):
            value = value.get("name")
        name = _clean_text(value)
        if name:
            return name
    return None


def _schema_image(product: dict) -> Any:
    return product.get("image")


def _schema_price_details(product: dict, url: str = "") -> dict[str, Any]:
    """
    The price of the requested variant (see ``offer_selection``).

    An offer the buyer can order now is preferred. If every offer is out of
    stock its price is still this product's price, so it is returned together
    with the stock status instead of searching the page for another number.
    """
    offers, variant_status, variant_name = select_offers(product, url)
    found: list[dict[str, Any]] = []
    for offer in offers:
        currency = _normalize_currency(offer.get("priceCurrency"))
        candidates: list[tuple[Any, str | None]] = [(offer.get("price"), currency), (offer.get("lowPrice"), currency)]
        specs = offer.get("priceSpecification")
        for spec in specs if isinstance(specs, list) else [specs]:
            if isinstance(spec, dict) and not is_reference_price(spec):
                candidates.append((spec.get("price"), _normalize_currency(spec.get("priceCurrency")) or currency))
        for value, value_currency in candidates:
            amount = _to_price(value)
            if amount is not None:
                raw = str(value).strip()
                found.append({"amount": amount, "raw": raw, "currency": value_currency or _currency_from_text(raw),
                              "availability": availability_status(offer.get("availability")),
                              "high": _to_price(offer.get("highPrice"))})
                break
    if not found:
        return {"amount": None, "raw": None, "currency": None}
    best = next((item for item in found if item["availability"] != "out_of_stock"), found[0])
    same_currency = [item for item in found if item["currency"] == best["currency"]]
    amounts = [item["amount"] for item in same_currency] + [item["high"] for item in same_currency if item["high"]]
    return {"amount": best["amount"], "raw": best["raw"], "currency": best["currency"],
            "availability": best["availability"], "source": "structured_data", "status": "extracted",
            "variant_status": variant_status, "variant_name": variant_name,
            "range": [min(amounts), max(amounts)] if min(amounts) != max(amounts) else None}


def _aggregate_rating(product: dict | None) -> dict:
    aggregate = product.get("aggregateRating") if product else None
    if isinstance(aggregate, list):
        aggregate = next((item for item in aggregate if isinstance(item, dict)), None)
    return aggregate if isinstance(aggregate, dict) else {}


def _schema_rating(product: dict) -> float | None:
    aggregate = _aggregate_rating(product)
    return _to_rating(aggregate.get("ratingValue"), aggregate.get("bestRating"))


def _schema_review_count(product: dict | None) -> int | None:
    aggregate = _aggregate_rating(product)
    return _to_count(aggregate.get("reviewCount") or aggregate.get("ratingCount"))


_COUNT_RE = re.compile(r"(\d[\d.,]*)\s*(k|m|lakhs?)?(?![a-z0-9])", re.IGNORECASE)
_COUNT_SCALE = {"k": 1_000, "m": 1_000_000, "lakh": 100_000, "lakhs": 100_000}


def _to_count(value: Any) -> int | None:
    """A positive count: "1,234", "1.234" and "1.2K" are 1234, 1234 and 1200."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return int(value) if value > 0 and value == int(value) else None
    match = _COUNT_RE.search(str(value))
    if not match:
        return None
    number, suffix = match.group(1).rstrip(".,"), (match.group(2) or "").lower()
    if suffix:
        try:
            count = round(float(number.replace(",", ".")) * _COUNT_SCALE[suffix])
        except ValueError:
            return None
    elif re.fullmatch(r"\d+|\d{1,3}(?:[.,]\d{2,3})*[.,]\d{3}", number):
        count = int(re.sub(r"[.,]", "", number))
    else:
        return None  # "4.5" is a score, not a count
    return count if count > 0 else None


def _extract_review_count(soup: BeautifulSoup, product: dict | None) -> int | None:
    count = _schema_review_count(product)
    if count is not None:
        return count
    for selector in (
        '[itemprop="reviewCount"]',
        '[itemprop="ratingCount"]',
        "#acrCustomerReviewText",
        '[class*="review-count" i]',
        '[class*="rating-count" i]',
    ):
        for node in soup.select(selector)[:10]:
            if _in_related_block(node):
                continue
            count = _to_count(node.get("content") or node.get_text(" "))
            if count is not None:
                return count
    return None


def _is_unusable_title(title: str) -> bool:
    normalized = re.sub(r"\s+", " ", title).strip().casefold()
    unusable = {
        "add to your order",
        "page not found",
        "access denied",
        "robot check",
        "sorry! something went wrong!",
        "just a moment...",
    }
    return (
        normalized in unusable
        or "add to your order" in normalized
        or "robot check" in normalized
        or len(normalized) < 3
    )


def _extract_title(
    soup: BeautifulSoup, product: dict | None = None, base_url: str = ""
) -> str:
    # Amazon's primary product title is more reliable than arbitrary page headings.
    amazon_title = soup.select_one("#productTitle")
    if amazon_title:
        text = _clean_text(amazon_title.get_text(" "))
        if text and not _is_unusable_title(text):
            return text

    if product:
        schema_title = _clean_text(str(product.get("name", "")))
        if schema_title and not _is_unusable_title(schema_title):
            return schema_title

    for selector in ('meta[property="og:title"]', 'meta[name="twitter:title"]'):
        tag = soup.select_one(selector)
        if tag:
            text = _clean_text(tag.get("content"))
            if text and not _is_unusable_title(text):
                return text

    h1 = soup.find("h1")
    if h1:
        text = _clean_text(h1.get_text(" "))
        if text and not _is_unusable_title(text):
            return text

    title_tag = soup.title
    if title_tag:
        text = _clean_text(title_tag.get_text(" "))
        if text and not _is_unusable_title(text):
            return text
    return ""


_BRAND_SPEC_NAMES = {"brand", "brand name", "brandname"}
_BRAND_LABEL_RE = re.compile(r"^brand(?:\s+name)?\s*[:：]\s*(\S.{0,59})$", re.IGNORECASE)
MAX_BRAND_WORDS = 5


def _identity(node: dict) -> set[str]:
    """Keys that identify a JSON-LD product: name, URL path, SKU, product id, GTIN."""
    keys: set[str] = set()
    name = _clean_text(str(node.get("name") or "")).casefold()
    if name:
        keys.add(f"name:{name}")
    url = node.get("url") or node.get("@id")
    if isinstance(url, str) and url.strip():
        path = urlparse(url.strip()).path.rstrip("/").casefold()
        if path:
            keys.add(f"path:{path}")
    for key in ("sku", "productID", "mpn", "gtin", "gtin8", "gtin12", "gtin13", "gtin14"):
        value = node.get(key)
        if isinstance(value, (str, int)) and str(value).strip():
            keys.add(f"{key}:{str(value).strip().casefold()}")
    return keys


def _same_product_brand(product: dict, nodes: list[dict]) -> str | None:
    """
    The brand from another JSON-LD node describing the *same* product (shared
    name, URL path or identifier), e.g. a theme and an app each emitting one
    Product block. Recommended products never share these, so their brands
    are never borrowed.
    """
    identity = _identity(product)
    if not identity:
        return None
    for node in nodes:
        if node is product or not (identity & _identity(node)):
            continue
        brand = _schema_brand(node)
        if brand:
            return brand
    return None


def _visible_labelled_brand(soup: BeautifulSoup, specifications: dict[str, str] | None) -> str | None:
    """A brand the page labels as such: a "Brand" specification row, else a
    short "Brand: X" element outside navigation, headers and footers."""
    for name, value in (specifications or {}).items():
        if name.casefold() in _BRAND_SPEC_NAMES and _plausible_brand(value):
            return _clean_text(value)
    for element in soup.find_all(["p", "li", "div", "span", "dd", "td"]):
        text = _clean_text(element.get_text(" "))
        if not text or len(text) > 80:
            continue
        match = _BRAND_LABEL_RE.match(text)
        if match and _plausible_brand(match.group(1)) and not _is_chrome(element):
            return _clean_text(match.group(1)).rstrip(".,;")
    return None


def _plausible_brand(value: Any) -> bool:
    text = _clean_text(str(value or ""))
    return bool(text) and len(text.split()) <= MAX_BRAND_WORDS and not re.search(r"https?://|[{}<>]", text)


def _shopify_vendor(soup: BeautifulSoup) -> str | None:
    """
    The Shopify ``vendor`` of the page's own product, from the storefront's
    ``var meta = {"product": {...}}`` block (scoped to this product, unlike the
    many ``"vendor"`` keys in recommendation widgets).
    """
    for script in soup.find_all("script"):
        raw = script.string or ""
        start = raw.find("var meta = ")
        if start < 0:
            continue
        try:
            meta, _ = json.JSONDecoder().raw_decode(raw[start + len("var meta = "):])
        except (json.JSONDecodeError, ValueError):
            continue
        vendor = (meta.get("product") or {}).get("vendor") if isinstance(meta, dict) else None
        return _clean_text(vendor) or None if isinstance(vendor, str) else None
    return None


def _vendor_confirmed(vendor: str, soup: BeautifulSoup, title: str, description: str | None) -> bool:
    """
    A Shopify vendor is often the merchant's internal account name
    ("boAtlifestylein"), so it is only trusted when the page itself shows it:
    it equals the store's ``og:site_name`` or appears in the title/description.
    ``og:site_name`` is never used as a brand on its own (on a multi-brand
    marketplace it names the marketplace, not the product's brand).
    """
    site_name = _meta_content(soup, "og:site_name") or ""
    if site_name and site_name.casefold() == vendor.casefold():
        return True
    pattern = rf"(?<![\w]){re.escape(vendor)}(?![\w])"
    return any(re.search(pattern, text or "", re.IGNORECASE) for text in (title, description))


def _extract_brand(
    soup: BeautifulSoup,
    product: dict | None,
    *,
    product_nodes: list[dict] | None = None,
    specifications: dict[str, str] | None = None,
    title: str = "",
    description: str | None = None,
) -> str | None:
    brand = _extract_declared_brand(soup, product, product_nodes or [])
    vendor = _shopify_vendor(soup)
    visible = _visible_labelled_brand(soup, specifications)
    vendor_ok = bool(vendor) and _vendor_confirmed(vendor, soup, title, description)
    if brand:
        # Shopify themes often fill JSON-LD "brand" from the vendor field. When
        # that vendor is unconfirmed and the page visibly labels another brand
        # ("Brand: boAt" next to vendor "boAtlifestylein"), the visible label wins.
        if (vendor and not vendor_ok and brand.casefold() == vendor.casefold()
                and visible and visible.casefold() != brand.casefold()):
            return visible
        return brand
    if visible:
        return visible
    if vendor and vendor_ok:
        return vendor
    return None


def _extract_declared_brand(soup: BeautifulSoup, product: dict | None, product_nodes: list[dict]) -> str | None:
    """Brand from structured sources: JSON-LD (all nodes of the same product),
    Amazon's byline, brand meta tags, then microdata."""
    if product:
        brand = _schema_brand(product) or _same_product_brand(product, product_nodes)
        if brand:
            return brand

    amazon_brand = soup.select_one("#bylineInfo")
    if amazon_brand:
        text = _clean_text(amazon_brand.get_text(" "))
        if text:
            text = re.sub(r"^(?:visit the|brand:)\s*", "", text, flags=re.IGNORECASE)
            text = re.sub(r"\s+store$", "", text, flags=re.IGNORECASE)
            return text or None

    brand = _meta_content(soup, "product:brand", "og:brand", "brand", "twitter:brand")
    if brand:
        return brand

    node = soup.find(itemprop="brand")
    if node:
        inner = node.select_one('[itemprop="name"]')
        source = inner or node
        text = _clean_text(source.get("content") or source.get_text(" "))
        if text:
            return text
    return None


def _parse_price_string(raw: str, *, displayed: bool = False) -> float | None:
    """Parse an amount. ``displayed`` marks text shown to shoppers, where a dot
    before exactly three digits groups thousands ("1.299 €"); in machine-readable
    data the dot is always the decimal point ("699.000")."""
    match = _NUMBER_RE.search(raw or "")
    if not match:
        return None
    token = match.group(0).rstrip(".,")
    has_comma, has_dot = "," in token, "." in token
    if has_comma and has_dot:
        decimal_sep = "," if token.rfind(",") > token.rfind(".") else "."
        thousands_sep = "." if decimal_sep == "," else ","
        token = token.replace(thousands_sep, "").replace(decimal_sep, ".")
    elif has_comma:
        is_thousands = bool(
            re.fullmatch(r"\d{1,3}(,\d{3})+", token)
            or re.fullmatch(r"\d{1,2}(,\d{2})+,\d{3}", token)
        )
        token = token.replace(",", "") if is_thousands else token.replace(",", ".")
    elif has_dot and (token.count(".") > 1 or (displayed and re.fullmatch(r"[1-9]\d{0,2}\.\d{3}", token))):
        token = token.replace(".", "")
    try:
        value = float(token)
    except ValueError:
        return None
    return value if value > 0 else None


def _to_price(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value) if value > 0 else None
    if isinstance(value, str):
        return _parse_price_string(value)
    return None


def _currency_from_text(raw: str) -> str | None:
    return currency_from_text(raw)


def _displayed_currency(raw: str, base_url: str) -> str | None:
    """Currency of a displayed price. A bare "$" on a Canadian, Australian, New
    Zealand, Singapore or Hong Kong domain is that country's dollar."""
    currency = currency_from_text(raw)
    if currency == "USD" and not re.search(r"USD|US\$", raw, re.IGNORECASE):
        tld = (urlparse(base_url).hostname or "").lower().rsplit(".", 1)[-1]
        return _DOLLAR_BY_TLD.get(tld, currency)
    return currency


def _in_related_block(node: Any) -> bool:
    """The element sits in a "related", "recommended" or similar container."""
    for element in [node, *node.parents]:
        if getattr(element, "name", None) in (None, "[document]", "body", "html"):
            return False
        marker = " ".join([*(element.get("class") or []), element.get("id") or ""])
        if marker.strip() and _RELATED_RE.search(marker):
            return True
    return False


def _normalize_currency(value: Any) -> str | None:
    return normalize_currency(value)


def _is_stale_price_element(element: Any) -> bool:
    if element.name in {"del", "s", "strike"} or element.find_parent(["del", "s", "strike"]):
        return True
    classes = " ".join(element.get("class") or [])
    identifier = element.get("id") or ""
    return bool(_STALE_PRICE_RE.search(f"{classes} {identifier}"))


def _price_details_from_node(node: Any, *, default_currency: str | None = None) -> dict[str, Any]:
    machine_value = node.get("content") or node.get("value")
    raw = _clean_text(str(machine_value or node.get_text(" ")))
    amount = _parse_price_string(raw, displayed=not machine_value)
    if amount is None:
        return {"amount": None, "raw": None, "currency": None}
    currency_node = node.find_parent(attrs={"itemtype": re.compile("Offer", re.IGNORECASE)})
    currency = None
    if currency_node:
        currency_tag = currency_node.select_one('[itemprop="priceCurrency"]')
        if currency_tag:
            currency = _normalize_currency(
                currency_tag.get("content") or currency_tag.get_text(" ")
            )
    return {
        "amount": amount,
        "raw": raw,
        "currency": currency or _currency_from_text(raw) or default_currency,
    }


def _extract_price(soup: BeautifulSoup, product: dict | None, cleaned_content: str) -> float | None:
    return _extract_price_details(soup, product, cleaned_content, "").get("amount")


def _extract_price_details(
    soup: BeautifulSoup,
    product: dict | None,
    cleaned_content: str,
    base_url: str = "",
) -> dict[str, Any]:
    """Amount, raw text and currency, plus ``source`` and ``status``:
    ``extracted`` as published, or ``inferred`` when the currency came from the
    marketplace's domain rather than from the page."""
    # Amazon: only inspect the primary product's price widgets, never page-wide
    # generic price selectors as a fallback for Amazon.
    host = (urlparse(base_url).hostname or "").lower()
    if "amazon." in host:
        marketplace = _AMAZON_CURRENCY.get(host.split("amazon.", 1)[1])
        for selector in (
            "#corePrice_feature_div .a-price:not(.a-text-price) .a-offscreen",
            "#corePrice_feature_div .a-price:not(.a-text-price) .a-price-whole",
            "#apex_desktop .a-price:not(.a-text-price) .a-offscreen",
            "#priceblock_dealprice",
            "#priceblock_ourprice",
        ):
            for node in soup.select(selector)[:5]:
                if _is_stale_price_element(node):
                    continue
                raw = _clean_text(node.get("content") or node.get_text(" "))
                amount = _parse_price_string(raw, displayed=True)
                if amount is not None:
                    stated = _displayed_currency(raw, base_url)
                    return {"amount": amount, "raw": raw, "currency": stated or marketplace,
                            "source": "page_price", "status": "extracted" if stated else "inferred"}

        # Amazon often publishes price and currency in a scoped JSON blob.
        details = _schema_price_details(product, base_url) if product else {"amount": None}
        if details["amount"] is not None:
            return details
        # Do not fall back to arbitrary page text on Amazon: it commonly contains
        # accessory/upsell prices unrelated to the requested product.
        return {"amount": None, "raw": None, "currency": None}

    if product:
        details = _schema_price_details(product, base_url)
        if details["amount"] is not None:
            return details

    details = _meta_price(soup)
    if details["amount"] is not None:
        return details

    for node in soup.select('[itemprop="price"]')[:10]:
        if _in_related_block(node):
            continue
        details = _price_details_from_node(node)
        if details["amount"] is not None:
            return {**details, "source": "microdata", "status": "extracted"}

    for node in soup.select('[class*="price" i], [id*="price" i]')[:40]:
        if _is_stale_price_element(node) or _in_related_block(node):
            continue
        # Skip broad containers that aggregate multiple price elements.
        if node.select_one('[class*="price" i], [id*="price" i]'):
            continue
        details = _price_text_details(node.get_text(" "), base_url)
        if details["amount"] is not None:
            return {**details, "source": "page_price", "status": "extracted"}

    # Generic free-text price extraction is a last resort for non-Amazon pages.
    # Text after a "You may also like" heading describes other products.
    text = cleaned_content[:20000]
    related = _RELATED_HEADING_RE.search(text)
    details = _price_text_details(text[: related.start()] if related else text, base_url)
    return {**details, "source": "page_text", "status": "extracted"} if details["amount"] is not None else details


def _meta_price(soup: BeautifulSoup) -> dict[str, Any]:
    raw = _meta_content(soup, "product:price:amount", "og:price:amount", "product:sale_price:amount")
    amount = _parse_price_string(raw) if raw else None
    if amount is None:
        return {"amount": None, "raw": None, "currency": None}
    return {
        "amount": amount,
        "raw": raw,
        "currency": _normalize_currency(_meta_content(soup, "product:price:currency", "og:price:currency"))
        or _currency_from_text(raw),
        "source": "page_metadata",
        "status": "extracted",
    }


def _page_availability(soup: BeautifulSoup) -> str | None:
    """Stock status from page metadata or microdata; never from free text."""
    status = availability_status(re.sub(r"\s", "", _meta_content(soup, "product:availability", "og:availability") or ""))
    if status:
        return status
    node = soup.select_one('[itemprop="availability"]')
    if node is None or _in_related_block(node):
        return None
    return availability_status(node.get("href") or node.get("content") or node.get_text(" "))


#: Two sources for one field may differ by this share before it is a conflict.
FIELD_CONFLICT_TOLERANCE = 0.01


def _price_conflicts(soup: BeautifulSoup, product: dict | None, used: dict[str, Any], base_url: str) -> list[dict[str, Any]]:
    """Other machine-readable prices on the page that contradict the one used."""
    if used.get("amount") is None:
        return []
    others = [_meta_price(soup)]
    others += [{**_price_details_from_node(node), "source": "microdata"}
               for node in soup.select('[itemprop="price"]')[:3] if not _in_related_block(node)]
    if product:
        others.append(_schema_price_details(product, base_url))
    conflicts: list[dict[str, Any]] = []
    for other in others:
        amount = other.get("amount")
        if amount is None or other.get("source") == used.get("source"):
            continue
        if other.get("currency") and used.get("currency") and other["currency"] != used["currency"]:
            continue  # a different currency is a different figure, not a contradiction
        if abs(amount - used["amount"]) > FIELD_CONFLICT_TOLERANCE * used["amount"]:
            conflicts.append({"field": "price", "used": used["amount"], "used_source": used.get("source"),
                              "other": amount, "other_source": other["source"]})
    return conflicts[:3]


def _rating_conflicts(soup: BeautifulSoup, used: float | None, source: str | None) -> list[dict[str, Any]]:
    if used is None or source != "structured_data":
        return []
    for node in soup.select('[itemprop="ratingValue"]')[:10]:
        if _rating_scope(node) != "aggregate" or _in_related_block(node):
            continue
        other = _microdata_rating(node)
        if other is not None and abs(other - used) > 0.1:
            return [{"field": "rating", "used": used, "used_source": source, "other": other, "other_source": "microdata"}]
    return []


def _specification_conflicts(pairs: list[tuple[str, str]], used: dict[str, str]) -> list[dict[str, Any]]:
    """Rows repeating a specification name with a different value. The first
    value is shown; the other must not disappear silently."""
    by_name = {name.casefold(): (name, value) for name, value in used.items()}
    conflicts: list[dict[str, Any]] = []
    for raw_name, raw_value in pairs:
        entry = by_name.get(_normalize_spec_name(raw_name).casefold())
        value = _clean_text(_strip_invisible(raw_value))
        if entry is None or not value or len(value) > MAX_SPEC_VALUE_CHARS:
            continue
        a, b = (re.sub(r"[^\w.]+", "", text.casefold()) for text in (entry[1], value))
        if a in b or b in a or any(c["field"] == f"specifications.{entry[0]}" for c in conflicts):
            continue
        conflicts.append({"field": f"specifications.{entry[0]}", "used": entry[1], "used_source": "specifications",
                          "other": value, "other_source": "specifications"})
    return conflicts[:10]


def _variant_summary(product: dict | None, price: dict[str, Any], base_url: str, confirmed: bool) -> dict[str, Any]:
    """How sure we are that the data is for the exact product in the URL."""
    status = price.get("variant_status") or (select_offers(product, base_url)[1] if product else "not_specified")
    if status == "not_specified" and price.get("range"):
        status = "ambiguous"
    return {"status": status, "name": price.get("variant_name"), "price_range": price.get("range"),
            "product_match": "confirmed" if confirmed or product is None else "unconfirmed"}


def _field_provenance(price: dict[str, Any], rating: float | None, rating_source: str | None, brand: str | None,
                      review_count: int | None, conflicts: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """Per field: ``extracted``, ``normalized``, ``inferred``, ``conflicting`` or ``missing``."""
    disputed = {conflict["field"] for conflict in conflicts}

    def entry(name: str, value: Any, source: str | None, status: str = "extracted") -> dict[str, Any]:
        if value is None:
            return {"status": "missing", "source": None}
        return {"status": "conflicting" if name in disputed else status, "source": source}

    source = price.get("source")
    return {
        "price": entry("price", price["amount"], source),
        "price_currency": entry("price_currency", price["currency"],
                                "marketplace_domain" if price.get("status") == "inferred" else source,
                                price.get("status") or "extracted"),
        "rating": entry("rating", rating, (rating_source or "").removesuffix(":normalized") or None,
                        "normalized" if (rating_source or "").endswith(":normalized") else "extracted"),
        "review_count": entry("review_count", review_count, "page"),
        "brand": entry("brand", brand, "page"),
    }


def _is_threshold_amount(text: str, start: int) -> bool:
    """True when the amount at ``start`` is a shipping/order threshold or a
    saving ("Free shipping over $100", "orders above ₹499", "Save $20"),
    not the product's price."""
    return bool(_THRESHOLD_CONTEXT_RE.search(text[max(0, start - 40):start]))


def _is_instalment(text: str, match: re.Match[str]) -> bool:
    """"$29.12/month" or "EMI from ₹999" is a payment, not the price."""
    return bool(_INSTALMENT_AFTER_RE.search(text[match.end():match.end() + 20])
                or _INSTALMENT_BEFORE_RE.search(text[max(0, match.start() - 40):match.start()]))


def _price_text_details(text: str, base_url: str = "") -> dict[str, Any]:
    text = text or ""
    match = None
    for pattern in (_PRICE_PREFIX_RE, _PRICE_SUFFIX_RE):
        match = next((m for m in pattern.finditer(text)
                      if not _is_threshold_amount(text, m.start()) and not _is_instalment(text, m)), None)
        if match:
            break
    if not match:
        return {"amount": None, "raw": None, "currency": None}
    raw = match.group(0).strip()
    return {
        "amount": _parse_price_string(match.group(1), displayed=True),
        "raw": raw,
        "currency": _displayed_currency(raw, base_url),
    }


def _to_rating(value: Any, best: Any = None) -> float | None:
    """
    A rating on the 0-5 scale, or ``None`` when absent, zero or out of range.

    ``best`` is the page's ``bestRating``. Without one, a value above 5 must be
    on a 10- or 100-point scale and is converted; a value of 5 or less is read
    as stars, the schema.org default.
    """
    number, scale = _leading_number(value), _leading_number(best)
    if number is None or number <= 0:
        return None  # 0 means "not rated yet" on shop pages
    if scale and scale > 0:
        return round(number / scale * 5, 2) if number <= scale else None
    for limit in (5, 10, 100):
        if number <= limit:
            return round(number / limit * 5, 2)
    return None


def _leading_number(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    match = re.match(r"\s*(\d+(?:[.,]\d+)?)\s*(?:$|%|/|out\b|stars?\b)", str(value), re.IGNORECASE)
    return float(match.group(1).replace(",", ".")) if match else None


def _microdata_rating(node: Any) -> float | None:
    scope = node.find_parent(attrs={"itemtype": re.compile("AggregateRating", re.IGNORECASE)})
    best = scope.select_one('[itemprop="bestRating"]') if scope else None
    return _to_rating(node.get("content") or node.get_text(" "),
                      (best.get("content") or best.get_text(" ")) if best else None)


def _extract_rating(soup: BeautifulSoup, product: dict | None) -> float | None:
    return _extract_rating_details(soup, product)[0]


def _extract_rating_details(soup: BeautifulSoup, product: dict | None) -> tuple[float | None, str | None]:
    """``(rating, source)``; the source ends in ``:normalized`` when the page
    used another scale."""
    if product:
        rating = _schema_rating(product)
        if rating is not None:
            published = _leading_number(_aggregate_rating(product).get("ratingValue"))
            rescaled = published is None or abs(published - rating) > 0.006
            return rating, "structured_data:normalized" if rescaled else "structured_data"
    rating = _page_rating(soup)
    return rating, "page" if rating is not None else None


def _page_rating(soup: BeautifulSoup) -> float | None:
    amazon_rating = soup.select_one("#acrPopover")
    if amazon_rating:
        title = str(amazon_rating.get("title") or "")
        match = re.search(r"(\d+(?:\.\d+)?)\s*out of", title, re.I)
        if match:
            rating = _to_rating(match.group(1))
            if rating is not None:
                return rating

    meta_rating = _meta_content(soup, "og:rating", "twitter:rating", "product:rating:value")
    if meta_rating:
        rating = _to_rating(meta_rating, _meta_content(soup, "og:rating_scale", "product:rating:scale"))
        if rating is not None:
            return rating

    for node in soup.select('[itemprop="ratingValue"]')[:10]:
        if _rating_scope(node) != "aggregate" or _in_related_block(node):
            continue
        rating = _microdata_rating(node)
        if rating is not None:
            return rating

    for node in soup.select('[class*="rating" i], [id*="rating" i]')[:20]:
        # A "4 out of 5" inside one customer's review is that customer's
        # score, not the product's: only accept text marked as an aggregate.
        if _rating_scope(node) != "aggregate" or _contains_review(node) or _in_related_block(node):
            continue
        match = re.search(r"(\d+(?:\.\d+)?)\s*(?:out of|/)\s*5", node.get_text(" "), re.I)
        if match:
            rating = _to_rating(match.group(1))
            if rating is not None:
                return rating
    return None


#: Markup naming a product-level summary of ratings.
_AGGREGATE_RATING_RE = re.compile(r"aggregate|average|overall|summary|\bavg", re.IGNORECASE)
#: Markup naming one customer's review (Amazon ``cr-``/``data-hook=review``,
#: Judge.me ``jdgm-rev__``, schema.org ``Review``, generic review cards).
_INDIVIDUAL_REVIEW_RE = re.compile(
    r"schema\.org/review\b|(?:^|\s)review(?:\s|$)|review[-_]?(?:rating|star|item|body|card|content|text|header)"
    r"|cr-lightbox|jdgm-rev__|(?:^|\s)comment",
    re.IGNORECASE,
)
_RATING_SCOPE_DEPTH = 6


def _is_review_element(element: Any) -> bool:
    itemtype = str(element.get("itemtype") or "").rstrip("/").rsplit("/", 1)[-1].lower()
    if itemtype == "review" or str(element.get("itemprop") or "").lower() in {"review", "reviews"}:
        return True
    marker = " ".join([*(element.get("class") or []), element.get("id") or "", element.get("data-hook") or ""])
    return bool(marker.strip()) and bool(_INDIVIDUAL_REVIEW_RE.search(marker))


def _contains_review(node: Any) -> bool:
    """A summary block that wraps individual reviews cannot be read as one
    aggregate figure: its text mixes in each customer's score."""
    return any(_is_review_element(child) for child in node.find_all(True, limit=500))


def _rating_scope(node: Any) -> str | None:
    """``"aggregate"`` when the nearest marked ancestor (or the node itself)
    describes a product-level rating summary, ``"review"`` when it is one
    customer's review, otherwise ``None`` (no evidence either way)."""
    for depth, element in enumerate([node, *node.parents]):
        if depth > _RATING_SCOPE_DEPTH or getattr(element, "name", None) in (None, "[document]", "body"):
            break
        itemtype = str(element.get("itemtype") or "")
        if itemtype:
            kind = itemtype.rstrip("/").rsplit("/", 1)[-1].lower()
            if kind == "aggregaterating":
                return "aggregate"
            if kind == "review":
                return "review"
        itemprop = str(element.get("itemprop") or "").lower()
        if itemprop == "aggregaterating":
            return "aggregate"
        if itemprop in {"review", "reviews"}:
            return "review"
        marker = " ".join(
            [*(element.get("class") or []), element.get("id") or "", element.get("data-hook") or ""]
        ).strip()
        if not marker:
            continue
        if _INDIVIDUAL_REVIEW_RE.search(marker):
            return "review"
        if _AGGREGATE_RATING_RE.search(marker):
            return "aggregate"
    return None


def _dimension(value: Any) -> int | None:
    match = re.match(r"\s*(\d+)", str(value)) if value is not None else None
    return int(match.group(1)) if match else None


def _is_valid_image_url(candidate: str | None) -> bool:
    if not candidate:
        return False
    parsed = urlparse(candidate)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        return False
    if _SKIP_IMAGE_RE.search(parsed.path):
        return False
    return True


def _first_large_image(soup: BeautifulSoup, base_url: str) -> str | None:
    unsized_fallback = None
    for img in soup.find_all("img"):
        src_value = (
            img.get("data-old-hires")
            or img.get("data-src")
            or img.get("data-lazy-src")
            or img.get("data-original")
            or img.get("src")
        )
        if not isinstance(src_value, str) or not src_value:
            continue
        absolute = _absolute_url(base_url, src_value)
        if not absolute or not _is_valid_image_url(absolute):
            continue
        if absolute.lower().split("?")[0].endswith((".svg", ".gif")):
            continue
        dims = [
            dimension
            for dimension in (_dimension(img.get("width")), _dimension(img.get("height")))
            if dimension
        ]
        if dims:
            if min(dims) >= MIN_IMAGE_DIMENSION:
                return absolute
            continue
        unsized_fallback = unsized_fallback or absolute
    return unsized_fallback


def _extract_image(soup: BeautifulSoup, product: dict | None, base_url: str) -> str | None:
    is_amazon = "amazon." in (urlparse(base_url).hostname or "").lower()
    if is_amazon:
        image_node = soup.select_one("#landingImage, #imgBlkFront")
        if image_node:
            candidates = [
                image_node.get("data-old-hires"),
                image_node.get("src"),
                image_node.get("data-src"),
            ]
            dynamic_images = image_node.get("data-a-dynamic-image")
            if isinstance(dynamic_images, str) and dynamic_images:
                try:
                    dynamic = json.loads(dynamic_images)
                    candidates.extend(
                        sorted(
                            dynamic.keys(),
                            key=lambda item: dynamic[item][0] * dynamic[item][1]
                            if isinstance(dynamic[item], list) and len(dynamic[item]) >= 2
                            else 0,
                            reverse=True,
                        )
                    )
                except (json.JSONDecodeError, TypeError, ValueError):
                    pass
            for candidate in candidates:
                absolute = _absolute_url(base_url, candidate)
                if absolute and _is_valid_image_url(absolute):
                    return absolute

        if product:
            schema_image = _schema_image(product)
            candidates = schema_image if isinstance(schema_image, list) else [schema_image]
            for candidate in candidates:
                absolute = _absolute_url(base_url, candidate)
                if absolute and _is_valid_image_url(absolute):
                    return absolute
        return None

    # General sites: product schema image first, then social metadata, then a
    # large image. Avoid returning obviously promotional banner URLs.
    if product:
        schema_image = _schema_image(product)
        candidates = schema_image if isinstance(schema_image, list) else [schema_image]
        for candidate in candidates:
            absolute = _absolute_url(base_url, candidate)
            if absolute and _is_valid_image_url(absolute):
                return absolute

    for key in ("og:image", "og:image:secure_url", "twitter:image", "twitter:image:src"):
        image = _absolute_url(base_url, _meta_content(soup, key))
        if image and _is_valid_image_url(image):
            return image
    return _first_large_image(soup, base_url)


def _looks_like_block_page(soup: BeautifulSoup, text: str) -> bool:
    title = _clean_text(soup.title.get_text(" ")) if soup.title else ""
    combined = f"{title} {text[:6000]}".casefold()
    indicators = (
        "robot check",
        "enter the characters you see below",
        "captcha",
        "verify you are human",
        "automated access",
        "unusual traffic",
        "access denied",
        "request blocked",
        "temporarily blocked",
        "security check",
        "enable javascript and cookies to continue",
    )
    if any(indicator in combined for indicator in indicators):
        return True
    # Common Amazon interstitial IDs without relying on page text alone.
    return bool(soup.select_one("#captchacharacters, form[action*='validateCaptcha']"))


def _extract_description(
    soup: BeautifulSoup, product: dict | None, cleaned_content: str
) -> str | None:
    if product:
        description = _clean_text(str(product.get("description", "")))
        if description:
            return description
    description = _meta_content(soup, "description", "og:description")
    if description:
        return description
    return _snippet(cleaned_content)


def _extract_cleaned_content(html: str, url: str) -> str:
    try:
        text = trafilatura.extract(
            html,
            url=url,
            include_comments=False,
            include_tables=True,
            include_links=False,
            favor_recall=True,
        )
    except Exception as exc:
        logger.debug("trafilatura failed for %s: %s", url, exc)
        return ""
    return (text or "").strip()


def _fallback_text(html: str) -> str:
    soup = BeautifulSoup(html, "lxml")
    for tag in soup(["script", "style", "noscript", "template", "svg"]):
        tag.decompose()
    lines = (_clean_text(line) for line in soup.get_text("\n").splitlines())
    return "\n".join(line for line in lines if line)
