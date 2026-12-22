"""Meta Instagram Graph API insights sync and performance scoring for Carousel feedback."""

import asyncio
import json
import math
import re
import statistics
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any

import httpx
from pydantic import BaseModel, Field

from app.config import (
    Settings,
    get_settings,
    is_instagram_login_token,
    normalize_instagram_access_token,
)
from app.database.models import InstagramInsightSnapshot
from app.database.repository import GenerationRepository
from app.database.session import get_session_factory
from app.services.gemini_service import GeminiService
from app.services.instagram_publisher_service import (
    graph_get_json,
    graph_get_json_with_headers,
)
from app.utils.errors import AppError, ErrorCategory
from app.utils.logging import get_logger


class _TopicTagItem(BaseModel):
    ig_media_id: str
    topic: str = Field(..., min_length=2, max_length=60)


class _TopicTagBatch(BaseModel):
    items: list[_TopicTagItem] = Field(default_factory=list)

logger = get_logger(__name__)

_INSIGHT_METRICS = "views,reach,saved,shares,total_interactions"


@dataclass(slots=True)
class PostPerformanceItem:
    """Normalized performance metrics for a single Instagram post/Carousel."""

    ig_media_id: str
    generation_id: str | None
    domain: str
    topic_title: str
    media_type: str
    views: int
    reach: int
    likes: int
    comments: int
    saved: int
    shares: int
    total_interactions: int
    engagement_score: float
    insights_source: str
    published_at: datetime | None
    permalink: str | None = None

    @property
    def save_rate_pct(self) -> float:
        return round((self.saved / self.reach) * 100.0, 2) if self.reach > 0 else 0.0

    @property
    def share_rate_pct(self) -> float:
        return round((self.shares / self.reach) * 100.0, 2) if self.reach > 0 else 0.0


@dataclass(slots=True)
class CarouselPerformanceSummary:
    """Aggregated Instagram performance feedback consumed by Carousel research & Telegram."""

    total_tracked: int = 0
    mature_scored_count: int = 0
    has_enough_data: bool = False
    insights_mode: str = "none"  # full_insights | basic_media | none
    top_winners: list[PostPerformanceItem] = field(default_factory=list)
    weak_performers: list[PostPerformanceItem] = field(default_factory=list)
    recent_posts: list[PostPerformanceItem] = field(default_factory=list)
    domain_rankings: list[tuple[str, float, int]] = field(default_factory=list)
    last_synced_at: datetime | None = None
    sync_warning: str | None = None


@dataclass(slots=True)
class InsightSyncResult:
    """Result metadata from an Instagram insights sync operation."""

    synced_count: int
    used_cache: bool
    insights_mode: str
    warning: str | None = None


def compute_engagement_score(
    *,
    reach: int,
    saved: int,
    shares: int,
    comments: int,
    likes: int,
) -> float:
    """Compute an educational Carousel score prioritizing Saves, Shares, and Reach."""
    if reach > 0:
        weighted_rate = (
            (5.0 * saved) + (4.0 * shares) + (2.0 * comments) + (1.0 * likes)
        ) / float(reach) * 100.0
        reach_scale = math.log10(max(reach, 10))
        return round(weighted_rate * reach_scale, 2)
    return round(float(likes + (3 * comments)), 2)


def _parse_meta_timestamp(raw: str | None) -> datetime | None:
    text = (raw or "").strip()
    if not text:
        return None
    normalized = text.replace("Z", "+00:00")
    if len(normalized) >= 5 and normalized[-5] in ("+", "-") and normalized[-3] != ":":
        normalized = normalized[:-2] + ":" + normalized[-2:]
    try:
        dt = datetime.fromisoformat(normalized)
        return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def _extract_caption_title(caption: str | None) -> str:
    for line in (caption or "").splitlines():
        cleaned = " ".join(line.split()).strip()
        if cleaned and not cleaned.startswith("#") and not cleaned.startswith("@"):
            return cleaned[:160]
    return "Instagram Post"


_DOMAIN_KEYWORDS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("Excel / MIS", ("mis", "excel", "xlookup", "vlookup", "pivot", "spreadsheet", "tracker", "google sheets")),
    ("SQL", ("sql", "query", "join", "cte", "window function", "postgres", "mysql")),
    ("Power BI", ("power bi", "dax", "tableau", "dashboard", "kpi")),
    ("Python & Data Science", ("python", "pandas", "numpy", "data science", "machine learning", "ml", "statistics", "regression")),
    ("AI Tools", ("ai", "llm", "chatgpt", "gemini", "prompt", "automation", "agent")),
    ("Interview Preparation", ("interview", "resume", "fresher", "job", "hiring", "portfolio", "github", "career", "hr", "placement", "salary")),
    ("Memes & Relatable", ("meme", "funny", "bhai", "bhayyyy", "glti", "padhai", "bachpan", "relatable", "comedy", "office life")),
)


def normalize_ig_format(media_type: str | None, media_product_type: str | None) -> str:
    """Distinguish Reels from legacy VIDEO and classify CAROUSEL_ALBUM, IMAGE, VIDEO, STORY."""
    mtype = str(media_type or "").upper().strip()
    ptype = str(media_product_type or "").upper().strip()
    if ptype == "STORY":
        return "story"
    if mtype == "CAROUSEL_ALBUM":
        return "carousel"
    if mtype == "IMAGE":
        return "image"
    if mtype == "VIDEO":
        return "reel" if ptype == "REELS" else "video"
    return "image"


def parse_meta_usage_pct(headers: dict[str, str]) -> float:
    """Extract highest usage percentage from x-app-usage / x-business-use-case-usage headers."""
    max_pct = 0.0
    for key in ("x-app-usage", "x-business-use-case-usage"):
        raw = headers.get(key)
        if not raw:
            continue
        try:
            data = json.loads(raw)
        except Exception:
            continue
        candidates: list[dict[str, Any]] = []
        if isinstance(data, dict):
            if "call_count" in data or "total_time" in data or "total_cputime" in data:
                candidates.append(data)
            else:
                for val in data.values():
                    if isinstance(val, list):
                        candidates.extend(x for x in val if isinstance(x, dict))
        for item in candidates:
            for field_name in ("call_count", "total_cputime", "total_time"):
                try:
                    max_pct = max(max_pct, float(item.get(field_name) or 0.0))
                except (TypeError, ValueError):
                    pass
    return max_pct


def compute_next_refresh_at(published_at: datetime | None, now: datetime) -> datetime:
    """Tiered refresh cadence: Hot (<14d)=6h, Warm (14-60d)=3d, Historical (>60d)=14d."""
    if published_at is None:
        return now + timedelta(days=3)
    pub_utc = (
        published_at
        if published_at.tzinfo is not None
        else published_at.replace(tzinfo=timezone.utc)
    )
    age = now - pub_utc
    if age < timedelta(days=14):
        return now + timedelta(hours=6)
    if age <= timedelta(days=60):
        return now + timedelta(days=3)
    return now + timedelta(days=14)


def eligible_milestone_windows(published_at: datetime | None, now: datetime) -> list[tuple[str, float]]:
    """Return reached immutable milestone windows (24h, 72h, 7d, 30d) for a post."""
    if published_at is None:
        return []
    pub_utc = (
        published_at
        if published_at.tzinfo is not None
        else published_at.replace(tzinfo=timezone.utc)
    )
    age_hours = max(0.0, (now - pub_utc).total_seconds() / 3600.0)
    thresholds = (("24h", 24.0), ("72h", 72.0), ("7d", 168.0), ("30d", 720.0))
    return [(label, age_hours) for label, min_h in thresholds if age_hours >= min_h]


def _infer_carousel_domain(caption: str | None) -> str | None:
    """Infer topic category using strict word-boundary matching so Hindi words never false-match."""
    text = " ".join((caption or "").lower().split())
    if not text:
        return None
    best_domain: str | None = None
    best_hits = 0
    for domain, keywords in _DOMAIN_KEYWORDS:
        hits = sum(
            1 for kw in keywords if re.search(rf"\b{re.escape(kw)}\b", text)
        )
        if hits > best_hits:
            best_hits = hits
            best_domain = domain
    return best_domain if best_hits > 0 else None


