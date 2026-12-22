"""Comprehensive tests for verified news research, Telegram interactive bot, scheduler, and IG publisher."""

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from app.config import get_settings
from app.database.repository import GenerationRepository
from app.database.session import get_session_factory
from app.main import create_app
from app.schemas.news import NewsRankingBundle, RankedNewsItemOutput
from app.services.instagram_publisher_service import InstagramPublisherService
from app.services.news_research_service import IST_TZ, FeedSource, NewsResearchService
from app.services.telegram_bot_service import TelegramBotService
from app.utils.errors import AppError, ConflictAppError, ValidationAppError
from app.workers.daily_news_scheduler import DailyNewsScheduler


def _sample_rss_xml(now_utc: datetime) -> str:
    fresh_rfc = (now_utc - timedelta(hours=3)).strftime("%a, %d %b %Y %H:%M:%S +0000")
    fresh2_rfc = (now_utc - timedelta(hours=5)).strftime("%a, %d %b %Y %H:%M:%S +0000")
    stale_rfc = (now_utc - timedelta(days=5)).strftime("%a, %d %b %Y %H:%M:%S +0000")
    return f"""<?xml version="1.0" encoding="UTF-8" ?>
<rss version="2.0">
  <channel>
    <title>Trusted AI Feed</title>
    <item>
      <title>OpenAI Launches Open-Weight Reasoning Model</title>
      <link>https://openai.com/news/open-reasoning?utm_source=rss&amp;utm_medium=feed</link>
      <pubDate>{fresh_rfc}</pubDate>
      <description>&lt;p&gt;OpenAI released a new reasoning model for developers with improved tool calling.&lt;/p&gt;</description>
    </item>
    <item>
      <title>OpenAI Launches Open-Weight Reasoning Model Duplicate Tracking</title>
      <link>https://openai.com/news/open-reasoning/?utm_campaign=twitter</link>
      <pubDate>{fresh_rfc}</pubDate>
      <description>Duplicate canonical URL entry.</description>
    </item>
    <item>
      <title>Databricks Upgrades Open Lakehouse SQL Engine</title>
      <link>https://databricks.com/blog/lakehouse-sql-upgrade</link>
      <pubDate>{fresh2_rfc}</pubDate>
      <description>Databricks introduced vectorized query execution updates for analytics teams.</description>
    </item>
    <item>
      <title>Old AI Hardware Announcement</title>
      <link>https://openai.com/news/stale-post</link>
      <pubDate>{stale_rfc}</pubDate>
      <description>This article is 5 days old and must be rejected.</description>
    </item>
    <item>
      <title>Undated Suspicious AI Claim</title>
      <link>https://openai.com/news/no-date</link>
      <description>Missing pubDate must fail closed.</description>
    </item>
    <item>
      <title>Blocked Medium AI Opinion Post</title>
      <link>https://medium.com/@random/fake-ai-rumor</link>
      <pubDate>{fresh_rfc}</pubDate>
      <description>AI model rumor on blocked domain.</description>
    </item>
  </channel>
</rss>"""


@pytest.mark.asyncio
async def test_news_research_enforces_freshness_blocklist_dedup_and_url_integrity(
    initialized_db, monkeypatch
):
    now_utc = datetime.now(timezone.utc)
    rss_xml = _sample_rss_xml(now_utc)
    feed = FeedSource(
        name="Test Trusted AI",
        url="https://trusted.example.com/rss.xml",
        domain="trusted.example.com",
        default_category="ai",
        credibility_weight=15,
    )
    settings = get_settings()
    service = NewsResearchService(settings=settings, feeds=(feed,))

    candidates = service.parse_feed_content(
        feed_source=feed,
        raw_xml=rss_xml,
        now_utc=now_utc,
        freshness_hours=48,
        excluded_canonical_urls=set(),
    )
    unique = service.deduplicate_and_sort_candidates(candidates)
    urls = [c.canonical_url for c in unique]

    assert "https://openai.com/news/open-reasoning" in urls
    assert "https://databricks.com/blog/lakehouse-sql-upgrade" in urls
    # Stale, undated, blocked Medium, and canonical duplicate are filtered out
    assert len(urls) == 2

    # Verify LLM hallucinated URL rejection + clean grounded fallback
    async def _fake_generate_structured(**_kwargs):
        return NewsRankingBundle(
            selected_items=[
                RankedNewsItemOutput(
                    candidate_id="cand_hallucinated_999",
                    source_url="https://fake-news.invalid/made-up-story",
                    category="ai",
                    verified_facts=["99.9% fake benchmark"],
                    why_relevant="Fake URL test",
                ),
                RankedNewsItemOutput(
                    candidate_id=unique[0].candidate_id,
                    source_url=unique[0].source_url,
                    category="ai",
                    verified_facts=["Verified grounded bullet from feed excerpt."],
                    why_relevant="Major AI model launch.",
                ),
            ]
        )

    monkeypatch.setattr(service.gemini, "generate_structured", _fake_generate_structured)
    ranked = await service.rank_and_extract_facts(unique, top_n=2)
    ranked_urls = {cand.source_url for cand, _ in ranked}
    assert "https://fake-news.invalid/made-up-story" not in ranked_urls
    assert unique[0].source_url in ranked_urls

    # Test DB persistence + cross-run deduplication + fail-closed when exhausted
    async def _mock_fetch_verified(*, excluded_canonical_urls=None, **_kwargs):
        excl = excluded_canonical_urls or set()
        return [c for c in unique if c.canonical_url not in excl]

    monkeypatch.setattr(service, "fetch_verified_candidates", _mock_fetch_verified)

    factory = get_session_factory()
    async with factory() as session:
        repo = GenerationRepository(session)
        digest = await service.create_daily_digest(repo, trigger_source="api")
        assert len(digest.items) == 2
        for item in digest.items:
            assert await repo.claim_news_item_for_generation(item.id)

        used = await repo.get_recent_used_canonical_urls(days=7)
        assert "https://openai.com/news/open-reasoning" in used
        assert "https://databricks.com/blog/lakehouse-sql-upgrade" in used

        # Fail closed when all fresh verified items are excluded/exhausted
        with pytest.raises(AppError, match="No verified fresh AI"):
            await service.create_daily_digest(repo, trigger_source="api")


@pytest.mark.asyncio
async def test_instagram_publisher_story_carousel_jpeg_and_idempotency(
    initialized_db, monkeypatch
):
    # Verify Cloudinary PNG -> JPEG conversion & safety rejection on memory://
    assert (
        InstagramPublisherService.to_instagram_jpeg_url(
            "https://res.cloudinary.com/demo/image/upload/v123/instagram_agent/gen_1/slide_1.png"
        )
        == "https://res.cloudinary.com/demo/image/upload/f_jpg,q_95/v123/instagram_agent/gen_1/slide_1.png"
    )
    with pytest.raises(ValidationAppError):
        InstagramPublisherService.to_instagram_jpeg_url("memory://gen_1/slide_1.png")

    monkeypatch.setenv("DEV_MOCK_MODE", "false")
    monkeypatch.setenv("INSTAGRAM_ENABLED", "true")
    monkeypatch.setenv("INSTAGRAM_IG_USER_ID", "17841400001")
    monkeypatch.setenv("INSTAGRAM_ACCESS_TOKEN", "ig-test-token")
    get_settings.cache_clear()
    settings = get_settings()

    recorded_calls: list[tuple[str, str, dict]] = []
    container_seq = {"n": 0}

    def _handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if request.method == "POST" and path.endswith("/media"):
            container_seq["n"] += 1
            cid = f"cont_{container_seq['n']}"
            recorded_calls.append(("POST", path, dict(request.content and {})))
            return httpx.Response(200, json={"id": cid})
        if request.method == "GET":
            recorded_calls.append(("GET", path, dict(request.url.params)))
            return httpx.Response(200, json={"status_code": "FINISHED"})
        if request.method == "POST" and path.endswith("/media_publish"):
            recorded_calls.append(("POST", path, {}))
            return httpx.Response(200, json={"id": "ig_media_live_777"})
        return httpx.Response(404, json={"error": {"message": "Unknown route"}})

    factory = get_session_factory()
    async with factory() as session:
        repo = GenerationRepository(session)
        await repo.create_generation(
            generation_id="gen_ig_story",
            original_input="Verified OpenAI news",
            content_type="story",
            image_count=1,
            ig_caption="Should not break story",
        )
        await repo.update_slide_image(
            "gen_ig_story",
            1,
            status="completed",
            final_image_path="https://res.cloudinary.com/demo/image/upload/v1/slide_1.png",
        )
        await repo.update_generation_status(
            "gen_ig_story", status="completed", current_stage="Completed", progress=100
        )

        await repo.create_generation(
            generation_id="gen_ig_car",
            original_input="Verified Databricks carousel",
            content_type="carousel",
            image_count=2,
            ig_caption="Databricks SQL update\n\n#Data #AI",
        )
        for idx in (1, 2):
            await repo.update_slide_image(
                "gen_ig_car",
                idx,
                status="completed",
                final_image_path=f"https://res.cloudinary.com/demo/image/upload/v1/slide_{idx}.png",
            )
        await repo.update_generation_status(
            "gen_ig_car", status="completed", current_stage="Completed", progress=100
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(_handler)) as mock_http:
        pub = InstagramPublisherService(
            settings=settings, http_client=mock_http, poll_interval_seconds=0.01
        )
        story_res = await pub.publish_generation("gen_ig_story")
        assert story_res.ig_publish_status == "published"
        assert story_res.ig_media_id == "ig_media_live_777"

        # Idempotency guard blocks duplicate publish attempts
        with pytest.raises(ConflictAppError, match="already published"):
            await pub.publish_generation("gen_ig_story")

        car_res = await pub.publish_generation("gen_ig_car")
        assert car_res.ig_publish_status == "published"
        assert car_res.content_type == "carousel"
        # Story: 1 create + 1 poll + 1 publish = 3
        # Carousel (2 slides): 2 child + 2 poll + 1 parent + 1 poll + 1 publish = 7 => total 10
        assert len(recorded_calls) == 10


