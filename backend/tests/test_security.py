"""Authentication, authorisation, SSRF, input-limit and rate-limit tests."""

from __future__ import annotations

import asyncio
import dataclasses
import os
import time
import unittest
from unittest.mock import AsyncMock, patch
from uuid import uuid4

os.environ.setdefault("DATABASE_URL", "sqlite://")

import httpx
import jwt
from fastapi import HTTPException
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import app.auth as auth_module
from app.api import analyze as analyze_module
from app.auth import get_current_user_id
from app.core.config import get_settings
from app.core.rate_limit import InFlightLimiter, SlidingWindowLimiter, reset_all_limiters
from app.db.database import Base, get_db
from app.main import app as production_app
from app.services import product_extractor
from app.services.url_safety import (
    UnsafeURLError,
    is_public_address,
    resolve_public_target,
    validate_url_syntax,
)

fastapi_app = production_app.app


def all_api_routes(routes=None) -> list[APIRoute]:
    """Flatten routes, including routers wrapped by ``include_router``."""
    found: list[APIRoute] = []
    for route in fastapi_app.routes if routes is None else routes:
        if isinstance(route, APIRoute):
            found.append(route)
        elif hasattr(route, "original_router"):
            found.extend(all_api_routes(route.original_router.routes))
    return found


SECRET = "test-secret-that-is-long-enough-for-hs256"
SUPABASE_URL = "https://project.supabase.co"


def make_token(sub: str | None = None, **overrides) -> str:
    claims = {
        "sub": sub or str(uuid4()),
        "aud": "authenticated",
        "iss": f"{SUPABASE_URL}/auth/v1",
        "exp": int(time.time()) + 3600,
        **overrides,
    }
    return jwt.encode({k: v for k, v in claims.items() if v is not None}, SECRET, algorithm="HS256")


def settings_with(**changes):
    return dataclasses.replace(get_settings(), **changes)


class ProductionAppTestCase(unittest.TestCase):
    """Runs requests through the real app (middleware, CORS, routers)."""

    def setUp(self) -> None:
        reset_all_limiters()
        auth_module.clear_token_cache()
        self.engine = create_engine(
            "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
        )
        Base.metadata.create_all(self.engine)
        self.session_factory = sessionmaker(bind=self.engine, expire_on_commit=False)
        self.user_id = uuid4()

        def override_get_db():
            with self.session_factory() as session:
                yield session

        self._saved_overrides = dict(fastapi_app.dependency_overrides)
        fastapi_app.dependency_overrides[get_db] = override_get_db
        fastapi_app.dependency_overrides[get_current_user_id] = lambda: self.user_id
        self.client = TestClient(production_app, raise_server_exceptions=False)

    def tearDown(self) -> None:
        self.client.close()
        fastapi_app.dependency_overrides.clear()
        fastapi_app.dependency_overrides.update(self._saved_overrides)
        Base.metadata.drop_all(self.engine)
        self.engine.dispose()
        reset_all_limiters()


# --------------------------------------------------------------------------- #
# Authentication
# --------------------------------------------------------------------------- #


class LocalJwtVerificationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.patch = patch.object(
            auth_module,
            "get_settings",
            return_value=settings_with(supabase_jwt_secret=SECRET, supabase_url=SUPABASE_URL),
        )
        self.patch.start()

    def tearDown(self) -> None:
        self.patch.stop()

    def verify(self, header: str | None):
        return asyncio.run(get_current_user_id(header))

    def test_valid_token_returns_subject(self) -> None:
        user = uuid4()
        self.assertEqual(self.verify(f"Bearer {make_token(str(user))}"), user)

    def test_rejections(self) -> None:
        cases = {
            "missing header": None,
            "wrong scheme": f"Basic {make_token()}",
            "empty token": "Bearer ",
            "not a jwt": "Bearer abc",
            "expired": f"Bearer {make_token(exp=int(time.time()) - 10)}",
            "wrong audience": f"Bearer {make_token(aud='anon')}",
            "wrong issuer": f"Bearer {make_token(iss='https://evil.example/auth/v1')}",
            "non-uuid subject": f"Bearer {make_token(sub='not-a-uuid')}",
            "wrong signature": "Bearer "
            + jwt.encode({"sub": str(uuid4()), "aud": "authenticated",
                          "exp": int(time.time()) + 60}, "other-secret-value-long-enough!!",
                         algorithm="HS256"),
            "alg none": "Bearer "
            + jwt.encode({"sub": str(uuid4()), "aud": "authenticated",
                          "exp": int(time.time()) + 60}, None, algorithm="none"),
            "oversized": "Bearer " + "a.b." + "c" * 9000,
        }
        for name, header in cases.items():
            with self.subTest(name), self.assertRaises(HTTPException) as caught:
                self.verify(header)
            self.assertEqual(caught.exception.status_code, 401, name)


