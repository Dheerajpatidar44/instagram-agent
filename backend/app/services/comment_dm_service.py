"""Per-post Instagram Comment-to-DM automation service."""

import json
import random
import re
from datetime import datetime, timedelta, timezone

import httpx

from app.config import (
    Settings,
    get_settings,
    is_instagram_login_token,
    normalize_instagram_access_token,
)
from app.database.models import CommentDmRuleRecord
from app.database.repository import GenerationRepository
from app.database.session import get_session_factory
from app.schemas.auto_dm import AutoDmButton
from app.schemas.comment_dm import (
    CommentDmActivityResponse,
    CommentDmDeliveryItem,
    CommentDmRuleConfig,
    CommentDmSummaryCounts,
    InstagramPostItem,
    InstagramPostsPageResponse,
    NormalizedCommentEvent,
    UpsertCommentDmRuleRequest,
)
from app.services.instagram_messaging_service import (
    AmbiguousSendTimeoutError,
    InstagramMessagingService,
)
from app.services.instagram_publisher_service import graph_get_json
from app.utils.errors import AppError, ConfigurationAppError, NotFoundAppError
from app.utils.logging import get_logger

logger = get_logger(__name__)

_USERNAME_PLACEHOLDER_RE = re.compile(
    r"<\s*(?:username|name)\s*>|\{\{\s*(?:username|name)\s*\}\}", re.IGNORECASE
)
_PRIVATE_REPLY_MAX_AGE_DAYS = 7


def _ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _parse_json_list(raw: str | None) -> list:
    if not raw:
        return []
    try:
        val = json.loads(raw)
        return val if isinstance(val, list) else []
    except Exception:
        return []


def _parse_resources(raw: str | None) -> list[AutoDmButton]:
    items = _parse_json_list(raw)
    out: list[AutoDmButton] = []
    for item in items[:3]:
        try:
            out.append(AutoDmButton.model_validate(item))
        except Exception:
            continue
    return out


def _render_comment_dm_text(template: str, username: str | None) -> str:
    clean = (username or "").strip().lstrip("@") or "there"
    return _USERNAME_PLACEHOLDER_RE.sub(clean, template)


def _append_plain_resource_links(text: str, resources: list[AutoDmButton]) -> str:
    if not resources:
        return text
    lines = [text.rstrip(), ""]
    for res in resources:
        lines.append(f"• {res.title}: {res.url}")
    return "\n".join(lines)


def match_comment_trigger(
    *,
    comment_text: str,
    trigger_mode: str,
    match_type: str,
    keywords: list[str],
) -> tuple[bool, str | None]:
    """Evaluate a comment against per-post trigger rules safely."""
    cleaned_comment = (comment_text or "").strip()
    if trigger_mode == "any_comment":
        if not cleaned_comment:
            return False, None
        return True, "any_comment"

    if not cleaned_comment or not keywords:
        return False, None

    low_comment = cleaned_comment.lower()
    stripped_exact = re.sub(r"^[\W_]+|[\W_]+$", "", low_comment, flags=re.UNICODE)

    for kw in keywords:
        clean_kw = (kw or "").strip()
        if not clean_kw:
            continue
        low_kw = clean_kw.lower()
        if match_type == "exact":
            cleaned_kw_exact = re.sub(r"^[\W_]+|[\W_]+$", "", low_kw, flags=re.UNICODE)
            if low_comment == low_kw or (
                cleaned_kw_exact and stripped_exact == cleaned_kw_exact
            ):
                return True, clean_kw
        else:
            # Word-boundary matching for alphanumeric tokens avoids matching e.g. 'notes' inside 'denotes'
            if re.search(r"[a-z0-9]", low_kw):
                pattern = r"(?<![a-z0-9])" + re.escape(low_kw) + r"(?![a-z0-9])"
                if re.search(pattern, low_comment):
                    return True, clean_kw
            elif low_kw in low_comment:
                return True, clean_kw

    return False, None


