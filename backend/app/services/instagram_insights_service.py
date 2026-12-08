"""Meta Instagram Graph API insights sync and performance scoring for Carousel feedback."""

import math
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any

import httpx

from app.config import (
    Settings,
    get_settings,
    is_instagram_login_token,
    normalize_instagram_access_token,
)
from app.database.models import InstagramInsightSnapshot
from app.database.repository import GenerationRepository
from app.database.session import get_session_factory
from app.services.instagram_publisher_service import graph_get_json
from app.utils.errors import AppError
from app.utils.logging import get_logger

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
    ("MIS Executive", ("mis ", "excel", "xlookup", "vlookup", "pivot", "spreadsheet", "tracker", "google sheets")),
    ("Data Analytics", ("data analyt", "sql", "power bi", "tableau", "dashboard", "kpi", "query", "join")),
    ("Business Analytics", ("business analyt", "churn", "conversion", "revenue", "stakeholder", "roi", "funnel")),
    ("Data Science", ("data scien", "machine learning", "ml ", "model", "statistics", "regression", "feature", "python")),
    ("Tech Roles & Interviews", ("interview", "resume", "fresher", "job", "hiring", "portfolio", "github", "career", "hr ")),
)


def _infer_carousel_domain(caption: str | None) -> str | None:
    """Infer role track for already-posted manual Instagram Carousels from caption text."""
    text = f" {' '.join((caption or '').lower().split())} "
    if not text.strip():
        return None
    best_domain: str | None = None
    best_hits = 0
    for domain, keywords in _DOMAIN_KEYWORDS:
        hits = sum(1 for kw in keywords if kw in text)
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
            await repo.delete_non_carousel_ig_insights()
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