@pytest.mark.asyncio
async def test_instagram_publisher_igaa_login_routes_to_graph_instagram_and_resolves_me(
    initialized_db, monkeypatch
):
    from urllib.parse import parse_qs

    monkeypatch.setenv("DEV_MOCK_MODE", "false")
    monkeypatch.setenv("INSTAGRAM_ENABLED", "true")
    monkeypatch.setenv("INSTAGRAM_IG_USER_ID", "")
    monkeypatch.setenv("INSTAGRAM_ACCESS_TOKEN", "Bearer IGAA1234567890ABCDEF")
    get_settings.cache_clear()
    settings = get_settings()
    assert settings.has_instagram_config is True

    calls: list[tuple[str, str, str, dict]] = []
    seq = {"n": 0}

    def _igaa_handler(request: httpx.Request) -> httpx.Response:
        host = request.url.host
        path = request.url.path
        if request.method == "GET" and path.endswith("/me"):
            params = dict(request.url.params)
            calls.append(("GET", host, path, params))
            return httpx.Response(200, json={"user_id": "279988776655", "username": "iota"})
        if request.method == "POST" and path.endswith("/media"):
            seq["n"] += 1
            form = {k: v[0] for k, v in parse_qs(request.content.decode("utf-8")).items()}
            calls.append(("POST", host, path, form))
            return httpx.Response(200, json={"id": f"ig_cont_{seq['n']}"})
        if request.method == "GET":
            params = dict(request.url.params)
            calls.append(("GET", host, path, params))
            return httpx.Response(200, json={"status_code": "FINISHED"})
        if request.method == "POST" and path.endswith("/media_publish"):
            form = {k: v[0] for k, v in parse_qs(request.content.decode("utf-8")).items()}
            calls.append(("POST", host, path, form))
            return httpx.Response(200, json={"id": "igaa_published_999"})
        return httpx.Response(404, json={"error": {"message": "Unknown route"}})

    factory = get_session_factory()
    async with factory() as session:
        repo = GenerationRepository(session)
        await repo.create_generation(
            generation_id="gen_igaa_story",
            original_input="Verified Story",
            content_type="story",
            image_count=1,
        )
        await repo.update_slide_image(
            "gen_igaa_story",
            1,
            status="completed",
            final_image_path="https://res.cloudinary.com/demo/image/upload/v1/story.png",
        )
        await repo.update_generation_status(
            "gen_igaa_story", status="completed", current_stage="Completed", progress=100
        )

        await repo.create_generation(
            generation_id="gen_igaa_car",
            original_input="Verified Carousel",
            content_type="carousel",
            image_count=2,
            ig_caption="Learn SQL today\n\n@iotaacademy.in",
        )
        for idx in (1, 2):
            await repo.update_slide_image(
                "gen_igaa_car",
                idx,
                status="completed",
                final_image_path=f"https://res.cloudinary.com/demo/image/upload/v1/s{idx}.png",
            )
        await repo.update_generation_status(
            "gen_igaa_car", status="completed", current_stage="Completed", progress=100
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(_igaa_handler)) as mock_http:
        pub = InstagramPublisherService(
            settings=settings, http_client=mock_http, poll_interval_seconds=0.01
        )
        assert pub._base_graph_url("IGAA1234567890ABCDEF") == "https://graph.instagram.com/v22.0"
        assert pub._base_graph_url("EAA1234567890ABCDEF") == "https://graph.facebook.com/v22.0"

        story_res = await pub.publish_generation("gen_igaa_story")
        assert story_res.ig_publish_status == "published"
        assert story_res.ig_media_id == "igaa_published_999"

        car_res = await pub.publish_generation("gen_igaa_car")
        assert car_res.ig_publish_status == "published"

    assert all(host == "graph.instagram.com" for _, host, _, _ in calls)
    assert any(path.endswith("/279988776655/media") for _, _, path, _ in calls)
    assert any(path.endswith("/279988776655/media_publish") for _, _, path, _ in calls)
    for _, _, _, payload in calls:
        assert payload.get("access_token") == "IGAA1234567890ABCDEF"


@pytest.mark.asyncio
async def test_telegram_bot_digest_selection_edit_loop_and_approval(
    initialized_db, monkeypatch
):
    monkeypatch.setenv("TELEGRAM_ENABLED", "true")
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "12345:test-token")
    monkeypatch.setenv("TELEGRAM_ALLOWED_CHAT_ID", "999888")
    get_settings.cache_clear()
    settings = get_settings()

    tg_calls: list[tuple[str, str]] = []

    def _tg_handler(request: httpx.Request) -> httpx.Response:
        method = request.url.path.rsplit("/", 1)[-1]
        tg_calls.append((method, request.url.path))
        if method == "sendMessage":
            return httpx.Response(200, json={"ok": True, "result": {"message_id": 501}})
        if method == "sendPhoto":
            return httpx.Response(200, json={"ok": True, "result": {"message_id": 502}})
        if method == "sendMediaGroup":
            return httpx.Response(200, json={"ok": True, "result": [{"message_id": 503}]})
        return httpx.Response(200, json={"ok": True, "result": True})

    now_utc = datetime.now(timezone.utc)
    factory = get_session_factory()
    async with factory() as session:
        repo = GenerationRepository(session)
        await repo.create_news_digest(
            digest_id="dig_tg_1",
            digest_date="2026-12-04",
            trigger_source="scheduler",
            telegram_chat_id="999888",
            items=[
                {
                    "id": "news_tg_1",
                    "rank": 1,
                    "category": "ai",
                    "title": "Google Cloud Releases Faster Gemini Batch API",
                    "source_name": "Google Cloud Blog",
                    "source_domain": "cloudblog.withgoogle.com",
                    "source_url": "https://cloudblog.withgoogle.com/ai/gemini-batch",
                    "canonical_url": "https://cloudblog.withgoogle.com/ai/gemini-batch",
                    "published_at": now_utc - timedelta(hours=2),
                    "summary": "Batch processing improvements for enterprise workloads.",
                    "verified_facts": ["Batch processing latency improvements announced."],
                    "why_relevant": "Key update for enterprise AI pipelines.",
                }
            ],
        )

    started_jobs: list[tuple[str, str, int]] = []
    edit_requests: list[tuple[str, int, str]] = []

    async def _fake_starter(
        *, news_item_id: str, news_snapshot, content_type: str, image_count: int, chat_id: str
    ) -> str:
        started_jobs.append((news_item_id, content_type, image_count))
        async with factory() as session:
            repo = GenerationRepository(session)
            await repo.create_generation(
                generation_id="gen_tg_story_1",
                original_input=news_snapshot.title,
                content_type=content_type,
                image_count=image_count,
                news_item_id=news_item_id,
                news_meta_json=news_snapshot.model_dump_json(),
                trigger_source="telegram",
                telegram_chat_id=chat_id,
                approval_status="pending_review",
                ig_caption="Batch API update caption #AI",
            )
            await repo.update_slide_image(
                "gen_tg_story_1",
                1,
                status="completed",
                final_image_path="memory://gen_tg_story_1/slide_1.png",
            )
            await repo.update_generation_status(
                "gen_tg_story_1", status="completed", current_stage="Completed", progress=100
            )
        from app.services.storage_service import _MEMORY_STORE

        _MEMORY_STORE["memory://gen_tg_story_1/slide_1.png"] = b"fake-png-bytes"
        return "gen_tg_story_1"

    async def _fake_regen(*, generation_id: str, slide_number: int, correction_instructions: str):
        edit_requests.append((generation_id, slide_number, correction_instructions))

    async with httpx.AsyncClient(transport=httpx.MockTransport(_tg_handler)) as mock_tg:
        bot = TelegramBotService(
            settings=settings,
            http_client=mock_tg,
            generation_starter=_fake_starter,
            slide_regenerator=_fake_regen,
        )
        msg_id = await bot.send_digest_to_telegram("dig_tg_1")
        assert msg_id == 501
        async with factory() as session:
            dig = await GenerationRepository(session).get_news_digest("dig_tg_1")
            _, digest_kb = TelegramBotService.build_digest_message_and_keyboard(dig)
            assert "#1 Story (9:16)" in json.dumps(digest_kb)
            assert "#1 Carousel (4:5)" not in json.dumps(digest_kb)

        # Unauthorized chat is ignored
        await bot.process_update(
            {
                "update_id": 1,
                "message": {"chat": {"id": 111111}, "text": "/news"},
            }
        )
        assert not started_jobs

        # Legacy #1 Carousel pick on news digest is rejected (Story-only digest)
        await bot.process_update(
            {
                "update_id": 3,
                "callback_query": {
                    "id": "cb_car_rej",
                    "data": "pick:dig_tg_1:1:carousel",
                    "message": {"message_id": 501, "chat": {"id": 999888}},
                },
            }
        )
        assert not started_jobs

        # Step 3: User clicks #1 Story
        await bot.process_update(
            {
                "update_id": 2,
                "callback_query": {
                    "id": "cb1",
                    "data": "pick:dig_tg_1:1:story",
                    "message": {"message_id": 501, "chat": {"id": 999888}},
                },
            }
        )
        assert started_jobs == [("news_tg_1", "story", 1)]

        # Step 5: Send preview to Telegram
        await bot.send_generation_review("gen_tg_story_1")
        assert any(m == "sendPhoto" for m, _ in tg_calls)

        # Step 6: User requests image edit -> replies with instructions
        await bot.process_update(
            {
                "update_id": 4,
                "callback_query": {
                    "id": "cb3",
                    "data": "edimg:gen_tg_story_1",
                    "message": {"message_id": 502, "chat": {"id": 999888}},
                },
            }
        )
        await bot.process_update(
            {
                "update_id": 5,
                "message": {
                    "chat": {"id": 999888},
                    "text": "Make the headline darker and bolder",
                },
            }
        )
        assert edit_requests == [
            ("gen_tg_story_1", 1, "Make the headline darker and bolder")
        ]

        # Step 7: Approve & simulate publish in DEV_MOCK_MODE
        await bot.process_update(
            {
                "update_id": 6,
                "callback_query": {
                    "id": "cb4",
                    "data": "appr:gen_tg_story_1",
                    "message": {"message_id": 502, "chat": {"id": 999888}},
                },
            }
        )

    async with factory() as session:
        repo = GenerationRepository(session)
        rec = await repo.get_generation("gen_tg_story_1")
        assert rec is not None
        assert rec.ig_publish_status == "published"
        assert rec.approval_status == "approved"


