"""FastAPI endpoints for verified daily news digests, automation control, and Instagram publishing."""

import json
from typing import Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.database.models import NewsDigestRecord
from app.database.repository import GenerationRepository
from app.database.session import get_db_session
from app.schemas.generation import CreateGenerationResponse
from app.schemas.news import (
    DigestListResponse,
    NewsDigestSummary,
    NewsItemSummary,
    NewsSourceSnapshot,
    PublishInstagramResponse,
    TriggerNewsDigestResponse,
)
from app.schemas.request import ContentType
from app.services.generation_service import GenerationService
from app.services.instagram_publisher_service import InstagramPublisherService
from app.services.news_research_service import NewsResearchService
from app.services.telegram_bot_service import get_telegram_bot_service
from app.utils.errors import ConflictAppError, NotFoundAppError, ValidationAppError

router = APIRouter(tags=["automation"])


def _to_digest_summary(digest: NewsDigestRecord) -> NewsDigestSummary:
    items = [
        NewsItemSummary(
            news_item_id=item.id,
            digest_id=item.digest_id,
            rank=item.rank,
            category=item.category,
            title=item.title,
            source_name=item.source_name,
            source_domain=item.source_domain,
            source_url=item.source_url,
            published_at=item.published_at,
            verified_facts=json.loads(item.verified_facts_json or "[]"),
            why_relevant=item.why_relevant,
            status=item.status,
        )
        for item in sorted(digest.items, key=lambda x: x.rank)
    ]
    return NewsDigestSummary(
        digest_id=digest.id,
        digest_date=digest.digest_date,
        trigger_source=digest.trigger_source,
        status=digest.status,
        telegram_message_id=digest.telegram_message_id,
        created_at=digest.created_at,
        items=items,
    )


@router.post("/api/automation/news-digest", response_model=TriggerNewsDigestResponse)
async def trigger_news_digest(
    focus_hint: Optional[str] = Query(default=None),
    send_to_telegram: bool = Query(default=True),
    session: AsyncSession = Depends(get_db_session),
) -> TriggerNewsDigestResponse:
    """Fetch verified AI, IT, Tech & Data news and optionally send digest to Telegram."""
    settings = get_settings()
    repo = GenerationRepository(session)
    news_service = NewsResearchService(settings=settings)
    digest = await news_service.create_daily_digest(
        repo,
        trigger_source="api",
        telegram_chat_id=settings.primary_telegram_chat_id or None,
        focus_hint=focus_hint,
    )

    sent = False
    if send_to_telegram and settings.telegram_enabled and settings.has_telegram_config:
        await get_telegram_bot_service().send_digest_to_telegram(digest.id)
        sent = True

    refreshed = await repo.get_news_digest(digest.id) or digest
    summary = _to_digest_summary(refreshed)
    return TriggerNewsDigestResponse(
        digest_id=summary.digest_id,
        digest_date=summary.digest_date,
        items_count=len(summary.items),
        sent_to_telegram=sent,
        items=summary.items,
    )


@router.get("/api/automation/digests", response_model=DigestListResponse)
async def list_news_digests(
    limit: int = Query(default=20, ge=1, le=50),
    offset: int = Query(default=0, ge=0),
    session: AsyncSession = Depends(get_db_session),
) -> DigestListResponse:
    """List recent verified news digests."""
    repo = GenerationRepository(session)
    rows, total = await repo.list_news_digests(limit=limit, offset=offset)
    return DigestListResponse(
        items=[_to_digest_summary(d) for d in rows],
        total=total,
    )


@router.post(
    "/api/automation/digests/{digest_id}/items/{rank}/generate",
    response_model=CreateGenerationResponse,
    status_code=202,
)
async def generate_from_digest_item(
    digest_id: str,
    rank: int,
    content_type: ContentType = Query(default="story"),
    image_count: Optional[int] = Query(default=None, ge=1, le=10),
    session: AsyncSession = Depends(get_db_session),
) -> CreateGenerationResponse:
    """Generate a Story or Carousel directly from a verified digest item."""
    settings = get_settings()
    repo = GenerationRepository(session)
    item = await repo.get_news_item_by_rank(digest_id, rank)
    if not item:
        raise NotFoundAppError(f"News item rank {rank} not found in digest '{digest_id}'.")

    if not await repo.claim_news_item_for_generation(item.id):
        raise ConflictAppError("This news item was already selected.")

    resolved_count = (
        image_count
        if image_count is not None
        else (1 if content_type == "story" else settings.default_carousel_slide_count)
    )
    if content_type == "carousel" and resolved_count < 2:
        await repo.update_news_item_status(item.id, "available")
        raise ValidationAppError("Carousel generations require at least 2 images.")

    snapshot = NewsSourceSnapshot(
        news_item_id=item.id,
        rank=item.rank,
        category=item.category,  # type: ignore[arg-type]
        title=item.title,
        source_name=item.source_name,
        source_url=item.source_url,
        published_at=item.published_at.isoformat(),
        verified_facts=json.loads(item.verified_facts_json or "[]"),
        why_relevant=item.why_relevant,
        official_image_url=item.image_url,
    )

    service = GenerationService(session, settings=settings)
    try:
        return await service.create_news_generation(
            news_item_id=item.id,
            news_snapshot=snapshot,
            content_type=content_type,
            image_count=resolved_count,
            trigger_source="api",
        )
    except Exception:
        await repo.update_news_item_status(item.id, "available")
        raise


@router.post(
    "/api/generations/{generation_id}/publish-instagram",
    response_model=PublishInstagramResponse,
)
async def publish_generation_to_instagram(
    generation_id: str,
) -> PublishInstagramResponse:
    """Publish a completed Story or Carousel generation to Instagram via Meta Graph API."""
    publisher = InstagramPublisherService(settings=get_settings())
    return await publisher.publish_generation(generation_id)