class CommentDmService:
    """Manages per-post Comment-to-DM rules, Meta media listing, webhook ingestion, and outbox."""

    def __init__(
        self,
        settings: Settings | None = None,
        *,
        messaging: InstagramMessagingService | None = None,
    ) -> None:
        self.settings = settings or get_settings()
        self.messaging = messaging or InstagramMessagingService(self.settings)

    def _resolve_account_id(self, account_id: str | None = None) -> str:
        resolved = (account_id or self.settings.instagram_ig_user_id or "default_ig").strip()
        return resolved or "default_ig"

    @staticmethod
    def _to_rule_config(
        rec: CommentDmRuleRecord, *, sent_count: int = 0
    ) -> CommentDmRuleConfig:
        return CommentDmRuleConfig(
            id=rec.id,
            instagram_account_id=rec.instagram_account_id,
            media_id=rec.media_id,
            media_caption_preview=rec.media_caption_preview,
            media_thumbnail_url=rec.media_thumbnail_url,
            media_permalink=rec.media_permalink,
            media_published_at=rec.media_published_at,
            is_enabled=rec.is_enabled,
            trigger_mode=rec.trigger_mode,  # type: ignore[arg-type]
            match_type=rec.match_type,  # type: ignore[arg-type]
            keywords=[str(k) for k in _parse_json_list(rec.keywords_json)],
            include_replies=rec.include_replies,
            dm_message=rec.dm_message,
            resources=_parse_resources(rec.resources_json),
            public_reply_enabled=rec.public_reply_enabled,
            public_reply_messages=[
                str(m) for m in _parse_json_list(rec.public_reply_messages_json)
            ],
            dms_sent_count=sent_count,
            created_at=rec.created_at,
            updated_at=rec.updated_at,
        )

    async def list_published_posts(
        self, *, after: str | None = None, limit: int = 12
    ) -> InstagramPostsPageResponse:
        account_id = self._resolve_account_id()
        factory = get_session_factory()
        async with factory() as session:
            repo = GenerationRepository(session)
            rule_rows = await repo.list_comment_dm_rules(instagram_account_id=account_id)
            sent_counts = await repo.get_comment_dm_sent_counts_by_rule(
                instagram_account_id=account_id
            )

        rules_list = [
            self._to_rule_config(r, sent_count=sent_counts.get(r.id, 0))
            for r in rule_rows
        ]
        rules_by_media = {r.media_id: r for r in rules_list}

        if self.settings.dev_mock_mode:
            mock_posts = [
                InstagramPostItem(
                    media_id="mock_media_1",
                    caption="Comment NOTES to receive our SQL Interview Notes PDF!",
                    media_type="CAROUSEL_ALBUM",
                    thumbnail_url=None,
                    permalink="https://instagram.com/p/mock1",
                    published_at=datetime.now(timezone.utc) - timedelta(days=1),
                    comments_count=11,
                    likes_count=55,
                    rule=rules_by_media.get("mock_media_1"),
                ),
                InstagramPostItem(
                    media_id="mock_media_2",
                    caption="Data Analytics Roadmap 2027 — Comment ROADMAP!",
                    media_type="VIDEO",
                    media_product_type="REELS",
                    thumbnail_url=None,
                    permalink="https://instagram.com/p/mock2",
                    published_at=datetime.now(timezone.utc) - timedelta(days=2),
                    comments_count=5,
                    likes_count=53,
                    rule=rules_by_media.get("mock_media_2"),
                ),
            ]
            return InstagramPostsPageResponse(
                items=mock_posts, rules=rules_list, next_cursor=None
            )

        token = normalize_instagram_access_token(self.settings.instagram_access_token)
        if not token:
            raise ConfigurationAppError(
                "Instagram access token is not configured.",
                user_message="Instagram access token is missing in backend .env.",
            )

        target_node = "me" if is_instagram_login_token(token) else account_id
        params: dict[str, str | int] = {
            "fields": "id,caption,media_type,media_product_type,media_url,thumbnail_url,permalink,timestamp,comments_count,like_count",
            "limit": limit,
            "access_token": token,
        }
        if after:
            params["after"] = after

        async with httpx.AsyncClient(timeout=15.0) as client:
            payload = await graph_get_json(
                client,
                self.settings.instagram_graph_api_version,
                f"{target_node}/media",
                params,
            )

        posts: list[InstagramPostItem] = []
        for item in payload.get("data") or []:
            mid = str(item.get("id") or "").strip()
            if not mid:
                continue
            thumb = item.get("thumbnail_url") or item.get("media_url")
            ts_raw = item.get("timestamp")
            pub_dt = None
            if ts_raw:
                try:
                    pub_dt = datetime.fromisoformat(str(ts_raw).replace("Z", "+00:00"))
                except Exception:
                    pub_dt = None
            posts.append(
                InstagramPostItem(
                    media_id=mid,
                    caption=str(item.get("caption") or ""),
                    media_type=str(item.get("media_type") or "IMAGE"),
                    media_product_type=item.get("media_product_type"),
                    thumbnail_url=thumb,
                    permalink=item.get("permalink"),
                    published_at=pub_dt,
                    comments_count=item.get("comments_count"),
                    likes_count=item.get("like_count"),
                    rule=rules_by_media.get(mid),
                )
            )

        next_cursor = ((payload.get("paging") or {}).get("cursors") or {}).get("after")
        has_next = bool((payload.get("paging") or {}).get("next"))
        return InstagramPostsPageResponse(
            items=posts,
            rules=rules_list,
            next_cursor=next_cursor if has_next else None,
        )

    async def get_rule(self, media_id: str) -> CommentDmRuleConfig | None:
        account_id = self._resolve_account_id()
        factory = get_session_factory()
        async with factory() as session:
            repo = GenerationRepository(session)
            rec = await repo.get_comment_dm_rule(
                instagram_account_id=account_id, media_id=media_id
            )
            if not rec:
                return None
            counts = await repo.get_comment_dm_sent_counts_by_rule(
                instagram_account_id=account_id
            )
            return self._to_rule_config(rec, sent_count=counts.get(rec.id, 0))

    async def _verify_media_accessible(self, media_id: str) -> dict:
        if self.settings.dev_mock_mode:
            return {"id": media_id}
        token = normalize_instagram_access_token(self.settings.instagram_access_token)
        if not token:
            return {"id": media_id}
        async with httpx.AsyncClient(timeout=10.0) as client:
            return await graph_get_json(
                client,
                self.settings.instagram_graph_api_version,
                media_id,
                {
                    "fields": "id,caption,media_type,media_url,thumbnail_url,permalink,timestamp",
                    "access_token": token,
                },
            )

    async def upsert_rule(
        self, media_id: str, payload: UpsertCommentDmRuleRequest
    ) -> CommentDmRuleConfig:
        account_id = self._resolve_account_id()
        media_meta = await self._verify_media_accessible(media_id)

        caption_preview = payload.media_caption_preview
        if not caption_preview and media_meta.get("caption"):
            caption_preview = str(media_meta["caption"])[:280]
        thumb = payload.media_thumbnail_url or media_meta.get("thumbnail_url") or media_meta.get("media_url")
        permalink = payload.media_permalink or media_meta.get("permalink")
        pub_at = payload.media_published_at
        if pub_at is None and media_meta.get("timestamp"):
            try:
                pub_at = datetime.fromisoformat(
                    str(media_meta["timestamp"]).replace("Z", "+00:00")
                )
            except Exception:
                pub_at = None

        factory = get_session_factory()
        async with factory() as session:
            repo = GenerationRepository(session)
            rec = await repo.upsert_comment_dm_rule(
                instagram_account_id=account_id,
                media_id=media_id,
                is_enabled=payload.is_enabled,
                trigger_mode=payload.trigger_mode,
                match_type=payload.match_type,
                keywords_json=json.dumps(payload.keywords),
                include_replies=payload.include_replies,
                dm_message=payload.dm_message,
                resources_json=json.dumps([r.model_dump() for r in payload.resources]),
                public_reply_enabled=payload.public_reply_enabled,
                public_reply_messages_json=json.dumps(payload.public_reply_messages),
                media_caption_preview=caption_preview,
                media_thumbnail_url=thumb,
                media_permalink=permalink,
                media_published_at=pub_at,
            )
            counts = await repo.get_comment_dm_sent_counts_by_rule(
                instagram_account_id=account_id
            )
            return self._to_rule_config(rec, sent_count=counts.get(rec.id, 0))

    async def toggle_rule(self, media_id: str, is_enabled: bool) -> CommentDmRuleConfig:
        account_id = self._resolve_account_id()
        factory = get_session_factory()
        async with factory() as session:
            repo = GenerationRepository(session)
            rec = await repo.set_comment_dm_rule_enabled(
                instagram_account_id=account_id,
                media_id=media_id,
                is_enabled=is_enabled,
            )
            if not rec:
                raise NotFoundAppError(
                    f"No Comment-to-DM rule found for post '{media_id}'."
                )
            counts = await repo.get_comment_dm_sent_counts_by_rule(
                instagram_account_id=account_id
            )
            return self._to_rule_config(rec, sent_count=counts.get(rec.id, 0))

    async def get_activity(
        self,
        *,
        limit: int = 20,
        offset: int = 0,
        status_filter: str | None = None,
    ) -> CommentDmActivityResponse:
        account_id = self._resolve_account_id()
        factory = get_session_factory()
        async with factory() as session:
            repo = GenerationRepository(session)
            summary = await repo.get_comment_dm_summary_counts(
                instagram_account_id=account_id
            )
            rows, total_items = await repo.list_comment_dm_deliveries(
                instagram_account_id=account_id,
                limit=limit,
                offset=offset,
                status_filter=status_filter,
            )
            items = [
                CommentDmDeliveryItem(
                    id=d.id,
                    media_id=d.media_id,
                    media_caption_preview=cap,
                    comment_id=d.comment_id,
                    commenter_igsid=d.commenter_igsid,
                    commenter_username=d.commenter_username,
                    comment_text=d.comment_text,
                    matched_keyword=d.matched_keyword,
                    resources_sent=_parse_resources(d.resources_snapshot_json),
                    status=d.status,
                    meta_message_id=d.meta_message_id,
                    public_reply_status=d.public_reply_status,
                    public_reply_id=d.public_reply_id,
                    public_reply_error=d.public_reply_error,
                    error_code=d.error_code,
                    error_message=d.error_message,
                    received_at=d.received_at,
                    sent_at=d.sent_at,
                )
                for d, cap in rows
            ]
            return CommentDmActivityResponse(
                summary=CommentDmSummaryCounts(**summary),
                total_items=total_items,
                items=items,
            )

    async def ingest_comment_event(self, event: NormalizedCommentEvent) -> str:
        """Validate comment against per-post rule and durably enqueue eligible private reply."""
        account_id = self._resolve_account_id(event.instagram_account_id)
        if not event.comment_id or not event.media_id or not event.commenter_igsid:
            return "ignored_invalid"
        if event.commenter_igsid == account_id:
            return "ignored_self"

        factory = get_session_factory()
        async with factory() as session:
            repo = GenerationRepository(session)
            rule = await repo.get_comment_dm_rule(
                instagram_account_id=account_id, media_id=event.media_id
            )
            if not rule or not rule.is_enabled:
                return "ignored_unconfigured_or_disabled"

            if event.parent_comment_id and not rule.include_replies:
                return "ignored_reply"

            keywords = [str(k) for k in _parse_json_list(rule.keywords_json)]
            matched, matched_kw = match_comment_trigger(
                comment_text=event.comment_text,
                trigger_mode=rule.trigger_mode,
                match_type=rule.match_type,
                keywords=keywords,
            )
            if not matched:
                return "ignored_unmatched"

            pub_reply_snapshot: str | None = None
            if rule.public_reply_enabled:
                reply_choices = [
                    str(m).strip()
                    for m in _parse_json_list(rule.public_reply_messages_json)
                    if str(m).strip()
                ]
                if reply_choices:
                    chosen = random.choice(reply_choices)
                    pub_reply_snapshot = _render_comment_dm_text(
                        chosen, event.commenter_username
                    )

            delivery = await repo.enqueue_comment_dm_delivery(
                rule_id=rule.id,
                instagram_account_id=account_id,
                media_id=event.media_id,
                comment_id=event.comment_id,
                commenter_igsid=event.commenter_igsid,
                commenter_username=event.commenter_username,
                comment_text=event.comment_text,
                parent_comment_id=event.parent_comment_id,
                comment_timestamp=_ensure_utc(event.comment_timestamp),
                matched_keyword=matched_kw,
                message_snapshot=rule.dm_message,
                resources_snapshot_json=rule.resources_json,
                public_reply_snapshot=pub_reply_snapshot,
            )
        if delivery:
            try:
                from app.workers.comment_dm_worker import get_comment_dm_worker

                get_comment_dm_worker(self.settings).wake()
            except Exception as exc:
                logger.warning("Failed to wake Comment-to-DM worker: %s", exc)
            return "queued"
        return "deduplicated"

    async def process_due_deliveries(
        self, *, now_utc: datetime | None = None
    ) -> dict[str, int]:
        """Claim and send queued Comment-to-DM private replies safely."""
        current_utc = _ensure_utc(now_utc or datetime.now(timezone.utc))
        factory = get_session_factory()
        stats = {
            "sent": 0,
            "cancelled": 0,
            "expired": 0,
            "requeued": 0,
            "uncertain": 0,
            "failed": 0,
        }

        async with factory() as session:
            repo = GenerationRepository(session)
            claimed = await repo.claim_due_comment_dm_deliveries(now_utc=current_utc)

        for row in claimed:
            # Verify rule still enabled + within Meta 7-day private reply window
            async with factory() as session:
                repo = GenerationRepository(session)
                rule = await repo.get_comment_dm_rule(
                    instagram_account_id=row.instagram_account_id,
                    media_id=row.media_id,
                )
                fresh = await session.get(type(row), row.id)
                if not fresh:
                    continue

                if not rule or not rule.is_enabled:
                    fresh.status = "cancelled"
                    fresh.error_message = "Post automation was disabled before send."
                    await session.commit()
                    stats["cancelled"] += 1
                    continue

                age = current_utc - _ensure_utc(fresh.comment_timestamp)
                if age > timedelta(days=_PRIVATE_REPLY_MAX_AGE_DAYS):
                    fresh.status = "expired"
                    fresh.error_message = (
                        "Comment is older than Meta's 7-day Private Reply window."
                    )
                    await session.commit()
                    stats["expired"] += 1
                    continue

            resources = _parse_resources(row.resources_snapshot_json)
            personalized_text = _render_comment_dm_text(
                row.message_snapshot, row.commenter_username
            )

            sent_mid: str | None = None
            new_status = "sent"
            err_code = ""
            err_msg: str | None = None
            next_retry: datetime | None = None

            try:
                sent_mid = await self.messaging.send_private_reply(
                    ig_user_id=row.instagram_account_id,
                    comment_id=row.comment_id,
                    text=personalized_text,
                    buttons=resources,
                )
            except AmbiguousSendTimeoutError as exc:
                # Never auto-retry a one-shot Private Reply on timeout!
                new_status = "uncertain"
                err_code = "timeout"
                err_msg = (
                    f"{exc.user_message} Marked uncertain to prevent duplicate DM."
                )
            except AppError as exc:
                subcode = getattr(exc, "meta_error_subcode", "")
                code = getattr(exc, "meta_error_code", "")
                # Non-follower rich-button rejection (subcode 1545133) -> fallback to plain text + URLs once
                if subcode == "1545133" and resources:
                    try:
                        plain = _append_plain_resource_links(personalized_text, resources)
                        sent_mid = await self.messaging.send_private_reply(
                            ig_user_id=row.instagram_account_id,
                            comment_id=row.comment_id,
                            text=plain,
                            buttons=None,
                        )
                    except AmbiguousSendTimeoutError as tex:
                        new_status = "uncertain"
                        err_code = "timeout"
                        err_msg = tex.user_message
                    except Exception as fex:
                        new_status = "failed"
                        err_code = code or "fallback_failed"
                        err_msg = fex.user_message if isinstance(fex, AppError) else str(fex)
                elif exc.retryable and row.attempt_count < 3:
                    new_status = "queued"
                    delay_sec = [30, 120, 600][min(2, max(0, row.attempt_count - 1))]
                    next_retry = current_utc + timedelta(seconds=delay_sec)
                    err_code = code or "retryable"
                    err_msg = exc.user_message
                else:
                    new_status = "failed"
                    err_code = code or "api_error"
                    err_msg = exc.user_message
            except Exception as exc:
                new_status = "failed"
                err_code = "unknown"
                err_msg = str(exc)

            pub_status = row.public_reply_status
            pub_id: str | None = None
            pub_err: str | None = None
            if new_status == "sent" and row.public_reply_snapshot:
                try:
                    pub_id = await self.messaging.reply_to_comment(
                        comment_id=row.comment_id,
                        message=row.public_reply_snapshot,
                    )
                    pub_status = "sent"
                except Exception as rex:
                    pub_status = "failed"
                    pub_err = rex.user_message if isinstance(rex, AppError) else str(rex)
                    logger.warning(
                        "Public comment reply failed for %s: %s",
                        row.comment_id,
                        pub_err,
                    )

            done_utc = datetime.now(timezone.utc)
            async with factory() as session:
                fresh = await session.get(type(row), row.id)
                if not fresh:
                    continue
                fresh.status = new_status
                fresh.error_code = err_code or None
                fresh.error_message = err_msg
                fresh.next_retry_at = next_retry
                if new_status == "sent":
                    fresh.meta_message_id = sent_mid
                    fresh.sent_at = done_utc
                    if row.public_reply_snapshot:
                        fresh.public_reply_status = pub_status
                        fresh.public_reply_id = pub_id
                        fresh.public_reply_error = pub_err
                await session.commit()

            stat_key = "requeued" if new_status == "queued" else new_status
            stats[stat_key] = stats.get(stat_key, 0) + 1

        return stats

    async def purge_old_deliveries(
        self, *, retention_days: int = 30, now_utc: datetime | None = None
    ) -> int:
        factory = get_session_factory()
        async with factory() as session:
            repo = GenerationRepository(session)
            return await repo.purge_old_comment_dm_deliveries(
                retention_days=retention_days, now_utc=now_utc
            )