@pytest.mark.asyncio
async def test_daily_scheduler_runs_once_per_ist_day(initialized_db, monkeypatch):
    monkeypatch.setenv("DAILY_NEWS_SCHEDULER_ENABLED", "true")
    monkeypatch.setenv("DAILY_NEWS_TIME_IST", "09:00")
    get_settings.cache_clear()
    settings = get_settings()

    feed = FeedSource(
        name="Scheduler Test Feed",
        url="https://trusted.example.com/rss.xml",
        domain="trusted.example.com",
        default_category="ai",
    )
    news_svc = NewsResearchService(settings=settings, feeds=(feed,))

    async def _fake_fetch(**_kwargs):
        rss = _sample_rss_xml(datetime.now(timezone.utc))
        return news_svc.parse_feed_content(
            feed_source=feed,
            raw_xml=rss,
            now_utc=datetime.now(timezone.utc),
            freshness_hours=48,
            excluded_canonical_urls=set(),
        )

    monkeypatch.setattr(news_svc, "fetch_verified_candidates", _fake_fetch)

    sent_digests: list[str] = []

    class _FakeTG:
        def configure(self, _s):
            pass

        async def send_digest_to_telegram(self, digest_id: str) -> int:
            sent_digests.append(digest_id)
            factory = get_session_factory()
            async with factory() as session:
                repo = GenerationRepository(session)
                await repo.update_digest_telegram_info(
                    digest_id, status="sent", telegram_chat_id="999888", telegram_message_id=10
                )
            return 10

    monkeypatch.setenv("TELEGRAM_ENABLED", "true")
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "123:abc")
    monkeypatch.setenv("TELEGRAM_ALLOWED_CHAT_ID", "999888")
    get_settings.cache_clear()
    settings = get_settings()

    scheduler = DailyNewsScheduler(
        settings=settings,
        news_service=news_svc,
        telegram_service=_FakeTG(),  # type: ignore[arg-type]
    )

    before_time = datetime(2026, 12, 4, 8, 45, tzinfo=IST_TZ)
    assert await scheduler.check_and_run_due_digest(now_ist=before_time) is None

    due_time = datetime(2026, 12, 4, 9, 5, tzinfo=IST_TZ)
    first_digest = await scheduler.check_and_run_due_digest(now_ist=due_time)
    assert first_digest is not None
    assert sent_digests == [first_digest]

    # Running again later the same IST day is idempotent
    later_time = datetime(2026, 12, 4, 9, 30, tzinfo=IST_TZ)
    assert await scheduler.check_and_run_due_digest(now_ist=later_time) is None


def test_automation_api_endpoints_end_to_end(initialized_db, monkeypatch):
    rss_xml = _sample_rss_xml(datetime.now(timezone.utc))

    async def _mock_fetch(self, *, excluded_canonical_urls=None, **_kwargs):
        feed = FeedSource(
            name="Mock Trusted Feed",
            url="https://openai.com/news/rss.xml",
            domain="openai.com",
            default_category="ai",
        )
        cands = self.parse_feed_content(
            feed_source=feed,
            raw_xml=rss_xml,
            now_utc=datetime.now(timezone.utc),
            freshness_hours=48,
            excluded_canonical_urls=excluded_canonical_urls or set(),
        )
        return self.deduplicate_and_sort_candidates(cands)

    monkeypatch.setattr(NewsResearchService, "fetch_verified_candidates", _mock_fetch)

    from app.api.auth import require_admin_auth

    app = create_app()
    app.dependency_overrides[require_admin_auth] = lambda: "test-admin"
    with TestClient(app) as client:
        health = client.get("/api/health")
        assert health.status_code == 200
        h_json = health.json()
        assert "telegram_configured" in h_json
        assert "instagram_configured" in h_json

        trig = client.post("/api/automation/news-digest?send_to_telegram=false")
        assert trig.status_code == 200
        trig_json = trig.json()
        assert trig_json["items_count"] == 2
        digest_id = trig_json["digest_id"]

        listed = client.get("/api/automation/digests")
        assert listed.status_code == 200
        assert listed.json()["total"] == 1

        gen = client.post(
            f"/api/automation/digests/{digest_id}/items/1/generate?content_type=story"
        )
        assert gen.status_code == 202
        gen_id = gen.json()["generation_id"]

        # Wait briefly for in-process mock generation
        import time

        for _ in range(40):
            st = client.get(f"/api/generations/{gen_id}").json()
            if st["status"] in ("completed", "partially_completed", "failed"):
                break
            time.sleep(0.1)

        res = client.get(f"/api/generations/{gen_id}/results")
        assert res.status_code == 200
        res_json = res.json()
        assert res_json["status"] == "completed"
        assert res_json["news_source"]["source_url"] == "https://openai.com/news/open-reasoning?utm_source=rss&utm_medium=feed"
        assert res_json["ig_caption"]

        pub = client.post(f"/api/generations/{gen_id}/publish-instagram")
        assert pub.status_code == 200
        assert pub.json()["ig_publish_status"] == "published"


def test_story_brand_logo_overlay_and_clean_news_prompts(isolated_env):
    import io
    from PIL import Image
    from app.prompts.visual_planner import build_unified_planning_prompt
    from app.schemas.news import NewsSourceSnapshot
    from app.services.compositor_service import CompositorService

    settings = get_settings()
    logo_path = settings.resolve_story_brand_logo_path()
    assert logo_path is not None and logo_path.is_file()

    # Plain solid canvas to distinguish logo pixels cleanly
    canvas = Image.new("RGB", (1080, 1920), color=(245, 240, 235))
    buf = io.BytesIO()
    canvas.save(buf, format="PNG")
    raw_bytes = buf.getvalue()

    compositor = CompositorService(settings=settings)

    # Story receives the IOTA ACADEMY logo near the bottom center
    story_out = compositor.finalize_slide_bytes(
        raw_bytes=raw_bytes,
        slide_number=1,
        target_width=1080,
        target_height=1920,
        content_type="story",
    )
    with Image.open(io.BytesIO(story_out)) as stamped:
        assert stamped.size == (1080, 1920)
        # Bottom-center logo area (~y=1725) must be altered from uniform cream background
        sample_px = stamped.getpixel((540, 1720))
        assert sample_px != (245, 240, 235)

    # Carousel remains completely untouched (no logo added)
    carousel_out = compositor.finalize_slide_bytes(
        raw_bytes=raw_bytes,
        slide_number=1,
        target_width=1080,
        target_height=1350,
        content_type="carousel",
    )
    with Image.open(io.BytesIO(carousel_out)) as car_img:
        assert car_img.size == (1080, 1350)
        assert car_img.getpixel((540, 1200)) == (245, 240, 235)

    # News Story prompt forbids Source:/TECH NEWS text and reserves bottom logo space
    snap = NewsSourceSnapshot(
        title="OpenAI Releases Developer Tooling",
        source_name="OpenAI News",
        source_url="https://openai.com/news/dev-tooling",
        published_at="2026-12-04T06:00:00+00:00",
        verified_facts=["OpenAI launched updated developer tooling."],
    )
    story_prompt = build_unified_planning_prompt(
        original_input="Headline: OpenAI Releases Developer Tooling",
        content_type="story",
        requested_image_count=1,
        aspect_ratio="9:16",
        width=1080,
        height=1920,
        reference_files=[],
        news_meta=snap,
    )
    assert '`"Source:"`' in story_prompt
    assert '`"TECH NEWS"`' in story_prompt
    assert "top_visual_prompt" in story_prompt


@pytest.mark.asyncio
async def test_wp_json_google_news_and_non_repeating_rotation(
    initialized_db, monkeypatch
):
    now_utc = datetime.now(timezone.utc)
    recent_iso = (now_utc - timedelta(hours=2)).strftime("%Y-%m-%dT%H:%M:%S")
    recent_iso2 = (now_utc - timedelta(hours=4)).strftime("%Y-%m-%dT%H:%M:%S")
    recent_iso3 = (now_utc - timedelta(hours=6)).strftime("%Y-%m-%dT%H:%M:%S")

    wp_payload = json.dumps(
        [
            {
                "link": "https://techcrunch.com/2026/12/04/ai-chip-launch/",
                "date_gmt": recent_iso,
                "title": {"rendered": "NVIDIA Unveils Next-Gen Inference Cluster"},
                "excerpt": {"rendered": "<p>New AI cluster cuts latency for enterprise inference.</p>"},
                "jetpack_featured_media_url": "https://techcrunch.com/img/nvidia-hero.jpg",
            },
            {
                "link": "https://techcrunch.com/2026/12/04/cloud-db-engine/",
                "date_gmt": recent_iso2,
                "title": {"rendered": "Snowflake Adds Vector Search Inside SQL Pipelines"},
                "excerpt": {"rendered": "<p>Enterprise analytics teams can run semantic SQL joins.</p>"},
                "_embedded": {
                    "wp:featuredmedia": [{"source_url": "https://techcrunch.com/img/snowflake.jpg"}]
                },
            },
            {
                "link": "https://techcrunch.com/2026/12/04/open-weights-agent/",
                "date_gmt": recent_iso3,
                "title": {"rendered": "Mistral Releases Open-Weight Coding Model"},
                "excerpt": {"rendered": "<p>Designed for local IDE and enterprise code review.</p>"},
            },
        ]
    )

    google_news_rss = f"""<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0"><channel><title>Technology - Google News</title>
  <item>
    <title>GitHub Expands Automated Security Patching for Python</title>
    <link>https://news.google.com/rss/articles/CBMiTest001</link>
    <pubDate>{(now_utc - timedelta(hours=1)).strftime("%a, %d %b %Y %H:%M:%S +0000")}</pubDate>
    <source url="https://github.blog">GitHub Blog</source>
    <description>Developers gain automated dependency vulnerability fixes.</description>
  </item>
</channel></rss>"""

    monkeypatch.setenv("NEWS_DIGEST_COUNT", "2")
    get_settings.cache_clear()
    settings = get_settings()

    wp_feed = FeedSource(
        name="TechCrunch",
        url="https://techcrunch.com/wp-json/wp/v2/posts",
        domain="techcrunch.com",
        default_category="tech",
        kind="wp_json",
    )
    gn_feed = FeedSource(
        name="Google News Tech",
        url="https://news.google.com/rss/topics/tech",
        domain="news.google.com",
        default_category="tech",
        kind="rss",
    )
    service = NewsResearchService(settings=settings, feeds=(wp_feed, gn_feed))

    wp_cands = service.parse_wp_json_content(
        feed_source=wp_feed,
        raw_json=wp_payload,
        now_utc=now_utc,
        freshness_hours=48,
        excluded_canonical_urls=set(),
    )
    assert len(wp_cands) == 3
    assert wp_cands[0].image_url == "https://techcrunch.com/img/nvidia-hero.jpg"
    assert wp_cands[1].image_url == "https://techcrunch.com/img/snowflake.jpg"

    gn_cands = service.parse_feed_content(
        feed_source=gn_feed,
        raw_xml=google_news_rss,
        now_utc=now_utc,
        freshness_hours=48,
        excluded_canonical_urls=set(),
    )
    assert len(gn_cands) == 1
    assert "GitHub Blog" in gn_cands[0].source_name

    all_cands = wp_cands + gn_cands

    async def _fake_fetch(*, excluded_canonical_urls=None, excluded_titles=(), **_kwargs):
        excl = excluded_canonical_urls or set()
        filtered = [c for c in all_cands if c.canonical_url not in excl]
        return service.deduplicate_and_sort_candidates(
            filtered, excluded_titles=excluded_titles
        )

    monkeypatch.setattr(service, "fetch_verified_candidates", _fake_fetch)

    factory = get_session_factory()
    async with factory() as session:
        repo = GenerationRepository(session)
        d1 = await service.create_daily_digest(repo, trigger_source="telegram_cmd")
        d1_urls = {i.canonical_url for i in d1.items}
        assert len(d1_urls) == 2

        # Second call MUST NOT repeat stories already shown in d1!
        d2 = await service.create_daily_digest(repo, trigger_source="telegram_refresh")
        d2_urls = {i.canonical_url for i in d2.items}
        assert len(d2_urls) == 2
        assert d1_urls.isdisjoint(d2_urls)


