"""Tests for IOTA Growth Insights (756+ multi-format sync, immutable milestones, adaptive rate limits) & Algorithm Forecast."""

import json
from datetime import datetime, timedelta, timezone

import httpx
import pytest
from sqlalchemy import create_engine, inspect, text

from app.config import get_settings
from app.database.models import Base, InstagramInsightSnapshot
from app.database.repository import GenerationRepository
from app.database.session import get_session_factory
from app.services.algorithm_forecast_service import AlgorithmForecastService
from app.services.instagram_insights_service import (
    InstagramInsightsService,
    _infer_carousel_domain,
    compute_next_refresh_at,
    eligible_milestone_windows,
    normalize_ig_format,
    parse_meta_usage_pct,
)


def test_normalize_ig_format_distinguishes_reels_from_video():
    assert normalize_ig_format("VIDEO", "REELS") == "reel"
    assert normalize_ig_format("VIDEO", "FEED") == "video"
    assert normalize_ig_format("CAROUSEL_ALBUM", "FEED") == "carousel"
    assert normalize_ig_format("IMAGE", "FEED") == "image"
    assert normalize_ig_format("IMAGE", "STORY") == "story"


def test_parse_meta_usage_pct_and_refresh_cadence():
    pct = parse_meta_usage_pct(
        {"x-app-usage": json.dumps({"call_count": 42, "total_cputime": 78, "total_time": 15})}
    )
    assert pct == 78.0

    now = datetime.now(timezone.utc)
    assert compute_next_refresh_at(now - timedelta(days=3), now) - now <= timedelta(hours=7)
    assert timedelta(days=2) <= (compute_next_refresh_at(now - timedelta(days=30), now) - now) <= timedelta(days=4)
    assert (compute_next_refresh_at(now - timedelta(days=90), now) - now) >= timedelta(days=13)

    wins = [w for w, _ in eligible_milestone_windows(now - timedelta(days=8), now)]
    assert wins == ["24h", "72h", "7d"]


def test_sqlite_dialect_compatibility_for_new_tables():
    """Verify Base.metadata.create_all and new insight tables work cleanly on SQLite."""
    engine = create_engine("sqlite:///:memory:")
    with engine.begin() as conn:
        Base.metadata.create_all(conn)
        tables = set(inspect(conn).get_table_names())
        assert "ig_post_metrics" in tables
        assert "ig_post_metric_snapshots" in tables
        assert "ig_insight_sync_state" in tables
    engine.dispose()


@pytest.mark.asyncio
async def test_immutable_milestone_snapshots_never_overwrite(initialized_db):
    factory = get_session_factory()
    async with factory() as session:
        repo = GenerationRepository(session)
        await repo.upsert_ig_insight_snapshots(
            [
                {
                    "ig_media_id": "m_hist_1",
                    "media_type": "CAROUSEL_ALBUM",
                    "media_product_type": "FEED",
                    "normalized_format": "carousel",
                    "source_origin": "manual",
                    "reach": 1000,
                    "saved": 80,
                }
            ]
        )
        inserted1 = await repo.insert_milestone_snapshots_if_missing(
            [
                {
                    "ig_media_id": "m_hist_1",
                    "snapshot_window": "24h",
                    "reach": 1000,
                    "saved": 80,
                    "post_age_hours": 25.0,
                }
            ]
        )
        # Attempt to overwrite 24h with different numbers -> must be ignored
        inserted2 = await repo.insert_milestone_snapshots_if_missing(
            [
                {
                    "ig_media_id": "m_hist_1",
                    "snapshot_window": "24h",
                    "reach": 9999,
                    "saved": 999,
                    "post_age_hours": 50.0,
                }
            ]
        )
        assert inserted1 == 1
        assert inserted2 == 0
        rows = await repo.get_milestone_snapshots(ig_media_id="m_hist_1")
        assert len(rows) == 1
        assert rows[0].reach == 1000


