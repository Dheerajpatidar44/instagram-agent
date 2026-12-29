"""Additive REST API endpoints powering the web dashboard without altering Telegram workflows."""

import json
from datetime import datetime, timezone
from typing import Any, Optional

from fastapi import APIRouter, Depends, File, Form, Query, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.auth import require_admin_auth
from app.config import get_settings
from app.database.repository import GenerationRepository
from app.database.session import get_db_session
from app.schemas.auto_dm import (
    AutoDmActivityResponse,
    AutoDmSettingsResponse,
    UpdateAutoDmSettingsRequest,
)
from app.schemas.comment_dm import (
    CommentDmActivityResponse,
    CommentDmRuleConfig,
    InstagramPostsPageResponse,
    ToggleCommentDmRuleRequest,
    UpsertCommentDmRuleRequest,
)
from app.schemas.poll import GeneratePollsRequest, TogglePollPostedRequest
from app.schemas.strategist import (
    AutonomousIdeasRequest,
    EditSlideImageRequest,
    RefineAutonomousDraftRequest,
    RepurposeGenerationRequest,
)
from app.services.auto_dm_service import AutoDmService
from app.services.carousel_research_service import CarouselResearchService
from app.services.comment_dm_service import CommentDmService
from app.services.idea_review_service import IdeaReviewService
from app.services.instagram_insights_service import InstagramInsightsService
from app.services.learning_story_service import LearningStoryService
from app.services.news_research_service import IST_TZ
from app.services.poll_service import PollService
from app.services.strategist_service import StrategistService
from app.utils.errors import ConflictAppError, NotFoundAppError, ValidationAppError
from app.utils.logging import get_logger
from app.workers.insights_sync_worker import get_insights_sync_worker

logger = get_logger(__name__)

router = APIRouter(
    prefix="/api/dashboard",
    tags=["dashboard"],
    dependencies=[Depends(require_admin_auth)],
)


class LearningDigestRequest(BaseModel):
    topic_hint: Optional[str] = None


class LearningCustomRequest(BaseModel):
    topic_hint: str = Field(..., min_length=2, max_length=240)


class LearningEditRequest(BaseModel):
    instruction: str = Field(..., min_length=2, max_length=1000)


class CarouselDraftRequest(BaseModel):
    topic_hint: Optional[str] = None


class CarouselEditScriptRequest(BaseModel):
    instruction: str = Field(..., min_length=2, max_length=1500)
    target_slide_number: Optional[int] = Field(default=None, ge=1, le=10)


class CarouselRewriteCaptionRequest(BaseModel):
    instruction: str = Field(
        default="Write a punchy, engaging Instagram caption with relevant hashtags.",
        min_length=2,
        max_length=1000,
    )


class IdeaReviewRequest(BaseModel):
    idea: str = Field(..., min_length=3, max_length=2000)


class ScheduleStoryRequest(BaseModel):
    scheduled_at_iso: str = Field(
        ..., description="ISO-8601 datetime string (timezone-aware recommended, or treated as IST)."
    )


class UpdateCaptionRequest(BaseModel):
    caption: str = Field(..., max_length=2200)


@router.get("/status")
async def get_dashboard_status(
    session: AsyncSession = Depends(get_db_session),
) -> dict[str, Any]:
    """Return extended automation, scheduler, presenter asset, and queue counts."""
    settings = get_settings()
    repo = GenerationRepository(session)
    scheduled = await repo.list_scheduled_generations()
    generations, total_projects = await repo.list_generations(limit=5, offset=0)
    digests, total_digests = await repo.list_news_digests(limit=1, offset=0)

    has_wrong = settings.resolve_carousel_wrong_person_path() is not None
    has_right = settings.resolve_carousel_right_person_path() is not None

    if settings.instagram_enabled and settings.has_instagram_config:
        ig_state = "configured"
        ig_label = "Enabled & Configured"
    elif settings.dev_mock_mode:
        ig_state = "mock"
        ig_label = "Dev Mock Mode"
    else:
        ig_state = "disabled"
        ig_label = "Disabled / Missing Token"

    return {
        "server_time_ist": datetime.now(IST_TZ).strftime("%Y-%m-%d %H:%M IST"),
        "daily_news_scheduler": {
            "enabled": settings.daily_news_scheduler_enabled,
            "time_ist": settings.daily_news_time_ist,
        },
        "learning_story_scheduler": {
            "enabled": settings.learning_story_scheduler_enabled,
            "time_ist": settings.learning_story_time_ist,
        },
        "instagram_publisher": {
            "state": ig_state,
            "label": ig_label,
        },
        "carousel_assets": {
            "ready": has_wrong and has_right,
            "has_wrong_pose": has_wrong,
            "has_right_pose": has_right,
            "slide_count": settings.default_carousel_slide_count,
        },
        "telegram_enabled": settings.telegram_enabled and settings.has_telegram_config,
        "news_freshness_hours": settings.news_freshness_hours,
        "counts": {
            "scheduled_count": len(scheduled),
            "total_projects": total_projects,
            "total_digests": total_digests,
        },
        "latest_digest_date": digests[0].digest_date if digests else None,
        "recent_projects": [
            {
                "generation_id": g.id,
                "original_input": g.original_input,
                "content_type": g.content_type,
                "status": g.status,
                "ig_publish_status": g.ig_publish_status,
                "trigger_source": g.trigger_source,
                "created_at": g.created_at.isoformat() if g.created_at else None,
            }
            for g in generations
        ],
    }