@pytest.mark.asyncio
async def test_article_html_enrichment_and_seamless_story_editorial_templates(
    isolated_env, monkeypatch
):
    import io
    from PIL import Image
    from app.image_processing.story_editorial_renderer import (
        StoryEditorialRenderer,
        _find_browser_executable,
    )
    from app.schemas.content_plan import StoryEditorialSpec

    html_sample = """<html><head>
    <meta property="og:image" content="https://cdn.example.com/official-hero.jpg" />
    </head><body>
    <p>Cookie preferences notice</p>
    <p>Jio Platforms and Accenture formed a $480 million joint venture to build enterprise AI tools across the US and Europe starting mid-2027.</p>
    </body></html>"""

    og_url = NewsResearchService._extract_meta_image_from_html(
        html_sample, "https://example.com/article"
    )
    assert og_url == "https://cdn.example.com/official-hero.jpg"
    lead = NewsResearchService._extract_lead_paragraphs_from_html(html_sample)
    assert "$480 million joint venture" in lead

    hero_img = Image.new("RGB", (800, 600), color=(35, 95, 165))
    hbuf = io.BytesIO()
    hero_img.save(hbuf, format="PNG")
    hero_bytes = hbuf.getvalue()

    settings = get_settings()
    renderer = StoryEditorialRenderer(settings=settings)

    for style, expected_bg in (
        ("dark_hero_fade", (5, 14, 38)),
        ("light_editorial_split", (247, 243, 238)),
        ("dark_centered_visual", (5, 14, 38)),
    ):
        spec = StoryEditorialSpec(
            template_style=style,  # type: ignore[arg-type]
            headline="Jio Enters US AI Market",
            headline_highlights=["US AI Market"],
            callout_pill="$480M Venture with Accenture",
            body_paragraphs=[
                "Jio Platforms and Accenture launched a $480 million venture to automate enterprise operations by mid-2027."
            ],
            body_highlights=["$480 million", "mid-2027"],
            top_visual_prompt="Clean editorial scene",
        )
        png_bytes = await renderer.render_story_card(
            spec=spec,
            hero_image_bytes=hero_bytes,
            target_width=1080,
            target_height=1920,
        )
        with Image.open(io.BytesIO(png_bytes)) as rendered:
            assert rendered.size == (1080, 1920)
            # Seamless background on left/right of bottom logo — NO separate black strip!
            assert rendered.getpixel((60, 1730)) == expected_bg
            assert rendered.getpixel((1020, 1730)) == expected_bg
            # Bottom center has exact stamped logo (not empty canvas)
            assert rendered.getpixel((540, 1730)) != expected_bg

    # If Chrome/Edge is available on this Windows machine, verify Playwright HTML render too
    if _find_browser_executable():
        monkeypatch.setenv("STORY_RENDERER_ENGINE", "playwright")
        get_settings.cache_clear()
        pw_renderer = StoryEditorialRenderer(settings=get_settings())
        spec = StoryEditorialSpec(
            template_style="dark_hero_fade",
            headline="An AI hacker targeted Perplexity",
            headline_highlights=["targeted Perplexity"],
            callout_pill=None,
            body_paragraphs=[
                "Perplexity blocked an autonomous attack targeting cloud credentials."
            ],
            body_highlights=["autonomous attack"],
            top_visual_prompt="Server room photo",
        )
        pw_png = await pw_renderer.render_story_card(
            spec=spec, hero_image_bytes=hero_bytes, target_width=1080, target_height=1920
        )
        with Image.open(io.BytesIO(pw_png)) as pw_img:
            assert pw_img.size == (1080, 1920)
            assert pw_img.getpixel((60, 1730)) == (5, 14, 38)
            assert pw_img.getpixel((540, 1730)) != (5, 14, 38)


@pytest.mark.asyncio
async def test_dynamic_story_archetypes_tone_detection_and_smart_edit_routing(
    initialized_db, monkeypatch
):
    import io
    from PIL import Image
    from app.image_processing.story_editorial_renderer import (
        StoryEditorialRenderer,
        _find_browser_executable,
        detect_hero_image_tone,
    )
    from app.schemas.content_plan import ContentPlan, SlidePlan, StoryEditorialSpec
    from app.schemas.design_system import ColorPalette, DesignSystem
    from app.schemas.visual_plan import SlideVisualPlan
    from app.services.image_generation_service import ImageGenerationService
    from app.services.storage_service import _MEMORY_STORE
    from app.workers.generation_worker import run_single_slide_regeneration

    # 1. Brightness tone detector catches bright/white-background photos
    white_buf = io.BytesIO()
    Image.new("RGB", (600, 400), (248, 248, 248)).save(white_buf, format="PNG")
    assert detect_hero_image_tone(white_buf.getvalue()) == "light"

    dark_buf = io.BytesIO()
    Image.new("RGB", (600, 400), (14, 22, 42)).save(dark_buf, format="PNG")
    assert detect_hero_image_tone(dark_buf.getvalue()) == "dark"

    # 2. All 5 archetypes + 4 font pairs render cleanly at 1080x1920
    if _find_browser_executable():
        monkeypatch.setenv("STORY_RENDERER_ENGINE", "playwright")
        monkeypatch.setenv("STORY_RENDERER_DPI_SCALE", "2")
        get_settings.cache_clear()
        renderer = StoryEditorialRenderer(settings=get_settings())
        cases = [
            ("top_fade_editorial", "modern_sans", "#050E26", "#FFFFFF", "#E8EEF8", "#00E5FF"),
            ("split_editorial", "editorial_serif", "#F7F3EE", "#081229", "#18181B", "#08405D"),
            ("inset_framed_card", "condensed_tech", "#0B1320", "#FFFFFF", "#E2E8F0", "#38BDF8"),
            ("centered_showcase", "punchy_geometric", "#071E22", "#FFFFFF", "#E6F4F1", "#34D399"),
            ("full_bleed_overlay", "condensed_tech", "#090D16", "#FFFFFF", "#F1F5F9", "#F59E0B"),
        ]
        for arch, fpair, bg, tc, bc, ac in cases:
            spec = StoryEditorialSpec(
                layout_archetype=arch,  # type: ignore[arg-type]
                font_pair=fpair,  # type: ignore[arg-type]
                bg_color=bg,
                text_color=tc,
                body_color=bc,
                accent_color=ac,
                headline="Dynamic Layout Verification Headline",
                headline_highlights=["Verification"],
                body_paragraphs=["Crisp dynamic typography and balanced bottom branding."],
                body_highlights=["balanced bottom"],
                top_visual_prompt="Clean tech office scene",
            )
            out_png = await renderer.render_story_card(
                spec=spec, hero_image_bytes=dark_buf.getvalue()
            )
            with Image.open(io.BytesIO(out_png)) as im:
                assert im.size == (1080, 1920)

    # 3. Smart [Edit Image] router distinguishes spacing/text edits vs visual edits
    monkeypatch.setenv("STORY_RENDERER_ENGINE", "pillow")
    get_settings.cache_clear()
    settings = get_settings()

    factory = get_session_factory()
    cp = ContentPlan(
        title="Smart Edit Test",
        content_type="story",
        language="English",
        topic="AI",
        audience="Developers",
        tone="Editorial",
        objective="Inform",
        total_slides=1,
        content_summary="Test summary",
        story_editorial=StoryEditorialSpec(
            layout_archetype="top_fade_editorial",
            font_pair="modern_sans",
            headline="Original Small Headline",
            headline_highlights=["Headline"],
            body_paragraphs=["Original body text paragraph."],
            body_highlights=[],
            top_visual_prompt="Clean photo",
        ),
        slides=[
            SlidePlan(
                slide_number=1,
                slide_role="Frame",
                headline="Original Small Headline",
                supporting_text="Original body text paragraph.",
                key_message="Original",
            )
        ],
    )
    ds = DesignSystem(
        design_theme="Dark Tech",
        design_description="Minimalist",
        color_palette=ColorPalette(
            primary="#050E26",
            secondary="#0B1320",
            accent="#00E5FF",
            background="#050E26",
            surface="#050E26",
            text_primary="#FFFFFF",
            text_secondary="#E8EEF8",
        ),
        background_style="Solid navy",
        typography_style="Bold sans",
        visual_art_style="Photography",
        lighting_style="Clean",
        composition_rules="Balanced",
        spacing_rules="Balanced",
        branding_rules="Bottom logo",
        visual_consistency_rules="Cohesive",
        text_rendering_rules="Crisp",
        negative_visual_rules="No clutter",
    )
    vp = SlideVisualPlan(
        slide_number=1,
        visual_concept="Test",
        subject="Tech",
        environment="Studio",
        composition="Editorial",
        camera_view="Medium",
        lighting="Clean",
        background="Dark",
        color_palette="Navy cyan",
        typography_direction="No baked text",
        image_prompt="Clean photo",
        negative_prompt="blurry",
        layout_type="editorial",
        aspect_ratio="4:3",
    )

    _MEMORY_STORE["memory://gen_smart_edit/hero_1.png"] = dark_buf.getvalue()
    async with factory() as session:
        repo = GenerationRepository(session)
        await repo.create_generation(
            generation_id="gen_smart_edit",
            original_input="AI story",
            content_type="story",
            image_count=1,
        )
        await repo.save_generation_plans(
            "gen_smart_edit",
            content_plan=cp.model_dump(),
            design_system=ds.model_dump(),
            visual_plans=[vp.model_dump()],
        )
        await repo.update_slide_image(
            "gen_smart_edit",
            1,
            status="completed",
            original_generated_path="memory://gen_smart_edit/hero_1.png",
            final_image_path="memory://gen_smart_edit/slide_1.png",
        )
        await repo.update_generation_status(
            "gen_smart_edit", status="completed", current_stage="Completed", progress=100
        )

    img_gen_calls = {"count": 0}
    orig_generate = ImageGenerationService.generate

    async def _counting_generate(self, payload):
        img_gen_calls["count"] += 1
        return await orig_generate(self, payload)

    monkeypatch.setattr(ImageGenerationService, "generate", _counting_generate)

    # A) Layout/spacing/font-size edit does NOT invoke AI image generation
    await run_single_slide_regeneration(
        generation_id="gen_smart_edit",
        slide_number=1,
        correction_instructions="space kam kro, text bada kro",
        edit_current_image=True,
        settings=settings,
    )
    assert img_gen_calls["count"] == 0

    async with factory() as session:
        repo = GenerationRepository(session)
        rec = await repo.get_generation("gen_smart_edit")
        assert rec is not None and rec.plans_json
        updated_se = json.loads(rec.plans_json)["content_plan"]["story_editorial"]
        assert updated_se["headline_size_px"] == 96
        assert updated_se["logo_gap_px"] == 36

    # B) Visual/photo edit triggers ImageGenerationService AND re-renders Story card
    await run_single_slide_regeneration(
        generation_id="gen_smart_edit",
        slide_number=1,
        correction_instructions="change top photo to a dark server room",
        edit_current_image=True,
        settings=settings,
    )
    assert img_gen_calls["count"] == 1


