"""Transaction integrity, event-loop safety, readiness, analysis honesty, migrations."""

from __future__ import annotations

import asyncio
import os
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch
from uuid import uuid4

os.environ.setdefault("DATABASE_URL", "sqlite://")

import sqlalchemy as sa
from alembic import command
from alembic.config import Config
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.api import analyze as analyze_module
from app.api import health as health_module
from app.api.analytics import router as analytics_router
from app.api.health import router as health_router
from app.api.history import router as history_router
from app.auth import get_current_user_id
from app.core.rate_limit import reset_all_limiters
from app.db.database import Base, get_db
from app.models.analysis import Analysis
from app.models.evidence import Evidence
from app.models.price_history import PriceHistory
from app.services.analysis_engine import analyze_product
from app.services.evidence_completeness import compute_evidence_completeness

BACKEND_DIR = Path(__file__).resolve().parents[1]


def successful_result(url: str = "https://shop.example/item") -> dict:
    return {
        "url": url,
        "status": "success",
        "title": "Product",
        "price": 100.0,
        "price_currency": "INR",
        "overall_score": 7.5,
        "verdict": "CONSIDER",
        "analysis": {"pros": ["Listing mentions comfort", "Listing mentions speed"],
                     "cons": ["Listing text mentions slowness"]},
    }


class ApiTestCase(unittest.TestCase):
    def setUp(self) -> None:
        reset_all_limiters()
        self.engine = create_engine(
            "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
        )
        Base.metadata.create_all(self.engine)
        self.session_factory = sessionmaker(bind=self.engine, expire_on_commit=False)
        self.user_id = uuid4()
        self.app = FastAPI()
        for router in (analyze_module.router, history_router, analytics_router, health_router):
            self.app.include_router(router)

        def override_get_db():
            with self.session_factory() as session:
                yield session

        self.app.dependency_overrides[get_db] = override_get_db
        self.app.dependency_overrides[get_current_user_id] = lambda: self.user_id
        self.client = TestClient(self.app)

    def tearDown(self) -> None:
        self.client.close()
        Base.metadata.drop_all(self.engine)
        self.engine.dispose()
        reset_all_limiters()

    def count(self, model) -> int:
        with self.session_factory() as session:
            return session.query(model).count()


class TransactionIntegrityTests(ApiTestCase):
    def test_product_is_saved_atomically(self) -> None:
        with patch.object(analyze_module, "_process_url",
                          new=AsyncMock(return_value=successful_result())):
            response = self.client.post("/analyze", json={"urls": ["https://shop.example/item"]})
        self.assertTrue(response.json()["products"][0]["history_saved"])
        self.assertEqual((self.count(Analysis), self.count(PriceHistory), self.count(Evidence)),
                         (1, 1, 3))

    def test_failure_midway_rolls_back_every_row_for_that_product(self) -> None:
        original = analyze_module.EvidenceRepository.create
        calls = {"n": 0}

        def flaky(*args, **kwargs):
            calls["n"] += 1
            if calls["n"] == 2:
                raise RuntimeError("simulated failure on second evidence row")
            return original(*args, **kwargs)

        with patch.object(analyze_module, "_process_url",
                          new=AsyncMock(return_value=successful_result())), \
                patch.object(analyze_module.EvidenceRepository, "create", side_effect=flaky):
            response = self.client.post("/analyze", json={"urls": ["https://shop.example/item"]})

        product = response.json()["products"][0]
        self.assertEqual(response.status_code, 200)
        self.assertFalse(product["history_saved"])
        self.assertEqual((self.count(Analysis), self.count(PriceHistory), self.count(Evidence)),
                         (0, 0, 0))

    def test_one_failed_save_does_not_affect_other_products(self) -> None:
        results = [successful_result("https://shop.example/a"),
                   successful_result("https://shop.example/b")]
        original = analyze_module.PriceHistoryRepository.create
        calls = {"n": 0}

        def fail_first(*args, **kwargs):
            calls["n"] += 1
            if calls["n"] == 1:
                raise RuntimeError("simulated")
            return original(*args, **kwargs)

        with patch.object(analyze_module, "_process_url", new=AsyncMock(side_effect=results)), \
                patch.object(analyze_module.PriceHistoryRepository, "create", side_effect=fail_first):
            response = self.client.post(
                "/analyze", json={"urls": ["https://shop.example/a", "https://shop.example/b"]}
            )
        saved = [p["history_saved"] for p in response.json()["products"]]
        self.assertEqual(saved, [False, True])
        with self.session_factory() as session:
            self.assertEqual([a.url for a in session.query(Analysis)], ["https://shop.example/b"])

    def test_new_rows_never_store_rating_derived_sentiment(self) -> None:
        result = successful_result()
        result["analysis"]["sentiment_score"] = 9.1  # legacy field from old clients
        with patch.object(analyze_module, "_process_url", new=AsyncMock(return_value=result)):
            self.client.post("/analyze", json={"urls": [result["url"]]})
        with self.session_factory() as session:
            self.assertIsNone(session.query(Analysis).one().sentiment_score)