# ------------------------------------------------------------------
# Learning Stories (mirrors /learn)
# ------------------------------------------------------------------

@router.get("/learning/digests/latest")
async def get_latest_learning_digest(
    session: AsyncSession = Depends(get_db_session),
) -> dict[str, Any]:
    """Return the most recently persisted Top-5 Learning Story digest."""
    repo = GenerationRepository(session)
    rec = await repo.get_latest_learning_digest()
    if not rec:
        return {"digest": None}
    topics = json.loads(rec.topics_json or "[]")
    selected_ranks_set: set[int] = set()
    if rec.selected_rank:
        selected_ranks_set.add(int(rec.selected_rank))
    for t in topics:
        if t.get("selected"):
            selected_ranks_set.add(int(t.get("rank", 0)))

    # Also match existing learning_story generations by title so previously created topics stay marked.
    recent_gens, _ = await repo.list_generations(content_type="story", limit=100, offset=0)
    learning_gens = [
        (g.id, (g.original_input or "").lower())
        for g in recent_gens
        if g.trigger_source == "learning_story"
    ]
    selected_generation_by_rank: dict[str, str] = {}
    for t in topics:
        rank_int = int(t.get("rank", 0))
        title = str(t.get("topic_title") or t.get("title") or "").strip().lower()
        if not title:
            continue
        matched_gen = next((gid for gid, inp in learning_gens if title in inp), None)
        if matched_gen:
            selected_ranks_set.add(rank_int)
            selected_generation_by_rank[str(rank_int)] = matched_gen

    return {
        "digest": {
            "digest_id": rec.id,
            "digest_date": rec.digest_date,
            "selected_rank": rec.selected_rank,
            "selected_ranks": sorted(r for r in selected_ranks_set if r > 0),
            "selected_generation_by_rank": selected_generation_by_rank,
            "topics": topics,
        }
    }


@router.post("/learning/digest")
async def create_learning_digest(
    body: Optional[LearningDigestRequest] = None,
) -> dict[str, Any]:
    """Research Top-5 Learning Story topics and persist the digest."""
    service = LearningStoryService(settings=get_settings())
    rec, candidates = await service.create_learning_digest(
        trigger_source="web_ui",
        topic_hint=(body.topic_hint.strip() if body and body.topic_hint else None),
    )
    return {
        "digest_id": rec.id,
        "digest_date": rec.digest_date,
        "topics": [c.model_dump(mode="json") for c in candidates],
    }


@router.post("/learning/digests/{digest_id}/items/{rank}/generate")
async def generate_learning_from_digest(
    digest_id: str,
    rank: int,
) -> dict[str, Any]:
    """Generate a 9:16 Learning Story from a selected Top-5 digest item."""
    service = LearningStoryService(settings=get_settings())
    gen_id, topic, visual_plan, _img_bytes = await service.generate_story_from_digest_rank(
        digest_id=digest_id,
        rank=rank,
    )
    return {
        "generation_id": gen_id,
        "topic": topic.model_dump(mode="json"),
        "layout_concept": visual_plan.layout_concept,
    }


@router.post("/learning/custom")
async def generate_learning_custom_topic(
    body: LearningCustomRequest,
) -> dict[str, Any]:
    """Generate a 9:16 Learning Story directly from a custom topic."""
    service = LearningStoryService(settings=get_settings())
    gen_id, topic, visual_plan, _img_bytes = await service.generate_story_for_custom_topic(
        topic_hint=body.topic_hint.strip(),
    )
    return {
        "generation_id": gen_id,
        "topic": topic.model_dump(mode="json"),
        "layout_concept": visual_plan.layout_concept,
    }


@router.post("/learning/{generation_id}/edit")
async def edit_learning_story(
    generation_id: str,
    body: LearningEditRequest,
) -> dict[str, Any]:
    """Edit an existing Learning Story image using plain-English instructions."""
    service = LearningStoryService(settings=get_settings())
    new_gen_id, topic, visual_plan, _img_bytes = await service.edit_story_image(
        generation_id,
        edit_instruction=body.instruction.strip(),
    )
    return {
        "generation_id": new_gen_id,
        "topic": topic.model_dump(mode="json"),
        "layout_concept": visual_plan.layout_concept,
    }


