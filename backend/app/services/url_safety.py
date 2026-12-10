"""
Outbound URL safety (SSRF protection) for product-page fetching.

Rules enforced for the submitted URL and for every redirect hop:

* scheme must be ``http`` or ``https``;
* no embedded credentials (``user:pass@host``);
* port must be the scheme default (80/443) — internal services on public
  hosts commonly listen on other ports;
* the hostname must resolve, and EVERY resolved address must be globally
  routable (no loopback, private, link-local, CGNAT, multicast, reserved,
  unspecified, or IPv4-mapped/compatible forms of those);
* the connection is pinned to the validated address, so a second DNS lookup
  cannot return a different (internal) address — this defeats DNS rebinding.
  TLS still verifies the certificate against the original hostname via SNI.
"""

from __future__ import annotations

import asyncio
import ipaddress
import socket
from dataclasses import dataclass
from urllib.parse import urlsplit

import httpx

__all__ = [
    "PinnedTarget",
    "UnsafeURLError",
    "is_public_address",
    "resolve_public_target",
    "validate_url_syntax",
]

_DEFAULT_PORTS = {"http": 80, "https": 443}
_SHARED_ADDRESS_SPACE = ipaddress.ip_network("100.64.0.0/10")  # CGNAT, RFC 6598


class UnsafeURLError(ValueError):
    """The URL or one of its resolved addresses is not allowed."""


@dataclass(frozen=True)
class PinnedTarget:
    """A validated request target bound to one resolved public IP."""

    url: str          # Original URL (hostname form), used for display/redirects.
    hostname: str     # Hostname for the Host header and TLS SNI.
    host_header: str  # Host header value (includes non-default port if any).
    ip: str           # Validated public IP address to connect to.
    pinned_url: str   # URL with the host replaced by ``ip``.
    scheme: str


def validate_url_syntax(url: str, *, max_length: int = 2048) -> str:
    """
    Validate and normalize a user-supplied URL without network access.

    A missing scheme defaults to ``https``. Returns the cleaned URL.

    Raises:
        UnsafeURLError: if the URL is malformed or not allowed.
    """
    if not isinstance(url, str):
        raise UnsafeURLError("URL must be a string.")
    cleaned = url.strip()
    if not cleaned:
        raise UnsafeURLError("URL must not be empty.")
    if len(cleaned) > max_length:
        raise UnsafeURLError(f"URL must be at most {max_length} characters.")
    if any(ord(char) < 0x20 or char in " \x7f" for char in cleaned):
        raise UnsafeURLError("URL contains whitespace or control characters.")
    if "://" not in cleaned:
        cleaned = f"https://{cleaned}"

    try:
        parts = urlsplit(cleaned)
        port = parts.port
    except ValueError as error:
        raise UnsafeURLError("URL is malformed.") from error

    scheme = parts.scheme.lower()
    if scheme not in _DEFAULT_PORTS:
        raise UnsafeURLError("Only http and https URLs are supported.")
    if not parts.hostname:
        raise UnsafeURLError("URL has no hostname.")
    if parts.username is not None or parts.password is not None or "@" in parts.netloc:
        raise UnsafeURLError("URLs containing embedded credentials are not supported.")
    if port is not None and port != _DEFAULT_PORTS[scheme]:
        raise UnsafeURLError("Only the default port for http or https is allowed.")
    return cleaned


def is_public_address(address: str) -> bool:
    """Return whether ``address`` is a globally routable unicast IP."""
    try:
        ip = ipaddress.ip_address(address.split("%", 1)[0])
    except ValueError:
        return False
    if isinstance(ip, ipaddress.IPv6Address):
        embedded = ip.ipv4_mapped or ip.sixtofour or (ip.teredo[1] if ip.teredo else None)
        if embedded is not None:
            return is_public_address(str(embedded))
        # IPv4-compatible (deprecated) ::a.b.c.d
        if int(ip) >> 32 == 0 and int(ip) != 0:
            return is_public_address(str(ipaddress.IPv4Address(int(ip) & 0xFFFFFFFF)))
    if isinstance(ip, ipaddress.IPv4Address) and ip in _SHARED_ADDRESS_SPACE:
        return False
    return bool(
        ip.is_global
        and not ip.is_multicast
        and not ip.is_reserved
        and not ip.is_loopback
        and not ip.is_link_local
        and not ip.is_unspecified
        and not ip.is_private
    )


async def _resolve(hostname: str, port: int) -> list[str]:
    try:
        infos = await asyncio.get_running_loop().getaddrinfo(
            hostname, port, type=socket.SOCK_STREAM
        )
    except (socket.gaierror, UnicodeError) as error:
        raise UnsafeURLError("The product page host could not be resolved.") from error
    return list(dict.fromkeys(str(info[4][0]) for info in infos))


async def resolve_public_target(url: str, *, max_length: int = 2048) -> PinnedTarget:
    """
    Validate ``url``, resolve its host, and pin it to a public address.

    Raises:
        UnsafeURLError: if the URL is invalid, unresolvable, or any resolved
            address is not public.
    """
    cleaned = validate_url_syntax(url, max_length=max_length)
    parsed = httpx.URL(cleaned)
    hostname = parsed.host
    scheme = parsed.scheme

    try:
        ipaddress.ip_address(hostname)
        addresses = [hostname]
    except ValueError:
        addresses = await _resolve(hostname, _DEFAULT_PORTS[scheme])

    if not addresses:
        raise UnsafeURLError("The product page host did not resolve to an address.")
    # Reject the host if ANY address is internal: a mixed answer is a classic
    # rebinding/split-horizon trick, and we cannot control which one is used.
    if not all(is_public_address(address) for address in addresses):
        raise UnsafeURLError("Refusing to fetch a non-public network address.")

    ip = addresses[0].split("%", 1)[0]
    pinned = parsed.copy_with(host=ip)
    host_header = hostname if ":" not in hostname else f"[{hostname}]"
    if parsed.port is not None:
        host_header = f"{host_header}:{parsed.port}"
    return PinnedTarget(
        url=cleaned,
        hostname=hostname,
        host_header=host_header,
        ip=ip,
        pinned_url=str(pinned),
        scheme=scheme,
    )