class EventLoopSafetyTests(ApiTestCase):
    def test_persistence_runs_off_the_event_loop_thread(self) -> None:
        threads: dict[str, int] = {}

        async def process(*args, **kwargs):
            threads["loop"] = threading.get_ident()
            return successful_result()

        def persist(db, products, user_id):
            threads["persist"] = threading.get_ident()

        with patch.object(analyze_module, "_process_url", new=process), \
                patch.object(analyze_module, "_persist_successful_products", new=persist):
            self.client.post("/analyze", json={"urls": ["https://shop.example/item"]})
        self.assertNotEqual(threads["loop"], threads["persist"])

    def test_slow_database_save_does_not_block_other_requests(self) -> None:
        import time

        import httpx

        def slow_persist(db, products, user_id):
            time.sleep(0.5)  # blocking I/O, as a real psycopg2 call would be

        async def scenario() -> float:
            transport = httpx.ASGITransport(app=self.app)
            async with httpx.AsyncClient(transport=transport, base_url="http://t") as client:
                started = time.perf_counter()
                analyze = asyncio.create_task(
                    client.post("/analyze", json={"urls": ["https://shop.example/item"]})
                )
                await asyncio.sleep(0.05)  # let the analysis reach the slow save
                health = await client.get("/health")
                # If the save blocked the loop, nothing (not even this sleep)
                # could finish before the 0.5 s save completed.
                elapsed = time.perf_counter() - started
                self.assertEqual(health.status_code, 200)
                self.assertEqual((await analyze).status_code, 200)
                return elapsed

        with patch.object(analyze_module, "_process_url",
                          new=AsyncMock(return_value=successful_result())), \
                patch.object(analyze_module, "_persist_successful_products", new=slow_persist):
            elapsed = asyncio.run(scenario())
        self.assertLess(elapsed, 0.3)

    def test_db_routes_are_sync_so_fastapi_uses_the_threadpool(self) -> None:
        for router in (history_router, analytics_router):
            for route in router.routes:
                self.assertFalse(
                    asyncio.iscoroutinefunction(route.endpoint),
                    f"{route.path} uses the database from an async endpoint",
                )

    def test_analyses_from_different_users_are_isolated(self) -> None:
        async def process(url, *args, **kwargs):
            await asyncio.sleep(0.01)
            return successful_result(url)

        users = [uuid4() for _ in range(4)]
        responses = {}

        def run(user):
            client = TestClient(self.app)
            self.app.dependency_overrides[get_current_user_id] = lambda: user
            responses[user] = client.post(
                "/analyze", json={"urls": [f"https://shop.example/{user}"]}
            )

        with patch.object(analyze_module, "_process_url", new=process):
            for user in users:
                run(user)
        self.assertTrue(all(r.status_code == 200 for r in responses.values()))
        with self.session_factory() as session:
            for user in users:
                rows = session.query(Analysis).filter(Analysis.user_id == user).all()
                self.assertEqual([r.url for r in rows], [f"https://shop.example/{user}"])

    def test_scraping_concurrency_is_bounded_per_request(self) -> None:
        active = {"now": 0, "peak": 0}

        async def extract(url):
            active["now"] += 1
            active["peak"] = max(active["peak"], active["now"])
            await asyncio.sleep(0.02)
            active["now"] -= 1
            return {"url": url, "status": "error", "error": "x"}

        semaphore_size = 2
        with patch.object(analyze_module, "extract_product_data", new=extract):
            async def run_all():
                semaphore = asyncio.Semaphore(semaphore_size)
                await asyncio.gather(*(
                    analyze_module._process_url(f"https://shop.example/{i}", None, semaphore)
                    for i in range(6)
                ))
            asyncio.run(run_all())
        self.assertLessEqual(active["peak"], semaphore_size)