@router.post("/learning/{generation_id}/regenerate")
async def regenerate_learning_story(generation_id: str) -> dict[str, Any]:
    """Regenerate a brand-new visual layout for an existing Learning Story topic."""
    service = LearningStoryService(settings=get_settings())
    new_gen_id, topic, visual_plan, _img_bytes = await service.regenerate_story_design(
        generation_id,
    )
    return {
        "generation_id": new_gen_id,
        "topic": topic.model_dump(mode="json"),
        "layout_concept": visual_plan.layout_concept,
    }


# ------------------------------------------------------------------
# Comparison Carousels (mirrors /carousel)
# ------------------------------------------------------------------

@router.post("/carousels/draft")
async def create_carousel_draft(
    body: Optional[CarouselDraftRequest] = None,
) -> dict[str, Any]:
    """Research a 10-slide comparison Carousel draft BEFORE rendering PNGs."""
    service = CarouselResearchService(settings=get_settings())
    gen_id, script = await service.create_carousel_draft(
        topic_hint=(body.topic_hint.strip() if body and body.topic_hint else None),
    )
    return {
        "generation_id": gen_id,
        "script": script.model_dump(mode="json"),
        "formatted_caption": service.format_instagram_caption(script),
    }


@router.get("/carousels/{generation_id}/draft")
async def get_carousel_draft(
    generation_id: str,
    session: AsyncSession = Depends(get_db_session),
) -> dict[str, Any]:
    """Fetch persisted comparison Carousel script draft and metadata."""
    repo = GenerationRepository(session)
    rec = await repo.get_generation(generation_id)
    if not rec:
        raise NotFoundAppError(f"Carousel '{generation_id}' not found.")
    script_data = None
    if rec.plans_json:
        try:
            blob = json.loads(rec.plans_json)
            script_data = blob.get("carousel_comparison") or (
                blob.get("content_plan") or {}
            ).get("carousel_comparison")
        except Exception:
            script_data = None
    return {
        "generation_id": rec.id,
        "status": rec.status,
        "approval_status": rec.approval_status,
        "ig_publish_status": rec.ig_publish_status,
        "ig_caption": rec.ig_caption,
        "script": script_data,
    }


@router.post("/carousels/{generation_id}/regenerate-draft")
async def regenerate_carousel_draft(
    generation_id: str,
    body: Optional[CarouselDraftRequest] = None,
) -> dict[str, Any]:
    """Replace an unrendered Carousel draft with a newly researched topic."""
    service = CarouselResearchService(settings=get_settings())
    script = await service.regenerate_carousel_draft(
        generation_id,
        topic_hint=(body.topic_hint.strip() if body and body.topic_hint else None),
    )
    return {
        "generation_id": generation_id,
        "script": script.model_dump(mode="json"),
        "formatted_caption": service.format_instagram_caption(script),
    }


@router.post("/carousels/{generation_id}/edit-script")
async def edit_carousel_script(
    generation_id: str,
    body: CarouselEditScriptRequest,
) -> dict[str, Any]:
    """Edit Carousel slide copy or design spec using plain instructions."""
    service = CarouselResearchService(settings=get_settings())
    updated_script, edit_res = await service.edit_carousel_script(
        generation_id,
        body.instruction.strip(),
        target_slide_number=body.target_slide_number,
    )
    return {
        "generation_id": generation_id,
        "script": updated_script.model_dump(mode="json"),
        "summary": edit_res.change_summary,
        "formatted_caption": service.format_instagram_caption(updated_script),
    }


@router.post("/carousels/{generation_id}/rewrite-caption")
async def rewrite_carousel_caption(
    generation_id: str,
    body: CarouselRewriteCaptionRequest,
) -> dict[str, Any]:
    """Rewrite a Carousel Instagram caption with AI."""
    service = CarouselResearchService(settings=get_settings())
    caption = await service.rewrite_carousel_caption(
        generation_id,
        body.instruction.strip(),
    )
    return {
        "generation_id": generation_id,
        "caption": caption,
    }


@router.post("/carousels/{generation_id}/render")
async def render_carousel_slides(generation_id: str) -> dict[str, Any]:
    """Approve a Carousel draft and render all 10 PNG slides."""
    service = CarouselResearchService(settings=get_settings())
    uris = await service.render_carousel_slides(generation_id)
    return {
        "generation_id": generation_id,
        "rendered_count": len(uris),
        "image_uris": uris,
    }


