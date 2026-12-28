"""Database repository operations for generations, images, and references."""

import json
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

from sqlalchemy import and_, case, delete, func, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.database.models import (
    AudienceDemographicSnapshot,
    AutoDmActivityLogRecord,
    AutoDmSettingsRecord,
    AutoDmUserStateRecord,
    AutoDmWebhookEventRecord,
    CommentDmDeliveryRecord,
    CommentDmRuleRecord,
    DailyFollowerSnapshot,
    GenerationImageRecord,
    GenerationRecord,
    InstagramInsightHistory,
    InstagramInsightSnapshot,
    InstagramInsightSyncState,
    LearningDigestRecord,
    NewsDigestRecord,
    NewsItemRecord,
    PollBatchRecord,
    ReferenceRecord,
    TelegramChatStateRecord,
)
from app.utils.file_utils import generate_prefixed_id


class GenerationRepository:
    """Encapsulates async SQLAlchemy CRUD operations."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def create_generation(
        self,
        *,
        generation_id: str,
        original_input: str,
        content_type: str,
        image_count: int,
        news_item_id: Optional[str] = None,
        news_meta_json: Optional[str] = None,
        trigger_source: str = "web",
        telegram_chat_id: Optional[str] = None,
        approval_status: str = "none",
        ig_caption: Optional[str] = None,
    ) -> GenerationRecord:
        record = GenerationRecord(
            id=generation_id,
            original_input=original_input,
            content_type=content_type,
            image_count=image_count,
            status="queued",
            current_stage="Preparing content",
            progress=0,
            news_item_id=news_item_id,
            news_meta_json=news_meta_json,
            trigger_source=trigger_source,
            telegram_chat_id=telegram_chat_id,
            approval_status=approval_status,
            ig_caption=ig_caption,
        )
        self.session.add(record)

        for slide_num in range(1, image_count + 1):
            img_record = GenerationImageRecord(
                id=generate_prefixed_id("img"),
                generation_id=generation_id,
                slide_number=slide_num,
                status="pending",
            )
            self.session.add(img_record)

        await self.session.commit()
        await self.session.refresh(record)
        return record

    async def get_generation(self, generation_id: str) -> Optional[GenerationRecord]:
        stmt = (
            select(GenerationRecord)
            .where(GenerationRecord.id == generation_id)
            .options(
                selectinload(GenerationRecord.images),
                selectinload(GenerationRecord.references),
            )
        )
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def update_generation_status(
        self,
        generation_id: str,
        *,
        status: Optional[str] = None,
        current_stage: Optional[str] = None,
        progress: Optional[int] = None,
        error: Optional[str] = None,
    ) -> None:
        record = await self.session.get(GenerationRecord, generation_id)
        if not record:
            return
        if status is not None:
            record.status = status
        if current_stage is not None:
            record.current_stage = current_stage
        if progress is not None:
            record.progress = max(0, min(100, progress))
        if error is not None:
            record.error = error
        record.updated_at = datetime.now(timezone.utc)
        await self.session.commit()

    async def save_generation_plans(
        self,
        generation_id: str,
        *,
        content_plan: dict[str, Any],
        design_system: dict[str, Any],
        visual_plans: list[dict[str, Any]],
    ) -> None:
        record = await self.session.get(GenerationRecord, generation_id)
        if not record:
            return
        record.plans_json = json.dumps(
            {
                "content_plan": content_plan,
                "design_system": design_system,
                "visual_plans": visual_plans,
            },
            ensure_ascii=False,
        )
        record.updated_at = datetime.now(timezone.utc)
        await self.session.commit()

    async def save_generation_qc(
        self, generation_id: str, qc_data: dict[str, Any]
    ) -> None:
        record = await self.session.get(GenerationRecord, generation_id)
        if not record:
            return
        record.qc_json = json.dumps(qc_data, ensure_ascii=False)
        record.updated_at = datetime.now(timezone.utc)
        await self.session.commit()

    async def update_slide_image(
        self,
        generation_id: str,
        slide_number: int,
        *,
        status: Optional[str] = None,
        prompt: Optional[str] = None,
        original_generated_path: Optional[str] = None,
        final_image_path: Optional[str] = None,
        qc_result: Optional[dict[str, Any]] = None,
        error: Optional[str] = None,
        clear_error: bool = False,
    ) -> Optional[GenerationImageRecord]:
        stmt = select(GenerationImageRecord).where(
            GenerationImageRecord.generation_id == generation_id,
            GenerationImageRecord.slide_number == slide_number,
        )
        result = await self.session.execute(stmt)
        record = result.scalar_one_or_none()
        if not record:
            return None

        if status is not None:
            record.status = status
        if prompt is not None:
            record.prompt = prompt
        if original_generated_path is not None:
            record.original_generated_path = original_generated_path
        if final_image_path is not None:
            record.final_image_path = final_image_path
        if qc_result is not None:
            record.qc_result = json.dumps(qc_result)
        if clear_error:
            record.error = None
        elif error is not None:
            record.error = error
        record.updated_at = datetime.now(timezone.utc)
        await self.session.commit()

    async def save_generation_plans(
        self,
        generation_id: str,
        *,
        content_plan: dict[str, Any],
        design_system: dict[str, Any],
        visual_plans: list[dict[str, Any]],
    ) -> None:
        record = await self.session.get(GenerationRecord, generation_id)
        if not record:
            return
        record.plans_json = json.dumps(
            {
                "content_plan": content_plan,
                "design_system": design_system,
                "visual_plans": visual_plans,
            },
            ensure_ascii=False,
        )
        record.updated_at = datetime.now(timezone.utc)
        await self.session.commit()

    async def save_generation_qc(
        self, generation_id: str, qc_data: dict[str, Any]
    ) -> None:
        record = await self.session.get(GenerationRecord, generation_id)
        if not record:
            return
        record.qc_json = json.dumps(qc_data, ensure_ascii=False)
        record.updated_at = datetime.now(timezone.utc)
        await self.session.commit()
        await self.session.refresh(record)
        return record

    async def get_image_by_id(self, image_id: str) -> Optional[GenerationImageRecord]:
        stmt = select(GenerationImageRecord).where(GenerationImageRecord.id == image_id)
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def get_generation_images(
        self, generation_id: str
    ) -> list[GenerationImageRecord]:
        stmt = (
            select(GenerationImageRecord)
            .where(GenerationImageRecord.generation_id == generation_id)
            .order_by(GenerationImageRecord.slide_number)
        )
        result = await self.session.execute(stmt)
        return list(result.scalars().all())

    async def add_reference_record(
        self,
        *,
        reference_id: str,
        generation_id: str,
        filename: str,
        file_path: str,
        role: Optional[str] = None,
        description: Optional[str] = None,
        preservation_instructions: Optional[str] = None,
    ) -> ReferenceRecord:
        record = ReferenceRecord(
            id=reference_id,
            generation_id=generation_id,
            filename=filename,
            file_path=file_path,
            role=role,
            description=description,
            preservation_instructions=preservation_instructions,
        )
        self.session.add(record)
        await self.session.commit()
        await self.session.refresh(record)
        return record

    async def update_reference_metadata(
        self,
        reference_id: str,
        *,
        role: str,
        description: str,
        preservation_instructions: str,
    ) -> None:
        record = await self.session.get(ReferenceRecord, reference_id)
        if not record:
            return
        record.role = role
        record.description = description
        record.preservation_instructions = preservation_instructions
        await self.session.commit()

    async def get_references(self, generation_id: str) -> list[ReferenceRecord]:
        stmt = select(ReferenceRecord).where(
            ReferenceRecord.generation_id == generation_id
        )
        result = await self.session.execute(stmt)
        return list(result.scalars().all())

    async def list_generations(
        self,
        *,
        content_type: Optional[str] = None,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[GenerationRecord], int]:
        base_filter = []
        if content_type in ("carousel", "story"):
            base_filter.append(GenerationRecord.content_type == content_type)

        count_stmt = select(func.count()).select_from(GenerationRecord)
        if base_filter:
            count_stmt = count_stmt.where(*base_filter)
        total = int((await self.session.execute(count_stmt)).scalar_one() or 0)

        stmt = (
            select(GenerationRecord)
            .where(*base_filter)
            .options(selectinload(GenerationRecord.images))
            .order_by(GenerationRecord.created_at.desc())
            .limit(limit)
            .offset(offset)
        )
        result = await self.session.execute(stmt)
        return list(result.scalars().all()), total

    async def delete_generation(self, generation_id: str) -> bool:
        record = await self.session.get(GenerationRecord, generation_id)
        if not record:
            return False
        await self.session.delete(record)
        await self.session.commit()
        return True

    async def update_generation_automation(
        self,
        generation_id: str,
        *,
        telegram_review_message_id: Optional[int] = None,
        approval_status: Optional[str] = None,
        ig_caption: Optional[str] = None,
        ig_publish_status: Optional[str] = None,
        ig_container_id: Optional[str] = None,
        ig_media_id: Optional[str] = None,
        ig_error: Optional[str] = None,
        clear_ig_error: bool = False,
        ig_published_at: Optional[datetime] = None,
    ) -> None:
        record = await self.session.get(GenerationRecord, generation_id)
        if not record:
            return
        if telegram_review_message_id is not None:
            record.telegram_review_message_id = telegram_review_message_id
        if approval_status is not None:
            record.approval_status = approval_status
        if ig_caption is not None:
            record.ig_caption = ig_caption
        if ig_publish_status is not None:
            record.ig_publish_status = ig_publish_status
        if ig_container_id is not None:
            record.ig_container_id = ig_container_id
        if ig_media_id is not None:
            record.ig_media_id = ig_media_id
        if clear_ig_error:
            record.ig_error = None
        elif ig_error is not None:
            record.ig_error = ig_error
        if ig_published_at is not None:
            record.ig_published_at = ig_published_at
        record.updated_at = datetime.now(timezone.utc)
        await self.session.commit()

    async def claim_generation_for_ig_publish(self, generation_id: str) -> bool:
        """Atomically claim a generation for Instagram publishing to enforce idempotency."""
        now = datetime.now(timezone.utc)
        stale_cutoff = now - timedelta(minutes=5)
        stmt = (
            update(GenerationRecord)
            .where(
                GenerationRecord.id == generation_id,
                or_(
                    GenerationRecord.ig_publish_status.in_(
                        ["not_published", "failed", "scheduled"]
                    ),
                    and_(
                        GenerationRecord.ig_publish_status == "publishing",
                        GenerationRecord.updated_at < stale_cutoff,
                    ),
                ),
            )
            .values(
                ig_publish_status="publishing",
                approval_status="approved",
                ig_error=None,
                updated_at=now,
            )
        )
        res = await self.session.execute(stmt)
        await self.session.commit()
        return (res.rowcount or 0) == 1

    async def schedule_generation(
        self,
        generation_id: str,
        *,
        scheduled_publish_at: datetime,
    ) -> Optional[GenerationRecord]:
        """Mark a generation as scheduled for future Instagram auto-publishing."""
        record = await self.session.get(GenerationRecord, generation_id)
        if not record:
            return None
        record.approval_status = "approved"
        record.ig_publish_status = "scheduled"
        record.scheduled_publish_at = scheduled_publish_at
        record.ig_error = None
        record.updated_at = datetime.now(timezone.utc)
        await self.session.commit()
        await self.session.refresh(record)
        return record

    async def get_due_scheduled_generations(
        self, *, now_utc: datetime | None = None
    ) -> list[GenerationRecord]:
        """Return all scheduled generations whose publish timestamp is due."""
        cutoff = now_utc or datetime.now(timezone.utc)
        stmt = (
            select(GenerationRecord)
            .where(
                and_(
                    GenerationRecord.ig_publish_status == "scheduled",
                    GenerationRecord.scheduled_publish_at.is_not(None),
                    GenerationRecord.scheduled_publish_at <= cutoff,
                )
            )
            .order_by(GenerationRecord.scheduled_publish_at.asc())
        )
        return list((await self.session.execute(stmt)).scalars().all())

    async def list_scheduled_generations(self) -> list[GenerationRecord]:
        """Return all upcoming scheduled generations ordered by publish time."""
        stmt = (
            select(GenerationRecord)
            .where(
                and_(
                    GenerationRecord.ig_publish_status == "scheduled",
                    GenerationRecord.scheduled_publish_at.is_not(None),
                )
            )
            .order_by(GenerationRecord.scheduled_publish_at.asc())
        )
        return list((await self.session.execute(stmt)).scalars().all())

    async def cancel_scheduled_generation(
        self, generation_id: str
    ) -> Optional[GenerationRecord]:
        """Cancel a scheduled publish and return the generation to pending state."""
        record = await self.session.get(GenerationRecord, generation_id)
        if not record or record.ig_publish_status != "scheduled":
            return None
        record.ig_publish_status = "not_published"
        record.scheduled_publish_at = None
        record.approval_status = "pending"
        record.updated_at = datetime.now(timezone.utc)
        await self.session.commit()
        await self.session.refresh(record)
        return record

    async def create_news_digest(
        self,
        *,
        digest_id: str,
        digest_date: str,
        trigger_source: str,
        telegram_chat_id: Optional[str],
        items: list[dict[str, Any]],
    ) -> NewsDigestRecord:
        digest = NewsDigestRecord(
            id=digest_id,
            digest_date=digest_date,
            trigger_source=trigger_source,
            telegram_chat_id=telegram_chat_id,
            status="created",
        )
        self.session.add(digest)
        for item in items:
            self.session.add(
                NewsItemRecord(
                    id=item["id"],
                    digest_id=digest_id,
                    rank=item["rank"],
                    category=item["category"],
                    title=item["title"],
                    source_name=item["source_name"],
                    source_domain=item["source_domain"],
                    source_url=item["source_url"],
                    canonical_url=item["canonical_url"],
                    published_at=item["published_at"],
                    summary=item.get("summary", ""),
                    verified_facts_json=json.dumps(
                        item.get("verified_facts") or [], ensure_ascii=False
                    ),
                    why_relevant=item.get("why_relevant", ""),
                    image_url=item.get("image_url"),
                    status="available",
                )
            )
        await self.session.commit()
        loaded = await self.get_news_digest(digest_id)
        assert loaded is not None
        return loaded

    async def get_news_digest(self, digest_id: str) -> Optional[NewsDigestRecord]:
        stmt = (
            select(NewsDigestRecord)
            .where(NewsDigestRecord.id == digest_id)
            .options(selectinload(NewsDigestRecord.items))
        )
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def list_news_digests(
        self, *, limit: int = 20, offset: int = 0
    ) -> tuple[list[NewsDigestRecord], int]:
        total = int(
            (await self.session.execute(select(func.count()).select_from(NewsDigestRecord))).scalar_one()
            or 0
        )
        stmt = (
            select(NewsDigestRecord)
            .options(selectinload(NewsDigestRecord.items))
            .order_by(NewsDigestRecord.created_at.desc())
            .limit(limit)
            .offset(offset)
        )
        result = await self.session.execute(stmt)
        return list(result.scalars().all()), total

    async def has_scheduler_digest_for_date(self, digest_date: str) -> bool:
        stmt = select(func.count()).select_from(NewsDigestRecord).where(
            NewsDigestRecord.digest_date == digest_date,
            NewsDigestRecord.trigger_source == "scheduler",
            NewsDigestRecord.status.in_(["sent", "picked"]),
        )
        count = int((await self.session.execute(stmt)).scalar_one() or 0)
        return count > 0

    async def update_digest_telegram_info(
        self,
        digest_id: str,
        *,
        status: Optional[str] = None,
        telegram_chat_id: Optional[str] = None,
        telegram_message_id: Optional[int] = None,
    ) -> None:
        digest = await self.session.get(NewsDigestRecord, digest_id)
        if not digest:
            return
        if status is not None:
            digest.status = status
        if telegram_chat_id is not None:
            digest.telegram_chat_id = telegram_chat_id
        if telegram_message_id is not None:
            digest.telegram_message_id = telegram_message_id
        await self.session.commit()

    async def get_news_item(self, news_item_id: str) -> Optional[NewsItemRecord]:
        return await self.session.get(NewsItemRecord, news_item_id)

    async def get_news_item_by_rank(
        self, digest_id: str, rank: int
    ) -> Optional[NewsItemRecord]:
        stmt = select(NewsItemRecord).where(
            NewsItemRecord.digest_id == digest_id,
            NewsItemRecord.rank == rank,
        )
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def claim_news_item_for_generation(self, news_item_id: str) -> bool:
        """Atomically claim a news item so duplicate Telegram taps cannot start parallel jobs."""
        stmt = (
            update(NewsItemRecord)
            .where(
                NewsItemRecord.id == news_item_id,
                NewsItemRecord.status == "available",
            )
            .values(status="selected")
        )
        res = await self.session.execute(stmt)
        await self.session.commit()
        return (res.rowcount or 0) == 1

    async def schedule_generation(
        self,
        generation_id: str,
        *,
        scheduled_publish_at: datetime,
    ) -> Optional[GenerationRecord]:
        """Mark a generation as scheduled for future Instagram auto-publishing."""
        record = await self.session.get(GenerationRecord, generation_id)
        if not record:
            return None
        record.approval_status = "approved"
        record.ig_publish_status = "scheduled"
        record.scheduled_publish_at = scheduled_publish_at
        record.ig_error = None
        record.updated_at = datetime.now(timezone.utc)
        await self.session.commit()
        await self.session.refresh(record)
        return record

    async def get_due_scheduled_generations(
        self, *, now_utc: datetime | None = None
    ) -> list[GenerationRecord]:
        """Return all scheduled generations whose publish timestamp is due."""
        cutoff = now_utc or datetime.now(timezone.utc)
        stmt = (
            select(GenerationRecord)
            .where(
                and_(
                    GenerationRecord.ig_publish_status == "scheduled",
                    GenerationRecord.scheduled_publish_at.is_not(None),
                    GenerationRecord.scheduled_publish_at <= cutoff,
                )
            )
            .order_by(GenerationRecord.scheduled_publish_at.asc())
        )
        return list((await self.session.execute(stmt)).scalars().all())

    async def list_scheduled_generations(self) -> list[GenerationRecord]:
        """Return all upcoming scheduled generations ordered by publish time."""
        stmt = (
            select(GenerationRecord)
            .where(
                and_(
                    GenerationRecord.ig_publish_status == "scheduled",
                    GenerationRecord.scheduled_publish_at.is_not(None),
                )
            )
            .order_by(GenerationRecord.scheduled_publish_at.asc())
        )
        return list((await self.session.execute(stmt)).scalars().all())

    async def cancel_scheduled_generation(
        self, generation_id: str
    ) -> Optional[GenerationRecord]:
        """Cancel a scheduled publish and return the generation to pending state."""
        record = await self.session.get(GenerationRecord, generation_id)
        if not record or record.ig_publish_status != "scheduled":
            return None
        record.ig_publish_status = "not_published"
        record.scheduled_publish_at = None
        record.approval_status = "pending"
        record.updated_at = datetime.now(timezone.utc)
        await self.session.commit()
        await self.session.refresh(record)
        return record

    async def update_news_item_status(self, news_item_id: str, status: str) -> None:
        item = await self.session.get(NewsItemRecord, news_item_id)
        if not item:
            return
        item.status = status
        await self.session.commit()

    async def get_recent_used_canonical_urls(self, *, days: int = 7) -> set[str]:
        """Return canonical URLs already selected/generated/published within recent days."""
        cutoff = datetime.now(timezone.utc) - timedelta(days=days)
        stmt = select(NewsItemRecord.canonical_url).where(
            NewsItemRecord.created_at >= cutoff,
            NewsItemRecord.status.in_(["selected", "generated", "published"]),
        )
        result = await self.session.execute(stmt)
        return {row[0] for row in result.all() if row[0]}

    async def get_recently_shown_news(
        self, *, hours: int = 36
    ) -> tuple[set[str], list[str]]:
        """Return canonical URLs and titles already shown in recent digests."""
        if hours <= 0:
            return set(), []
        cutoff = datetime.now(timezone.utc) - timedelta(hours=hours)
        stmt = select(NewsItemRecord.canonical_url, NewsItemRecord.title).where(
            NewsItemRecord.created_at >= cutoff
        )
        result = await self.session.execute(stmt)
        urls: set[str] = set()
        titles: list[str] = []
        for url, title in result.all():
            if url:
                urls.add(url)
            if title:
                titles.append(title)
        return urls, titles

    async def get_telegram_chat_state(
        self, chat_id: str
    ) -> Optional[TelegramChatStateRecord]:
        return await self.session.get(TelegramChatStateRecord, chat_id)

    async def set_telegram_pending_action(
        self,
        *,
        chat_id: str,
        pending_action: Optional[str],
        target_generation_id: Optional[str] = None,
        target_slide_number: Optional[int] = None,
    ) -> None:
        rec = await self.session.get(TelegramChatStateRecord, chat_id)
        if not rec:
            rec = TelegramChatStateRecord(chat_id=chat_id, last_update_id=0)
            self.session.add(rec)
        rec.pending_action = pending_action
        rec.target_generation_id = target_generation_id
        rec.target_slide_number = target_slide_number
        rec.updated_at = datetime.now(timezone.utc)
        await self.session.commit()

    async def get_telegram_polling_offset(self) -> int:
        rec = await self.session.get(TelegramChatStateRecord, "__polling_cursor__")
        return int(rec.last_update_id) if rec else 0

    async def set_telegram_polling_offset(self, offset: int) -> None:
        rec = await self.session.get(TelegramChatStateRecord, "__polling_cursor__")
        if not rec:
            rec = TelegramChatStateRecord(
                chat_id="__polling_cursor__", last_update_id=offset
            )
            self.session.add(rec)
        else:
            rec.last_update_id = offset
        rec.updated_at = datetime.now(timezone.utc)
        await self.session.commit()

    async def get_recent_story_themes(self, *, limit: int = 5) -> list[dict[str, str]]:
        """Return editorial style tokens used by the most recent Story generations."""
        stmt = (
            select(GenerationRecord.plans_json)
            .where(
                GenerationRecord.content_type == "story",
                GenerationRecord.plans_json.is_not(None),
            )
            .order_by(GenerationRecord.created_at.desc())
            .limit(max(1, limit))
        )
        rows = (await self.session.execute(stmt)).all()
        themes: list[dict[str, str]] = []
        for (raw_plans,) in rows:
            if not raw_plans:
                continue
            try:
                blob = json.loads(raw_plans)
                se = (blob.get("content_plan") or {}).get("story_editorial")
                if isinstance(se, dict):
                    themes.append(
                        {
                            "layout_archetype": str(se.get("layout_archetype") or ""),
                            "font_pair": str(se.get("font_pair") or ""),
                            "bg_color": str(se.get("bg_color") or ""),
                            "accent_color": str(se.get("accent_color") or ""),
                        }
                    )
            except Exception:
                continue
        return themes

    async def get_recent_carousel_topics(self, *, limit: int = 25) -> list[dict[str, str]]:
        """Return recent Carousel comparison topics and domains so research never repeats."""
        stmt = (
            select(GenerationRecord.plans_json, GenerationRecord.original_input)
            .where(GenerationRecord.content_type == "carousel")
            .order_by(GenerationRecord.created_at.desc())
            .limit(max(1, limit))
        )
        rows = (await self.session.execute(stmt)).all()
        topics: list[dict[str, str]] = []
        for raw_plans, raw_input in rows:
            domain = ""
            topic_title = ""
            if raw_plans:
                try:
                    blob = json.loads(raw_plans)
                    comp = blob.get("carousel_comparison")
                    if isinstance(comp, dict):
                        domain = str(comp.get("domain") or "").strip()
                        topic_title = str(comp.get("topic_title") or "").strip()
                    elif isinstance(blob.get("content_plan"), dict):
                        topic_title = str(blob["content_plan"].get("title") or "").strip()
                except Exception:
                    pass
            if not topic_title and raw_input:
                topic_title = " ".join(str(raw_input).split())[:100]
            if topic_title:
                topics.append({"domain": domain, "topic_title": topic_title})
        return topics

    async def upsert_ig_insight_snapshots(self, snapshots: list[dict[str, Any]]) -> None:
        """Insert or update cached Instagram media insight snapshots."""
        now = datetime.now(timezone.utc)
        for item in snapshots:
            media_id = str(item.get("ig_media_id") or "").strip()
            if not media_id:
                continue
            rec = await self.session.get(InstagramInsightSnapshot, media_id)
            if not rec:
                rec = InstagramInsightSnapshot(ig_media_id=media_id)
                self.session.add(rec)
            rec.generation_id = item.get("generation_id")
            rec.media_type = str(item.get("media_type") or "CAROUSEL_ALBUM")
            rec.media_product_type = str(item.get("media_product_type") or "FEED")
            rec.normalized_format = str(item.get("normalized_format") or rec.normalized_format or "carousel")
            raw_src = item.get("source_origin") or rec.source_origin or "manual"
            rec.source_origin = "manual" if raw_src == "unknown" and not rec.generation_id else str(raw_src)
            # Preserve user-set domain_override and already-AI-classified topics across syncs
            if rec.domain_override:
                rec.domain = rec.domain_override
            elif rec.topic_classified_by == "ai" and rec.domain:
                pass
            else:
                rec.domain = item.get("domain")
                if item.get("topic_classified_by"):
                    rec.topic_classified_by = str(item["topic_classified_by"])
            rec.topic_title = item.get("topic_title")
            rec.caption_excerpt = item.get("caption_excerpt")
            if item.get("thumbnail_url"):
                rec.thumbnail_url = item.get("thumbnail_url")
            rec.permalink = item.get("permalink")
            rec.published_at = item.get("published_at")
            rec.views = int(item.get("views") or 0)
            rec.reach = int(item.get("reach") or 0)
            rec.likes = int(item.get("likes") or 0)
            rec.comments = int(item.get("comments") or 0)
            rec.saved = int(item.get("saved") or 0)
            rec.shares = int(item.get("shares") or 0)
            rec.total_interactions = int(item.get("total_interactions") or 0)
            rec.engagement_score = float(item.get("engagement_score") or 0.0)
            rec.insights_source = str(item.get("insights_source") or "basic_media")
            if "next_refresh_at" in item:
                rec.next_refresh_at = item.get("next_refresh_at")
            if "last_sync_error" in item:
                rec.last_sync_error = item.get("last_sync_error")
            rec.fetched_at = item.get("fetched_at") or now
        await self.session.commit()

    async def insert_milestone_snapshots_if_missing(
        self, milestones: list[dict[str, Any]]
    ) -> int:
        """Insert immutable 24h/72h/7d/30d snapshots only if that window is not yet recorded."""
        inserted = 0
        for item in milestones:
            media_id = str(item.get("ig_media_id") or "").strip()
            window = str(item.get("snapshot_window") or "").strip()
            if not media_id or window not in ("24h", "72h", "7d", "30d"):
                continue
            existing = (
                await self.session.execute(
                    select(InstagramInsightHistory.id).where(
                        InstagramInsightHistory.ig_media_id == media_id,
                        InstagramInsightHistory.snapshot_window == window,
                    )
                )
            ).scalar_one_or_none()
            if existing is not None:
                continue
            rec = InstagramInsightHistory(
                id=generate_prefixed_id("mhist"),
                ig_media_id=media_id,
                snapshot_window=window,
                views=int(item.get("views") or 0),
                reach=int(item.get("reach") or 0),
                likes=int(item.get("likes") or 0),
                comments=int(item.get("comments") or 0),
                saved=int(item.get("saved") or 0),
                shares=int(item.get("shares") or 0),
                total_interactions=int(item.get("total_interactions") or 0),
                save_rate_pct=float(item.get("save_rate_pct") or 0.0),
                share_rate_pct=float(item.get("share_rate_pct") or 0.0),
                post_age_hours=float(item.get("post_age_hours") or 0.0),
                captured_at=item.get("captured_at") or datetime.now(timezone.utc),
            )
            self.session.add(rec)
            inserted += 1
        if inserted:
            await self.session.commit()
        return inserted

    async def get_milestone_snapshots(
        self, *, ig_media_id: str | None = None, limit: int = 200
    ) -> list[InstagramInsightHistory]:
        stmt = select(InstagramInsightHistory)
        if ig_media_id:
            stmt = stmt.where(InstagramInsightHistory.ig_media_id == ig_media_id)
        stmt = stmt.order_by(InstagramInsightHistory.captured_at.desc()).limit(max(1, limit))
        return list((await self.session.execute(stmt)).scalars().all())

    async def get_or_create_insight_sync_state(self) -> InstagramInsightSyncState:
        rec = await self.session.get(InstagramInsightSyncState, "default")
        if not rec:
            rec = InstagramInsightSyncState(id="default", sync_status="idle")
            self.session.add(rec)
            await self.session.commit()
            await self.session.refresh(rec)
        return rec

    async def update_insight_sync_state(self, **fields: Any) -> InstagramInsightSyncState:
        rec = await self.get_or_create_insight_sync_state()
        for key, value in fields.items():
            if hasattr(rec, key):
                setattr(rec, key, value)
        await self.session.commit()
        await self.session.refresh(rec)
        return rec

    async def update_insight_domain_override(
        self, ig_media_id: str, domain: str
    ) -> Optional[InstagramInsightSnapshot]:
        rec = await self.session.get(InstagramInsightSnapshot, ig_media_id)
        if not rec:
            return None
        clean = domain.strip()[:64]
        rec.domain_override = clean or None
        if clean:
            rec.domain = clean
        await self.session.commit()
        await self.session.refresh(rec)
        return rec

    async def get_due_refresh_ig_snapshots(
        self, *, now: datetime, limit: int = 100
    ) -> list[InstagramInsightSnapshot]:
        unfetched_first = case(
            (InstagramInsightSnapshot.insights_source == "basic_media", 0),
            else_=1,
        )
        stmt = (
            select(InstagramInsightSnapshot)
            .where(
                or_(
                    InstagramInsightSnapshot.insights_source == "basic_media",
                    InstagramInsightSnapshot.next_refresh_at.is_(None),
                    InstagramInsightSnapshot.next_refresh_at <= now,
                )
            )
            .order_by(
                unfetched_first.asc(),
                InstagramInsightSnapshot.published_at.desc(),
                InstagramInsightSnapshot.fetched_at.asc(),
            )
            .limit(max(1, limit))
        )
        return list((await self.session.execute(stmt)).scalars().all())

    async def get_unclassified_ai_topic_snapshots(
        self, *, limit: int = 100
    ) -> list[InstagramInsightSnapshot]:
        stmt = (
            select(InstagramInsightSnapshot)
            .where(
                InstagramInsightSnapshot.domain_override.is_(None),
                InstagramInsightSnapshot.topic_classified_by != "ai",
                InstagramInsightSnapshot.topic_classified_by != "generation",
            )
            .order_by(InstagramInsightSnapshot.published_at.desc())
            .limit(max(1, limit))
        )
        return list((await self.session.execute(stmt)).scalars().all())

    async def update_ai_classified_topics(
        self, updates: list[tuple[str, str]]
    ) -> int:
        count = 0
        for media_id, topic in updates:
            rec = await self.session.get(InstagramInsightSnapshot, media_id)
            if not rec or rec.domain_override:
                continue
            rec.domain = topic.strip()[:64] or "General"
            rec.topic_classified_by = "ai"
            count += 1
        if count:
            await self.session.commit()
        return count

    async def get_published_media_metadata_map(
        self, *, limit: int = 1000
    ) -> dict[str, dict[str, str]]:
        """Map ALL published ig_media_id -> local GenerationRecord domain, topic, and origin."""
        stmt = (
            select(
                GenerationRecord.id,
                GenerationRecord.ig_media_id,
                GenerationRecord.plans_json,
                GenerationRecord.original_input,
                GenerationRecord.content_type,
            )
            .where(
                GenerationRecord.ig_publish_status == "published",
                GenerationRecord.ig_media_id.is_not(None),
            )
            .order_by(GenerationRecord.ig_published_at.desc())
            .limit(max(1, limit))
        )
        rows = (await self.session.execute(stmt)).all()
        mapping: dict[str, dict[str, str]] = {}
        for gen_id, media_id, raw_plans, raw_input, content_type in rows:
            mid = str(media_id or "").strip()
            if not mid:
                continue
            domain = ""
            topic_title = ""
            hook_summary = ""
            audience = ""
            if raw_plans:
                try:
                    blob = json.loads(raw_plans)
                    comp = blob.get("carousel_comparison") or (
                        (blob.get("content_plan") or {}).get("carousel_comparison")
                    )
                    aplan = (blob.get("content_plan") or {}).get("autonomous_plan")
                    if isinstance(comp, dict):
                        domain = str(comp.get("domain") or "").strip()
                        topic_title = str(comp.get("topic_title") or "").strip()
                        hook_summary = str(comp.get("hook_summary") or "").strip()
                        audience = str(comp.get("target_audience_segment") or "").strip()
                    elif isinstance(aplan, dict):
                        domain = str(aplan.get("domain") or "").strip()
                        topic_title = str(aplan.get("title") or "").strip()
                    elif isinstance(blob.get("content_plan"), dict):
                        topic_title = str(blob["content_plan"].get("title") or "").strip()
                except Exception:
                    pass
            if not topic_title and raw_input:
                topic_title = str(raw_input).strip()[:200]
            mapping[mid] = {
                "generation_id": gen_id,
                "domain": domain,
                "topic_title": topic_title,
                "hook_summary": hook_summary,
                "target_audience_segment": audience,
                "content_type": str(content_type or ""),
            }
        return mapping

    async def get_ig_insight_snapshots(
        self, *, limit: int = 30
    ) -> list[InstagramInsightSnapshot]:
        """Return cached Instagram insight snapshots ordered by published_at/fetched_at."""
        stmt = (
            select(InstagramInsightSnapshot)
            .order_by(
                InstagramInsightSnapshot.published_at.desc(),
                InstagramInsightSnapshot.fetched_at.desc(),
            )
            .limit(max(1, limit))
        )
        return list((await self.session.execute(stmt)).scalars().all())

    async def delete_non_carousel_ig_insights(self) -> int:
        """Remove any cached non-Carousel rows (Reels, single Images, Stories) from ig_post_metrics."""
        stmt = delete(InstagramInsightSnapshot).where(
            func.upper(InstagramInsightSnapshot.media_type) != "CAROUSEL_ALBUM"
        )
        res = await self.session.execute(stmt)
        await self.session.commit()
        return int(res.rowcount or 0)

    async def get_latest_ig_insights_sync_time(self) -> Optional[datetime]:
        """Return most recent snapshot fetched_at timestamp, or None if empty."""
        stmt = select(func.max(InstagramInsightSnapshot.fetched_at))
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def get_published_carousel_metadata_map(
        self, *, limit: int = 50
    ) -> dict[str, dict[str, str]]:
        """Map published ig_media_id -> local Carousel domain, topic, audience, and hook."""
        stmt = (
            select(
                GenerationRecord.id,
                GenerationRecord.ig_media_id,
                GenerationRecord.plans_json,
                GenerationRecord.original_input,
            )
            .where(
                GenerationRecord.content_type == "carousel",
                GenerationRecord.ig_publish_status == "published",
                GenerationRecord.ig_media_id.is_not(None),
            )
            .order_by(GenerationRecord.ig_published_at.desc())
            .limit(max(1, limit))
        )
        rows = (await self.session.execute(stmt)).all()
        mapping: dict[str, dict[str, str]] = {}
        for gen_id, media_id, raw_plans, raw_input in rows:
            mid = str(media_id or "").strip()
            if not mid:
                continue
            domain = ""
            topic_title = ""
            hook_summary = ""
            audience = ""
            if raw_plans:
                try:
                    blob = json.loads(raw_plans)
                    comp = blob.get("carousel_comparison") or (
                        (blob.get("content_plan") or {}).get("carousel_comparison")
                    )
                    if isinstance(comp, dict):
                        domain = str(comp.get("domain") or "").strip()
                        topic_title = str(comp.get("topic_title") or "").strip()
                        hook_summary = str(comp.get("hook_summary") or "").strip()
                        audience = str(comp.get("target_audience_segment") or "").strip()
                    elif isinstance(blob.get("content_plan"), dict):
                        topic_title = str(blob["content_plan"].get("title") or "").strip()
                except Exception:
                    pass
            if not topic_title and raw_input:
                topic_title = str(raw_input).strip()[:200]
            mapping[mid] = {
                "generation_id": gen_id,
                "domain": domain,
                "topic_title": topic_title,
                "hook_summary": hook_summary,
                "target_audience_segment": audience,
            }
        return mapping

    # ------------------------------------------------------------------
    # Learning Story Digests & Anti-Repetition History
    # ------------------------------------------------------------------

    async def create_learning_digest(
        self,
        *,
        digest_id: str,
        digest_date: str,
        trigger_source: str,
        telegram_chat_id: str | None,
        topics: list[dict[str, Any]],
    ) -> LearningDigestRecord:
        record = LearningDigestRecord(
            id=digest_id,
            digest_date=digest_date,
            trigger_source=trigger_source,
            telegram_chat_id=telegram_chat_id,
            topics_json=json.dumps(topics, ensure_ascii=False),
            status="created",
        )
        self.session.add(record)
        await self.session.commit()
        await self.session.refresh(record)
        return record

    async def get_learning_digest(
        self, digest_id: str
    ) -> Optional[LearningDigestRecord]:
        stmt = select(LearningDigestRecord).where(
            LearningDigestRecord.id == digest_id
        )
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def get_latest_learning_digest(self) -> Optional[LearningDigestRecord]:
        stmt = (
            select(LearningDigestRecord)
            .order_by(LearningDigestRecord.created_at.desc())
            .limit(1)
        )
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def has_learning_scheduler_digest_for_date(self, digest_date: str) -> bool:
        stmt = (
            select(LearningDigestRecord.id)
            .where(
                and_(
                    LearningDigestRecord.digest_date == digest_date,
                    LearningDigestRecord.trigger_source == "scheduler",
                )
            )
            .limit(1)
        )
        return (await self.session.execute(stmt)).scalar_one_or_none() is not None

    async def update_learning_digest_telegram_info(
        self,
        digest_id: str,
        *,
        telegram_chat_id: str | None = None,
        telegram_message_id: int | None = None,
        selected_rank: int | None = None,
        status: str | None = None,
    ) -> None:
        values: dict[str, Any] = {}
        if telegram_chat_id is not None:
            values["telegram_chat_id"] = telegram_chat_id
        if telegram_message_id is not None:
            values["telegram_message_id"] = telegram_message_id
        if selected_rank is not None:
            values["selected_rank"] = selected_rank
        if status is not None:
            values["status"] = status
        if not values:
            return
        await self.session.execute(
            update(LearningDigestRecord)
            .where(LearningDigestRecord.id == digest_id)
            .values(**values)
        )
        await self.session.commit()

    async def get_recent_learning_topics(
        self, *, limit: int = 30
    ) -> list[dict[str, str]]:
        """Return recent learning story topics from generations and digests to avoid repetition."""
        seen: set[str] = set()
        topics: list[dict[str, str]] = []

        gen_stmt = (
            select(GenerationRecord.plans_json, GenerationRecord.original_input)
            .where(
                and_(
                    GenerationRecord.content_type == "story",
                    GenerationRecord.trigger_source == "learning_story",
                )
            )
            .order_by(GenerationRecord.created_at.desc())
            .limit(max(1, limit))
        )
        for raw_plans, raw_input in (await self.session.execute(gen_stmt)).all():
            domain = ""
            title = ""
            if raw_plans:
                try:
                    blob = json.loads(raw_plans)
                    ls = blob.get("learning_story") or (
                        (blob.get("content_plan") or {}).get("learning_story")
                    )
                    if isinstance(ls, dict):
                        domain = str(ls.get("domain") or "").strip()
                        title = str(ls.get("topic_title") or "").strip()
                except Exception:
                    pass
            if not title and raw_input:
                title = " ".join(str(raw_input).split())[:100]
            key = title.lower()
            if title and key not in seen:
                seen.add(key)
                topics.append({"domain": domain, "topic_title": title})

        if len(topics) < limit:
            dig_stmt = (
                select(LearningDigestRecord.topics_json)
                .order_by(LearningDigestRecord.created_at.desc())
                .limit(6)
            )
            for (raw_topics,) in (await self.session.execute(dig_stmt)).all():
                try:
                    items = json.loads(raw_topics or "[]")
                    for item in items:
                        if not isinstance(item, dict):
                            continue
                        title = str(item.get("topic_title") or "").strip()
                        domain = str(item.get("domain") or "").strip()
                        key = title.lower()
                        if title and key not in seen:
                            seen.add(key)
                            topics.append({"domain": domain, "topic_title": title})
                            if len(topics) >= limit:
                                return topics
                except Exception:
                    continue

        return topics[:limit]

    # ------------------------------------------------------------------
    # Story Poll Batches & Anti-Repetition History
    # ------------------------------------------------------------------

    async def create_poll_batch(
        self,
        *,
        batch_id: str,
        batch_date: str,
        topic_hint: str | None,
        option_mode: str,
        polls: list[dict[str, Any]],
    ) -> PollBatchRecord:
        record = PollBatchRecord(
            id=batch_id,
            batch_date=batch_date,
            topic_hint=topic_hint,
            option_mode=option_mode,
            polls_json=json.dumps(polls, ensure_ascii=False),
        )
        self.session.add(record)
        await self.session.commit()
        await self.session.refresh(record)
        return record

    async def get_poll_batch(self, batch_id: str) -> Optional[PollBatchRecord]:
        stmt = select(PollBatchRecord).where(PollBatchRecord.id == batch_id)
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def get_latest_poll_batch(self) -> Optional[PollBatchRecord]:
        stmt = (
            select(PollBatchRecord)
            .order_by(PollBatchRecord.created_at.desc())
            .limit(1)
        )
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def update_poll_batch_json(
        self, batch_id: str, polls: list[dict[str, Any]]
    ) -> Optional[PollBatchRecord]:
        record = await self.get_poll_batch(batch_id)
        if not record:
            return None
        record.polls_json = json.dumps(polls, ensure_ascii=False)
        await self.session.commit()
        await self.session.refresh(record)
        return record

    async def get_recent_poll_questions(self, *, limit: int = 100) -> list[str]:
        stmt = (
            select(PollBatchRecord.polls_json)
            .order_by(PollBatchRecord.created_at.desc())
            .limit(20)
        )
        raw_list = (await self.session.execute(stmt)).scalars().all()
        questions: list[str] = []
        for raw in raw_list:
            try:
                items = json.loads(raw or "[]")
            except Exception:
                continue
            for item in items:
                q = (item.get("question") or "").strip()
                if q:
                    questions.append(q)
                    if len(questions) >= limit:
                        return questions
        return questions

    # ------------------------------------------------------------------
    # Instagram Auto DM & Reminder Repository
    # ------------------------------------------------------------------

    async def get_or_create_auto_dm_settings(
        self,
        *,
        instagram_account_id: str,
        default_welcome_message: str,
        default_reminder_message: str,
        default_welcome_buttons_json: str = "[]",
        default_reminder_buttons_json: str = "[]",
    ) -> AutoDmSettingsRecord:
        stmt = select(AutoDmSettingsRecord).where(
            AutoDmSettingsRecord.instagram_account_id == instagram_account_id
        )
        existing = (await self.session.execute(stmt)).scalar_one_or_none()
        if existing:
            return existing

        record = AutoDmSettingsRecord(
            id=generate_prefixed_id("adms"),
            instagram_account_id=instagram_account_id,
            is_enabled=False,
            welcome_message=default_welcome_message,
            welcome_buttons_json=default_welcome_buttons_json,
            reminder_enabled=True,
            reminder_delay_minutes=1380,
            reminder_message=default_reminder_message,
            reminder_buttons_json=default_reminder_buttons_json,
        )
        try:
            async with self.session.begin_nested():
                self.session.add(record)
                await self.session.flush()
            await self.session.commit()
            await self.session.refresh(record)
            return record
        except IntegrityError:
            existing = (await self.session.execute(stmt)).scalar_one()
            return existing

    async def update_auto_dm_settings(
        self,
        *,
        instagram_account_id: str,
        is_enabled: bool,
        welcome_message: str,
        welcome_buttons_json: str,
        reminder_enabled: bool,
        reminder_delay_minutes: int,
        reminder_message: str,
        reminder_buttons_json: str,
    ) -> AutoDmSettingsRecord:
        record = await self.get_or_create_auto_dm_settings(
            instagram_account_id=instagram_account_id,
            default_welcome_message=welcome_message,
            default_reminder_message=reminder_message,
            default_welcome_buttons_json=welcome_buttons_json,
            default_reminder_buttons_json=reminder_buttons_json,
        )
        record.is_enabled = is_enabled
        record.welcome_message = welcome_message
        record.welcome_buttons_json = welcome_buttons_json
        record.reminder_enabled = reminder_enabled
        record.reminder_delay_minutes = reminder_delay_minutes
        record.reminder_message = reminder_message
        record.reminder_buttons_json = reminder_buttons_json
        record.updated_at = datetime.now(timezone.utc)
        await self.session.commit()
        await self.session.refresh(record)
        return record

    async def record_webhook_event_if_new(
        self,
        *,
        instagram_account_id: str,
        message_id: str,
        instagram_scoped_user_id: str,
    ) -> bool:
        """Persist Meta message_id atomically; return False if already processed."""
        event = AutoDmWebhookEventRecord(
            id=generate_prefixed_id("admw"),
            instagram_account_id=instagram_account_id,
            message_id=message_id,
            instagram_scoped_user_id=instagram_scoped_user_id,
            received_at=datetime.now(timezone.utc),
        )
        try:
            async with self.session.begin_nested():
                self.session.add(event)
                await self.session.flush()
            return True
        except IntegrityError:
            return False

    async def get_or_create_user_state_locked(
        self,
        *,
        instagram_account_id: str,
        instagram_scoped_user_id: str,
        inbound_at: datetime,
    ) -> AutoDmUserStateRecord:
        """Fetch and lock user state row, safely handling concurrent first-time inserts."""
        stmt = (
            select(AutoDmUserStateRecord)
            .where(
                and_(
                    AutoDmUserStateRecord.instagram_account_id == instagram_account_id,
                    AutoDmUserStateRecord.instagram_scoped_user_id
                    == instagram_scoped_user_id,
                )
            )
            .with_for_update()
        )
        existing = (await self.session.execute(stmt)).scalar_one_or_none()
        if existing:
            return existing

        record = AutoDmUserStateRecord(
            id=generate_prefixed_id("admu"),
            instagram_account_id=instagram_account_id,
            instagram_scoped_user_id=instagram_scoped_user_id,
            welcome_message_status="pending",
            reminder_status="none",
            last_inbound_message_at=inbound_at,
        )
        try:
            async with self.session.begin_nested():
                self.session.add(record)
                await self.session.flush()
            return record
        except IntegrityError:
            return (await self.session.execute(stmt)).scalar_one()

    async def create_auto_dm_activity_log(
        self,
        *,
        user_state_id: str,
        instagram_account_id: str,
        instagram_scoped_user_id: str,
        sender_name: str | None = None,
        event_type: str,
        status: str,
        message_type: str | None = None,
        message_id: str | None = None,
        error_message: str | None = None,
        sent_at: datetime | None = None,
    ) -> AutoDmActivityLogRecord:
        log = AutoDmActivityLogRecord(
            id=generate_prefixed_id("adml"),
            user_state_id=user_state_id,
            instagram_account_id=instagram_account_id,
            instagram_scoped_user_id=instagram_scoped_user_id,
            sender_name=sender_name,
            event_type=event_type,
            message_type=message_type,
            message_id=message_id,
            status=status,
            error_message=error_message,
            sent_at=sent_at,
        )
        self.session.add(log)
        return log

    async def claim_due_auto_dm_reminders(
        self, *, now_utc: datetime, limit: int = 25
    ) -> list[AutoDmUserStateRecord]:
        """Atomically claim due reminders ('scheduled' -> 'processing') across workers."""
        due_ids_stmt = (
            select(AutoDmUserStateRecord.id)
            .where(
                and_(
                    AutoDmUserStateRecord.reminder_status == "scheduled",
                    AutoDmUserStateRecord.reminder_scheduled_at.is_not(None),
                    AutoDmUserStateRecord.reminder_scheduled_at <= now_utc,
                )
            )
            .order_by(AutoDmUserStateRecord.reminder_scheduled_at.asc())
            .limit(limit)
        )
        candidate_ids = list((await self.session.execute(due_ids_stmt)).scalars().all())
        if not candidate_ids:
            return []

        claim_stmt = (
            update(AutoDmUserStateRecord)
            .where(
                and_(
                    AutoDmUserStateRecord.id.in_(candidate_ids),
                    AutoDmUserStateRecord.reminder_status == "scheduled",
                )
            )
            .values(reminder_status="processing", updated_at=now_utc)
            .returning(AutoDmUserStateRecord.id)
        )
        claimed_ids = list((await self.session.execute(claim_stmt)).scalars().all())
        await self.session.commit()
        if not claimed_ids:
            return []

        rows_stmt = select(AutoDmUserStateRecord).where(
            AutoDmUserStateRecord.id.in_(claimed_ids)
        )
        return list((await self.session.execute(rows_stmt)).scalars().all())

    async def list_auto_dm_activity_logs(
        self,
        *,
        instagram_account_id: str,
        limit: int = 20,
        offset: int = 0,
        status_filter: str | None = None,
    ) -> tuple[list[AutoDmActivityLogRecord], int]:
        conditions = [AutoDmActivityLogRecord.instagram_account_id == instagram_account_id]
        if status_filter and status_filter != "all":
            conditions.append(AutoDmActivityLogRecord.status == status_filter)
        where_clause = and_(*conditions)

        total_items = (
            await self.session.execute(
                select(func.count(AutoDmActivityLogRecord.id)).where(where_clause)
            )
        ).scalar_one()

        stmt = (
            select(AutoDmActivityLogRecord)
            .where(where_clause)
            .order_by(AutoDmActivityLogRecord.created_at.desc())
            .offset(offset)
            .limit(limit)
        )
        rows = list((await self.session.execute(stmt)).scalars().all())
        return rows, int(total_items or 0)

    async def purge_old_auto_dm_logs(
        self, *, retention_days: int = 30, now_utc: datetime | None = None
    ) -> tuple[int, int]:
        """Safely delete audit logs & webhook dedup events older than retention_days.

        NEVER deletes AutoDmUserStateRecord so one-time welcome enforcement remains permanent.
        """
        cutoff = (now_utc or datetime.now(timezone.utc)) - timedelta(days=retention_days)
        del_logs = await self.session.execute(
            delete(AutoDmActivityLogRecord).where(
                AutoDmActivityLogRecord.created_at < cutoff
            )
        )
        del_webhooks = await self.session.execute(
            delete(AutoDmWebhookEventRecord).where(
                AutoDmWebhookEventRecord.received_at < cutoff
            )
        )
        await self.session.commit()
        return int(del_logs.rowcount or 0), int(del_webhooks.rowcount or 0)

    # ------------------------------------------------------------------
    # Instagram Comment-to-DM Repository
    # ------------------------------------------------------------------

    async def get_comment_dm_rule(
        self, *, instagram_account_id: str, media_id: str
    ) -> Optional[CommentDmRuleRecord]:
        stmt = select(CommentDmRuleRecord).where(
            and_(
                CommentDmRuleRecord.instagram_account_id == instagram_account_id,
                CommentDmRuleRecord.media_id == media_id,
            )
        )
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def list_comment_dm_rules(
        self, *, instagram_account_id: str
    ) -> list[CommentDmRuleRecord]:
        stmt = (
            select(CommentDmRuleRecord)
            .where(CommentDmRuleRecord.instagram_account_id == instagram_account_id)
            .order_by(CommentDmRuleRecord.updated_at.desc())
        )
        return list((await self.session.execute(stmt)).scalars().all())

    async def upsert_comment_dm_rule(
        self,
        *,
        instagram_account_id: str,
        media_id: str,
        is_enabled: bool,
        trigger_mode: str,
        match_type: str,
        keywords_json: str,
        include_replies: bool,
        dm_message: str,
        resources_json: str,
        public_reply_enabled: bool = False,
        public_reply_messages_json: str = "[]",
        media_caption_preview: str | None = None,
        media_thumbnail_url: str | None = None,
        media_permalink: str | None = None,
        media_published_at: datetime | None = None,
    ) -> CommentDmRuleRecord:
        existing = await self.get_comment_dm_rule(
            instagram_account_id=instagram_account_id, media_id=media_id
        )
        if existing:
            existing.is_enabled = is_enabled
            existing.trigger_mode = trigger_mode
            existing.match_type = match_type
            existing.keywords_json = keywords_json
            existing.include_replies = include_replies
            existing.dm_message = dm_message
            existing.resources_json = resources_json
            existing.public_reply_enabled = public_reply_enabled
            existing.public_reply_messages_json = public_reply_messages_json
            if media_caption_preview is not None:
                existing.media_caption_preview = media_caption_preview
            if media_thumbnail_url is not None:
                existing.media_thumbnail_url = media_thumbnail_url
            if media_permalink is not None:
                existing.media_permalink = media_permalink
            if media_published_at is not None:
                existing.media_published_at = media_published_at
            existing.updated_at = datetime.now(timezone.utc)
            await self.session.commit()
            await self.session.refresh(existing)
            return existing

        record = CommentDmRuleRecord(
            id=generate_prefixed_id("cdmr"),
            instagram_account_id=instagram_account_id,
            media_id=media_id,
            media_caption_preview=media_caption_preview,
            media_thumbnail_url=media_thumbnail_url,
            media_permalink=media_permalink,
            media_published_at=media_published_at,
            is_enabled=is_enabled,
            trigger_mode=trigger_mode,
            match_type=match_type,
            keywords_json=keywords_json,
            include_replies=include_replies,
            dm_message=dm_message,
            resources_json=resources_json,
            public_reply_enabled=public_reply_enabled,
            public_reply_messages_json=public_reply_messages_json,
        )
        self.session.add(record)
        await self.session.commit()
        await self.session.refresh(record)
        return record

    async def set_comment_dm_rule_enabled(
        self, *, instagram_account_id: str, media_id: str, is_enabled: bool
    ) -> Optional[CommentDmRuleRecord]:
        existing = await self.get_comment_dm_rule(
            instagram_account_id=instagram_account_id, media_id=media_id
        )
        if not existing:
            return None
        existing.is_enabled = is_enabled
        existing.updated_at = datetime.now(timezone.utc)
        await self.session.commit()
        await self.session.refresh(existing)
        return existing

    async def enqueue_comment_dm_delivery(
        self,
        *,
        rule_id: str,
        instagram_account_id: str,
        media_id: str,
        comment_id: str,
        commenter_igsid: str,
        commenter_username: str | None,
        comment_text: str,
        parent_comment_id: str | None,
        comment_timestamp: datetime,
        matched_keyword: str | None,
        message_snapshot: str,
        resources_snapshot_json: str,
        public_reply_snapshot: str | None = None,
    ) -> Optional[CommentDmDeliveryRecord]:
        """Insert queued delivery atomically; return None if comment_id already exists."""
        record = CommentDmDeliveryRecord(
            id=generate_prefixed_id("cdmd"),
            rule_id=rule_id,
            instagram_account_id=instagram_account_id,
            media_id=media_id,
            comment_id=comment_id,
            commenter_igsid=commenter_igsid,
            commenter_username=commenter_username,
            comment_text=comment_text,
            parent_comment_id=parent_comment_id,
            comment_timestamp=comment_timestamp,
            matched_keyword=matched_keyword,
            message_snapshot=message_snapshot,
            resources_snapshot_json=resources_snapshot_json,
            public_reply_snapshot=public_reply_snapshot,
            public_reply_status="pending" if public_reply_snapshot else "none",
            status="queued",
            received_at=datetime.now(timezone.utc),
        )
        try:
            async with self.session.begin_nested():
                self.session.add(record)
                await self.session.flush()
            await self.session.commit()
            await self.session.refresh(record)
            return record
        except IntegrityError:
            return None

    async def claim_due_comment_dm_deliveries(
        self, *, now_utc: datetime, limit: int = 20
    ) -> list[CommentDmDeliveryRecord]:
        """Recover stale processing records and atomically claim due queued deliveries."""
        stale_cutoff = now_utc - timedelta(minutes=5)
        # If worker crashed mid-send (attempt_count >= 1), mark 'uncertain' to prevent duplicate DM!
        await self.session.execute(
            update(CommentDmDeliveryRecord)
            .where(
                and_(
                    CommentDmDeliveryRecord.status == "processing",
                    CommentDmDeliveryRecord.processing_started_at.is_not(None),
                    CommentDmDeliveryRecord.processing_started_at < stale_cutoff,
                    CommentDmDeliveryRecord.attempt_count >= 1,
                )
            )
            .values(
                status="uncertain",
                error_message="Worker restarted during send; marked uncertain to prevent duplicate DM.",
            )
        )
        await self.session.commit()

        due_stmt = (
            select(CommentDmDeliveryRecord.id)
            .where(
                and_(
                    CommentDmDeliveryRecord.status == "queued",
                    or_(
                        CommentDmDeliveryRecord.next_retry_at.is_(None),
                        CommentDmDeliveryRecord.next_retry_at <= now_utc,
                    ),
                )
            )
            .order_by(CommentDmDeliveryRecord.received_at.asc())
            .limit(limit)
        )
        candidate_ids = list((await self.session.execute(due_stmt)).scalars().all())
        if not candidate_ids:
            return []

        claim_stmt = (
            update(CommentDmDeliveryRecord)
            .where(
                and_(
                    CommentDmDeliveryRecord.id.in_(candidate_ids),
                    CommentDmDeliveryRecord.status == "queued",
                )
            )
            .values(
                status="processing",
                processing_started_at=now_utc,
                attempt_count=CommentDmDeliveryRecord.attempt_count + 1,
            )
            .returning(CommentDmDeliveryRecord.id)
        )
        claimed_ids = list((await self.session.execute(claim_stmt)).scalars().all())
        await self.session.commit()
        if not claimed_ids:
            return []

        rows_stmt = select(CommentDmDeliveryRecord).where(
            CommentDmDeliveryRecord.id.in_(claimed_ids)
        )
        return list((await self.session.execute(rows_stmt)).scalars().all())

    async def has_sent_comment_dm_for_user(
        self, *, instagram_account_id: str, commenter_igsid: str
    ) -> bool:
        """True if this commenter already received a Comment-to-DM private reply."""
        stmt = (
            select(CommentDmDeliveryRecord.id)
            .where(
                and_(
                    CommentDmDeliveryRecord.instagram_account_id == instagram_account_id,
                    CommentDmDeliveryRecord.commenter_igsid == commenter_igsid,
                    CommentDmDeliveryRecord.status == "sent",
                )
            )
            .limit(1)
        )
        return (await self.session.execute(stmt)).scalar_one_or_none() is not None

    async def get_comment_dm_sent_counts_by_rule(
        self, *, instagram_account_id: str
    ) -> dict[str, int]:
        stmt = (
            select(
                CommentDmDeliveryRecord.rule_id,
                func.count(CommentDmDeliveryRecord.id),
            )
            .where(
                and_(
                    CommentDmDeliveryRecord.instagram_account_id == instagram_account_id,
                    CommentDmDeliveryRecord.status == "sent",
                )
            )
            .group_by(CommentDmDeliveryRecord.rule_id)
        )
        rows = (await self.session.execute(stmt)).all()
        return {str(rule_id): int(cnt or 0) for rule_id, cnt in rows}

    async def list_comment_dm_deliveries(
        self,
        *,
        instagram_account_id: str,
        limit: int = 20,
        offset: int = 0,
        status_filter: str | None = None,
    ) -> tuple[list[tuple[CommentDmDeliveryRecord, str | None]], int]:
        conditions = [
            CommentDmDeliveryRecord.instagram_account_id == instagram_account_id
        ]
        if status_filter and status_filter != "all":
            conditions.append(CommentDmDeliveryRecord.status == status_filter)
        where_clause = and_(*conditions)

        total_items = (
            await self.session.execute(
                select(func.count(CommentDmDeliveryRecord.id)).where(where_clause)
            )
        ).scalar_one()

        stmt = (
            select(CommentDmDeliveryRecord, CommentDmRuleRecord.media_caption_preview)
            .outerjoin(
                CommentDmRuleRecord,
                CommentDmDeliveryRecord.rule_id == CommentDmRuleRecord.id,
            )
            .where(where_clause)
            .order_by(CommentDmDeliveryRecord.received_at.desc())
            .offset(offset)
            .limit(limit)
        )
        rows = list((await self.session.execute(stmt)).all())
        return [(d, cap) for d, cap in rows], int(total_items or 0)

    async def get_comment_dm_summary_counts(
        self, *, instagram_account_id: str
    ) -> dict[str, int]:
        active_rules = (
            await self.session.execute(
                select(func.count(CommentDmRuleRecord.id)).where(
                    and_(
                        CommentDmRuleRecord.instagram_account_id == instagram_account_id,
                        CommentDmRuleRecord.is_enabled.is_(True),
                    )
                )
            )
        ).scalar_one()
        total_deliveries = (
            await self.session.execute(
                select(func.count(CommentDmDeliveryRecord.id)).where(
                    CommentDmDeliveryRecord.instagram_account_id == instagram_account_id
                )
            )
        ).scalar_one()
        dms_sent = (
            await self.session.execute(
                select(func.count(CommentDmDeliveryRecord.id)).where(
                    and_(
                        CommentDmDeliveryRecord.instagram_account_id == instagram_account_id,
                        CommentDmDeliveryRecord.status == "sent",
                    )
                )
            )
        ).scalar_one()
        failed_or_uncertain = (
            await self.session.execute(
                select(func.count(CommentDmDeliveryRecord.id)).where(
                    and_(
                        CommentDmDeliveryRecord.instagram_account_id == instagram_account_id,
                        CommentDmDeliveryRecord.status.in_(["failed", "uncertain"]),
                    )
                )
            )
        ).scalar_one()
        return {
            "active_rules": int(active_rules or 0),
            "total_deliveries": int(total_deliveries or 0),
            "dms_sent": int(dms_sent or 0),
            "failed_or_uncertain": int(failed_or_uncertain or 0),
        }

    async def purge_old_comment_dm_deliveries(
        self, *, retention_days: int = 30, now_utc: datetime | None = None
    ) -> int:
        """Delete Comment-to-DM delivery logs older than retention_days (rules are preserved)."""
        cutoff = (now_utc or datetime.now(timezone.utc)) - timedelta(days=retention_days)
        res = await self.session.execute(
            delete(CommentDmDeliveryRecord).where(
                and_(
                    CommentDmDeliveryRecord.received_at < cutoff,
                    CommentDmDeliveryRecord.status.notin_(["queued", "processing"]),
                )
            )
        )
        await self.session.commit()
        return int(res.rowcount or 0)

    async def get_auto_dm_summary_counts(
        self, *, instagram_account_id: str
    ) -> dict[str, int]:
        total_users = (
            await self.session.execute(
                select(func.count(AutoDmUserStateRecord.id)).where(
                    AutoDmUserStateRecord.instagram_account_id == instagram_account_id
                )
            )
        ).scalar_one()
        welcomes_sent = (
            await self.session.execute(
                select(func.count(AutoDmUserStateRecord.id)).where(
                    and_(
                        AutoDmUserStateRecord.instagram_account_id == instagram_account_id,
                        AutoDmUserStateRecord.welcome_message_status == "sent",
                    )
                )
            )
        ).scalar_one()
        reminders_pending = (
            await self.session.execute(
                select(func.count(AutoDmUserStateRecord.id)).where(
                    and_(
                        AutoDmUserStateRecord.instagram_account_id == instagram_account_id,
                        AutoDmUserStateRecord.reminder_status == "scheduled",
                    )
                )
            )
        ).scalar_one()
        reminders_sent = (
            await self.session.execute(
                select(func.count(AutoDmUserStateRecord.id)).where(
                    and_(
                        AutoDmUserStateRecord.instagram_account_id == instagram_account_id,
                        AutoDmUserStateRecord.reminder_status == "sent",
                    )
                )
            )
        ).scalar_one()
        return {
            "total_users": int(total_users or 0),
            "welcomes_sent": int(welcomes_sent or 0),
            "reminders_pending": int(reminders_pending or 0),
            "reminders_sent": int(reminders_sent or 0),
        }

    # ------------------------------------------------------------------
    # Audience Demographics & Daily Follower Snapshots
    # ------------------------------------------------------------------

    async def upsert_audience_demographic_snapshot(
        self,
        *,
        ig_user_id: str,
        snapshot_date: str,
        audience_type: str,
        timeframe: str,
        breakdown: str,
        items: list[dict[str, Any]],
        total_count: int,
    ) -> AudienceDemographicSnapshot:
        stmt = select(AudienceDemographicSnapshot).where(
            and_(
                AudienceDemographicSnapshot.ig_user_id == ig_user_id,
                AudienceDemographicSnapshot.snapshot_date == snapshot_date,
                AudienceDemographicSnapshot.audience_type == audience_type,
                AudienceDemographicSnapshot.timeframe == timeframe,
                AudienceDemographicSnapshot.breakdown == breakdown,
            )
        )
        rec = (await self.session.execute(stmt)).scalar_one_or_none()
        payload = json.dumps(items, ensure_ascii=False)
        now = datetime.now(timezone.utc)
        if rec:
            rec.data_json = payload
            rec.total_count = int(total_count)
            rec.fetched_at = now
        else:
            rec = AudienceDemographicSnapshot(
                ig_user_id=ig_user_id,
                snapshot_date=snapshot_date,
                audience_type=audience_type,
                timeframe=timeframe,
                breakdown=breakdown,
                data_json=payload,
                total_count=int(total_count),
                fetched_at=now,
            )
            self.session.add(rec)
        await self.session.commit()
        await self.session.refresh(rec)
        return rec

    async def get_latest_audience_demographics(
        self,
        *,
        audience_type: str,
        timeframe: str,
        ig_user_id: str | None = None,
    ) -> dict[str, Any]:
        result: dict[str, Any] = {
            "age": [],
            "gender": [],
            "city": [],
            "country": [],
            "total_count": 0,
            "fetched_at": None,
        }
        latest_ts: datetime | None = None
        for breakdown in ("age", "gender", "city", "country"):
            conds = [
                AudienceDemographicSnapshot.audience_type == audience_type,
                AudienceDemographicSnapshot.timeframe == timeframe,
                AudienceDemographicSnapshot.breakdown == breakdown,
            ]
            if ig_user_id:
                conds.append(AudienceDemographicSnapshot.ig_user_id == ig_user_id)
            stmt = (
                select(AudienceDemographicSnapshot)
                .where(and_(*conds))
                .order_by(
                    AudienceDemographicSnapshot.snapshot_date.desc(),
                    AudienceDemographicSnapshot.fetched_at.desc(),
                )
                .limit(1)
            )
            row = (await self.session.execute(stmt)).scalar_one_or_none()
            if row:
                try:
                    result[breakdown] = json.loads(row.data_json or "[]")
                except Exception:
                    result[breakdown] = []
                if breakdown == "age":
                    result["total_count"] = int(row.total_count or 0)
                if row.fetched_at and (latest_ts is None or row.fetched_at > latest_ts):
                    latest_ts = row.fetched_at
        result["fetched_at"] = latest_ts.isoformat() if latest_ts else None
        return result

    async def get_audience_last_fetched_at(
        self, *, ig_user_id: str, audience_type: str, timeframe: str
    ) -> datetime | None:
        stmt = (
            select(func.max(AudienceDemographicSnapshot.fetched_at))
            .where(
                and_(
                    AudienceDemographicSnapshot.ig_user_id == ig_user_id,
                    AudienceDemographicSnapshot.audience_type == audience_type,
                    AudienceDemographicSnapshot.timeframe == timeframe,
                )
            )
        )
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def upsert_daily_follower_snapshot(
        self,
        *,
        ig_user_id: str,
        snapshot_date: str,
        followers_count: int,
        media_count: int,
    ) -> DailyFollowerSnapshot:
        stmt = select(DailyFollowerSnapshot).where(
            and_(
                DailyFollowerSnapshot.ig_user_id == ig_user_id,
                DailyFollowerSnapshot.snapshot_date == snapshot_date,
            )
        )
        rec = (await self.session.execute(stmt)).scalar_one_or_none()
        now = datetime.now(timezone.utc)
        if rec:
            rec.followers_count = int(followers_count)
            rec.media_count = int(media_count)
            rec.fetched_at = now
        else:
            rec = DailyFollowerSnapshot(
                ig_user_id=ig_user_id,
                snapshot_date=snapshot_date,
                followers_count=int(followers_count),
                media_count=int(media_count),
                fetched_at=now,
            )
            self.session.add(rec)
        await self.session.commit()
        await self.session.refresh(rec)
        return rec

    async def get_follower_growth_deltas(
        self, *, ig_user_id: str | None = None
    ) -> dict[str, int | None]:
        conds = []
        if ig_user_id:
            conds.append(DailyFollowerSnapshot.ig_user_id == ig_user_id)
        stmt = select(DailyFollowerSnapshot)
        if conds:
            stmt = stmt.where(and_(*conds))
        stmt = stmt.order_by(DailyFollowerSnapshot.snapshot_date.desc()).limit(35)
        rows = (await self.session.execute(stmt)).scalars().all()
        if not rows:
            return {"delta_7d": None, "delta_30d": None}
        latest = rows[0]
        latest_date = datetime.strptime(latest.snapshot_date, "%Y-%m-%d").date()

        def _delta_for_days(days: int) -> int | None:
            cutoff = latest_date - timedelta(days=days)
            candidates = [
                r
                for r in rows
                if datetime.strptime(r.snapshot_date, "%Y-%m-%d").date() <= cutoff
            ]
            if not candidates:
                return None
            return int(latest.followers_count - candidates[0].followers_count)

        return {"delta_7d": _delta_for_days(7), "delta_30d": _delta_for_days(30)}

    # ------------------------------------------------------------------
    # Event-Driven Worker Next-Due Queries (Indexed MIN() for smart sleep)
    # ------------------------------------------------------------------

    async def get_next_due_comment_dm_at(self) -> datetime | None:
        """Return earliest due/retry timestamp for queued Comment-to-DM deliveries."""
        # If any queued row has no retry delay (next_retry_at IS NULL), it is due immediately.
        immediate_stmt = (
            select(CommentDmDeliveryRecord.id)
            .where(
                and_(
                    CommentDmDeliveryRecord.status == "queued",
                    CommentDmDeliveryRecord.next_retry_at.is_(None),
                )
            )
            .limit(1)
        )
        if (await self.session.execute(immediate_stmt)).scalar_one_or_none() is not None:
            return datetime.now(timezone.utc)

        retry_stmt = select(func.min(CommentDmDeliveryRecord.next_retry_at)).where(
            and_(
                CommentDmDeliveryRecord.status.in_(["queued", "retry"]),
                CommentDmDeliveryRecord.next_retry_at.is_not(None),
            )
        )
        return (await self.session.execute(retry_stmt)).scalar_one_or_none()

    async def get_next_due_dm_reminder_at(self) -> datetime | None:
        """Return earliest scheduled reminder timestamp (excluding sent/cancelled/skipped)."""
        stmt = select(func.min(AutoDmUserStateRecord.reminder_scheduled_at)).where(
            and_(
                AutoDmUserStateRecord.reminder_status == "scheduled",
                AutoDmUserStateRecord.reminder_scheduled_at.is_not(None),
            )
        )
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def get_next_scheduled_publish_at(self) -> datetime | None:
        """Return earliest upcoming scheduled Instagram publish timestamp."""
        stmt = select(func.min(GenerationRecord.scheduled_publish_at)).where(
            and_(
                GenerationRecord.scheduled_publish_at.is_not(None),
                GenerationRecord.ig_publish_status.notin_(
                    ["published", "failed", "publishing", "cancelled"]
                ),
            )
        )
        return (await self.session.execute(stmt)).scalar_one_or_none()
