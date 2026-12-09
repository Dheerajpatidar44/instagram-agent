"""Unit and integration tests for the Learning Story pipeline (mock mode)."""

import io
from datetime import datetime

import pytest
from PIL import Image

from app.config import get_settings
from app.database.repository import GenerationRepository
from app.database.session import get_session_factory
from app.services.learning_story_service import LearningStoryService
from app.services.news_research_service import IST_TZ
from app.services.telegram_bot_service import TelegramBotService
from app.workers.learning_story_scheduler import LearningStoryScheduler


@pytest.mark.asyncio
async def test_learning_story_digest_and_generation_flow(initialized_db):
    settings = get_settings()
    service = LearningStoryService(settings=settings)

    digest_rec, candidates = await service.create_learning_digest(
        trigger_source="telegram_cmd",
        telegram_chat_id="12345",
    )
    assert len(candidates) == 5
    assert [c.rank for c in candidates] == [1, 2, 3, 4, 5]

    gen_id, topic, visual_plan, png_bytes = await service.generate_story_from_digest_rank(
        digest_id=digest_rec.id,
        rank=2,
        telegram_chat_id="12345",
    )
    assert topic.rank == 2
    assert visual_plan.topic_title == topic.topic_title

    with Image.open(io.BytesIO(png_bytes)) as img:
        assert img.size == (settings.story_width, settings.story_height)

    factory = get_session_factory()
    async with factory() as session:
        repo = GenerationRepository(session)
        rec = await repo.get_generation(gen_id)
        assert rec is not None
        assert rec.content_type == "story"
        assert rec.trigger_source == "learning_story"
        assert rec.status == "completed"
        recent = await repo.get_recent_learning_topics(limit=10)
        assert any(t["topic_title"] == topic.topic_title for t in recent)

    regen_id, regen_topic, _, regen_bytes = await service.regenerate_story_design(
        gen_id,
        telegram_chat_id="12345",
    )
    assert regen_id != gen_id
    assert regen_topic.topic_title == topic.topic_title
    assert len(regen_bytes) > 0

    edited_id, edited_topic, edited_plan, edited_bytes = await service.edit_story_image(
        regen_id,
        edit_instruction="Use a plain solid white background and make the title bold",
        telegram_chat_id="12345",
    )
    assert edited_id != regen_id
    assert edited_topic.topic_title == topic.topic_title
    assert "plain solid white background" in edited_plan.image_generation_prompt
    assert len(edited_bytes) > 0


@pytest.mark.asyncio
async def test_learning_digest_telegram_keyboard_and_scheduler(initialized_db):
    settings = get_settings()
    service = LearningStoryService(settings=settings)
    digest_rec, candidates = await service.create_learning_digest(
        trigger_source="telegram_cmd",
        telegram_chat_id="12345",
    )

    text, keyboard = TelegramBotService.build_learning_digest_message_and_keyboard(
        digest_rec.id, candidates
    )
    assert "Top 5 Learning Story Topics" in text
    flat_callbacks = [
        btn["callback_data"]
        for row in keyboard["inline_keyboard"]
        for btn in row
    ]
    assert f"lpick:{digest_rec.id}:1" in flat_callbacks
    assert f"lpick:{digest_rec.id}:5" in flat_callbacks
    assert f"lref:{digest_rec.id}" in flat_callbacks

    scheduler = LearningStoryScheduler(settings=settings, learning_service=service)
    before_time = datetime(2026, 12, 8, 10, 0, tzinfo=IST_TZ)
    assert await scheduler.check_and_run_due_digest(now_ist=before_time) is None

    due_time = datetime(2026, 12, 8, 17, 5, tzinfo=IST_TZ)
    created_id = await scheduler.check_and_run_due_digest(now_ist=due_time)
    assert created_id is not None

    # Same day second tick must deduplicate
    assert await scheduler.check_and_run_due_digest(now_ist=due_time) is None