@router.post("/generations/{generation_id}/caption")
async def update_generation_caption(
    generation_id: str,
    body: UpdateCaptionRequest,
    session: AsyncSession = Depends(get_db_session),
) -> dict[str, Any]:
    """Save a manually edited Instagram caption on any generation."""
    repo = GenerationRepository(session)
    rec = await repo.get_generation(generation_id)
    if not rec:
        raise NotFoundAppError(f"Generation '{generation_id}' not found.")
    if rec.ig_publish_status == "published":
        raise ConflictAppError("Already published to Instagram. Caption editing is locked.")
    await repo.update_generation_automation(generation_id, ig_caption=body.caption.strip())
    return {"generation_id": generation_id, "caption": body.caption.strip()}


# ------------------------------------------------------------------
# Idea Review (mirrors /review)
# ------------------------------------------------------------------

@router.post("/idea-review")
async def review_idea(body: IdeaReviewRequest) -> dict[str, Any]:
    """Evaluate a content idea against past Instagram performance and history."""
    service = IdeaReviewService(settings=get_settings())
    review_id, result = await service.review_idea(body.idea.strip())
    return {
        "review_id": review_id,
        "idea": body.idea.strip(),
        "result": result.model_dump(mode="json"),
    }


# ------------------------------------------------------------------
# Scheduled Stories Queue (mirrors /scheduled)
# ------------------------------------------------------------------

@router.get("/scheduled")
async def list_scheduled_stories(
    session: AsyncSession = Depends(get_db_session),
) -> dict[str, Any]:
    """List upcoming scheduled Instagram Stories."""
    repo = GenerationRepository(session)
    items = await repo.list_scheduled_generations()
    return {
        "items": [
            {
                "generation_id": item.id,
                "content_type": item.content_type,
                "trigger_source": item.trigger_source,
                "original_input": item.original_input,
                "scheduled_publish_at_utc": (
                    item.scheduled_publish_at.isoformat()
                    if item.scheduled_publish_at
                    else None
                ),
                "scheduled_publish_at_ist": (
                    item.scheduled_publish_at.astimezone(IST_TZ).strftime(
                        "%Y-%m-%d %H:%M IST"
                    )
                    if item.scheduled_publish_at
                    else None
                ),
                "ig_publish_status": item.ig_publish_status,
            }
            for item in items
        ],
        "total": len(items),
    }


@router.post("/generations/{generation_id}/schedule")
async def schedule_story(
    generation_id: str,
    body: ScheduleStoryRequest,
    session: AsyncSession = Depends(get_db_session),
) -> dict[str, Any]:
    """Schedule a completed Story for Instagram publishing."""
    try:
        raw = body.scheduled_at_iso.strip().replace("Z", "+00:00")
        parsed = datetime.fromisoformat(raw)
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=IST_TZ)
        utc_dt = parsed.astimezone(timezone.utc)
    except Exception as exc:
        raise ValidationAppError("Invalid date/time format. Please pick a valid future IST time.") from exc

    if utc_dt <= datetime.now(timezone.utc):
        raise ValidationAppError("Scheduled time must be in the future.")

    repo = GenerationRepository(session)
    rec = await repo.get_generation(generation_id)
    if not rec:
        raise NotFoundAppError(f"Generation '{generation_id}' not found.")
    if rec.ig_publish_status == "published":
        raise ConflictAppError("This generation is already published to Instagram.")

    await repo.schedule_generation(generation_id, scheduled_publish_at=utc_dt)
    try:
        from app.workers.scheduled_publish_worker import get_scheduled_publish_worker

        get_scheduled_publish_worker().wake()
    except Exception as exc:
        logger.warning("Failed to wake scheduled publish worker after schedule: %s", exc)
    return {
        "generation_id": generation_id,
        "scheduled_publish_at_utc": utc_dt.isoformat(),
        "scheduled_publish_at_ist": utc_dt.astimezone(IST_TZ).strftime("%Y-%m-%d %H:%M IST"),
    }


@router.delete("/generations/{generation_id}/schedule")
async def cancel_scheduled_story(
    generation_id: str,
    session: AsyncSession = Depends(get_db_session),
) -> dict[str, Any]:
    """Cancel a previously scheduled Story."""
    repo = GenerationRepository(session)
    ok = await repo.cancel_scheduled_generation(generation_id)
    if not ok:
        raise NotFoundAppError(f"No scheduled generation found for '{generation_id}'.")
    try:
        from app.workers.scheduled_publish_worker import get_scheduled_publish_worker

        get_scheduled_publish_worker().wake()
    except Exception as exc:
        logger.warning("Failed to wake scheduled publish worker after cancel: %s", exc)
    return {"generation_id": generation_id, "cancelled": True}


# ------------------------------------------------------------------
# Insights (mirrors /insights)
# ------------------------------------------------------------------

class UpdateInsightDomainRequest(BaseModel):
    domain: str = Field(..., min_length=2, max_length=64)