@pytest.mark.asyncio
async def test_paginated_multiformat_sync_classification_and_domain_override(
    initialized_db, monkeypatch
):
    monkeypatch.setenv("INSTAGRAM_ENABLED", "true")
    monkeypatch.setenv("INSTAGRAM_ACCESS_TOKEN", "IGAA_TEST_TOKEN")
    monkeypatch.setenv("INSTAGRAM_INSIGHTS_ENABLED", "true")
    get_settings.cache_clear()
    settings = get_settings()

    factory = get_session_factory()
    async with factory() as session:
        repo = GenerationRepository(session)
        await repo.create_generation(
            generation_id="gen_ai_1",
            original_input="[Data Analytics] SQL Joins",
            content_type="carousel",
            image_count=5,
        )
        await repo.update_generation_automation(
            "gen_ai_1",
            ig_publish_status="published",
            ig_media_id="ig_ai_car_1",
            ig_published_at=datetime.now(timezone.utc) - timedelta(days=10),
        )

    old_ts = (datetime.now(timezone.utc) - timedelta(days=10)).isoformat()

    def _handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        after = request.url.params.get("after")
        if path.endswith("/me"):
            return httpx.Response(200, json={"user_id": "17841400001"})
        if path.endswith("/media") and not after:
            return httpx.Response(
                200,
                json={
                    "data": [
                        {
                            "id": "ig_ai_car_1",
                            "caption": "SQL Joins breakdown #sql",
                            "media_type": "CAROUSEL_ALBUM",
                            "media_product_type": "FEED",
                            "timestamp": old_ts,
                            "like_count": 120,
                            "comments_count": 12,
                        }
                    ],
                    "paging": {
                        "cursors": {"after": "cursor_page_2"},
                        "next": "https://graph.instagram.com/next",
                    },
                },
                headers={"x-app-usage": json.dumps({"call_count": 20})},
            )
        if path.endswith("/media") and after == "cursor_page_2":
            return httpx.Response(
                200,
                json={
                    "data": [
                        {
                            "id": "ig_manual_reel_1",
                            "caption": "Excel shortcut for freshers #excel",
                            "media_type": "VIDEO",
                            "media_product_type": "REELS",
                            "timestamp": old_ts,
                            "like_count": 300,
                            "comments_count": 20,
                        },
                        {
                            "id": "ig_manual_img_1",
                            "caption": "Python list vs tuple #python",
                            "media_type": "IMAGE",
                            "media_product_type": "FEED",
                            "timestamp": old_ts,
                            "like_count": 80,
                            "comments_count": 5,
                        },
                    ],
                    "paging": {},
                },
            )
        if path.endswith("/insights"):
            return httpx.Response(
                200,
                json={
                    "data": [
                        {"name": "views", "values": [{"value": 2500}]},
                        {"name": "reach", "values": [{"value": 2000}]},
                        {"name": "saved", "values": [{"value": 150}]},
                        {"name": "shares", "values": [{"value": 60}]},
                    ]
                },
            )
        return httpx.Response(404, json={"error": {"message": "Not found"}})

    async with httpx.AsyncClient(transport=httpx.MockTransport(_handler)) as client:
        svc = InstagramInsightsService(settings=settings, http_client=client)
        res = await svc.sync_account_insights(max_pages=5, max_refresh_items=10)
        assert res["sync_status"] == "completed"
        assert res["discovered"] == 3
        assert res["refreshed"] == 3

        # Apply manual domain override and verify re-sync preserves it
        async with factory() as session:
            await GenerationRepository(session).update_insight_domain_override(
                "ig_manual_reel_1", "AI & Automation"
            )
        growth = await svc.get_growth_insights(maturity_hours=168)
        assert growth["total_tracked"] == 3
        assert "carousel" in growth["format_comparison"]
        assert "reel" in growth["format_comparison"]
        assert "image" in growth["format_comparison"]
        assert "ai_agent" in growth["source_comparison"]
        assert "manual" in growth["source_comparison"]
        reel_post = next(
            p for p in growth["top_posts"] if p["ig_media_id"] == "ig_manual_reel_1"
        )
        assert reel_post["domain"] == "AI & Automation"


