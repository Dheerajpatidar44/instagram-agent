"""Unit and integration tests for the /review Idea Reviewer feature."""

from datetime import datetime, timezone

import pytest

from app.config import get_settings
from app.database.repository import GenerationRepository
from app.database.session import get_session_factory
from app.services.idea_review_service import IdeaReviewService
from app.services.telegram_bot_service import TelegramBotService
from app.utils.errors import AppError


@pytest.mark.asyncio
async def test_idea_review_with_insights_and_telegram_buttons(initialized_db):
    settings = get_settings()
    factory = get_session_factory()
    async with factory() as session:
        repo = GenerationRepository(session)
        await repo.upsert_ig_insight_snapshots(
            [
                {
                    "ig_media_id": "ig_win_1",
                    "generation_id": None,
                    "media_type": "CAROUSEL_ALBUM",
                    "media_product_type": "FEED",
                    "domain": "Data Analytics",
                    "topic_title": "SQL Joins vs Subqueries",
                    "caption_excerpt": "SQL Joins vs Subqueries",
                    "permalink": "https://instagram.com/p/1",
                    "published_at": datetime(2026, 12, 1, 10, 0, tzinfo=timezone.utc),
                    "views": 2400,
                    "reach": 1800,
                    "likes": 120,
                    "comments": 14,
                    "saved": 95,
                    "shares": 40,
                    "total_interactions": 269,
                    "engagement_score": 115.4,
                    "insights_source": "full_insights",
                }
            ]
        )

    service = IdeaReviewService(settings=settings)
    review_id, result = await service.review_idea(
        "9 SQL Mistakes Freshers Make in Data Analyst Interviews"
    )
    assert review_id.startswith("rev_")
    assert result.recommended_format == "Carousel (10 Slides)"
    assert 1.0 <= result.predicted_score <= 10.0
    assert len(result.upgraded_hooks) >= 2
    assert "1 tracked posts" in result.data_backed_reasoning

    cached = service.get_cached_review(review_id)
    assert cached is not None
    assert cached.result.refined_topic_prompt == result.refined_topic_prompt

    text, kb = TelegramBotService.build_idea_review_message_and_keyboard(
        review_id, "9 SQL Mistakes Freshers Make", result
    )
    assert "Idea Review" in text
    assert "Carousel (10 Slides)" in text
    callbacks = [btn["callback_data"] for row in kb["inline_keyboard"] for btn in row]
    assert f"rev_learn:{review_id}" in callbacks
    assert f"rev_car:{review_id}" in callbacks


@pytest.mark.asyncio
async def test_idea_review_rejects_empty_input(initialized_db):
    service = IdeaReviewService(settings=get_settings())
    with pytest.raises(AppError):
        await service.review_idea("   ")