@router.get("/insights")
async def get_insights(
    force_sync: bool = Query(default=False),
    media_format: Optional[str] = Query(default=None),
    source_origin: Optional[str] = Query(default=None),
    domain: Optional[str] = Query(default=None),
    days: Optional[int] = Query(default=None),
    sort_by: str = Query(default="reach"),
    posts_limit: int = Query(default=20, ge=1, le=100),
    posts_offset: int = Query(default=0, ge=0),
    trend_granularity: str = Query(default="weekly"),
) -> dict[str, Any]:
    """Return non-blocking PostgreSQL IOTA Growth Insights across all feed formats."""
    settings = get_settings()
    if force_sync:
        get_insights_sync_worker(settings).trigger_now()

    service = InstagramInsightsService(settings=settings)
    growth = await service.get_growth_insights(
        media_format=media_format,
        source_origin=source_origin,
        domain=domain,
        days=days,
        sort_by=sort_by,
        maturity_hours=168,
        posts_limit=posts_limit,
        posts_offset=posts_offset,
        trend_granularity=trend_granularity,
    )
    sync_state = growth.get("sync_state") or {}
    return {
        "insights_mode": growth.get("insights_mode", "none"),
        "total_tracked": growth.get("total_tracked", 0),
        "total_synced_metrics": growth.get("total_synced_metrics", 0),
        "mature_scored_count": growth.get("mature_scored_count", 0),
        "maturity_hours": growth.get("maturity_hours", 168),
        "followers_count": growth.get("followers_count", 0),
        "ig_media_count": growth.get("ig_media_count", 0),
        "total_reach": growth.get("total_reach", 0),
        "total_saves": growth.get("total_saves", 0),
        "total_shares": growth.get("total_shares", 0),
        "period_deltas": growth.get("period_deltas", {}),
        "available_topics": growth.get("available_topics", []),
        "trend_series": growth.get("trend_series", []),
        "sync_warning": sync_state.get("last_error"),
        "last_synced_at": sync_state.get("last_sync_completed_at"),
        "sync_state": sync_state,
        "format_comparison": growth.get("format_comparison", {}),
        "source_comparison": growth.get("source_comparison", {}),
        "key_insights": growth.get("key_insights", []),
        "domain_rankings": growth.get("domain_rankings", []),
        "top_posts_total": growth.get("top_posts_total", 0),
        "top_posts": [
            {
                "media_id": p["ig_media_id"],
                "title": p["topic_title"],
                "domain": p["domain"],
                "domain_override": p.get("domain_override"),
                "normalized_format": p["normalized_format"],
                "source_origin": p["source_origin"],
                "thumbnail_url": p.get("thumbnail_url"),
                "score": round(float(p["engagement_score"]), 2),
                "reach": int(p["reach"] or 0),
                "views": int(p["views"] or 0),
                "saved": int(p["saved"] or 0),
                "shares": int(p["shares"] or 0),
                "likes": int(p["likes"] or 0),
                "comments": int(p["comments"] or 0),
                "save_rate_pct": p["save_rate_pct"],
                "share_rate_pct": p["share_rate_pct"],
                "permalink": p.get("permalink"),
                "published_at": p.get("published_at"),
            }
            for p in (growth.get("top_posts") or [])
        ],
        "recent_posts": growth.get("recent_posts", []),
    }


@router.get("/insights/audience")
async def get_dashboard_audience_insights(
    audience_type: str = Query(default="follower"),
    timeframe: str = Query(default="this_month"),
    force_sync: bool = Query(default=False),
) -> dict[str, Any]:
    """Return cached Instagram audience demographics & geography (age, gender, city, country)."""
    service = InstagramInsightsService(settings=get_settings())
    return await service.get_audience_insights(
        audience_type=audience_type,
        timeframe=timeframe,
        force_sync=force_sync,
    )


@router.post("/insights/sync")
async def trigger_insights_sync() -> dict[str, Any]:
    """Trigger a non-blocking background Instagram Insights discovery & refresh pass."""
    started = get_insights_sync_worker(get_settings()).trigger_now()
    return {
        "started": started,
        "message": (
            "Background Instagram insights sync started."
            if started
            else "Insights sync is already running."
        ),
    }


@router.patch("/insights/{ig_media_id}/domain")
async def update_insight_domain(
    ig_media_id: str,
    body: UpdateInsightDomainRequest,
    session: AsyncSession = Depends(get_db_session),
) -> dict[str, Any]:
    """Manually override/correct a post's domain classification (preserved across future syncs)."""
    repo = GenerationRepository(session)
    updated = await repo.update_insight_domain_override(ig_media_id, body.domain)
    if not updated:
        raise NotFoundAppError(f"Insight record '{ig_media_id}' not found.")
    return {
        "ig_media_id": updated.ig_media_id,
        "domain": updated.domain,
        "domain_override": updated.domain_override,
    }


# ------------------------------------------------------------------
# Story Polls Content Generator
# ------------------------------------------------------------------