@pytest.mark.asyncio
async def test_story_overflow_never_clips_logo_and_telegram_published_lock(
    initialized_db, monkeypatch
):
    import io
    from PIL import Image
    from app.image_processing.story_editorial_renderer import (
        StoryEditorialRenderer,
        _find_browser_executable,
    )
    from app.schemas.content_plan import StoryEditorialSpec

    # 1. Verify Playwright auto-fit script protects bottom logo even under extreme oversized text
    from app.image_processing.story_editorial_renderer import (
        build_story_editorial_html,
        resolve_story_spec,
    )

    dark_muted = StoryEditorialSpec(
        layout_archetype="top_fade_editorial",
        bg_color="#050E26",
        text_color="#FFFFFF",
        body_color="#94A3B8",
        headline="Sample Headline",
        body_paragraphs=["Sample body copy."],
        top_visual_prompt="Clean dark server room",
    )
    assert resolve_story_spec(dark_muted).body_color == "#FFFFFF"

    if _find_browser_executable():
        monkeypatch.setenv("STORY_RENDERER_ENGINE", "playwright")
        get_settings.cache_clear()
        renderer = StoryEditorialRenderer(settings=get_settings())
        hero_buf = io.BytesIO()
        Image.new("RGB", (800, 600), (20, 40, 80)).save(hero_buf, format="PNG")
        html_preview = build_story_editorial_html(
            spec=dark_muted, hero_image_bytes=hero_buf.getvalue(), logo_path=None
        )
        assert '<div class="divider">' not in html_preview
        extreme_spec = StoryEditorialSpec(
            layout_archetype="top_fade_editorial",
            font_pair="modern_sans",
            hero_height_pct=52,
            headline_size_px=120,
            body_size_px=58,
            content_gap_px=48,
            logo_gap_px=140,
            headline="Ultra Massive Multi-Line Enterprise Cloud Security Architecture Update Announcement",
            headline_highlights=["Enterprise Cloud"],
            callout_pill="$999M Mega Enterprise Deal",
            body_paragraphs=[
                "A very long verified summary testing extreme vertical space constraints to ensure the bottom brand logo never gets clipped outside the 1920px canvas.",
                "Second long paragraph reinforcing verified enterprise facts and scale.",
            ],
            body_highlights=["1920px"],
            top_visual_prompt="Dark datacenter",
        )
        out_png = await renderer.render_story_card(
            spec=extreme_spec, hero_image_bytes=hero_buf.getvalue()
        )
        with Image.open(io.BytesIO(out_png)) as im:
            assert im.size == (1080, 1920)
            # Bottom center retains logo pixels rather than plain navy background
            has_logo_pixels = any(
                im.getpixel((540, y)) != (5, 14, 38) for y in range(1650, 1875, 15)
            )
            assert has_logo_pixels

    # 2. Verify Telegram published lock blocks swsty / edimg & Carousel retry keyboard preserves Carousel
    monkeypatch.setenv("TELEGRAM_ENABLED", "true")
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "123:test")
    monkeypatch.setenv("TELEGRAM_ALLOWED_CHAT_ID", "777")
    get_settings.cache_clear()
    settings = get_settings()

    sent_payloads: list[dict] = []

    def _tg_handler(request: httpx.Request) -> httpx.Response:
        method = request.url.path.rsplit("/", 1)[-1]
        body = json.loads(request.content.decode("utf-8")) if request.content else {}
        sent_payloads.append({"method": method, "body": body})
        return httpx.Response(200, json={"ok": True, "result": {"message_id": 10}})

    factory = get_session_factory()
    async with factory() as session:
        repo = GenerationRepository(session)
        await repo.create_generation(
            generation_id="gen_pub_locked",
            original_input="Published story",
            content_type="story",
            image_count=1,
        )
        await repo.update_generation_automation(
            "gen_pub_locked", ig_publish_status="published", approval_status="approved"
        )

        await repo.create_generation(
            generation_id="gen_car_retry",
            original_input="Carousel retry",
            content_type="carousel",
            image_count=3,
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(_tg_handler)) as mock_tg:
        bot = TelegramBotService(settings=settings, http_client=mock_tg)
        await bot.process_update(
            {
                "update_id": 10,
                "callback_query": {
                    "id": "cb_lock",
                    "data": "edimg:gen_pub_locked",
                    "message": {"message_id": 1, "chat": {"id": 777}},
                },
            }
        )
        ack = next(p for p in sent_payloads if p["method"] == "answerCallbackQuery")
        assert "Already published" in ack["body"]["text"]

        # Trigger failing IG publish on Carousel (wrong IG creds when not in mock) -> retry keyboard stays Carousel
        monkeypatch.setenv("DEV_MOCK_MODE", "false")
        monkeypatch.setenv("INSTAGRAM_ENABLED", "false")
        get_settings.cache_clear()
        bot.configure(get_settings())

        sent_payloads.clear()
        await bot.process_update(
            {
                "update_id": 11,
                "callback_query": {
                    "id": "cb_car_fail",
                    "data": "appr:gen_car_retry",
                    "message": {"message_id": 2, "chat": {"id": 777}},
                },
            }
        )
        retry_msg = next(p for p in sent_payloads if p["method"] == "sendMessage")
        kb_text = json.dumps(retry_msg["body"].get("reply_markup", {}))
        assert "Approve & Post Carousel" in kb_text


