"""
Supabase access-token verification for protected API routes.

Two verification modes, chosen by configuration:

1. Local (preferred): when ``SUPABASE_JWT_SECRET`` is set, the HS256 access
   token is verified in-process — signature, ``exp``, ``aud="authenticated"``
   and, when ``SUPABASE_URL`` is set, ``iss``. No network call per request.
2. Remote (fallback): the token is sent to ``{SUPABASE_URL}/auth/v1/user``.
   Successful verifications are cached in memory, keyed by a SHA-256 digest
   of the token (the token itself is never stored), for at most
   ``AUTH_CACHE_TTL_SECONDS`` and never beyond the token's own ``exp``.

The frontend's authentication state is never trusted; every protected
request is verified here.
"""

from __future__ import annotations

import hashlib
import logging
import threading
import time
from collections import OrderedDict
from uuid import UUID

import httpx
import jwt
from fastapi import Header, HTTPException, status

from app.core.config import get_settings

__all__ = ["clear_token_cache", "get_current_user_id"]

logger = logging.getLogger(__name__)

_AUDIENCE = "authenticated"


def _unauthorized(detail: str = "Invalid authentication credentials") -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail=detail,
        headers={"WWW-Authenticate": "Bearer"},
    )


def _unavailable() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        detail="Authentication service is unavailable",
    )


class _TokenCache:
    """Small thread-safe TTL + LRU cache: token digest -> (user_id, expiry)."""

    def __init__(self) -> None:
        self._items: OrderedDict[str, tuple[UUID, float]] = OrderedDict()
        self._lock = threading.Lock()

    def get(self, key: str) -> UUID | None:
        now = time.monotonic()
        with self._lock:
            item = self._items.get(key)
            if item is None:
                return None
            user_id, expires_at = item
            if expires_at <= now:
                del self._items[key]
                return None
            self._items.move_to_end(key)
            return user_id

    def put(self, key: str, user_id: UUID, ttl: float, max_entries: int) -> None:
        if ttl <= 0:
            return
        with self._lock:
            self._items[key] = (user_id, time.monotonic() + ttl)
            self._items.move_to_end(key)
            while len(self._items) > max_entries:
                self._items.popitem(last=False)

    def clear(self) -> None:
        with self._lock:
            self._items.clear()


_cache = _TokenCache()
_http_client: httpx.AsyncClient | None = None


def clear_token_cache() -> None:
    _cache.clear()


def _client() -> httpx.AsyncClient:
    global _http_client
    if _http_client is None or _http_client.is_closed:
        _http_client = httpx.AsyncClient(timeout=httpx.Timeout(5.0), trust_env=False)
    return _http_client


def _parse_bearer(authorization: str | None, max_length: int) -> str:
    if authorization is None:
        raise _unauthorized("Authentication required")
    scheme, separator, token = authorization.partition(" ")
    token = token.strip()
    if scheme.lower() != "bearer" or not separator or not token:
        raise _unauthorized()
    if len(token) > max_length or token.count(".") != 2:
        raise _unauthorized()
    return token


def _user_id_from_claims(claims: dict) -> UUID:
    try:
        return UUID(str(claims["sub"]))
    except (KeyError, TypeError, ValueError) as error:
        raise _unauthorized() from error


def _verify_locally(token: str, secret: str, supabase_url: str) -> UUID:
    options = {"require": ["exp", "sub"]}
    kwargs: dict = {"algorithms": ["HS256"], "audience": _AUDIENCE, "options": options}
    if supabase_url:
        kwargs["issuer"] = f"{supabase_url}/auth/v1"
    try:
        claims = jwt.decode(token, secret, **kwargs)
    except jwt.ExpiredSignatureError as error:
        raise _unauthorized("Invalid or expired authentication token") from error
    except jwt.PyJWTError as error:
        raise _unauthorized("Invalid or expired authentication token") from error
    return _user_id_from_claims(claims)


def _unverified_expiry(token: str) -> float | None:
    """Read ``exp`` WITHOUT verification — only to bound the cache TTL."""
    try:
        claims = jwt.decode(token, options={"verify_signature": False})
        exp = float(claims.get("exp"))
    except (jwt.PyJWTError, TypeError, ValueError):
        return None
    return exp


async def _verify_remotely(token: str) -> UUID:
    settings = get_settings()
    if not settings.supabase_url or not settings.supabase_anon_key:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=(
                "Supabase token verification is not configured on the backend. "
                "Set SUPABASE_JWT_SECRET, or SUPABASE_URL and SUPABASE_ANON_KEY, "
                "for the same Supabase project used by the frontend."
            ),
        )

    key = hashlib.sha256(token.encode()).hexdigest()
    cached = _cache.get(key)
    if cached is not None:
        return cached

    try:
        response = await _client().get(
            f"{settings.supabase_url}/auth/v1/user",
            headers={"apikey": settings.supabase_anon_key, "Authorization": f"Bearer {token}"},
        )
    except httpx.RequestError as error:
        logger.warning("Supabase auth request failed: %s", type(error).__name__)
        raise _unavailable() from error

    if response.status_code in (400, 401, 403):
        raise _unauthorized("Invalid or expired authentication token")
    if not response.is_success:
        raise _unavailable()

    try:
        user_id = UUID(response.json()["id"])
    except (KeyError, TypeError, ValueError) as error:
        raise _unauthorized() from error

    ttl = float(settings.auth_cache_ttl_seconds)
    exp = _unverified_expiry(token)
    if exp is not None:
        ttl = min(ttl, exp - time.time())
    _cache.put(key, user_id, ttl, settings.auth_cache_max_entries)
    return user_id


async def get_current_user_id(
    authorization: str | None = Header(default=None, alias="Authorization"),
) -> UUID:
    """Verify a Supabase access token and return its authenticated user UUID."""
    settings = get_settings()
    token = _parse_bearer(authorization, settings.max_token_length)
    if settings.supabase_jwt_secret:
        return _verify_locally(token, settings.supabase_jwt_secret, settings.supabase_url)
    return await _verify_remotely(token)