@router.get("/polls/latest")
async def get_latest_polls() -> dict[str, Any]:
    """Return the most recently generated Instagram Story poll batch."""
    service = PollService(settings=get_settings())
    batch = await service.get_latest_batch()
    return {"batch": batch.model_dump(mode="json") if batch else None}


@router.post("/polls/generate")
async def generate_polls(body: GeneratePollsRequest) -> dict[str, Any]:
    """Generate a fresh batch of 2-4 option Instagram Story poll questions."""
    service = PollService(settings=get_settings())
    batch = await service.generate_poll_batch(
        topic_hint=body.topic_hint,
        count=body.count,
        option_mode=body.option_mode,
    )
    return {"batch": batch.model_dump(mode="json")}


@router.post("/polls/{batch_id}/items/{poll_index}/posted")
async def toggle_poll_posted(
    batch_id: str,
    poll_index: int,
    body: TogglePollPostedRequest,
) -> dict[str, Any]:
    """Mark a poll item as posted or unposted."""
    service = PollService(settings=get_settings())
    batch = await service.toggle_poll_posted(
        batch_id=batch_id,
        poll_index=poll_index,
        is_posted=body.is_posted,
    )
    return {"batch": batch.model_dump(mode="json")}


@router.post("/polls/{batch_id}/send-telegram")
async def send_polls_to_telegram(batch_id: str) -> dict[str, Any]:
    """Send generated poll batch to the configured Telegram chat for mobile copy-paste."""
    service = PollService(settings=get_settings())
    message_id = await service.send_batch_to_telegram(batch_id)
    return {"batch_id": batch_id, "telegram_message_id": message_id}


# ------------------------------------------------------------------
# Autonomous AI Content Creator
# ------------------------------------------------------------------


@router.post("/creator/ideas")
async def propose_autonomous_ideas(
    body: Optional[AutonomousIdeasRequest] = None,
) -> dict[str, Any]:
    """Think & research independently to propose 3-5 creative Instagram post concepts."""
    service = StrategistService(settings=get_settings())
    ideas = await service.propose_ideas(
        count=body.count if body else 3,
        focus_hint=body.focus_hint if body else None,
    )
    return {"ideas": [idea.model_dump(mode="json") for idea in ideas]}


@router.post("/creator/draft")
async def create_autonomous_draft(
    topic: Optional[str] = Form(default=None),
    preferred_medium: str = Form(default="auto"),
    reference_mode: str = Form(default="auto"),
    reference_roles: Optional[str] = Form(default=None),
    reference_image: Optional[UploadFile] = File(default=None),
    reference_images: Optional[list[UploadFile]] = File(default=None),
) -> dict[str, Any]:
    """Create a free-form autonomous post/carousel plan with optional reference image(s)."""
    medium_val = (
        preferred_medium
        if preferred_medium in ("auto", "single_post", "carousel")
        else "auto"
    )
    if reference_mode not in ("auto", "person", "template"):
        raise ValidationAppError(
            f"Invalid reference_mode '{reference_mode}'. Must be 'auto', 'person', or 'template'."
        )

    uploads: list[UploadFile] = []
    if reference_image is not None and reference_image.filename:
        uploads.append(reference_image)
    if reference_images:
        uploads.extend(f for f in reference_images if f is not None and f.filename)
    if len(uploads) > 4:
        raise ValidationAppError("At most 4 reference images can be uploaded per draft.")

    parsed_roles: list[str] | None = None
    if reference_roles and reference_roles.strip():
        try:
            raw_roles = json.loads(reference_roles)
        except Exception as exc:
            raise ValidationAppError("reference_roles must be a valid JSON array.") from exc
        if not isinstance(raw_roles, list) or any(
            r not in ("auto", "person", "template") for r in raw_roles
        ):
            raise ValidationAppError(
                "Each item in reference_roles must be 'auto', 'person', or 'template'."
            )
        if uploads and len(raw_roles) != len(uploads):
            raise ValidationAppError(
                "reference_roles count must match uploaded reference images."
            )
        parsed_roles = raw_roles

    ref_items: list[tuple[bytes, str]] = []
    for up in uploads:
        raw_ref = await up.read()
        if len(raw_ref) > 10 * 1024 * 1024:
            raise ValidationAppError(f"Reference image '{up.filename}' must be under 10 MB.")
        if raw_ref:
            ref_items.append((raw_ref, up.filename or "reference.png"))

    service = StrategistService(settings=get_settings())
    gen_id, plan, caption, has_ref = await service.create_autonomous_draft(
        topic_or_goal=topic,
        preferred_medium=medium_val,  # type: ignore[arg-type]
        reference_mode=reference_mode,  # type: ignore[arg-type]
        reference_roles=parsed_roles,  # type: ignore[arg-type]
        reference_images=ref_items or None,
    )
    return {
        "generation_id": gen_id,
        "plan": plan.model_dump(mode="json"),
        "formatted_caption": caption,
        "has_reference_image": has_ref,
    }