def _extract_metric_value(entry: dict[str, Any]) -> int:
    total_val = entry.get("total_value")
    if isinstance(total_val, dict) and "value" in total_val:
        try:
            return int(total_val["value"])
        except (TypeError, ValueError):
            return 0
    values = entry.get("values")
    if isinstance(values, list) and values:
        val = values[0].get("value") if isinstance(values[0], dict) else 0
        try:
            return int(val or 0)
        except (TypeError, ValueError):
            return 0
    return 0


class InstagramInsightsService:
    """Fetches, caches, and scores Instagram Carousel & Feed post performance."""

    def __init__(
        self,
        settings: Settings | None = None,
        *,
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        self.settings = settings or get_settings()
        self._external_client = http_client

    async def _resolve_target_user_id(
        self, client: httpx.AsyncClient, access_token: str
    ) -> str:
        configured = (self.settings.instagram_ig_user_id or "").strip()
        if not is_instagram_login_token(access_token):
            return configured or "me"
        try:
            me_data = await graph_get_json(
                client,
                self.settings.instagram_graph_api_version,
                "me",
                {"fields": "user_id,username", "access_token": access_token},
            )
            if isinstance(me_data, dict):
                uid = str(me_data.get("user_id") or me_data.get("id") or "").strip()
                if uid:
                    return uid
                data_list = me_data.get("data")
                if isinstance(data_list, list) and data_list and isinstance(data_list[0], dict):
                    uid = str(data_list[0].get("user_id") or data_list[0].get("id") or "").strip()
                    if uid:
                        return uid
        except AppError as exc:
            msg_low = str(exc).lower()
            if "oauth" in msg_low or "access token" in msg_low or "expired" in msg_low:
                raise
            logger.debug("IG /me lookup skipped in insights service: %s", exc)
        return configured or "me"

    async def _fetch_media_insights(
        self,
        client: httpx.AsyncClient,
        media_id: str,
        access_token: str,
    ) -> tuple[dict[str, int], str, str | None]:
        """Return (metrics_dict, source_mode, permission_warning)."""
        try:
            payload = await graph_get_json(
                client,
                self.settings.instagram_graph_api_version,
                f"{media_id}/insights",
                {"metric": _INSIGHT_METRICS, "access_token": access_token},
            )
            metrics: dict[str, int] = {}
            for entry in payload.get("data") or []:
                if isinstance(entry, dict) and entry.get("name"):
                    metrics[str(entry["name"])] = _extract_metric_value(entry)
            return metrics, "full_insights", None
        except AppError as exc:
            msg_low = str(exc).lower()
            if "oauth" in msg_low or "expired" in msg_low:
                raise
            return {}, "basic_media", exc.user_message

    async def _sync_with_client(
        self,
        client: httpx.AsyncClient,
        *,
        limit: int,
        access_token: str,
    ) -> InsightSyncResult:
        target_id = await self._resolve_target_user_id(client, access_token)
        media_resp = await graph_get_json(
            client,
            self.settings.instagram_graph_api_version,
            f"{target_id}/media",
            {
                "fields": "id,caption,media_type,media_product_type,timestamp,permalink,like_count,comments_count",
                "limit": str(max(1, min(limit, 50))),
                "access_token": access_token,
            },
        )
        raw_items = [
            item
            for item in (media_resp.get("data") or [])
            if isinstance(item, dict)
            and str(item.get("media_type") or "").upper() == "CAROUSEL_ALBUM"
        ]

        factory = get_session_factory()
        async with factory() as session:
            repo = GenerationRepository(session)
            meta_map = await repo.get_published_carousel_metadata_map(limit=60)

        snapshots: list[dict[str, Any]] = []
        mode_seen = "basic_media"
        first_warning: str | None = None
        now = datetime.now(timezone.utc)

        for item in raw_items:
            media_id = str(item.get("id") or "").strip()
            if not media_id:
                continue
            likes = int(item.get("like_count") or 0)
            comments = int(item.get("comments_count") or 0)

            metrics, src_mode, warn = await self._fetch_media_insights(
                client, media_id, access_token
            )
            if src_mode == "full_insights":
                mode_seen = "full_insights"
            elif warn and first_warning is None:
                first_warning = warn

            views = int(metrics.get("views") or 0)
            reach = int(metrics.get("reach") or 0)
            saved = int(metrics.get("saved") or 0)
            shares = int(metrics.get("shares") or 0)
            total_interactions = int(
                metrics.get("total_interactions")
                or (likes + comments + saved + shares)
            )
            score = compute_engagement_score(
                reach=reach,
                saved=saved,
                shares=shares,
                comments=comments,
                likes=likes,
            )

            local_meta = meta_map.get(media_id) or {}
            caption = str(item.get("caption") or "").strip()
            topic_title = (
                local_meta.get("topic_title") or _extract_caption_title(caption)
            )
            snapshots.append(
                {
                    "ig_media_id": media_id,
                    "generation_id": local_meta.get("generation_id"),
                    "media_type": str(item.get("media_type") or "CAROUSEL_ALBUM"),
                    "media_product_type": str(item.get("media_product_type") or "FEED"),
                    "domain": local_meta.get("domain") or _infer_carousel_domain(caption),
                    "topic_title": topic_title[:255],
                    "caption_excerpt": caption[:500] if caption else None,
                    "permalink": item.get("permalink"),
                    "published_at": _parse_meta_timestamp(item.get("timestamp")),
                    "views": views,
                    "reach": reach,
                    "likes": likes,
                    "comments": comments,
                    "saved": saved,
                    "shares": shares,
                    "total_interactions": total_interactions,
                    "engagement_score": score,
                    "insights_source": src_mode,
                    "fetched_at": now,
                }
            )

        async with factory() as session:
            repo = GenerationRepository(session)
            await repo.upsert_ig_insight_snapshots(snapshots)

        return InsightSyncResult(
            synced_count=len(snapshots),
            used_cache=False,
            insights_mode=mode_seen,
            warning=first_warning if mode_seen != "full_insights" else None,
        )

    async def sync_recent_insights(
        self, *, limit: int = 25, force: bool = False
    ) -> InsightSyncResult:
        """Sync recent Instagram posts + insights into DB, respecting TTL cache."""
        if not self.settings.instagram_insights_enabled:
            return InsightSyncResult(
                synced_count=0,
                used_cache=True,
                insights_mode="none",
                warning="Instagram insights sync is disabled.",
            )
        if not (self.settings.instagram_enabled and self.settings.has_instagram_config):
            return InsightSyncResult(
                synced_count=0,
                used_cache=True,
                insights_mode="none",
                warning="Instagram publishing credentials are not configured.",
            )

        factory = get_session_factory()
        if not force:
            async with factory() as session:
                repo = GenerationRepository(session)
                last_sync = await repo.get_latest_ig_insights_sync_time()
            if last_sync is not None:
                last_utc = (
                    last_sync
                    if last_sync.tzinfo is not None
                    else last_sync.replace(tzinfo=timezone.utc)
                )
                ttl = timedelta(hours=self.settings.instagram_insights_sync_ttl_hours)
                if datetime.now(timezone.utc) - last_utc < ttl:
                    return InsightSyncResult(
                        synced_count=0, used_cache=True, insights_mode="cached"
                    )

        access_token = normalize_instagram_access_token(
            self.settings.instagram_access_token
        )
        if self._external_client is not None:
            return await self._sync_with_client(
                self._external_client, limit=limit, access_token=access_token
            )

        async with httpx.AsyncClient(timeout=httpx.Timeout(25.0)) as client:
            return await self._sync_with_client(
                client, limit=limit, access_token=access_token
            )

    @staticmethod
    def _to_item(row: InstagramInsightSnapshot) -> PostPerformanceItem:
        return PostPerformanceItem(
            ig_media_id=row.ig_media_id,
            generation_id=row.generation_id,
            domain=(row.domain or "General / Manual Post").strip(),
            topic_title=(row.topic_title or "Instagram Post").strip(),
            media_type=row.media_type,
            views=row.views,
            reach=row.reach,
            likes=row.likes,
            comments=row.comments,
            saved=row.saved,
            shares=row.shares,
            total_interactions=row.total_interactions,
            engagement_score=row.engagement_score,
            insights_source=row.insights_source,
            published_at=row.published_at,
            permalink=row.permalink,
        )

    async def get_performance_summary(
        self,
        *,
        sync_if_stale: bool = True,
        force_sync: bool = False,
        min_scored_posts: int = 5,
    ) -> CarouselPerformanceSummary:
        """Return scored winner/weak posts and domain rankings for Carousel research."""
        sync_warning: str | None = None
        if sync_if_stale or force_sync:
            try:
                res = await self.sync_recent_insights(force=force_sync)
                sync_warning = res.warning
            except Exception as exc:
                logger.warning("Instagram insights sync failed safely: %s", exc)
                sync_warning = exc.user_message if isinstance(exc, AppError) else str(exc)

        factory = get_session_factory()
        async with factory() as session:
            repo = GenerationRepository(session)
            rows = await repo.get_ig_insight_snapshots(limit=30)
            last_synced = await repo.get_latest_ig_insights_sync_time()

        rows = [
            r
            for r in rows
            if str(r.media_type or "").upper() == "CAROUSEL_ALBUM"
        ]
        if not rows:
            return CarouselPerformanceSummary(
                last_synced_at=last_synced,
                sync_warning=sync_warning,
            )

        items = [self._to_item(r) for r in rows]
        now = datetime.now(timezone.utc)
        min_age = timedelta(hours=self.settings.instagram_insights_min_post_age_hours)
        mature = [
            it
            for it in items
            if it.published_at is None
            or (
                now
                - (
                    it.published_at
                    if it.published_at.tzinfo is not None
                    else it.published_at.replace(tzinfo=timezone.utc)
                )
            )
            >= min_age
        ]

        ranked_mature = sorted(
            mature, key=lambda x: (x.engagement_score, x.reach, x.saved), reverse=True
        )
        top_winners = ranked_mature[:3]
        weak_performers = (
            list(reversed(ranked_mature[-2:])) if len(ranked_mature) >= min_scored_posts else []
        )

        domain_buckets: dict[str, list[float]] = {}
        for it in mature:
            if it.domain and it.domain != "General / Manual Post":
                domain_buckets.setdefault(it.domain, []).append(it.engagement_score)

        domain_rankings = sorted(
            (
                (dom, round(sum(scores) / len(scores), 2), len(scores))
                for dom, scores in domain_buckets.items()
                if scores
            ),
            key=lambda x: x[1],
            reverse=True,
        )

        mode = (
            "full_insights"
            if any(it.insights_source == "full_insights" for it in items)
            else "basic_media"
        )
        return CarouselPerformanceSummary(
            total_tracked=len(items),
            mature_scored_count=len(mature),
            has_enough_data=len(mature) >= min_scored_posts,
            insights_mode=mode,
            top_winners=top_winners,
            weak_performers=weak_performers,
            recent_posts=sorted(
                items,
                key=lambda x: (x.engagement_score, x.reach, x.likes),
                reverse=True,
            )[:5],
            domain_rankings=domain_rankings,
            last_synced_at=last_synced,
            sync_warning=sync_warning,
        )

    # ------------------------------------------------------------------
    # Complete Account Growth Sync (756+ Posts, All Formats, Adaptive Rate Limits)
    # ------------------------------------------------------------------

    async def _fetch_media_insights_adaptive(
        self,
        client: httpx.AsyncClient,
        media_id: str,
        access_token: str,
    ) -> tuple[dict[str, int], str, str | None, float]:
        """Fetch /{media_id}/insights with exponential backoff on rate limits."""
        backoff = 15.0
        max_usage = 0.0
        for attempt in range(3):
            try:
                payload, headers = await graph_get_json_with_headers(
                    client,
                    self.settings.instagram_graph_api_version,
                    f"{media_id}/insights",
                    {"metric": _INSIGHT_METRICS, "access_token": access_token},
                )
                max_usage = max(max_usage, parse_meta_usage_pct(headers))
                metrics: dict[str, int] = {}
                for entry in payload.get("data") or []:
                    if isinstance(entry, dict) and entry.get("name"):
                        metrics[str(entry["name"])] = _extract_metric_value(entry)
                return metrics, "full_insights", None, max_usage
            except AppError as exc:
                if exc.category == ErrorCategory.RATE_LIMIT:
                    if attempt < 2:
                        await asyncio.sleep(backoff)
                        backoff *= 2.0
                        continue
                    raise
                msg_low = str(exc).lower()
                if "oauth" in msg_low or "expired" in msg_low:
                    raise
                return {}, "basic_media", exc.user_message, max_usage
        return {}, "basic_media", "Insights temporarily unavailable", max_usage

    async def sync_account_insights(
        self,
        *,
        max_pages: int = 20,
        max_refresh_items: int = 100,
    ) -> dict[str, Any]:
        """Paginated discovery of all feed media + tiered refresh with immutable milestone snapshots."""
        if not self.settings.instagram_insights_enabled:
            return {"sync_status": "idle", "discovered": 0, "refreshed": 0}
        if not (self.settings.instagram_enabled and self.settings.has_instagram_config):
            return {"sync_status": "idle", "discovered": 0, "refreshed": 0}

        factory = get_session_factory()
        now = datetime.now(timezone.utc)
        async with factory() as session:
            repo = GenerationRepository(session)
            state = await repo.get_or_create_insight_sync_state()
            if (
                state.sync_status == "rate_limited"
                and state.rate_limit_reset_at is not None
            ):
                reset_utc = (
                    state.rate_limit_reset_at
                    if state.rate_limit_reset_at.tzinfo is not None
                    else state.rate_limit_reset_at.replace(tzinfo=timezone.utc)
                )
                if now < reset_utc:
                    return {
                        "sync_status": "rate_limited",
                        "discovered": 0,
                        "refreshed": 0,
                    }
            cursor = state.discovery_cursor
            backfill_completed = bool(state.backfill_completed)
            await repo.update_insight_sync_state(
                sync_status="syncing",
                last_sync_started_at=now,
                last_error=None,
            )

        access_token = normalize_instagram_access_token(
            self.settings.instagram_access_token
        )

        async def _run(client: httpx.AsyncClient) -> dict[str, Any]:
            nonlocal cursor, backfill_completed
            target_id = await self._resolve_target_user_id(client, access_token)
            async with factory() as session:
                meta_map = await GenerationRepository(session).get_published_media_metadata_map(
                    limit=1500
                )

            discovered_count = 0
            refreshed_count = 0
            max_usage_seen = 0.0
            followers_count = 0
            ig_media_count = 0
            pages_to_scan = 2 if backfill_completed else max(1, max_pages)

            try:
                # 0. Fetch live Instagram account followers & media_count
                try:
                    profile_resp, prof_headers = await graph_get_json_with_headers(
                        client,
                        self.settings.instagram_graph_api_version,
                        target_id,
                        {
                            "fields": "followers_count,media_count",
                            "access_token": access_token,
                        },
                    )
                    max_usage_seen = max(max_usage_seen, parse_meta_usage_pct(prof_headers))
                    followers_count = int(profile_resp.get("followers_count") or 0)
                    ig_media_count = int(profile_resp.get("media_count") or 0)
                except Exception as exc:
                    logger.debug("Profile followers_count lookup skipped: %s", exc)

                # 1. Paginated Media Discovery (Carousels, Single Images, Reels, Videos)
                for _ in range(pages_to_scan):
                    params: dict[str, Any] = {
                        "fields": "id,caption,media_type,media_product_type,thumbnail_url,media_url,timestamp,permalink,like_count,comments_count",
                        "limit": "50",
                        "access_token": access_token,
                    }
                    if cursor:
                        params["after"] = cursor
                    media_resp, headers = await graph_get_json_with_headers(
                        client,
                        self.settings.instagram_graph_api_version,
                        f"{target_id}/media",
                        params,
                    )
                    max_usage_seen = max(max_usage_seen, parse_meta_usage_pct(headers))

                    page_items = [
                        it for it in (media_resp.get("data") or []) if isinstance(it, dict)
                    ]
                    snapshots_to_upsert: list[dict[str, Any]] = []
                    for item in page_items:
                        media_id = str(item.get("id") or "").strip()
                        if not media_id:
                            continue
                        norm_fmt = normalize_ig_format(
                            item.get("media_type"), item.get("media_product_type")
                        )
                        if norm_fmt == "story":
                            continue
                        local_meta = meta_map.get(media_id)
                        source_origin = "ai_agent" if local_meta else "manual"
                        caption = str(item.get("caption") or "").strip()
                        pub_at = _parse_meta_timestamp(item.get("timestamp"))
                        likes = int(item.get("like_count") or 0)
                        comments = int(item.get("comments_count") or 0)
                        thumb = str(item.get("thumbnail_url") or item.get("media_url") or "").strip() or None
                        snapshots_to_upsert.append(
                            {
                                "ig_media_id": media_id,
                                "generation_id": local_meta.get("generation_id") if local_meta else None,
                                "media_type": str(item.get("media_type") or "IMAGE"),
                                "media_product_type": str(item.get("media_product_type") or "FEED"),
                                "normalized_format": norm_fmt,
                                "source_origin": source_origin,
                                "domain": (local_meta.get("domain") if local_meta else None)
                                or _infer_carousel_domain(caption),
                                "topic_classified_by": "generation" if (local_meta and local_meta.get("domain")) else "keyword",
                                "topic_title": (
                                    (local_meta.get("topic_title") if local_meta else None)
                                    or _extract_caption_title(caption)
                                )[:255],
                                "caption_excerpt": caption[:500] if caption else None,
                                "thumbnail_url": thumb,
                                "permalink": item.get("permalink"),
                                "published_at": pub_at,
                                "likes": likes,
                                "comments": comments,
                                "total_interactions": likes + comments,
                                "engagement_score": compute_engagement_score(
                                    reach=0, saved=0, shares=0, comments=comments, likes=likes
                                ),
                                "insights_source": "basic_media",
                                "fetched_at": datetime.now(timezone.utc),
                            }
                        )
                    if snapshots_to_upsert:
                        async with factory() as session:
                            await GenerationRepository(session).upsert_ig_insight_snapshots(
                                snapshots_to_upsert
                            )
                        discovered_count += len(snapshots_to_upsert)

                    paging = media_resp.get("paging") or {}
                    next_cursor = ((paging.get("cursors") or {}).get("after")) if paging.get("next") else None
                    if next_cursor and not backfill_completed:
                        cursor = str(next_cursor)
                        async with factory() as session:
                            await GenerationRepository(session).update_insight_sync_state(
                                discovery_cursor=cursor,
                                last_api_usage_pct=max_usage_seen,
                            )
                    else:
                        if not backfill_completed and not next_cursor:
                            backfill_completed = True
                            cursor = None
                        break

                # 2. Adaptive Refresh for Due Snapshots + Immutable Milestones
                async with factory() as session:
                    due_rows = await GenerationRepository(session).get_due_refresh_ig_snapshots(
                        now=datetime.now(timezone.utc), limit=max_refresh_items
                    )

                concurrency = 2 if max_usage_seen >= 60.0 else 4
                sem = asyncio.Semaphore(concurrency)

                async def _refresh_one(row: InstagramInsightSnapshot) -> tuple[dict[str, Any], list[dict[str, Any]]]:
                    nonlocal max_usage_seen
                    async with sem:
                        if max_usage_seen >= 85.0:
                            raise AppError(
                                "Meta Graph API usage >= 85%; pausing sync.",
                                category=ErrorCategory.RATE_LIMIT,
                                status_code=429,
                                retryable=True,
                            )
                        if max_usage_seen >= 60.0:
                            await asyncio.sleep(0.5)
                        metrics, src_mode, warn, usage_pct = await self._fetch_media_insights_adaptive(
                            client, row.ig_media_id, access_token
                        )
                        max_usage_seen = max(max_usage_seen, usage_pct)
                        now_ts = datetime.now(timezone.utc)
                        views = int(metrics.get("views") or row.views or 0)
                        reach = int(metrics.get("reach") or row.reach or 0)
                        saved = int(metrics.get("saved") or row.saved or 0)
                        shares = int(metrics.get("shares") or row.shares or 0)
                        likes = int(row.likes or 0)
                        comments = int(row.comments or 0)
                        total_inter = int(
                            metrics.get("total_interactions")
                            or (likes + comments + saved + shares)
                        )
                        score = compute_engagement_score(
                            reach=reach, saved=saved, shares=shares, comments=comments, likes=likes
                        )
                        updated_row = {
                            "ig_media_id": row.ig_media_id,
                            "generation_id": row.generation_id,
                            "media_type": row.media_type,
                            "media_product_type": row.media_product_type,
                            "normalized_format": row.normalized_format,
                            "source_origin": row.source_origin,
                            "domain": row.domain,
                            "topic_title": row.topic_title,
                            "caption_excerpt": row.caption_excerpt,
                            "permalink": row.permalink,
                            "published_at": row.published_at,
                            "views": views,
                            "reach": reach,
                            "likes": likes,
                            "comments": comments,
                            "saved": saved,
                            "shares": shares,
                            "total_interactions": total_inter,
                            "engagement_score": score,
                            "insights_source": src_mode,
                            "next_refresh_at": compute_next_refresh_at(row.published_at, now_ts),
                            "last_sync_error": warn,
                            "fetched_at": now_ts,
                        }
                        milestones: list[dict[str, Any]] = []
                        save_rate = round((saved / reach) * 100.0, 2) if reach > 0 else 0.0
                        share_rate = round((shares / reach) * 100.0, 2) if reach > 0 else 0.0
                        for win, age_h in eligible_milestone_windows(row.published_at, now_ts):
                            milestones.append(
                                {
                                    "ig_media_id": row.ig_media_id,
                                    "snapshot_window": win,
                                    "views": views,
                                    "reach": reach,
                                    "likes": likes,
                                    "comments": comments,
                                    "saved": saved,
                                    "shares": shares,
                                    "total_interactions": total_inter,
                                    "save_rate_pct": save_rate,
                                    "share_rate_pct": share_rate,
                                    "post_age_hours": round(age_h, 1),
                                    "captured_at": now_ts,
                                }
                            )
                        return updated_row, milestones

                refreshed_rows: list[dict[str, Any]] = []
                all_milestones: list[dict[str, Any]] = []
                deleted_media_ids: list[str] = []
                for row in due_rows:
                    u_row, m_list = await _refresh_one(row)
                    err_txt = str(u_row.get("last_sync_error") or "").lower()
                    if "does not exist" in err_txt:
                        deleted_media_ids.append(row.ig_media_id)
                        continue
                    refreshed_rows.append(u_row)
                    all_milestones.extend(m_list)

                if deleted_media_ids:
                    from sqlalchemy import delete as sa_delete

                    async with factory() as session:
                        await session.execute(
                            sa_delete(InstagramInsightSnapshot).where(
                                InstagramInsightSnapshot.ig_media_id.in_(deleted_media_ids)
                            )
                        )
                        await session.commit()
                    logger.info(
                        "Pruned %d deleted/archived Instagram insight row(s): %s",
                        len(deleted_media_ids),
                        deleted_media_ids,
                    )

                if refreshed_rows:
                    async with factory() as session:
                        repo = GenerationRepository(session)
                        await repo.upsert_ig_insight_snapshots(refreshed_rows)
                        if all_milestones:
                            await repo.insert_milestone_snapshots_if_missing(all_milestones)
                    refreshed_count = len(refreshed_rows)

                # 3. AI Batch Topic Classification (for unclassified / keyword-only manual posts)
                if not self.settings.dev_mock_mode and self.settings.has_auth_configured:
                    await self._classify_untagged_posts_ai(max_items=75)

                # 4. Daily follower snapshot + cached audience demographics (6h guard)
                if followers_count > 0:
                    try:
                        ist_today = (
                            datetime.now(timezone.utc) + timedelta(hours=5, minutes=30)
                        ).strftime("%Y-%m-%d")
                        async with factory() as session:
                            await GenerationRepository(session).upsert_daily_follower_snapshot(
                                ig_user_id=target_id,
                                snapshot_date=ist_today,
                                followers_count=followers_count,
                                media_count=ig_media_count,
                            )
                    except Exception as exc:
                        logger.warning("Daily follower snapshot skipped: %s", exc)
                try:
                    await self.sync_audience_demographics(
                        client, target_id, access_token, force=False
                    )
                except Exception as exc:
                    logger.warning("Audience demographics sync skipped: %s", exc)

                async with factory() as session:
                    repo = GenerationRepository(session)
                    all_rows = await repo.get_ig_insight_snapshots(limit=5000)
                    total_rows = len(all_rows)
                    synced_rows = sum(
                        1 for r in all_rows if r.insights_source == "full_insights"
                    )
                    state_update: dict[str, Any] = {
                        "sync_status": "completed",
                        "backfill_completed": backfill_completed,
                        "discovery_cursor": cursor,
                        "rate_limit_reset_at": None,
                        "last_api_usage_pct": max_usage_seen,
                        "total_discovered": total_rows,
                        "total_synced": synced_rows,
                        "last_sync_completed_at": datetime.now(timezone.utc),
                        "last_error": None,
                    }
                    if followers_count > 0:
                        state_update["followers_count"] = followers_count
                    if ig_media_count > 0:
                        state_update["ig_media_count"] = ig_media_count
                    await repo.update_insight_sync_state(**state_update)
                return {
                    "sync_status": "completed",
                    "discovered": discovered_count,
                    "refreshed": refreshed_count,
                    "usage_pct": max_usage_seen,
                }
            except AppError as exc:
                is_rl = exc.category == ErrorCategory.RATE_LIMIT
                async with factory() as session:
                    await GenerationRepository(session).update_insight_sync_state(
                        sync_status="rate_limited" if is_rl else "failed",
                        discovery_cursor=cursor,
                        rate_limit_reset_at=(
                            datetime.now(timezone.utc) + timedelta(minutes=15)
                            if is_rl
                            else None
                        ),
                        last_api_usage_pct=max_usage_seen,
                        last_error=exc.user_message,
                    )
                return {
                    "sync_status": "rate_limited" if is_rl else "failed",
                    "discovered": discovered_count,
                    "refreshed": refreshed_count,
                    "error": exc.user_message,
                }
            except Exception as exc:
                async with factory() as session:
                    await GenerationRepository(session).update_insight_sync_state(
                        sync_status="failed",
                        discovery_cursor=cursor,
                        last_error=str(exc),
                    )
                return {
                    "sync_status": "failed",
                    "discovered": discovered_count,
                    "refreshed": refreshed_count,
                    "error": str(exc),
                }

        if self._external_client is not None:
            return await _run(self._external_client)
        async with httpx.AsyncClient(timeout=httpx.Timeout(25.0)) as client:
            return await _run(client)

    async def _classify_untagged_posts_ai(self, *, max_items: int = 75) -> int:
        """Batch-classify manual/Hinglish/Meme/Tech captions into clean dynamic topics via Gemini."""
        factory = get_session_factory()
        async with factory() as session:
            pending = await GenerationRepository(session).get_unclassified_ai_topic_snapshots(
                limit=max_items
            )
        if not pending:
            return 0

        gemini = GeminiService(self.settings)
        classified_total = 0
        for i in range(0, len(pending), 25):
            batch = pending[i : i + 25]
            items_block = "\n".join(
                f"- id={r.ig_media_id} | format={r.normalized_format} | caption={(r.caption_excerpt or r.topic_title or '')[:220]!r}"
                for r in batch
            )
            prompt = f"""Classify each Instagram post from @iotaacademy.in into ONE short, clean, consistent Topic label (2-3 words max).

Understand English, Hinglish, memes, reels, and tech/career posts accurately:
- Tech/Data examples: "Interview Preparation", "Excel / MIS", "SQL", "Power BI", "Python & Data Science", "AI Tools", "Data Analytics"
- Non-tech/Relatable examples: "Memes & Relatable", "Student Life", "Career & Motivation", "Institute Updates"
- You may invent another clean 2-3 word label ONLY if none of the above fit.
- NEVER tag Hindi/Hinglish words like 'hai', 'gai', 'bhai', 'padhai' as AI unless the post is actually about Artificial Intelligence.

POSTS:
{items_block}

Return structured JSON matching _TopicTagBatch with exact `ig_media_id` and `topic`."""
            try:
                res = await gemini.generate_structured(
                    prompt=prompt,
                    response_schema=_TopicTagBatch,
                    model=self.settings.text_model,
                    temperature=0.1,
                    thinking_budget=0,
                )
                updates = [
                    (it.ig_media_id.strip(), it.topic.strip())
                    for it in res.items
                    if it.ig_media_id.strip() and it.topic.strip()
                ]
                if updates:
                    async with factory() as session:
                        classified_total += await GenerationRepository(
                            session
                        ).update_ai_classified_topics(updates)
            except Exception as exc:
                logger.warning("AI batch topic classification skipped: %s", exc)
                break
        return classified_total

    # ------------------------------------------------------------------
    # Audience Demographics & Geography (Followers / Reached / Engaged)
    # ------------------------------------------------------------------

    _AGE_ORDER = {
        "13-17": 0,
        "18-24": 1,
        "25-34": 2,
        "35-44": 3,
        "45-54": 4,
        "55-64": 5,
        "65+": 6,
        "Unknown": 7,
    }

    @classmethod
    def _parse_demographic_results(
        cls, response: dict[str, Any], *, breakdown: str
    ) -> tuple[list[dict[str, Any]], int]:
        data = response.get("data") or []
        if not data:
            return [], 0
        total_val = data[0].get("total_value") or {}
        breakdowns = total_val.get("breakdowns") or []
        if not breakdowns:
            return [], 0
        results = breakdowns[0].get("results") or []
        raw_items: list[tuple[str, int]] = []
        for entry in results:
            dims = entry.get("dimension_values") or []
            label = str(dims[0]).strip() if dims else "Unknown"
            if not label:
                label = "Unknown"
            count = int(entry.get("value") or 0)
            if count <= 0:
                continue
            raw_items.append((label, count))
        total = sum(c for _, c in raw_items)
        if total <= 0:
            return [], 0
        if breakdown == "age":
            raw_items.sort(key=lambda x: cls._AGE_ORDER.get(x[0], 99))
        else:
            raw_items.sort(key=lambda x: x[1], reverse=True)
        items = [
            {
                "label": lbl,
                "count": cnt,
                "pct": round((cnt / total) * 100.0, 1),
            }
            for lbl, cnt in raw_items
        ]
        return items, total

    async def sync_audience_demographics(
        self,
        client: httpx.AsyncClient,
        target_id: str,
        access_token: str,
        *,
        force: bool = False,
        timeframes: tuple[str, ...] = ("this_month", "last_90_days"),
    ) -> int:
        """Fetch & cache follower/reached/engaged demographics with a 6h freshness guard."""
        factory = get_session_factory()
        ist_now = datetime.now(timezone.utc) + timedelta(hours=5, minutes=30)
        ist_today = ist_now.strftime("%Y-%m-%d")
        now_utc = datetime.now(timezone.utc)
        saved = 0

        jobs: list[tuple[str, str, str]] = [("follower", "follower_demographics", "lifetime")]
        for tf in timeframes:
            jobs.append(("reached", "reached_audience_demographics", tf))
            jobs.append(("engaged", "engaged_audience_demographics", tf))

        for aud_type, metric_name, tf in jobs:
            if not force:
                async with factory() as session:
                    last_ts = await GenerationRepository(
                        session
                    ).get_audience_last_fetched_at(
                        ig_user_id=target_id, audience_type=aud_type, timeframe=tf
                    )
                if last_ts is not None:
                    last_utc = (
                        last_ts
                        if last_ts.tzinfo is not None
                        else last_ts.replace(tzinfo=timezone.utc)
                    )
                    if (now_utc - last_utc) < timedelta(hours=6):
                        continue

            for breakdown in ("age", "gender", "city", "country"):
                params: dict[str, Any] = {
                    "metric": metric_name,
                    "period": "lifetime",
                    "metric_type": "total_value",
                    "breakdown": breakdown,
                    "access_token": access_token,
                }
                if tf != "lifetime":
                    params["timeframe"] = tf
                try:
                    resp, _ = await graph_get_json_with_headers(
                        client,
                        self.settings.instagram_graph_api_version,
                        f"{target_id}/insights",
                        params,
                    )
                    items, total_cnt = self._parse_demographic_results(
                        resp, breakdown=breakdown
                    )
                    if items:
                        async with factory() as session:
                            await GenerationRepository(
                                session
                            ).upsert_audience_demographic_snapshot(
                                ig_user_id=target_id,
                                snapshot_date=ist_today,
                                audience_type=aud_type,
                                timeframe=tf,
                                breakdown=breakdown,
                                items=items,
                                total_count=total_cnt,
                            )
                        saved += 1
                except Exception as exc:
                    logger.warning(
                        "Demographics fetch skipped (%s/%s/%s): %s",
                        aud_type,
                        tf,
                        breakdown,
                        exc,
                    )
        return saved

    async def get_audience_insights(
        self,
        *,
        audience_type: str = "follower",
        timeframe: str = "this_month",
        force_sync: bool = False,
    ) -> dict[str, Any]:
        """Read cached audience demographics & geography from PostgreSQL."""
        aud = audience_type if audience_type in ("follower", "reached", "engaged") else "follower"
        if aud == "follower":
            tf = "lifetime"
        else:
            tf = (
                timeframe
                if timeframe in ("this_week", "this_month", "last_14_days", "last_90_days")
                else "this_month"
            )

        if force_sync and self.settings.instagram_enabled and self.settings.has_instagram_config:
            token = normalize_instagram_access_token(self.settings.instagram_access_token)
            async with httpx.AsyncClient(timeout=25.0) as client:
                target_id = await self._resolve_target_user_id(client, token)
                await self.sync_audience_demographics(
                    client,
                    target_id,
                    token,
                    force=True,
                    timeframes=(tf,) if tf != "lifetime" else ("this_month", "last_90_days"),
                )

        factory = get_session_factory()
        async with factory() as session:
            repo = GenerationRepository(session)
            data = await repo.get_latest_audience_demographics(
                audience_type=aud, timeframe=tf
            )
            deltas = await repo.get_follower_growth_deltas()

        # If a specific non-cached timeframe is requested (e.g. this_week / last_14_days), fetch once on demand
        if (
            not data.get("age")
            and not force_sync
            and self.settings.instagram_enabled
            and self.settings.has_instagram_config
            and not self.settings.dev_mock_mode
        ):
            try:
                token = normalize_instagram_access_token(self.settings.instagram_access_token)
                async with httpx.AsyncClient(timeout=25.0) as client:
                    target_id = await self._resolve_target_user_id(client, token)
                    await self.sync_audience_demographics(
                        client,
                        target_id,
                        token,
                        force=True,
                        timeframes=(tf,) if tf != "lifetime" else ("this_month",),
                    )
                async with factory() as session:
                    data = await GenerationRepository(
                        session
                    ).get_latest_audience_demographics(audience_type=aud, timeframe=tf)
            except Exception as exc:
                logger.warning("On-demand audience sync skipped: %s", exc)

        # Build concise data-backed summary bullets
        summary_lines: list[str] = []
        age_items = data.get("age") or []
        gender_items = data.get("gender") or []
        city_items = data.get("city") or []
        if age_items:
            top_age = max(age_items, key=lambda x: x["count"])
            summary_lines.append(
                f"Core Age Group: {top_age['label']} ({top_age['pct']}%)"
            )
        if city_items:
            top_city = city_items[0]
            summary_lines.append(
                f"Top City: {top_city['label']} ({top_city['pct']}%)"
            )
        if gender_items:
            label_map = {"M": "Male", "F": "Female", "U": "Unspecified"}
            top_g = gender_items[0]
            summary_lines.append(
                f"Top Gender: {label_map.get(top_g['label'], top_g['label'])} ({top_g['pct']}%)"
            )

        return {
            "audience_type": aud,
            "timeframe": tf,
            "age": age_items,
            "gender": gender_items,
            "city": city_items,
            "country": data.get("country") or [],
            "total_count": data.get("total_count") or 0,
            "fetched_at": data.get("fetched_at"),
            "summary_insights": summary_lines,
            "followers_delta_7d": deltas.get("delta_7d"),
            "followers_delta_30d": deltas.get("delta_30d"),
        }

    async def get_growth_insights(
        self,
        *,
        media_format: str | None = None,
        source_origin: str | None = None,
        domain: str | None = None,
        days: int | None = None,
        sort_by: str = "reach",
        maturity_hours: int = 168,
        posts_limit: int = 20,
        posts_offset: int = 0,
        trend_granularity: str = "weekly",
    ) -> dict[str, Any]:
        """Instant PostgreSQL read powering the Growth Insights UI across all feed formats."""
        factory = get_session_factory()
        async with factory() as session:
            repo = GenerationRepository(session)
            rows = await repo.get_ig_insight_snapshots(limit=2000)
            sync_state = await repo.get_or_create_insight_sync_state()

        now = datetime.now(timezone.utc)
        cutoff = now - timedelta(days=days) if days and days > 0 else None
        prev_cutoff = now - timedelta(days=days * 2) if days and days > 0 else None

        def _pub_utc(dt: datetime | None) -> datetime | None:
            if dt is None:
                return None
            return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)

        def _norm_src(r: InstagramInsightSnapshot) -> str:
            if r.source_origin == "ai_agent" or r.generation_id:
                return "ai_agent"
            return "manual"

        def _norm_topic(r: InstagramInsightSnapshot) -> str:
            return (r.domain_override or r.domain or "General").strip()

        available_topics = sorted(
            {
                _norm_topic(r)
                for r in rows
                if _norm_topic(r) and _norm_topic(r) != "General"
            }
        )

        filtered: list[InstagramInsightSnapshot] = []
        previous_period: list[InstagramInsightSnapshot] = []
        for r in rows:
            fmt = r.normalized_format or normalize_ig_format(r.media_type, r.media_product_type)
            if media_format and media_format != "all" and fmt != media_format:
                continue
            src = _norm_src(r)
            if source_origin and source_origin != "all" and src != source_origin:
                continue
            dom = _norm_topic(r)
            if domain and domain != "all" and dom.lower() != domain.lower():
                continue
            pub = _pub_utc(r.published_at)
            if cutoff and pub is not None:
                if pub >= cutoff:
                    filtered.append(r)
                elif prev_cutoff and pub >= prev_cutoff:
                    previous_period.append(r)
            else:
                filtered.append(r)

        # Use posts with real synced insights for reach/save/share rates so unsynced 0-reach rows never distort averages
        synced_rows = [
            r for r in filtered if r.insights_source == "full_insights" or r.reach > 0
        ]
        metric_rows = synced_rows if synced_rows else filtered

        total_reach = sum(r.reach for r in metric_rows)
        total_saves = sum(r.saved for r in metric_rows)
        total_shares = sum(r.shares for r in metric_rows)

        def _pct_delta(curr: int, prev_rows: list[InstagramInsightSnapshot], attr: str) -> float | None:
            if not days or days <= 0 or not prev_rows:
                return None
            prev_synced = [
                x for x in prev_rows if x.insights_source == "full_insights" or x.reach > 0
            ]
            prev_total = sum(int(getattr(x, attr) or 0) for x in prev_synced)
            if prev_total <= 0:
                return None
            return round(((curr - prev_total) / prev_total) * 100.0, 1)

        period_deltas = {
            "reach_delta_pct": _pct_delta(total_reach, previous_period, "reach"),
            "saves_delta_pct": _pct_delta(total_saves, previous_period, "saved"),
            "shares_delta_pct": _pct_delta(total_shares, previous_period, "shares"),
        }

        min_age = timedelta(hours=max(0, maturity_hours))
        mature_rows: list[InstagramInsightSnapshot] = []
        for r in metric_rows:
            pub = _pub_utc(r.published_at)
            if pub is None or (now - pub) >= min_age:
                mature_rows.append(r)

        def _summarize_group(group_rows: list[InstagramInsightSnapshot]) -> dict[str, Any]:
            if not group_rows:
                return {
                    "count": 0,
                    "total_reach": 0,
                    "reach_share_pct": 0.0,
                    "avg_reach": 0.0,
                    "median_reach": 0.0,
                    "avg_save_rate_pct": 0.0,
                    "avg_share_rate_pct": 0.0,
                    "avg_interaction_rate_pct": 0.0,
                }
            reaches = [r.reach for r in group_rows]
            grp_reach = sum(reaches)
            save_rates = [(r.saved / r.reach) * 100.0 for r in group_rows if r.reach > 0]
            share_rates = [(r.shares / r.reach) * 100.0 for r in group_rows if r.reach > 0]
            inter_rates = [
                (r.total_interactions / r.reach) * 100.0 for r in group_rows if r.reach > 0
            ]
            return {
                "count": len(group_rows),
                "total_reach": grp_reach,
                "reach_share_pct": round((grp_reach / total_reach) * 100.0, 1) if total_reach > 0 else 0.0,
                "avg_reach": round(grp_reach / len(reaches), 1),
                "median_reach": round(float(statistics.median(reaches)), 1),
                "avg_save_rate_pct": round(sum(save_rates) / len(save_rates), 2) if save_rates else 0.0,
                "avg_share_rate_pct": round(sum(share_rates) / len(share_rates), 2) if share_rates else 0.0,
                "avg_interaction_rate_pct": round(sum(inter_rates) / len(inter_rates), 2) if inter_rates else 0.0,
            }

        format_buckets: dict[str, list[InstagramInsightSnapshot]] = {}
        source_buckets: dict[str, list[InstagramInsightSnapshot]] = {}
        domain_buckets: dict[str, list[InstagramInsightSnapshot]] = {}
        for r in metric_rows:
            fmt = r.normalized_format or normalize_ig_format(r.media_type, r.media_product_type)
            src = _norm_src(r)
            dom = _norm_topic(r)
            format_buckets.setdefault(fmt, []).append(r)
            source_buckets.setdefault(src, []).append(r)
            if dom != "General":
                domain_buckets.setdefault(dom, []).append(r)

        def _sort_key(r: InstagramInsightSnapshot) -> tuple[float, int]:
            if sort_by == "save_rate":
                return ((r.saved / r.reach) * 100.0 if r.reach > 0 else 0.0, r.saved)
            if sort_by == "share_rate":
                return ((r.shares / r.reach) * 100.0 if r.reach > 0 else 0.0, r.shares)
            if sort_by == "saved":
                return (float(r.saved), r.reach)
            if sort_by == "shares":
                return (float(r.shares), r.reach)
            if sort_by == "score":
                return (float(r.engagement_score), r.reach)
            return (float(r.reach), r.saved)

        def _serialize_row(r: InstagramInsightSnapshot) -> dict[str, Any]:
            fmt = r.normalized_format or normalize_ig_format(r.media_type, r.media_product_type)
            src = _norm_src(r)
            dom = _norm_topic(r)
            return {
                "ig_media_id": r.ig_media_id,
                "generation_id": r.generation_id,
                "normalized_format": fmt,
                "source_origin": src,
                "domain": dom,
                "domain_override": r.domain_override,
                "topic_title": r.topic_title or "Instagram Post",
                "thumbnail_url": r.thumbnail_url,
                "views": r.views,
                "reach": r.reach,
                "likes": r.likes,
                "comments": r.comments,
                "saved": r.saved,
                "shares": r.shares,
                "total_interactions": r.total_interactions,
                "save_rate_pct": round((r.saved / r.reach) * 100.0, 2) if r.reach > 0 else 0.0,
                "share_rate_pct": round((r.shares / r.reach) * 100.0, 2) if r.reach > 0 else 0.0,
                "engagement_score": r.engagement_score,
                "published_at": r.published_at.isoformat() if r.published_at else None,
                "permalink": r.permalink,
            }

        ranked_posts = sorted(metric_rows, key=_sort_key, reverse=True)
        recent_all = sorted(
            filtered,
            key=lambda r: r.published_at.timestamp() if r.published_at else 0.0,
            reverse=True,
        )

        # Top Topics ranked by Save Rate % (with total reach/saves/shares)
        topic_breakdown = sorted(
            [
                {
                    "domain": dom,
                    "post_count": len(g_rows),
                    "total_reach": sum(x.reach for x in g_rows),
                    "total_saves": sum(x.saved for x in g_rows),
                    "total_shares": sum(x.shares for x in g_rows),
                    "save_rate_pct": round(
                        (sum(x.saved for x in g_rows) / sum(x.reach for x in g_rows)) * 100.0, 2
                    )
                    if sum(x.reach for x in g_rows) > 0
                    else 0.0,
                    "avg_score": round(sum(x.engagement_score for x in g_rows) / len(g_rows), 2),
                    "avg_reach": round(sum(x.reach for x in g_rows) / len(g_rows), 1),
                    "median_reach": round(float(statistics.median([x.reach for x in g_rows])), 1),
                    "avg_saves": round(sum(x.saved for x in g_rows) / len(g_rows), 1),
                }
                for dom, g_rows in domain_buckets.items()
                if g_rows
            ],
            key=lambda x: (x["save_rate_pct"], x["total_saves"]),
            reverse=True,
        )

        # IST Time-bucketed Trend Series (Daily / Weekly / Monthly)
        gran = (trend_granularity or "weekly").lower().strip()
        if gran not in ("daily", "weekly", "monthly"):
            gran = "weekly"
        ist_offset = timedelta(hours=5, minutes=30)

        trend_buckets: dict[str, dict[str, Any]] = {}
        for r in metric_rows:
            pub = _pub_utc(r.published_at)
            if pub is None:
                continue
            pub_ist = pub + ist_offset
            if gran == "monthly":
                bucket_dt = pub_ist.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
                label = bucket_dt.strftime("%b %y")
            elif gran == "daily":
                bucket_dt = pub_ist.replace(hour=0, minute=0, second=0, microsecond=0)
                label = bucket_dt.strftime("%b %d")
            else:
                week_start = (pub_ist - timedelta(days=pub_ist.weekday())).replace(
                    hour=0, minute=0, second=0, microsecond=0
                )
                week_end = week_start + timedelta(days=6)
                bucket_dt = week_start
                label = f"{week_start.strftime('%b %d')}–{week_end.strftime('%d')}"
            key = bucket_dt.strftime("%Y-%m-%d")
            entry = trend_buckets.setdefault(
                key,
                {
                    "sort_key": bucket_dt.timestamp(),
                    "label": label,
                    "reach": 0,
                    "saves": 0,
                    "shares": 0,
                    "post_count": 0,
                },
            )
            entry["reach"] += int(r.reach or 0)
            entry["saves"] += int(r.saved or 0)
            entry["shares"] += int(r.shares or 0)
            entry["post_count"] += 1

        max_points = 14 if gran == "daily" else 12
        sorted_buckets = sorted(trend_buckets.values(), key=lambda x: x["sort_key"])[-max_points:]
        trend_series: list[dict[str, Any]] = []
        prev_reach: int | None = None
        for v in sorted_buckets:
            pc = max(1, int(v["post_count"]))
            wow_pct: float | None = None
            if prev_reach is not None and prev_reach > 0:
                wow_pct = round(((v["reach"] - prev_reach) / prev_reach) * 100.0, 1)
            trend_series.append(
                {
                    "label": v["label"],
                    "reach": v["reach"],
                    "saves": v["saves"],
                    "shares": v["shares"],
                    "post_count": v["post_count"],
                    "avg_reach": round(v["reach"] / pc),
                    "avg_saves": round(v["saves"] / pc),
                    "avg_shares": round(v["shares"] / pc),
                    "wow_reach_pct": wow_pct,
                }
            )
            prev_reach = int(v["reach"])

        fmt_comp = {
            fmt: _summarize_group(g_rows)
            for fmt, g_rows in sorted(format_buckets.items())
        }
        src_comp = {
            src: _summarize_group(g_rows)
            for src, g_rows in sorted(source_buckets.items())
        }

        # Pure data-backed Key Insights (zero hardcoding, minimum sample guard >= 3)
        key_insights: list[dict[str, str]] = []
        fmt_labels = {
            "reel": "Reels",
            "carousel": "Carousels",
            "image": "Single Images",
            "video": "Videos",
        }
        eligible_fmts = [
            (fmt, st)
            for fmt, st in fmt_comp.items()
            if fmt in ("reel", "carousel", "image") and int(st.get("count") or 0) >= 3
        ]
        if len(eligible_fmts) >= 2:
            # 1. Reach winner
            by_reach = sorted(
                eligible_fmts, key=lambda x: float(x[1].get("avg_reach") or 0.0), reverse=True
            )
            top_r_fmt, top_r_st = by_reach[0]
            sec_r_fmt, sec_r_st = by_reach[1]
            top_r = float(top_r_st.get("avg_reach") or 0.0)
            sec_r = float(sec_r_st.get("avg_reach") or 0.0)
            if top_r > 0 and sec_r > 0:
                pct_diff = round(((top_r - sec_r) / sec_r) * 100)
                if pct_diff >= 5:
                    key_insights.append(
                        {
                            "icon": "reach",
                            "headline": f"{fmt_labels[top_r_fmt]} give {pct_diff}% higher reach",
                            "detail": f"than {fmt_labels[sec_r_fmt].lower()} on average ({int(top_r):,} vs {int(sec_r):,}).",
                        }
                    )

            # 2. Save rate winner
            by_saves = sorted(
                eligible_fmts,
                key=lambda x: float(x[1].get("avg_save_rate_pct") or 0.0),
                reverse=True,
            )
            top_s_fmt, top_s_st = by_saves[0]
            sec_s_fmt, sec_s_st = by_saves[1]
            top_s = float(top_s_st.get("avg_save_rate_pct") or 0.0)
            sec_s = float(sec_s_st.get("avg_save_rate_pct") or 0.0)
            if top_s > 0 and sec_s > 0:
                mult = round(top_s / sec_s, 1)
                if mult >= 1.1:
                    key_insights.append(
                        {
                            "icon": "saves",
                            "headline": f"{fmt_labels[top_s_fmt]} drive {mult}× higher saves",
                            "detail": f"rate than {fmt_labels[sec_s_fmt].lower()} ({top_s}% vs {sec_s}%).",
                        }
                    )

        # 3. Top topics by save rate (min 3 posts each)
        eligible_topics = sorted(
            [
                t
                for t in topic_breakdown
                if int(t.get("post_count") or 0) >= 3
                and float(t.get("save_rate_pct") or 0.0) > 0
            ],
            key=lambda x: float(x.get("save_rate_pct") or 0.0),
            reverse=True,
        )
        if len(eligible_topics) >= 2:
            t1, t2 = eligible_topics[0], eligible_topics[1]
            key_insights.append(
                {
                    "icon": "topic",
                    "headline": f"{t1['domain']} and {t2['domain']} topics",
                    "detail": f"have the best save rate ({t1['save_rate_pct']}% & {t2['save_rate_pct']}%).",
                }
            )
        elif len(eligible_topics) == 1:
            t1 = eligible_topics[0]
            key_insights.append(
                {
                    "icon": "topic",
                    "headline": f"{t1['domain']} leads in save rate",
                    "detail": f"at {t1['save_rate_pct']}% across {t1['post_count']} posts.",
                }
            )

        # 4. AI Agent vs Manual comparison
        ai_st = src_comp.get("ai_agent")
        man_st = src_comp.get("manual")
        if (
            ai_st
            and man_st
            and int(ai_st.get("count") or 0) >= 3
            and int(man_st.get("count") or 0) >= 3
        ):
            ai_sr = float(ai_st.get("avg_save_rate_pct") or 0.0)
            man_sr = float(man_st.get("avg_save_rate_pct") or 0.0)
            if man_sr > 0 and ai_sr != man_sr:
                diff = round(((ai_sr - man_sr) / man_sr) * 100)
                if diff >= 0:
                    key_insights.append(
                        {
                            "icon": "source",
                            "headline": f"AI Agent posts perform {diff}% better",
                            "detail": f"in save rate compared to manual posts ({ai_sr}% vs {man_sr}%).",
                        }
                    )
                else:
                    key_insights.append(
                        {
                            "icon": "source",
                            "headline": f"Manual posts lead by {abs(diff)}%",
                            "detail": f"in save rate vs AI Agent posts ({man_sr}% vs {ai_sr}%).",
                        }
                    )
        else:
            ai_cnt = int((ai_st or {}).get("count") or 0)
            key_insights.append(
                {
                    "icon": "source",
                    "headline": "AI Agent vs Manual comparison building",
                    "detail": f"Currently {ai_cnt} AI Agent post(s) tracked — need 3+ to compare fairly.",
                }
            )

        # 5. Best posting window (IST 3-hour slots, min 3 posts)
        ist_tz = timezone(timedelta(hours=5, minutes=30))
        slot_reaches: dict[int, list[int]] = {}
        all_reaches: list[int] = []
        for r in metric_rows:
            pub_dt = _pub_utc(r.published_at)
            if pub_dt is None:
                continue
            r_reach = int(r.reach or 0)
            if r_reach <= 0:
                continue
            ist_hour = pub_dt.astimezone(ist_tz).hour
            slot_start = (ist_hour // 3) * 3
            slot_reaches.setdefault(slot_start, []).append(r_reach)
            all_reaches.append(r_reach)

        eligible_slots = [
            (slot, vals) for slot, vals in slot_reaches.items() if len(vals) >= 3
        ]
        if eligible_slots and all_reaches:
            overall_avg = sum(all_reaches) / len(all_reaches)
            best_slot, best_vals = max(
                eligible_slots, key=lambda kv: sum(kv[1]) / len(kv[1])
            )
            best_avg = sum(best_vals) / len(best_vals)
            if overall_avg > 0:
                lift = round(((best_avg - overall_avg) / overall_avg) * 100)

                def _fmt_hr(h: int) -> str:
                    h24 = h % 24
                    suffix = "AM" if h24 < 12 else "PM"
                    h12 = h24 % 12 or 12
                    return f"{h12} {suffix}"

                slot_label = f"{_fmt_hr(best_slot)} – {_fmt_hr(best_slot + 3)} IST"
                key_insights.append(
                    {
                        "icon": "time",
                        "headline": f"Best posting window: {slot_label}",
                        "detail": (
                            f"({lift}% higher average reach across {len(best_vals)} posts)."
                            if lift > 0
                            else f"(consistent reach across {len(best_vals)} posts)."
                        ),
                    }
                )

        return {
            "total_tracked": len(filtered),
            "total_synced_metrics": len(synced_rows),
            "mature_scored_count": len(mature_rows),
            "maturity_hours": maturity_hours,
            "followers_count": int(sync_state.followers_count or 0),
            "ig_media_count": int(sync_state.ig_media_count or 0),
            "total_reach": total_reach,
            "total_saves": total_saves,
            "total_shares": total_shares,
            "period_deltas": period_deltas,
            "available_topics": available_topics,
            "trend_series": trend_series,
            "insights_mode": (
                "full_insights"
                if synced_rows
                else ("basic_media" if filtered else "none")
            ),
            "sync_state": {
                "sync_status": sync_state.sync_status,
                "backfill_completed": sync_state.backfill_completed,
                "total_discovered": sync_state.total_discovered,
                "total_synced": sync_state.total_synced,
                "followers_count": sync_state.followers_count,
                "ig_media_count": sync_state.ig_media_count,
                "last_api_usage_pct": sync_state.last_api_usage_pct,
                "last_sync_completed_at": (
                    sync_state.last_sync_completed_at.isoformat()
                    if sync_state.last_sync_completed_at
                    else None
                ),
                "last_error": sync_state.last_error,
            },
            "format_comparison": fmt_comp,
            "source_comparison": src_comp,
            "key_insights": key_insights,
            "domain_rankings": topic_breakdown,
            "top_posts_total": len(ranked_posts),
            "top_posts": [
                _serialize_row(r)
                for r in ranked_posts[posts_offset : posts_offset + posts_limit]
            ],
            "recent_posts": [_serialize_row(r) for r in recent_all[:15]],
        }