@pytest.mark.asyncio
async def test_news_grounded_new_ai_visual_and_smart_edit(initialized_db, monkeypatch):
    import io
    from PIL import Image

    from app.schemas.content_plan import ContentPlan, SlidePlan, StoryEditorialSpec
    from app.schemas.design_system import ColorPalette, DesignSystem
    from app.schemas.visual_plan import SlideVisualPlan
    from app.services.image_generation_service import ImageGenerationService
    from app.services.storage_service import StorageService
    from app.workers.generation_worker import run_single_slide_regeneration

    monkeypatch.setenv("DEV_MOCK_MODE", "true")
    monkeypatch.setenv("TELEGRAM_ENABLED", "false")
    monkeypatch.setenv("ENABLE_AI_QUALITY_REVIEW", "false")
    monkeypatch.setenv("STORY_RENDERER_ENGINE", "pillow")
    get_settings.cache_clear()
    settings = get_settings()

    storage = StorageService(settings)
    buf = io.BytesIO()
    Image.new("RGB", (800, 600), (15, 25, 45)).save(buf, format="PNG")
    hero_uri = await storage.upload_image_bytes(
        generation_id="gen_swai_test",
        public_name="hero_1",
        image_bytes=buf.getvalue(),
    )

    spec = StoryEditorialSpec(
        layout_archetype="top_fade_editorial",
        font_pair="modern_sans",
        headline="OpenAI Launches Voice API",
        body_paragraphs=["Developers can stream low-latency voice responses in apps."],
        top_visual_prompt="Initial generic studio microphone",
    )
    cp = ContentPlan(
        title="OpenAI Launches GPT-5 Voice API",
        content_type="story",
        topic="OpenAI Voice API",
        audience="Developers",
        tone="Editorial",
        objective="Inform",
        total_slides=1,
        content_summary="OpenAI launched low-latency voice streaming.",
        story_editorial=spec,
        slides=[
            SlidePlan(
                slide_number=1,
                slide_role="Frame",
                headline="OpenAI Launches Voice API",
                supporting_text="Stream voice.",
                key_message="OpenAI Voice API",
                visual_direction="Editorial",
            )
        ],
    )
    ds = DesignSystem(
        design_theme="Dark Editorial",
        design_description="Deep navy",
        color_palette=ColorPalette(
            primary="#050E26",
            secondary="#0B1320",
            accent="#00E5FF",
            background="#050E26",
            surface="#050E26",
            text_primary="#FFFFFF",
            text_secondary="#E2E8F0",
        ),
        background_style="Dark navy",
        typography_style="Sans",
        visual_art_style="Editorial photography",
        lighting_style="Dramatic",
        composition_rules="Top photo",
        spacing_rules="Balanced",
        branding_rules="Logo",
        visual_consistency_rules="Uniform",
        text_rendering_rules="Crisp",
        negative_visual_rules="No unrequested text or logos",
    )
    vp = SlideVisualPlan(
        slide_number=1,
        visual_concept="Voice API",
        subject="Voice",
        environment="Studio",
        composition="4:3",
        camera_view="Close",
        lighting="Soft",
        background="Navy",
        color_palette="#050E26",
        typography_direction="No text",
        text_safe_area="bottom",
        image_prompt=spec.top_visual_prompt,
        negative_prompt="watermark",
        layout_type="editorial",
        aspect_ratio="4:3",
        render_text_in_image=False,
    )

    factory = get_session_factory()
    news_meta = {
        "news_item_id": "news_1",
        "rank": 1,
        "category": "ai",
        "title": "OpenAI Launches GPT-5 Developer Voice API",
        "source_name": "OpenAI News",
        "source_url": "https://openai.com/news/voice-api",
        "published_at": "2026-12-04T06:00:00+00:00",
        "verified_facts": ["Real-time low-latency audio streaming for software engineers."],
        "why_relevant": "Major AI dev update.",
        "article_excerpt": "Engineers can build voice assistants directly with WebRTC.",
    }
    async with factory() as session:
        repo = GenerationRepository(session)
        await repo.create_generation(
            generation_id="gen_swai_test",
            original_input="OpenAI Voice API",
            content_type="story",
            image_count=1,
            news_meta_json=json.dumps(news_meta),
        )
        await repo.save_generation_plans(
            "gen_swai_test",
            content_plan=cp.model_dump(),
            design_system=ds.model_dump(),
            visual_plans=[vp.model_dump()],
        )
        await repo.update_slide_image(
            "gen_swai_test",
            1,
            status="completed",
            original_generated_path=hero_uri,
            final_image_path=hero_uri,
        )

    captured_prompts: list[str] = []
    orig_generate = ImageGenerationService.generate

    async def _spy_generate(self, payload, **kwargs):
        captured_prompts.append(payload.prompt)
        return await orig_generate(self, payload, **kwargs)

    monkeypatch.setattr(ImageGenerationService, "generate", _spy_generate)

    # 1) New AI Visual path (edit_current_image=False, correction_instructions=None)
    await run_single_slide_regeneration(
        generation_id="gen_swai_test",
        slide_number=1,
        correction_instructions=None,
        edit_current_image=False,
        settings=settings,
    )
    assert len(captured_prompts) == 1
    assert "concrete" not in captured_prompts[0].lower()
    assert "OpenAI Launches GPT-5 Developer Voice API" in captured_prompts[0]

    # Verify DB plan persisted updated top_visual_prompt
    async with factory() as session:
        rec = await GenerationRepository(session).get_generation("gen_swai_test")
        saved_plans = json.loads(rec.plans_json)
        assert (
            saved_plans["content_plan"]["story_editorial"]["top_visual_prompt"]
            == captured_prompts[0]
        )

    # 2) Edit Image asking for a news-matching visual replacement
    await run_single_slide_regeneration(
        generation_id="gen_swai_test",
        slide_number=1,
        correction_instructions="image change kro, news ke hisab se image banao",
        edit_current_image=True,
        settings=settings,
    )
    assert len(captured_prompts) == 2
    assert "OpenAI Launches GPT-5 Developer Voice API" in captured_prompts[1]

    # 3) Layout/text Edit Image preserves hero visual and clears any legacy template_style
    async with factory() as session:
        rec = await GenerationRepository(session).get_generation("gen_swai_test")
        plans = json.loads(rec.plans_json)
        plans["content_plan"]["story_editorial"]["template_style"] = "dark_centered_visual"
        await GenerationRepository(session).save_generation_plans(
            "gen_swai_test",
            content_plan=plans["content_plan"],
            design_system=plans["design_system"],
            visual_plans=plans["visual_plans"],
        )

    await run_single_slide_regeneration(
        generation_id="gen_swai_test",
        slide_number=1,
        correction_instructions="text size badhao aur logo spacing kam kro",
        edit_current_image=True,
        settings=settings,
    )
    assert len(captured_prompts) == 2
    async with factory() as session:
        rec = await GenerationRepository(session).get_generation("gen_swai_test")
        saved_spec = json.loads(rec.plans_json)["content_plan"]["story_editorial"]
        assert saved_spec.get("template_style") is None
        assert saved_spec["headline_size_px"] >= 90


@pytest.mark.asyncio
async def test_auto_story_theme_rotation_avoids_repeats(initialized_db):
    from app.image_processing.story_editorial_renderer import (
        STORY_STYLE_THEMES,
        pick_next_rotated_theme,
    )

    factory = get_session_factory()
    async with factory() as session:
        repo = GenerationRepository(session)
        for idx, theme in enumerate(STORY_STYLE_THEMES[:2]):
            gid = f"gen_rot_{idx}"
            await repo.create_generation(
                generation_id=gid,
                original_input=f"Story {idx}",
                content_type="story",
                image_count=1,
            )
            await repo.save_generation_plans(
                gid,
                content_plan={"story_editorial": theme},
                design_system={},
                visual_plans=[],
            )
        recent = await repo.get_recent_story_themes(limit=5)
        assert len(recent) >= 2
        nxt = pick_next_rotated_theme(recent, hero_tone_hint="dark")
        assert nxt["layout_archetype"] != recent[0]["layout_archetype"]
        assert nxt["bg_color"].upper() != recent[0]["bg_color"].upper()
        assert all(
            t["layout_archetype"] in {"top_fade_editorial", "split_editorial"}
            and t.get("text_align", "left") == "left"
            and t.get("callout_pill") is None
            for t in STORY_STYLE_THEMES
        )


@pytest.mark.asyncio
async def test_telegram_api_call_auto_retry_on_connect_error(monkeypatch):
    monkeypatch.setenv("TELEGRAM_ENABLED", "true")
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "123:test")
    monkeypatch.setenv("TELEGRAM_ALLOWED_CHAT_ID", "777")
    monkeypatch.setenv("TELEGRAM_API_RETRIES", "3")
    get_settings.cache_clear()
    settings = get_settings()

    attempts = {"count": 0}

    def _flaky_handler(request: httpx.Request) -> httpx.Response:
        attempts["count"] += 1
        if attempts["count"] < 3:
            raise httpx.ConnectError("Simulated TLS glitch", request=request)
        return httpx.Response(200, json={"ok": True, "result": {"message_id": 42}})

    async def _no_sleep(_sec):
        return None

    monkeypatch.setattr("app.services.telegram_bot_service.asyncio.sleep", _no_sleep)
 
    async with httpx.AsyncClient(transport=httpx.MockTransport(_flaky_handler)) as mock_client:
        bot = TelegramBotService(settings=settings, http_client=mock_client)
        res = await bot.send_message("777", "Hello after retry")
        assert attempts["count"] == 3
        assert res["result"]["message_id"] == 42

    # HTTP 400 API errors must NOT retry
    bad_attempts = {"count": 0}

    def _bad_req_handler(request: httpx.Request) -> httpx.Response:
        bad_attempts["count"] += 1
        return httpx.Response(400, json={"ok": False, "description": "Bad Request: chat not found"})

    async with httpx.AsyncClient(transport=httpx.MockTransport(_bad_req_handler)) as bad_client:
        bot2 = TelegramBotService(settings=settings, http_client=bad_client)
        with pytest.raises(RuntimeError, match="Bad Request"):
            await bot2.send_message("777", "Should fail once")
        assert bad_attempts["count"] == 1


@pytest.mark.asyncio
async def test_carousel_research_tier_audience_rotation_and_locked_cta(
    initialized_db, monkeypatch
):
    from app.prompts.carousel_comparison import (
        build_carousel_script_prompt,
        build_carousel_topic_pitch_prompt,
    )
    from app.schemas.carousel_comparison import CarouselTopicPitch
    from app.services.carousel_research_service import CarouselResearchService

    monkeypatch.setenv("DEV_MOCK_MODE", "true")
    get_settings.cache_clear()
    settings = get_settings()

    pitch_prompt = build_carousel_topic_pitch_prompt(
        target_domain="MIS Executive",
        domain_focus="Automated MIS reporting, XLOOKUP, Pivot tables",
    )
    assert "Tier 1" not in pitch_prompt and "Tier 2" not in pitch_prompt
    assert "Beginners, freshers" in pitch_prompt
    assert "MIS Executive" in pitch_prompt

    dummy_pitch = CarouselTopicPitch(
        domain="MIS Executive",
        target_audience_segment="Beginners, freshers & job seekers",
        topic_title="Daily MIS Reporting Habits",
        target_angle="Simple habits that save hours",
        sub_concepts=[f"Concept {i}" for i in range(1, 10)],
    )
    script_prompt = build_carousel_script_prompt(
        pitch=dummy_pitch,
        cta_wrong_text=settings.carousel_cta_wrong_text,
        cta_right_text=settings.carousel_cta_right_text,
    )
    assert "4 to 9 words" in script_prompt
    assert "5 to 12 words" in script_prompt
    assert "Tier 1" not in script_prompt and "Tier 2" not in script_prompt

    svc = CarouselResearchService(settings=settings)
    gen_id_1, script_1 = await svc.create_carousel_draft(chat_id="777")
    gen_id_2, script_2 = await svc.create_carousel_draft(chat_id="777")

    assert gen_id_1 != gen_id_2
    assert len(script_1.slides) == 10
    assert len(script_2.slides) == 10
    assert script_1.domain != script_2.domain
    assert script_1.topic_title != script_2.topic_title
    # Fixed Slide 10 CTA must stay exact verbatim across all Carousels
    for sc in (script_1, script_2):
        assert sc.slides[-1].slide_number == 10
        assert sc.slides[-1].wrong_text == settings.carousel_cta_wrong_text
        assert sc.slides[-1].right_text == settings.carousel_cta_right_text