@router.post("/creator/{generation_id}/refine")
async def refine_autonomous_draft(
    generation_id: str,
    body: RefineAutonomousDraftRequest,
) -> dict[str, Any]:
    """Refine an autonomous creative plan using natural-language instructions."""
    service = StrategistService(settings=get_settings())
    plan, caption = await service.refine_autonomous_draft(
        generation_id, instruction=body.instruction
    )
    return {
        "generation_id": generation_id,
        "plan": plan.model_dump(mode="json"),
        "formatted_caption": caption,
    }


@router.post("/creator/{generation_id}/render")
async def render_autonomous_post(generation_id: str) -> dict[str, Any]:
    """Render all planned visuals using Gemini Image AI + Vision QC."""
    service = StrategistService(settings=get_settings())
    urls = await service.render_autonomous_post(generation_id)
    return {
        "generation_id": generation_id,
        "rendered_count": len(urls),
        "image_uris": urls,
    }


@router.post("/creator/exact-recreate")
async def exact_recreate_single_image(
    reference_image: UploadFile = File(...),
    instruction: Optional[str] = Form(default=None),
    caption: Optional[str] = Form(default=None),
) -> dict[str, Any]:
    """Directly recreate a single image from a reference image, skipping the separate planner LLM step."""
    raw_ref = await reference_image.read()
    if not raw_ref:
        raise ValidationAppError("Please upload a reference image.")
    if len(raw_ref) > 10 * 1024 * 1024:
        raise ValidationAppError("Reference image must be under 10 MB.")
    service = StrategistService(settings=get_settings())
    return await service.create_exact_recreate_post(
        reference_image_bytes=raw_ref,
        reference_filename=reference_image.filename or "reference.png",
        instruction=instruction,
        caption=caption,
    )


@router.post("/creator/{generation_id}/slides/{slide_number}/edit")
async def edit_or_regenerate_creator_slide(
    generation_id: str,
    slide_number: int,
    body: Optional[EditSlideImageRequest] = None,
) -> dict[str, Any]:
    """Edit (with instruction) or cleanly regenerate a single slide without touching other slides."""
    service = StrategistService(settings=get_settings())
    return await service.edit_or_regenerate_slide(
        generation_id=generation_id,
        slide_number=slide_number,
        instruction=body.instruction if body else None,
    )


@router.post("/creator/recreate-carousel", status_code=202)
async def recreate_carousel(
    slides: list[UploadFile] = File(...),
    person_image: Optional[UploadFile] = File(default=None),
    apply_person_to: str = Form(default="cover"),
    global_branding_rule: Optional[str] = Form(default=None),
    slide_instructions: Optional[str] = Form(default=None),
    caption: Optional[str] = Form(default=None),
) -> dict[str, Any]:
    """Recreate a 1–20 slide carousel in exact order with optional person swap & @iotaacademy.in branding."""
    if len(slides) > 20:
        raise ValidationAppError("At most 20 slides are allowed per Carousel Recreate.")
    if apply_person_to not in ("cover", "all", "none"):
        raise ValidationAppError("apply_person_to must be 'cover', 'all', or 'none'.")

    slide_items: list[tuple[bytes, str]] = []
    for up in slides:
        raw = await up.read()
        if not raw:
            continue
        if len(raw) > 10 * 1024 * 1024:
            raise ValidationAppError(f"Slide '{up.filename}' exceeds the 10 MB limit.")
        slide_items.append((raw, up.filename or "slide.png"))

    person_item: tuple[bytes, str] | None = None
    if person_image is not None and person_image.filename:
        praw = await person_image.read()
        if praw:
            if len(praw) > 10 * 1024 * 1024:
                raise ValidationAppError("Person image exceeds the 10 MB limit.")
            person_item = (praw, person_image.filename)

    parsed_notes: list[str] = []
    if slide_instructions and slide_instructions.strip():
        try:
            raw_notes = json.loads(slide_instructions)
            if isinstance(raw_notes, list):
                parsed_notes = [str(x or "") for x in raw_notes]
        except Exception as exc:
            raise ValidationAppError("slide_instructions must be a valid JSON array.") from exc

    service = StrategistService(settings=get_settings())
    return await service.enqueue_recreate_carousel_post(
        slides=slide_items,
        person_image=person_item,
        apply_person_to=apply_person_to,  # type: ignore[arg-type]
        global_branding_rule=global_branding_rule,
        slide_instructions=parsed_notes,
        caption=caption,
    )