class RemoteVerificationCacheTests(unittest.TestCase):
    def setUp(self) -> None:
        auth_module.clear_token_cache()
        self.calls = 0
        self.user = uuid4()

        def handler(request: httpx.Request) -> httpx.Response:
            self.calls += 1
            if request.headers["Authorization"] == "Bearer " + self.good:
                return httpx.Response(200, json={"id": str(self.user)})
            return httpx.Response(401, json={"msg": "bad"})

        self.good = make_token(str(self.user))
        client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        self.patches = [
            patch.object(auth_module, "_client", return_value=client),
            patch.object(
                auth_module,
                "get_settings",
                return_value=settings_with(
                    supabase_jwt_secret="", supabase_url=SUPABASE_URL,
                    supabase_anon_key="anon", auth_cache_ttl_seconds=60,
                ),
            ),
        ]
        for item in self.patches:
            item.start()

    def tearDown(self) -> None:
        for item in self.patches:
            item.stop()
        auth_module.clear_token_cache()

    def test_successful_verification_is_cached(self) -> None:
        for _ in range(3):
            self.assertEqual(asyncio.run(get_current_user_id(f"Bearer {self.good}")), self.user)
        self.assertEqual(self.calls, 1)

    def test_rejected_tokens_are_not_cached(self) -> None:
        bad = make_token()
        for _ in range(2):
            with self.assertRaises(HTTPException) as caught:
                asyncio.run(get_current_user_id(f"Bearer {bad}"))
            self.assertEqual(caught.exception.status_code, 401)
        self.assertEqual(self.calls, 2)

    def test_cache_never_outlives_token_expiry(self) -> None:
        short = make_token(str(self.user), exp=int(time.time()) - 1)
        self.good = short
        asyncio.run(get_current_user_id(f"Bearer {short}"))
        asyncio.run(get_current_user_id(f"Bearer {short}"))
        self.assertEqual(self.calls, 2)


class EndpointAuthorizationAuditTests(unittest.TestCase):
    #: Routes that are intentionally public. Everything else must authenticate.
    PUBLIC = {("GET", "/"), ("GET", "/health"), ("GET", "/health/ready"), ("GET", "/leaderboard")}

    @staticmethod
    def _requires_auth(dependant) -> bool:
        return any(
            dep.call is get_current_user_id or EndpointAuthorizationAuditTests._requires_auth(dep)
            for dep in dependant.dependencies
        )

    def test_every_non_public_route_requires_authentication(self) -> None:
        checked = 0
        for route in all_api_routes():
            for method in route.methods:
                if (method, route.path) in self.PUBLIC:
                    continue
                checked += 1
                self.assertTrue(
                    self._requires_auth(route.dependant), f"{method} {route.path} is unauthenticated"
                )
        self.assertGreaterEqual(checked, 8)

    def test_removed_unauthenticated_analytics_endpoints_are_gone(self) -> None:
        paths = {route.path for route in all_api_routes()}
        self.assertIn("/analytics/compare", paths)
        for removed in ("/analytics/review-analysis", "/analytics/explain", "/analytics/retrieve"):
            self.assertNotIn(removed, paths)