class HealthTests(ApiTestCase):
    def test_readiness_reflects_database_state(self) -> None:
        with patch.object(health_module, "check_database", return_value=True):
            ok = self.client.get("/health/ready")
        with patch.object(health_module, "check_database", return_value=False):
            down = self.client.get("/health/ready")
        self.assertEqual((ok.status_code, ok.json()["status"]), (200, "ready"))
        self.assertEqual((down.status_code, down.json()["checks"]["database"]),
                         (503, "unavailable"))
        self.assertEqual(self.client.get("/health").status_code, 200)


class HistoryResponseTests(ApiTestCase):
    def test_history_does_not_expose_legacy_sentiment_and_reports_completeness(self) -> None:
        with self.session_factory() as session:
            row = Analysis(user_id=self.user_id, url="https://shop.example/x", title="Old",
                           overall_score=7.0, verdict="CONSIDER", sentiment_score=8.5,
                           rating=4.2, price=10.0, price_currency="USD")
            session.add(row)
            session.commit()
            analysis_id = row.id
        listing = self.client.get("/history").json()[0]
        detail = self.client.get(f"/history/{analysis_id}").json()
        for payload in (listing, detail):
            self.assertNotIn("sentiment_score", payload)
            self.assertEqual(payload["review_sentiment"]["status"], "not_available")
        self.assertIn("rating", detail["evidence_completeness"]["known"])
        self.assertIn("review_count", detail["evidence_completeness"]["missing"])
        # The legacy value is preserved in the database, just not shown.
        with self.session_factory() as session:
            self.assertEqual(session.get(Analysis, analysis_id).sentiment_score, 8.5)


class AnalysisHonestyTests(unittest.TestCase):
    def test_no_sentiment_is_manufactured_from_ratings(self) -> None:
        result = analyze_product("Phone", "Great battery", 100.0, 4.9)
        self.assertNotIn("sentiment_score", result)
        self.assertEqual(result["review_sentiment"]["status"], "not_available")
        self.assertIsNone(result["review_sentiment"]["score"])
        self.assertNotIn("sentiment", result["explanation"].lower())
        self.assertEqual(result["rating_assessment"], {"rating": 4.9, "scale": 5, "tier": "high"})

    def test_missing_rating_is_reported_as_unknown(self) -> None:
        result = analyze_product("Phone", None, None, None)
        self.assertEqual(result["rating_assessment"]["tier"], "unknown")
        self.assertIn("missing_rating", result["risk_flags"])

    def test_high_price_flag_requires_a_currency_with_a_threshold(self) -> None:
        self.assertIn("high_price", analyze_product("TV", "d", 60_000, 4.0, None, "INR")["risk_flags"])
        self.assertNotIn("high_price", analyze_product("TV", "d", 60_000, 4.0, None, "JPY")["risk_flags"])
        self.assertNotIn("high_price", analyze_product("TV", "d", 60_000, 4.0)["risk_flags"])

    def test_keyword_hits_are_described_as_listing_mentions(self) -> None:
        result = analyze_product("Phone", "Battery and camera, but heavy", None, 4.0)
        self.assertTrue(all(item.startswith("Listing") for item in result["pros"] + result["cons"]))

    def test_evidence_completeness(self) -> None:
        empty = compute_evidence_completeness({})
        full = compute_evidence_completeness({
            "title": "t", "price": 1, "price_currency": "USD", "rating": 4, "review_count": 3,
            "description": "d", "brand": "b", "image_url": "https://i", "specifications": {"a": 1},
        })
        self.assertEqual((empty["score"], full["score"]), (0.0, 1.0))
        self.assertEqual(full["missing"], [])
        self.assertNotIn("rating", compute_evidence_completeness({"rating": 0})["known"])


class MigrationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.url = f"sqlite:///{Path(self.tmp.name) / 'ansme.db'}"
        self.engine = create_engine(self.url)

    def tearDown(self) -> None:
        self.engine.dispose()
        self.tmp.cleanup()

    def upgrade(self) -> None:
        config = Config(str(BACKEND_DIR / "alembic.ini"))
        config.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
        with self.engine.begin() as connection:
            config.attributes["connection"] = connection
            command.upgrade(config, "head")

    def test_fresh_database_matches_the_orm_models(self) -> None:
        self.upgrade()
        inspector = sa.inspect(self.engine)
        for table in Base.metadata.sorted_tables:
            self.assertIn(table.name, inspector.get_table_names())
            present = {c["name"] for c in inspector.get_columns(table.name)}
            self.assertEqual(present, {c.name for c in table.columns}, table.name)

    def test_legacy_database_is_upgraded_without_data_loss_and_is_idempotent(self) -> None:
        # Schema as it was before migrations/001-006 were applied.
        with self.engine.begin() as connection:
            connection.execute(sa.text(
                "CREATE TABLE analyses (id INTEGER PRIMARY KEY, url TEXT NOT NULL, "
                "title TEXT, brand TEXT, price FLOAT, rating FLOAT, image_url TEXT, "
                "description TEXT, overall_score FLOAT NOT NULL, verdict VARCHAR(50) NOT NULL, "
                "created_at DATETIME)"
            ))
            connection.execute(sa.text(
                "CREATE TABLE evidence (id INTEGER PRIMARY KEY, analysis_id INTEGER NOT NULL "
                "REFERENCES analyses(id) ON DELETE CASCADE, source_type VARCHAR(50) NOT NULL, "
                "evidence_text TEXT NOT NULL, created_at DATETIME)"
            ))
            connection.execute(sa.text(
                "INSERT INTO analyses (id, url, title, overall_score, verdict) "
                "VALUES (1, 'https://shop.example/legacy', 'Legacy', 6.5, 'CONSIDER')"
            ))
            connection.execute(sa.text(
                "INSERT INTO evidence (id, analysis_id, source_type, evidence_text) "
                "VALUES (1, 1, 'pro', 'kept')"
            ))

        self.upgrade()
        self.upgrade()  # second run must be a no-op

        with self.engine.connect() as connection:
            row = connection.execute(sa.text(
                "SELECT url, title, overall_score, category, sources_analyzed FROM analyses"
            )).one()
            self.assertEqual(tuple(row), ("https://shop.example/legacy", "Legacy", 6.5, "Other", 1))
            self.assertEqual(
                connection.execute(sa.text("SELECT quality_score FROM evidence")).scalar(), 0
            )
        columns = {c["name"] for c in sa.inspect(self.engine).get_columns("analyses")}
        self.assertTrue({"user_id", "price_currency", "metrics", "requirement_match"} <= columns)
        self.assertIn("user_preferences", sa.inspect(self.engine).get_table_names())


if __name__ == "__main__":
    unittest.main()