@router.post("/creator/{generation_id}/slides/edit-all")
async def edit_all_creator_slides(
    generation_id: str,
    body: EditSlideImageRequest,
) -> dict[str, Any]:
    """Apply one natural-language edit instruction across all slides in parallel."""
    service = StrategistService(settings=get_settings())
    return await service.edit_all_slides(
        generation_id=generation_id,
        instruction=body.instruction or "",
    )


@router.post("/creator/{generation_id}/retry-missing", status_code=202)
async def retry_missing_creator_slides(
    generation_id: str,
) -> dict[str, Any]:
    """Queue ONLY pending/failed slides of a recreate_carousel generation in background."""
    service = StrategistService(settings=get_settings())
    return await service.enqueue_retry_missing_recreate_slides(generation_id=generation_id)


@router.post("/creator/{generation_id}/caption/generate")
async def generate_creator_caption_from_slides(
    generation_id: str,
) -> dict[str, Any]:
    """Generate a medium-length, strictly slide-relevant Instagram caption from completed slides."""
    service = StrategistService(settings=get_settings())
    return await service.generate_caption_from_existing_slides(
        generation_id=generation_id
    )


@router.post("/generations/{generation_id}/repurpose")
async def repurpose_generation(
    generation_id: str,
    body: Optional[RepurposeGenerationRequest] = None,
) -> dict[str, Any]:
    """1-click autonomous repurpose of an existing Story into a feed post or carousel."""
    service = StrategistService(settings=get_settings())
    req = body or RepurposeGenerationRequest()
    return await service.repurpose_generation(
        generation_id,
        instruction=req.instruction,
    )


# ------------------------------------------------------------------
# Instagram Auto DM & Reminder Automation
# ------------------------------------------------------------------


@router.get("/dm-automation/settings", response_model=AutoDmSettingsResponse)
async def get_dm_automation_settings() -> AutoDmSettingsResponse:
    """Return persistent Auto DM settings for the configured Instagram account."""
    service = AutoDmService(settings=get_settings())
    return await service.get_settings_for_account()


@router.put("/dm-automation/settings", response_model=AutoDmSettingsResponse)
async def update_dm_automation_settings(
    body: UpdateAutoDmSettingsRequest,
) -> AutoDmSettingsResponse:
    """Save persistent Auto DM & Reminder configuration in PostgreSQL."""
    service = AutoDmService(settings=get_settings())
    return await service.update_settings_for_account(body)


@router.get("/dm-automation/activity", response_model=AutoDmActivityResponse)
async def get_dm_automation_activity(
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    status: Optional[str] = Query(default=None),
) -> AutoDmActivityResponse:
    """Return Auto DM summary counts and paginated/filtered activity logs."""
    service = AutoDmService(settings=get_settings())
    return await service.get_activity(
        limit=limit,
        offset=offset,
        status_filter=status,
    )


# ------------------------------------------------------------------
# Instagram Per-Post Comment-to-DM Automation
# ------------------------------------------------------------------


@router.get("/comment-dm/posts", response_model=InstagramPostsPageResponse)
async def list_comment_dm_posts(
    after: Optional[str] = Query(default=None),
    limit: int = Query(default=12, ge=1, le=50),
) -> InstagramPostsPageResponse:
    """List published Instagram posts merged with per-post Comment-to-DM rules."""
    service = CommentDmService(settings=get_settings())
    return await service.list_published_posts(after=after, limit=limit)


@router.get("/comment-dm/rules/{media_id}", response_model=Optional[CommentDmRuleConfig])
async def get_comment_dm_rule(media_id: str) -> Optional[CommentDmRuleConfig]:
    """Fetch per-post Comment-to-DM configuration."""
    service = CommentDmService(settings=get_settings())
    return await service.get_rule(media_id)


@router.put("/comment-dm/rules/{media_id}", response_model=CommentDmRuleConfig)
async def upsert_comment_dm_rule(
    media_id: str,
    body: UpsertCommentDmRuleRequest,
) -> CommentDmRuleConfig:
    """Create or update per-post Comment-to-DM automation configuration."""
    service = CommentDmService(settings=get_settings())
    return await service.upsert_rule(media_id, body)


@router.patch("/comment-dm/rules/{media_id}/toggle", response_model=CommentDmRuleConfig)
async def toggle_comment_dm_rule(
    media_id: str,
    body: ToggleCommentDmRuleRequest,
) -> CommentDmRuleConfig:
    """Enable or pause Comment-to-DM automation for a single post."""
    service = CommentDmService(settings=get_settings())
    return await service.toggle_rule(media_id, body.is_enabled)


@router.get("/comment-dm/activity", response_model=CommentDmActivityResponse)
async def get_comment_dm_activity(
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    status: Optional[str] = Query(default=None),
) -> CommentDmActivityResponse:
    """Return Comment-to-DM summary counts and paginated delivery activity."""
    service = CommentDmService(settings=get_settings())
    return await service.get_activity(
        limit=limit, offset=offset, status_filter=status
    )