@pytest.mark.asyncio
async def test_carousel_two_phase_telegram_workflow_and_1080x1350_rendering(
    initialized_db, monkeypatch, tmp_path
):
    import io
    import re
    from PIL import Image

    wrong_img = tmp_path / "wrong_pose.png"
    right_img = tmp_path / "right_pose.png"
    Image.new("RGBA", (500, 620), (245, 245, 245, 255)).save(wrong_img)
    Image.new("RGBA", (500, 620), (245, 245, 245, 255)).save(right_img)

    monkeypatch.setenv("DEV_MOCK_MODE", "true")
    monkeypatch.setenv("TELEGRAM_ENABLED", "true")
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "123:test")
    monkeypatch.setenv("TELEGRAM_ALLOWED_CHAT_ID", "777")
    monkeypatch.setenv("CAROUSEL_WRONG_PERSON_PATH", str(wrong_img))
    monkeypatch.setenv("CAROUSEL_RIGHT_PERSON_PATH", str(right_img))
    monkeypatch.setenv("STORY_RENDERER_ENGINE", "auto")
    get_settings.cache_clear()
    settings = get_settings()

    tg_events: list[dict] = []

    def _tg_handler(request: httpx.Request) -> httpx.Response:
        method = request.url.path.rsplit("/", 1)[-1]
        raw = request.content.decode("utf-8", errors="ignore") if request.content else ""
        tg_events.append({"method": method, "raw": raw})
        if method == "sendMediaGroup":
            return httpx.Response(200, json={"ok": True, "result": [{"message_id": 91}]})
        return httpx.Response(200, json={"ok": True, "result": {"message_id": 90}})

    async with httpx.AsyncClient(transport=httpx.MockTransport(_tg_handler)) as mock_tg:
        bot = TelegramBotService(settings=settings, http_client=mock_tg)

        # Phase 1: /carousel generates text draft first (NO images yet)
        await bot.process_update(
            {
                "update_id": 100,
                "message": {"chat": {"id": 777}, "text": "/carousel MIS Executive"},
            }
        )
        draft_msg = next(
            e for e in tg_events if e["method"] == "sendMessage" and "Carousel Content Draft" in e["raw"]
        )
        assert "Approve Content & Generate Images" in draft_msg["raw"]
        assert "Edit Slide Content" in draft_msg["raw"]
        assert not any(e["method"] == "sendMediaGroup" for e in tg_events)

        id_match = re.search(r"cgen:(car_[a-z0-9_]+)", draft_msg["raw"])
        assert id_match is not None
        gen_id = id_match.group(1)

        # Edit Slide Content before rendering images
        tg_events.clear()
        await bot.process_update(
            {
                "update_id": 101,
                "callback_query": {
                    "id": "cb_cedit",
                    "data": f"cedit:{gen_id}",
                    "message": {"message_id": 90, "chat": {"id": 777}},
                },
            }
        )
        await bot.process_update(
            {
                "update_id": 102,
                "message": {"chat": {"id": 777}, "text": "Use XLOOKUP KPI example"},
            }
        )
        assert any("Use XLOOKUP KPI example" in e["raw"] for e in tg_events if e["method"] == "sendMessage")

        # Phase 2: User approves content -> renders all 10 PNGs (1080x1350) & sends album
        tg_events.clear()
        await bot.process_update(
            {
                "update_id": 103,
                "callback_query": {
                    "id": "cb_cgen",
                    "data": f"cgen:{gen_id}",
                    "message": {"message_id": 90, "chat": {"id": 777}},
                },
            }
        )
        assert any(e["method"] == "sendMediaGroup" for e in tg_events)
        assert any("Approve & Post Carousel" in e["raw"] for e in tg_events if e["method"] == "sendMessage")

        factory = get_session_factory()
        async with factory() as session:
            rec = await GenerationRepository(session).get_generation(gen_id)
            assert rec is not None
            assert len(rec.images) == 10
            assert all(img.status == "completed" and img.final_image_path for img in rec.images)

        # Check rendered dimensions & single-slide post-render edit
        from app.services.storage_service import _MEMORY_STORE

        slide1_bytes = _MEMORY_STORE[f"memory://{gen_id}/slide_01.png"]
        with Image.open(io.BytesIO(slide1_bytes)) as s1:
            assert s1.size == (1080, 1350)

        tg_events.clear()
        await bot.process_update(
            {
                "update_id": 104,
                "callback_query": {
                    "id": "cb_edsl",
                    "data": f"edsl:{gen_id}:2",
                    "message": {"message_id": 90, "chat": {"id": 777}},
                },
            }
        )
        await bot.process_update(
            {
                "update_id": 105,
                "message": {"chat": {"id": 777}, "text": "Highlight Power Query savings"},
            }
        )
        assert any("Approve & Post Carousel" in e["raw"] for e in tg_events if e["method"] == "sendMessage")


def test_carousel_missing_presenter_assets_raises_clean_config_error(monkeypatch, tmp_path):
    from app.image_processing.carousel_comparison_renderer import CarouselComparisonRenderer
    from app.utils.errors import ConfigurationAppError

    monkeypatch.setenv("CAROUSEL_WRONG_PERSON_PATH", str(tmp_path / "missing_wrong.png"))
    monkeypatch.setenv("CAROUSEL_RIGHT_PERSON_PATH", str(tmp_path / "missing_right.png"))
    get_settings.cache_clear()
    renderer = CarouselComparisonRenderer(settings=get_settings())
    with pytest.raises(ConfigurationAppError, match="missing_wrong.png"):
        renderer.load_presenter_images()


@pytest.mark.asyncio
async def test_carousel_footer_handle_global_style_edit_and_ai_caption(
    initialized_db, monkeypatch, tmp_path
):
    from PIL import Image

    from app.image_processing.carousel_comparison_renderer import (
        build_carousel_comparison_html,
    )
    from app.schemas.carousel_comparison import CarouselDesignSpec, ComparisonSlideItem

    wrong_img = tmp_path / "wrong_pose.png"
    right_img = tmp_path / "right_pose.png"
    Image.new("RGBA", (500, 620), (245, 245, 245, 255)).save(wrong_img)
    Image.new("RGBA", (500, 620), (245, 245, 245, 255)).save(right_img)

    # Verify non-bold bottom-center @iotaacademy.in footer & dynamic icon/font HTML
    html_doc = build_carousel_comparison_html(
        slide=ComparisonSlideItem(
            slide_number=1,
            concept_title="Hook",
            wrong_text="Old habit text",
            right_text="New smart habit text",
        ),
        wrong_pose_data_uri="data:image/png;base64,AA==",
        right_pose_data_uri="data:image/png;base64,AA==",
        design_spec=CarouselDesignSpec(
            font_pair="editorial_serif",
            icon_style="badge_circle",
            footer_handle="@iotaacademy.in",
        ),
    )
    assert "@iotaacademy.in" in html_doc
    assert "font-weight: 400" in html_doc
    assert '<circle cx="60" cy="60"' in html_doc
    assert "Georgia" in html_doc

    monkeypatch.setenv("DEV_MOCK_MODE", "true")
    monkeypatch.setenv("TELEGRAM_ENABLED", "true")
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "123:test")
    monkeypatch.setenv("TELEGRAM_ALLOWED_CHAT_ID", "777")
    monkeypatch.setenv("CAROUSEL_WRONG_PERSON_PATH", str(wrong_img))
    monkeypatch.setenv("CAROUSEL_RIGHT_PERSON_PATH", str(right_img))
    monkeypatch.setenv("STORY_RENDERER_ENGINE", "pillow")
    get_settings.cache_clear()
    settings = get_settings()

    tg_events: list[dict] = []

    def _tg_handler(request: httpx.Request) -> httpx.Response:
        method = request.url.path.rsplit("/", 1)[-1]
        raw = request.content.decode("utf-8", errors="ignore") if request.content else ""
        tg_events.append({"method": method, "raw": raw})
        if method == "sendMediaGroup":
            return httpx.Response(200, json={"ok": True, "result": [{"message_id": 201}]})
        return httpx.Response(200, json={"ok": True, "result": {"message_id": 200}})

    async with httpx.AsyncClient(transport=httpx.MockTransport(_tg_handler)) as mock_tg:
        bot = TelegramBotService(settings=settings, http_client=mock_tg)
        gen_id, _ = await bot.carousel_service.create_carousel_draft(chat_id="777")
        await bot.carousel_service.render_carousel_slides(gen_id)

        # Verify edimg offers "All Slides" button (edsl:<gen_id>:0)
        tg_events.clear()
        await bot.process_update(
            {
                "update_id": 200,
                "callback_query": {
                    "id": "cb_edimg_all",
                    "data": f"edimg:{gen_id}",
                    "message": {"message_id": 200, "chat": {"id": 777}},
                },
            }
        )
        assert any(f"edsl:{gen_id}:0" in e["raw"] for e in tg_events if e["method"] == "sendMessage")

        # Select All Slides (slide 0) -> update font style & bold icons globally
        await bot.process_update(
            {
                "update_id": 201,
                "callback_query": {
                    "id": "cb_all_pick",
                    "data": f"edsl:{gen_id}:0",
                    "message": {"message_id": 200, "chat": {"id": 777}},
                },
            }
        )
        await bot.process_update(
            {
                "update_id": 202,
                "message": {"chat": {"id": 777}, "text": "font style serif rakho aur cross right icons bold kro aur @iotaacademy.in bada kro"},
            }
        )
        factory = get_session_factory()
        async with factory() as session:
            rec = await GenerationRepository(session).get_generation(gen_id)
            blob = json.loads(rec.plans_json)
            ds = blob["carousel_comparison"]["design_spec"]
            assert ds["font_pair"] == "editorial_serif"
            assert ds["icon_style"] == "bold_heavy"
            assert ds["footer_size_px"] >= 38
            assert ds["right_color"] == "#149E1A"

        # Verify Edit Caption offers AI button & rewrites grounded caption ending with @iotaacademy.in
        tg_events.clear()
        await bot.process_update(
            {
                "update_id": 203,
                "callback_query": {
                    "id": "cb_capai",
                    "data": f"capai:{gen_id}",
                    "message": {"message_id": 200, "chat": {"id": 777}},
                },
            }
        )
        async with factory() as session:
            rec = await GenerationRepository(session).get_generation(gen_id)
            assert rec.ig_caption is not None
            assert rec.ig_caption.strip().endswith("@iotaacademy.in")
            assert "🚀" in rec.ig_caption or "💡" in rec.ig_caption