@pytest.mark.asyncio
async def test_rate_limit_preserves_existing_db_data(initialized_db, monkeypatch):
    monkeypatch.setenv("INSTAGRAM_ENABLED", "true")
    monkeypatch.setenv("INSTAGRAM_ACCESS_TOKEN", "IGAA_TEST_TOKEN")
    monkeypatch.setenv("INSTAGRAM_INSIGHTS_ENABLED", "true")
    get_settings.cache_clear()
    settings = get_settings()

    factory = get_session_factory()
    async with factory() as session:
        await GenerationRepository(session).upsert_ig_insight_snapshots(
            [
                {
                    "ig_media_id": "existing_post_1",
                    "media_type": "IMAGE",
                    "media_product_type": "FEED",
                    "normalized_format": "image",
                    "source_origin": "manual",
                    "reach": 500,
                }
            ]
        )

    def _throttle_handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/me"):
            return httpx.Response(200, json={"user_id": "17841400001"})
        return httpx.Response(
            429,
            json={"error": {"message": "Application request limit reached", "code": 4}},
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(_throttle_handler)) as client:
        svc = InstagramInsightsService(settings=settings, http_client=client)
        res = await svc.sync_account_insights(max_pages=1, max_refresh_items=5)
        assert res["sync_status"] == "rate_limited"

    async with factory() as session:
        rows = await GenerationRepository(session).get_ig_insight_snapshots(limit=10)
        assert len(rows) == 1
        assert rows[0].ig_media_id == "existing_post_1"
        assert rows[0].reach == 500


@pytest.mark.asyncio
async def test_algorithm_forecast_data_gate_and_segments(initialized_db):
    settings = get_settings()
    svc = AlgorithmForecastService(settings=settings)

    # With < 10 mature posts -> insufficient_history
    fc_low = await svc.forecast_concept(
        domain="Tech Roles & Interviews",
        topic_title="Resume tips for freshers",
        medium="carousel",
        slide_count=5,
    )
    assert fc_low.calibration_status == "insufficient_history"
    assert fc_low.audience_segment == "job_seekers"
    assert fc_low.city_tier == "tier_1_and_2"

    # Insert 10 mature (10d old) posts -> calibrated
    factory = get_session_factory()
    old_pub = datetime.now(timezone.utc) - timedelta(days=10)
    async with factory() as session:
        await GenerationRepository(session).upsert_ig_insight_snapshots(
            [
                {
                    "ig_media_id": f"m_cal_{i}",
                    "media_type": "CAROUSEL_ALBUM",
                    "media_product_type": "FEED",
                    "normalized_format": "carousel",
                    "source_origin": "ai_agent",
                    "domain": "Tech Roles & Interviews",
                    "reach": 1500,
                    "saved": 120,
                    "shares": 45,
                    "published_at": old_pub,
                }
                for i in range(10)
            ]
        )

    fc_cal = await svc.forecast_concept(
        domain="Tech Roles & Interviews",
        topic_title="Resume tips for freshers",
        medium="carousel",
        slide_count=5,
    )
    assert fc_cal.calibration_status == "calibrated"
    assert fc_cal.mature_posts_used >= 10


def test_word_boundary_domain_never_misclassifies_hindi_captions():
    assert _infer_carousel_domain("Glti ho gai yaar") == "Memes & Relatable"
    assert _infer_carousel_domain("Padhai kr le bhai") == "Memes & Relatable"
    assert _infer_carousel_domain("Hope this time it will work hai") != "AI Tools"
    assert _infer_carousel_domain("Top 5 AI tools and ChatGPT prompts") == "AI Tools"


@pytest.mark.asyncio
async def test_priority_refresh_queue_drains_unfetched_basic_media_first(initialized_db):
    now = datetime.now(timezone.utc)
    factory = get_session_factory()
    async with factory() as session:
        repo = GenerationRepository(session)
        await repo.upsert_ig_insight_snapshots(
            [
                {
                    "ig_media_id": "already_synced_newer",
                    "insights_source": "full_insights",
                    "published_at": now - timedelta(days=1),
                    "next_refresh_at": now - timedelta(hours=1),
                    "reach": 900,
                },
                {
                    "ig_media_id": "unfetched_older",
                    "insights_source": "basic_media",
                    "published_at": now - timedelta(days=40),
                    "next_refresh_at": now + timedelta(days=10),
                    "reach": 0,
                },
            ]
        )
        due = await repo.get_due_refresh_ig_snapshots(now=now, limit=5)
        assert due[0].ig_media_id == "unfetched_older"

