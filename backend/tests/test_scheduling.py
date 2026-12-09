"""Unit and integration tests for custom-time Story scheduling and ScheduledPublishWorker."""

from datetime import datetime, timedelta, timezone

import pytest

from app.config import get_settings
from app.database.repository import GenerationRepository
from app.database.session import get_session_factory
from app.services.learning_story_service import LearningStoryService
from app.services.news_research_service import IST_TZ
from app.services.telegram_bot_service import TelegramBotService
from app.workers.scheduled_publish_worker import ScheduledPublishWorker


def test_parse_custom_ist_datetime_formats():
    now_ist = datetime(2026, 12, 9, 11, 0, tzinfo=IST_TZ)

    dt_24 = TelegramBotService.parse_custom_ist_datetime("17:00", now_ist=now_ist)
    assert dt_24.astimezone(IST_TZ) == datetime(2026, 12, 9, 17, 0, tzinfo=IST_TZ)

    dt_12 = TelegramBotService.parse_custom_ist_datetime("5:30 PM", now_ist=now_ist)
    assert dt_12.astimezone(IST_TZ) == datetime(2026, 12, 9, 17, 30, tzinfo=IST_TZ)

    dt_tom = TelegramBotService.parse_custom_ist_datetime(
        "Tomorrow 10:00 AM", now_ist=now_ist
    )
    assert dt_tom.astimezone(IST_TZ) == datetime(2026, 12, 10, 10, 0, tzinfo=IST_TZ)

    dt_full = TelegramBotService.parse_custom_ist_datetime(
        "2026-12-11 20:15", now_ist=now_ist
    )
    assert dt_full.astimezone(IST_TZ) == datetime(2026, 12, 11, 20, 15, tzinfo=IST_TZ)

    with pytest.raises(ValueError, match="past"):
        TelegramBotService.parse_custom_ist_datetime("09:00", now_ist=now_ist)

    with pytest.raises(ValueError):
        TelegramBotService.parse_custom_ist_datetime("not a time", now_ist=now_ist)


def test_news_story_review_keyboard_has_6_buttons_with_schedule():
    kb = TelegramBotService._review_keyboard(
        "gen_abc", "story", is_story_editorial=True
    )
    buttons = [btn for row in kb["inline_keyboard"] for btn in row]
    assert len(buttons) == 6
    callbacks = [b["callback_data"] for b in buttons]
    assert "sched:gen_abc" in callbacks
    assert "appr:gen_abc" in callbacks


@pytest.mark.asyncio
async def test_scheduled_publish_worker_and_cancel_flow(initialized_db):
    settings = get_settings()
    learning_service = LearningStoryService(settings=settings)
    digest_rec, _ = await learning_service.create_learning_digest(
        trigger_source="telegram_cmd",
        telegram_chat_id="12345",
    )
    gen_id_1, _, _, _ = await learning_service.generate_story_from_digest_rank(
        digest_id=digest_rec.id,
        rank=1,
        telegram_chat_id="12345",
    )
    gen_id_2, _, _, _ = await learning_service.generate_story_from_digest_rank(
        digest_id=digest_rec.id,
        rank=2,
        telegram_chat_id="12345",
    )

    now_utc = datetime.now(timezone.utc)
    due_time = now_utc - timedelta(minutes=1)
    future_time = now_utc + timedelta(hours=3)

    factory = get_session_factory()
    async with factory() as session:
        repo = GenerationRepository(session)
        await repo.schedule_generation(gen_id_1, scheduled_publish_at=due_time)
        await repo.schedule_generation(gen_id_2, scheduled_publish_at=future_time)
        listed = await repo.list_scheduled_generations()
        assert [r.id for r in listed] == [gen_id_1, gen_id_2]

    worker = ScheduledPublishWorker(settings=settings)
    published = await worker.process_due_publications(now_utc=now_utc)
    assert published == [gen_id_1]

    # Second tick must not re-publish gen_id_1, and gen_id_2 is not due yet
    assert await worker.process_due_publications(now_utc=now_utc) == []

    async with factory() as session:
        repo = GenerationRepository(session)
        rec1 = await repo.get_generation(gen_id_1)
        assert rec1 is not None and rec1.ig_publish_status == "published"

        cancelled = await repo.cancel_scheduled_generation(gen_id_2)
        assert cancelled is not None
        assert cancelled.ig_publish_status == "not_published"
        assert cancelled.scheduled_publish_at is None