class UnauthenticatedRequestTests(ProductionAppTestCase):
    def test_compare_and_analyze_reject_missing_tokens(self) -> None:
        fastapi_app.dependency_overrides.pop(get_current_user_id)
        with patch.object(auth_module, "get_settings",
                          return_value=settings_with(supabase_jwt_secret=SECRET)):
            compare = self.client.post(
                "/analytics/compare", json={"product_a": {}, "product_b": {}}
            )
            analyze = self.client.post("/analyze", json={"urls": ["https://shop.example/x"]})
        self.assertEqual(compare.status_code, 401)
        self.assertEqual(analyze.status_code, 401)


# --------------------------------------------------------------------------- #
# SSRF
# --------------------------------------------------------------------------- #


class UrlSafetyTests(unittest.TestCase):
    def test_non_public_addresses_are_rejected(self) -> None:
        for address in (
            "127.0.0.1", "10.1.2.3", "172.16.0.1", "192.168.1.1", "169.254.169.254",
            "100.64.0.1", "0.0.0.0", "224.0.0.1", "::1", "fe80::1", "fc00::1",
            "::ffff:127.0.0.1", "::ffff:10.0.0.1", "2002:7f00:1::", "::127.0.0.1",
            "not-an-ip",
        ):
            with self.subTest(address):
                self.assertFalse(is_public_address(address))

    def test_public_addresses_are_allowed(self) -> None:
        for address in ("93.184.216.34", "2606:2800:220:1:248:1893:25c8:1946", "::ffff:8.8.8.8"):
            with self.subTest(address):
                self.assertTrue(is_public_address(address))

    def test_syntax_rules(self) -> None:
        rejected = (
            "ftp://shop.example/x",
            "https://user:pass@shop.example/x",
            "https://@shop.example/x",
            "https://shop.example:8080/x",
            "http://shop.example:443/x",
            "https://shop.example/a b",
            "https://shop.example/\x00",
            "javascript:alert(1)",
            "https://",
            "https://shop.example/" + "a" * 3000,
        )
        for url in rejected:
            with self.subTest(url), self.assertRaises(UnsafeURLError):
                validate_url_syntax(url)
        self.assertEqual(validate_url_syntax("shop.example/x"), "https://shop.example/x")
        self.assertEqual(
            validate_url_syntax("https://shop.example:443/x"), "https://shop.example:443/x"
        )

    def test_hosts_resolving_to_private_or_mixed_addresses_are_rejected(self) -> None:
        for answer in (["10.0.0.5"], ["93.184.216.34", "127.0.0.1"]):
            with self.subTest(answer), patch(
                "app.services.url_safety._resolve", new=AsyncMock(return_value=answer)
            ), self.assertRaises(UnsafeURLError):
                asyncio.run(resolve_public_target("https://rebind.example/item"))

    def test_ip_literals_are_checked_without_dns(self) -> None:
        for url in ("http://127.0.0.1/", "http://[::1]/", "http://169.254.169.254/latest"):
            with self.subTest(url), self.assertRaises(UnsafeURLError):
                asyncio.run(resolve_public_target(url))

    def test_public_target_is_pinned_to_the_validated_ip(self) -> None:
        with patch("app.services.url_safety._resolve",
                   new=AsyncMock(return_value=["93.184.216.34"])):
            target = asyncio.run(resolve_public_target("https://shop.example/item?id=1"))
        self.assertEqual(target.ip, "93.184.216.34")
        self.assertEqual(target.pinned_url, "https://93.184.216.34/item?id=1")
        self.assertEqual(target.host_header, "shop.example")
        self.assertEqual(target.hostname, "shop.example")


PRODUCT_HTML = """<html><head><title>Phone</title>
<script type="application/ld+json">{"@type": "Product", "name": "Test Phone",
"brand": {"name": "Acme"}, "offers": {"price": "199.00", "priceCurrency": "USD"},
"aggregateRating": {"ratingValue": "4.4", "reviewCount": "120"}}</script>
</head><body><h1>Test Phone</h1></body></html>"""