@pytest.mark.asyncio
async def test_instagram_insights_sync_scoring_maturity_filter_and_permission_fallback(
    initialized_db, monkeypatch
):
    from datetime import datetime, timedelta, timezone

    from app.services.instagram_insights_service import (
        InstagramInsightsService,
        _infer_carousel_domain,
    )

    assert _infer_carousel_domain("Top SQL and Power BI dashboard mistakes") == "Data Analytics"
    assert _infer_carousel_domain("Excel XLOOKUP and Pivot tips for MIS") == "MIS Executive"

    monkeypatch.setenv("DEV_MOCK_MODE", "false")
    monkeypatch.setenv("INSTAGRAM_ENABLED", "true")
    monkeypatch.setenv("INSTAGRAM_IG_USER_ID", "")
    monkeypatch.setenv("INSTAGRAM_ACCESS_TOKEN", "IGAA1234567890INSIGHTS")
    monkeypatch.setenv("INSTAGRAM_INSIGHTS_ENABLED", "true")
    monkeypatch.setenv("INSTAGRAM_INSIGHTS_MIN_POST_AGE_HOURS", "48")
    get_settings.cache_clear()
    settings = get_settings()

    now = datetime.now(timezone.utc)
    old_ts = (now - timedelta(days=4)).isoformat()
    fresh_ts = (now - timedelta(hours=3)).isoformat()

    factory = get_session_factory()
    async with factory() as session:
        repo = GenerationRepository(session)
        await repo.create_generation(
            generation_id="car_win_1",
            original_input="[Data Analytics] SQL Joins Trap",
            content_type="carousel",
            image_count=10,
        )
        await repo.save_generation_plans(
            "car_win_1",
            content_plan={
                "carousel_comparison": {
                    "domain": "Data Analytics",
                    "topic_title": "SQL Joins vs CTEs in Interviews",
                    "hook_summary": "Why freshers fail SQL joins",
                    "target_audience_segment": "Tier 1 & 2 Freshers",
                }
            },
            design_system={},
            visual_plans=[],
        )
        await repo.update_generation_automation(
            "car_win_1",
            ig_publish_status="published",
            ig_media_id="media_win_1",
            ig_published_at=now - timedelta(days=4),
        )

    hosts_seen: list[str] = []

    def _insights_handler(request: httpx.Request) -> httpx.Response:
        hosts_seen.append(request.url.host)
        path = request.url.path
        if path.endswith("/me"):
            return httpx.Response(200, json={"user_id": "270001", "username": "iota"})
        if path.endswith("/270001/media"):
            return httpx.Response(
                200,
                json={
                    "data": [
                        {
                            "id": "media_win_1",
                            "media_type": "CAROUSEL_ALBUM",
                            "media_product_type": "FEED",
                            "timestamp": old_ts,
                            "like_count": 120,
                            "comments_count": 18,
                            "caption": "SQL Joins vs CTEs",
                        },
                        {
                            "id": "media_fresh_2",
                            "media_type": "CAROUSEL_ALBUM",
                            "media_product_type": "FEED",
                            "timestamp": fresh_ts,
                            "like_count": 12,
                            "comments_count": 1,
                            "caption": "Brand New Post Under 48h",
                        },
                        {
                            "id": "media_story_skip",
                            "media_type": "IMAGE",
                            "media_product_type": "STORY",
                            "timestamp": fresh_ts,
                        },
                        {
                            "id": "media_reel_skip",
                            "media_type": "VIDEO",
                            "media_product_type": "REELS",
                            "timestamp": old_ts,
                            "like_count": 9999,
                            "comments_count": 500,
                            "caption": "Viral Reel Should Be Ignored",
                        },
                        {
                            "id": "media_single_img_skip",
                            "media_type": "IMAGE",
                            "media_product_type": "FEED",
                            "timestamp": old_ts,
                            "like_count": 300,
                            "caption": "Single Image Post Should Be Ignored",
                        },
                    ]
                },
            )
        if path.endswith("/media_reel_skip/insights") or path.endswith("/media_single_img_skip/insights"):
            raise AssertionError(f"Non-carousel insights endpoint should never be queried: {path}")
        if path.endswith("/media_win_1/insights"):
            return httpx.Response(
                200,
                json={
                    "data": [
                        {"name": "views", "values": [{"value": 4500}]},
                        {"name": "reach", "values": [{"value": 3200}]},
                        {"name": "saved", "values": [{"value": 210}]},
                        {"name": "shares", "values": [{"value": 95}]},
                        {"name": "total_interactions", "values": [{"value": 443}]},
                    ]
                },
            )
        if path.endswith("/media_fresh_2/insights"):
            # Simulate missing permission / immature insights fallback
            return httpx.Response(
                403, json={"error": {"message": "(#10) Application does not have permission"}}
            )
        return httpx.Response(404, json={"error": {"message": "Not found"}})

    async with httpx.AsyncClient(transport=httpx.MockTransport(_insights_handler)) as client:
        svc = InstagramInsightsService(settings=settings, http_client=client)
        res = await svc.sync_recent_insights(force=True)
        assert res.synced_count == 2  # Story skipped
        assert res.used_cache is False
        assert res.insights_mode == "full_insights"

        # Second call without force uses TTL cache
        cached_res = await svc.sync_recent_insights(force=False)
        assert cached_res.used_cache is True

        summary = await svc.get_performance_summary(sync_if_stale=False, min_scored_posts=1)
        assert summary.total_tracked == 2
        assert summary.mature_scored_count == 1  # <48h post excluded from mature scoring
        assert summary.top_winners[0].topic_title == "SQL Joins vs CTEs in Interviews"
        assert summary.top_winners[0].domain == "Data Analytics"
        assert summary.top_winners[0].reach == 3200
        assert summary.top_winners[0].saved == 210
        assert summary.domain_rankings[0][0] == "Data Analytics"

    assert all(h == "graph.instagram.com" for h in hosts_seen)


@pytest.mark.asyncio
async def test_carousel_research_uses_insights_70_30_and_never_repeats_winners(
    initialized_db, monkeypatch
):
    from datetime import datetime, timedelta, timezone

    from app.services.carousel_research_service import CarouselResearchService
    from app.services.gemini_service import GeminiService
    from app.services.instagram_insights_service import (
        InstagramInsightsService,
        _infer_carousel_domain,
    )

    assert _infer_carousel_domain("Top SQL and Power BI dashboard mistakes") == "Data Analytics"
    assert _infer_carousel_domain("Excel XLOOKUP and Pivot tips for MIS") == "MIS Executive"
    from app.services.telegram_bot_service import TelegramBotService

    monkeypatch.setenv("DEV_MOCK_MODE", "true")
    monkeypatch.setenv("TELEGRAM_ENABLED", "true")
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "123:test")
    monkeypatch.setenv("TELEGRAM_ALLOWED_CHAT_ID", "777")
    monkeypatch.setenv("INSTAGRAM_INSIGHTS_ENABLED", "true")
    monkeypatch.setenv("INSTAGRAM_ENABLED", "false")
    get_settings.cache_clear()
    settings = get_settings()

    now = datetime.now(timezone.utc)
    factory = get_session_factory()
    async with factory() as session:
        repo = GenerationRepository(session)
        await repo.upsert_ig_insight_snapshots(
            [
                {
                    "ig_media_id": f"m_da_{i}",
                    "domain": "Data Analytics",
                    "topic_title": f"High Save SQL Mistake #{i}",
                    "views": 5000,
                    "reach": 3500,
                    "likes": 150,
                    "comments": 20,
                    "saved": 220,
                    "shares": 90,
                    "total_interactions": 480,
                    "engagement_score": 160.0 + i,
                    "insights_source": "full_insights",
                    "published_at": now - timedelta(days=5 + i),
                    "fetched_at": now,
                }
                for i in range(1, 4)
            ]
            + [
                {
                    "ig_media_id": f"m_ds_{i}",
                    "domain": "Data Science",
                    "topic_title": f"Low Save Generic Theory #{i}",
                    "views": 900,
                    "reach": 700,
                    "likes": 18,
                    "comments": 1,
                    "saved": 4,
                    "shares": 1,
                    "total_interactions": 24,
                    "engagement_score": 9.5,
                    "insights_source": "full_insights",
                    "published_at": now - timedelta(days=6 + i),
                    "fetched_at": now,
                }
                for i in range(1, 4)
            ]
        )

    insights_svc = InstagramInsightsService(settings=settings)
    summary = await insights_svc.get_performance_summary(sync_if_stale=False)
    assert summary.has_enough_data is True

    # Exploit slot (len=1 -> 1%10 < 7): picks top domain Data Analytics (when last wasn't DA)
    chosen_exploit = CarouselResearchService.select_next_role_pillar(
        [{"domain": "MIS Executive", "topic_title": "XLOOKUP vs VLOOKUP"}],
        performance_summary=summary,
    )
    assert chosen_exploit["domain"] == "Data Analytics"

    # Exploration slot (len=8 -> 8%10 >= 7): rotates away to an under-used domain
    recent_eight = [{"domain": "Data Analytics", "topic_title": f"Old {i}"} for i in range(8)]
    chosen_explore = CarouselResearchService.select_next_role_pillar(
        recent_eight, performance_summary=summary
    )
    assert chosen_explore["domain"] != "Data Analytics"

    # Verify prompt injection includes top winners & STRICT ANTI-REPEAT RULE
    captured_prompts: list[str] = []
    orig_gen = GeminiService.generate_structured

    async def _spy_gen(self, **kwargs):
        captured_prompts.append(kwargs.get("prompt", ""))
        return await orig_gen(self, **kwargs)

    monkeypatch.setattr(GeminiService, "generate_structured", _spy_gen)
    car_svc = CarouselResearchService(settings=settings, insights_service=insights_svc)
    gen_id, _script = await car_svc.create_carousel_draft(chat_id="777")
    assert any("STRICT ANTI-REPEAT RULE" in p and "High Save SQL Mistake #3" in p for p in captured_prompts)

    async with factory() as session:
        rec = await GenerationRepository(session).get_generation(gen_id)
        plan = json.loads(rec.plans_json)
        assert "insight_strategy_note" in plan["content_plan"]

    # Verify Telegram /insights command renders the report cleanly
    tg_msgs: list[str] = []

    def _tg_handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/sendMessage"):
            body = json.loads(request.content.decode("utf-8"))
            tg_msgs.append(body.get("text", ""))
        return httpx.Response(200, json={"ok": True, "result": {"message_id": 55}})

    async with httpx.AsyncClient(transport=httpx.MockTransport(_tg_handler)) as tg_client:
        bot = TelegramBotService(settings=settings, http_client=tg_client)
        await bot.process_update(
            {"update_id": 300, "message": {"chat": {"id": 777}, "text": "/insights"}}
        )
    assert any("Instagram Carousel Insights Report" in m and "Data Analytics" in m for m in tg_msgs)

    # Verify Telegram /carousel & edit UI messages use clean English (no Hinglish / Tier 1-2)
    tg_msgs.clear()
    async with httpx.AsyncClient(transport=httpx.MockTransport(_tg_handler)) as tg_client:
        bot = TelegramBotService(settings=settings, http_client=tg_client)
        await bot.process_update(
            {"update_id": 301, "message": {"chat": {"id": 777}, "text": "/carousel"}}
        )
        await bot.process_update(
            {
                "update_id": 302,
                "callback_query": {
                    "id": "cb_edsl_clean",
                    "data": f"edsl:{gen_id}:0",
                    "message": {"message_id": 55, "chat": {"id": 777}},
                },
            }
        )
    assert all("Tier 1" not in m and " kro" not in m.lower() for m in tg_msgs)