class ExtractorFetchSafetyTests(unittest.TestCase):
    DNS = {"shop.example": ["93.184.216.34"], "internal.example": ["10.0.0.5"],
           "other.example": ["93.184.216.35"]}

    def run_extract(self, handler, url="https://shop.example/item"):
        async def fake_resolve(host: str, port: int) -> list[str]:
            return self.DNS[host]

        transport = httpx.MockTransport(handler)
        with patch("app.services.url_safety._resolve", new=fake_resolve), \
                patch.object(product_extractor, "_TRANSPORT", transport):
            return asyncio.run(product_extractor.extract_product_data(url))

    def test_connection_is_pinned_and_host_header_preserved(self) -> None:
        seen = []

        def handler(request: httpx.Request) -> httpx.Response:
            seen.append(request)
            return httpx.Response(200, text=PRODUCT_HTML, headers={"content-type": "text/html"})

        result = self.run_extract(handler)
        self.assertEqual(result["status"], "success", result)
        self.assertEqual(result["price"], 199.0)
        self.assertEqual(seen[0].url.host, "93.184.216.34")
        self.assertEqual(seen[0].headers["host"], "shop.example")
        self.assertEqual(seen[0].extensions.get("sni_hostname"), "shop.example")

    def test_redirect_to_private_network_is_blocked(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(302, headers={"location": "http://internal.example/admin"})

        result = self.run_extract(handler)
        self.assertEqual(result["status"], "error")
        self.assertEqual(result["error_code"], "url_not_allowed")

    def test_redirect_to_literal_metadata_ip_is_blocked(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(301, headers={"location": "http://169.254.169.254/latest"})

        self.assertEqual(self.run_extract(handler)["error_code"], "url_not_allowed")

    def test_safe_redirects_are_followed_and_revalidated(self) -> None:
        hosts = []

        def handler(request: httpx.Request) -> httpx.Response:
            hosts.append(request.headers["host"])
            if request.headers["host"] == "shop.example":
                return httpx.Response(301, headers={"location": "https://other.example/p"})
            return httpx.Response(200, text=PRODUCT_HTML, headers={"content-type": "text/html"})

        self.assertEqual(self.run_extract(handler)["status"], "success")
        self.assertEqual(hosts, ["shop.example", "other.example"])

    def test_redirect_loops_are_bounded(self) -> None:
        count = 0

        def handler(request: httpx.Request) -> httpx.Response:
            nonlocal count
            count += 1
            return httpx.Response(302, headers={"location": "https://shop.example/loop"})

        self.assertEqual(self.run_extract(handler)["error_code"], "too_many_redirects")
        self.assertEqual(count, get_settings().scrape_max_redirects + 1)

    def test_oversized_declared_body_is_rejected(self) -> None:
        limit = get_settings().scrape_max_response_bytes

        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(
                200, content=b"x", headers={"content-type": "text/html",
                                            "content-length": str(limit * 10)},
            )

        self.assertEqual(self.run_extract(handler)["error_code"], "response_too_large")

    def test_non_html_content_is_rejected(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(200, content=b"\x00", headers={"content-type": "application/pdf"})

        self.assertEqual(self.run_extract(handler)["status"], "error")

    def test_total_deadline_bounds_slow_pages(self) -> None:
        async def slow_fetch(url: str):
            await asyncio.sleep(5)

        with patch.object(product_extractor, "_fetch_html", new=slow_fetch), \
                patch.object(product_extractor, "get_settings",
                             return_value=settings_with(scrape_total_timeout_seconds=0.05)):
            result = asyncio.run(product_extractor.extract_product_data("https://shop.example/x"))
        self.assertEqual(result["error_code"], "request_timeout")

    def test_credentials_in_url_are_rejected_before_any_request(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:  # pragma: no cover
            raise AssertionError("no request expected")

        result = self.run_extract(handler, url="https://admin:pw@shop.example/item")
        self.assertEqual(result["error_code"], "url_not_allowed")


# --------------------------------------------------------------------------- #
# Input validation and request limits
# --------------------------------------------------------------------------- #


class InputValidationTests(ProductionAppTestCase):
    def post_analyze(self, payload: dict):
        with patch.object(
            analyze_module, "_process_url",
            new=AsyncMock(return_value={"url": "u", "status": "error", "error": "x"}),
        ):
            return self.client.post("/analyze", json=payload)

    def test_invalid_analyze_payloads_are_rejected(self) -> None:
        max_urls = get_settings().max_urls_per_request
        cases = {
            "too many urls": {"urls": [f"https://shop.example/{i}" for i in range(max_urls + 1)]},
            "no urls": {"urls": []},
            "url too long": {"urls": ["https://shop.example/" + "a" * 3000]},
            "requirements too long": {"urls": ["https://shop.example/1"],
                                      "requirements": "x" * 1001},
            "negative budget": {"urls": ["https://shop.example/1"], "budget": -5},
            "bad currency": {"urls": ["https://shop.example/1"], "budget_currency": "US1"},
            "unknown field": {"urls": ["https://shop.example/1"], "callback": "http://x"},
        }
        for name, payload in cases.items():
            with self.subTest(name):
                self.assertEqual(self.post_analyze(payload).status_code, 422, name)

    def test_blank_urls_are_a_400(self) -> None:
        self.assertEqual(self.post_analyze({"urls": ["   "]}).status_code, 400)

    def test_oversized_body_is_rejected_with_413(self) -> None:
        limit = get_settings().max_request_body_bytes
        response = self.client.post(
            "/analytics/compare",
            content=b"{" + b" " * (limit + 10) + b"}",
            headers={"content-type": "application/json", "Origin": "http://localhost:8080"},
        )
        self.assertEqual(response.status_code, 413)
        self.assertEqual(response.headers.get("access-control-allow-origin"),
                         "http://localhost:8080")

    def test_chunked_oversized_body_is_rejected_with_413(self) -> None:
        limit = get_settings().max_request_body_bytes

        def chunks():
            for _ in range(limit // 1000 + 5):
                yield b" " * 1000

        response = self.client.post(
            "/analytics/compare", content=chunks(), headers={"content-type": "application/json"}
        )
        self.assertEqual(response.status_code, 413)

    def test_compare_payload_fields_are_bounded(self) -> None:
        response = self.client.post(
            "/analytics/compare",
            json={"product_a": {"title": "x" * 2000}, "product_b": {}},
        )
        self.assertEqual(response.status_code, 422)

    def test_compare_accepts_full_frontend_product_and_context(self) -> None:
        product = {
            "status": "success", "url": "https://shop.example/a", "title": "A",
            "price": 100, "price_currency": "INR", "rating": 4.1, "review_count": None,
            "evidence": [{"snippet": "ignored"}], "price_history": {"history": []},
            "analysis": {"requirement_match": 8.0, "requirements_assessed": True,
                         "pros": ["ignored"], "explanation": "ignored"},
        }
        response = self.client.post(
            "/analytics/compare",
            json={"product_a": product, "product_b": {**product, "title": "B", "price": 120},
                  "context": {"budget": 150, "budget_currency": "INR"}},
        )
        self.assertEqual(response.status_code, 200, response.text)
        self.assertTrue(response.json()["decision"]["budget_applied"])

    def test_internal_errors_are_not_leaked_to_clients(self) -> None:
        with patch.object(analyze_module, "extract_product_data",
                          new=AsyncMock(side_effect=RuntimeError("db password=hunter2"))):
            response = self.client.post(
                "/analyze", json={"urls": ["https://shop.example/1"], "save_history": False}
            )
        self.assertEqual(response.status_code, 200)
        self.assertNotIn("hunter2", response.text)


# --------------------------------------------------------------------------- #
# Rate limiting
# --------------------------------------------------------------------------- #


class RateLimiterUnitTests(unittest.TestCase):
    def test_sliding_window_blocks_and_recovers(self) -> None:
        now = [1000.0]
        limiter = SlidingWindowLimiter("test", 3, 60, clock=lambda: now[0])
        for _ in range(3):
            limiter.hit("user")
        with self.assertRaises(HTTPException) as caught:
            limiter.hit("user")
        self.assertEqual(caught.exception.status_code, 429)
        self.assertIn("Retry-After", caught.exception.headers)
        limiter.hit("other-user")  # keys are isolated
        now[0] += 61
        limiter.hit("user")

    def test_cost_counts_urls(self) -> None:
        limiter = SlidingWindowLimiter("urls", 5, 3600, clock=lambda: 0.0)
        limiter.hit("user", cost=3)
        with self.assertRaises(HTTPException):
            limiter.hit("user", cost=3)
        limiter.hit("user", cost=2)

    def test_key_table_is_bounded(self) -> None:
        limiter = SlidingWindowLimiter("bounded", 1, 60, clock=lambda: 0.0, max_keys=10)
        for index in range(100):
            limiter.hit(f"user-{index}")
        self.assertLessEqual(len(limiter._events), 10)

    def test_in_flight_limit(self) -> None:
        limiter = InFlightLimiter("analysis", 1)
        with limiter.acquire("user"):
            with self.assertRaises(HTTPException):
                with limiter.acquire("user"):
                    pass
            with limiter.acquire("other"):
                pass
        with limiter.acquire("user"):
            pass


class EndpointRateLimitTests(ProductionAppTestCase):
    def test_analyze_is_rate_limited_per_user(self) -> None:
        limit = get_settings().analyze_requests_per_minute
        statuses = []
        with patch.object(analyze_module, "_process_url",
                          new=AsyncMock(return_value={"url": "u", "status": "error", "error": "x"})):
            for _ in range(limit + 1):
                statuses.append(self.client.post(
                    "/analyze", json={"urls": ["https://shop.example/1"], "save_history": False}
                ).status_code)
            self.user_id = uuid4()  # a different user is unaffected
            other = self.client.post(
                "/analyze", json={"urls": ["https://shop.example/1"], "save_history": False}
            )
        self.assertEqual(statuses[:limit], [200] * limit)
        self.assertEqual(statuses[-1], 429)
        self.assertEqual(other.status_code, 200)

    def test_public_leaderboard_is_rate_limited_per_ip(self) -> None:
        limit = get_settings().public_requests_per_minute
        statuses = [self.client.get("/leaderboard").status_code for _ in range(limit + 1)]
        self.assertEqual(statuses[-1], 429)
        self.assertTrue(all(code == 200 for code in statuses[:limit]))


# --------------------------------------------------------------------------- #
# Correlation IDs and CORS configuration
# --------------------------------------------------------------------------- #


class RequestIdTests(ProductionAppTestCase):
    def test_request_id_is_generated_echoed_or_replaced(self) -> None:
        generated = self.client.get("/health").headers.get("x-request-id")
        self.assertTrue(generated)
        echoed = self.client.get("/health", headers={"X-Request-ID": "abc-123"})
        self.assertEqual(echoed.headers["x-request-id"], "abc-123")
        unsafe = self.client.get("/health", headers={"X-Request-ID": "bad id\r\nInjected: 1"})
        self.assertNotEqual(unsafe.headers["x-request-id"], "bad id\r\nInjected: 1")

    def test_unhandled_errors_return_request_id_without_details(self) -> None:
        from app.repositories.analysis_repository import AnalysisRepository

        with patch.object(AnalysisRepository, "list_analyses",
                          side_effect=RuntimeError("secret internals")):
            response = self.client.get("/history", headers={"X-Request-ID": "req-1"})
        self.assertEqual(response.status_code, 500)
        self.assertEqual(response.json(), {"detail": "Internal server error", "request_id": "req-1"})


class CorsConfigTests(unittest.TestCase):
    def test_wildcard_origin_is_dropped(self) -> None:
        from app.core.config import Settings

        with patch.dict(os.environ, {"FRONTEND_URLS": "*,https://app.example/"}):
            self.assertEqual(Settings().cors_origins, ("https://app.example",))


if __name__ == "__main__":
    unittest.main()
