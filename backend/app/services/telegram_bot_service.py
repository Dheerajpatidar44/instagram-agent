"""Interactive Telegram Bot service for news digests, story/carousel selection, review, and approval."""

import asyncio
import html
import json
import re
from datetime import datetime, timedelta, timezone
from typing import Any, Awaitable, Callable

import httpx

from app.config import Settings, get_settings
from app.database.models import GenerationRecord, NewsDigestRecord
from app.database.repository import GenerationRepository
from app.database.session import get_session_factory
from app.image_processing.story_editorial_renderer import (
    STORY_STYLE_THEMES,
    StoryEditorialRenderer,
    resolve_story_spec,
)
from app.schemas.carousel_comparison import CarouselComparisonScript
from app.schemas.content_plan import StoryEditorialSpec
from app.schemas.idea_review import IdeaReviewResult
from app.schemas.learning_story import LearningTopicCandidate, LearningVisualPlan
from app.schemas.news import CaptionRewriteOutput, NewsSourceSnapshot
from app.services.carousel_research_service import CarouselResearchService
from app.services.gemini_service import GeminiService
from app.services.idea_review_service import IdeaReviewService
from app.services.instagram_insights_service import (
    CarouselPerformanceSummary,
    InstagramInsightsService,
)
from app.services.instagram_publisher_service import InstagramPublisherService
from app.services.learning_story_service import LearningStoryService
from app.services.news_research_service import IST_TZ, NewsResearchService
from app.services.storage_service import StorageService
from app.utils.errors import AppError
from app.utils.logging import get_logger

logger = get_logger(__name__)


class TelegramBotService:
    """Handles Telegram Bot API messaging, long polling, inline callbacks, and edit state."""

    def __init__(
        self,
        settings: Settings | None = None,
        *,
        http_client: httpx.AsyncClient | None = None,
        storage: StorageService | None = None,
        gemini: GeminiService | None = None,
        news_service: NewsResearchService | None = None,
        carousel_service: CarouselResearchService | None = None,
        learning_service: LearningStoryService | None = None,
        idea_review_service: IdeaReviewService | None = None,
        ig_publisher: InstagramPublisherService | None = None,
        insights_service: InstagramInsightsService | None = None,
        generation_starter: Callable[..., Awaitable[str]] | None = None,
        slide_regenerator: Callable[..., Awaitable[None]] | None = None,
    ) -> None:
        self.settings = settings or get_settings()
        self._external_client = http_client
        self._shared_client: httpx.AsyncClient | None = None
        self._shared_client_loop: asyncio.AbstractEventLoop | None = None
        self.storage = storage or StorageService(self.settings)
        self.gemini = gemini or GeminiService(self.settings)
        self.news_service = news_service or NewsResearchService(
            gemini=self.gemini, settings=self.settings
        )
        self.insights_service = insights_service or InstagramInsightsService(self.settings)
        self.carousel_service = carousel_service or CarouselResearchService(
            settings=self.settings,
            gemini=self.gemini,
            storage=self.storage,
            insights_service=self.insights_service,
        )
        self.learning_service = learning_service or LearningStoryService(
            settings=self.settings,
            gemini=self.gemini,
            storage=self.storage,
        )
        self.idea_review_service = idea_review_service or IdeaReviewService(
            settings=self.settings,
            gemini=self.gemini,
            insights_service=self.insights_service,
        )
        self.ig_publisher = ig_publisher or InstagramPublisherService(self.settings)
        self._generation_starter = generation_starter
        self._slide_regenerator = slide_regenerator
        self._polling_task: asyncio.Task[None] | None = None
        self._stop_event = asyncio.Event()
        self._background_tasks: set[asyncio.Task[Any]] = set()
        self._active_render_locks: set[str] = set()

    def configure(self, settings: Settings) -> None:
        """Update settings across child services consistently."""
        self.settings = settings
        self.storage.settings = settings
        self.gemini.settings = settings
        self.news_service.settings = settings
        self.insights_service.settings = settings
        self.carousel_service.configure(settings)
        self.learning_service.configure(settings)
        self.idea_review_service.configure(settings)
        self.ig_publisher.settings = settings

    def _bot_api_url(self, method: str) -> str:
        token = (self.settings.telegram_bot_token or "").strip()
        return f"https://api.telegram.org/bot{token}/{method}"

    async def _close_shared_client(self) -> None:
        client = self._shared_client
        self._shared_client = None
        self._shared_client_loop = None
        if client is not None and not client.is_closed:
            try:
                await client.aclose()
            except Exception:
                pass

    async def _get_shared_client(self, timeout_seconds: float) -> httpx.AsyncClient:
        loop = asyncio.get_running_loop()
        if (
            self._shared_client is not None
            and not self._shared_client.is_closed
            and self._shared_client_loop is loop
        ):
            return self._shared_client
        await self._close_shared_client()
        proxy = (self.settings.telegram_proxy_url or "").strip() or None
        self._shared_client = httpx.AsyncClient(
            timeout=httpx.Timeout(timeout_seconds),
            limits=httpx.Limits(max_keepalive_connections=10, max_connections=20),
            proxy=proxy,
        )
        self._shared_client_loop = loop
        return self._shared_client

    async def _api_call(
        self,
        method: str,
        *,
        json_body: dict[str, Any] | None = None,
        data: dict[str, Any] | None = None,
        files: dict[str, Any] | None = None,
        timeout_seconds: float = 30.0,
    ) -> dict[str, Any]:
        url = self._bot_api_url(method)

        async def _execute(client: httpx.AsyncClient) -> dict[str, Any]:
            if files is not None:
                resp = await client.post(
                    url, data=data or {}, files=files, timeout=timeout_seconds
                )
            else:
                resp = await client.post(
                    url, json=json_body or {}, timeout=timeout_seconds
                )
            payload = resp.json()
            if resp.status_code >= 400 or not payload.get("ok"):
                desc = payload.get("description") or f"HTTP {resp.status_code}"
                raise RuntimeError(f"Telegram API '{method}' failed: {desc}")
            return payload

        max_retries = max(0, int(getattr(self.settings, "telegram_api_retries", 3)))
        last_exc: Exception | None = None
        for attempt in range(max_retries + 1):
            try:
                active_client = (
                    self._external_client
                    if self._external_client is not None
                    else await self._get_shared_client(timeout_seconds)
                )
                return await _execute(active_client)
            except httpx.TransportError as exc:
                last_exc = exc
                if self._external_client is None:
                    await self._close_shared_client()
                if attempt >= max_retries:
                    raise
                delay = min(4.0, 0.6 * (2**attempt))
                logger.warning(
                    "Telegram API '%s' transient network error (%s); retrying in %.1fs (%d/%d)",
                    method,
                    exc.__class__.__name__,
                    delay,
                    attempt + 1,
                    max_retries,
                )
                await asyncio.sleep(delay)

        assert last_exc is not None
        raise last_exc

    def _spawn_background(self, coro: Awaitable[Any], name: str) -> asyncio.Task[Any]:
        async def _runner() -> Any:
            try:
                return await coro
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception("Unhandled error in Telegram background task '%s'", name)

        task = asyncio.create_task(_runner(), name=name)
        self._background_tasks.add(task)
        task.add_done_callback(self._background_tasks.discard)
        return task

    @staticmethod
    def _is_comparison_carousel(record: GenerationRecord | None) -> bool:
        if not record or not record.plans_json:
            return False
        try:
            blob = json.loads(record.plans_json)
            return bool(
                blob.get("carousel_comparison")
                or (blob.get("content_plan") or {}).get("carousel_comparison")
            )
        except Exception:
            return False

    @staticmethod
    def _wants_ai_caption_rewrite(raw_text: str) -> bool:
        low = (raw_text or "").strip().lower()
        if low.startswith("/ai"):
            return True
        if len(low) <= 120 and any(
            kw in low
            for kw in (
                "new caption",
                "generate",
                "banao",
                "badiya",
                "better",
                "rewrite",
                "emoji",
                "shorter",
                "punchier",
                "hashtag",
                "hinglish",
                "ai caption",
                "change caption",
            )
        ):
            return True
        return False

    @staticmethod
    def _format_time_ago(published_at: datetime) -> str:
        now = datetime.now(timezone.utc)
        pub = (
            published_at.astimezone(timezone.utc)
            if published_at.tzinfo
            else published_at.replace(tzinfo=timezone.utc)
        )
        delta_mins = max(1, int((now - pub).total_seconds() // 60))
        if delta_mins < 60:
            return f"{delta_mins}m ago"
        hours = delta_mins // 60
        if hours < 24:
            return f"{hours}h ago"
        return f"{hours // 24}d ago"

    @staticmethod
    def build_digest_message_and_keyboard(
        digest: NewsDigestRecord,
    ) -> tuple[str, dict[str, Any]]:
        """Format daily news digest HTML message and per-item Story buttons."""
        lines = [
            f"<b>Verified Daily Tech &amp; AI Digest ({html.escape(digest.digest_date)})</b>",
            "<i>Fresh from trusted AI, IT, Tech &amp; Data sources (use /carousel for educational carousels):</i>\n",
        ]
        keyboard_rows: list[list[dict[str, str]]] = []

        for item in sorted(digest.items, key=lambda x: x.rank):
            cat_badge = html.escape(item.category.upper())
            title_esc = html.escape(item.title)
            src_esc = html.escape(item.source_name)
            url_esc = html.escape(item.source_url, quote=True)
            ago = TelegramBotService._format_time_ago(item.published_at)
            why_esc = html.escape(item.why_relevant or "")
            status_tag = (
                f" <b>[{html.escape(item.status.upper())}]</b>"
                if item.status != "available"
                else ""
            )

            lines.append(
                f"<b>{item.rank}. [{cat_badge}]</b> {title_esc}{status_tag}\n"
                f"   Source: <i>{src_esc}</i> ({ago}) · <a href=\"{url_esc}\">Verify Link</a>\n"
                f"   {why_esc}"
            )
            keyboard_rows.append(
                [
                    {
                        "text": f"#{item.rank} Story (9:16)",
                        "callback_data": f"pick:{digest.id}:{item.rank}:story",
                    }
                ]
            )

        lines.append("\nSelect any story below to generate your Instagram Story visual:")
        keyboard_rows.append(
            [{"text": "Refresh Latest News", "callback_data": f"refresh:{digest.id}"}]
        )
        return "\n\n".join(lines)[:4090], {"inline_keyboard": keyboard_rows}

    @staticmethod
    def build_carousel_draft_message_and_keyboard(
        generation_id: str,
        script: CarouselComparisonScript,
    ) -> tuple[str, dict[str, Any]]:
        """Format 10-slide comparison script draft for user review BEFORE generating images."""
        header = (
            f"<b>Carousel Content Draft</b> (<code>{html.escape(generation_id)}</code>)\n"
            f"<b>Track:</b> {html.escape(script.domain)}\n"
            f"<b>Topic:</b> {html.escape(script.topic_title)}\n"
            f"<b>Audience:</b> {html.escape(script.target_audience_segment)}\n"
        )
        slide_blocks: list[str] = []
        for s in script.slides:
            tag = "CTA" if s.slide_number == 10 else html.escape(s.concept_title)
            slide_blocks.append(
                f"<b>Slide {s.slide_number} ({tag})</b>\n"
                f"❌ {html.escape(s.wrong_text)}\n"
                f"✅ {html.escape(s.right_text)}"
            )
        caption_line = f"<b>Draft Caption:</b> {html.escape(script.instagram_caption[:260])}"
        full_text = header + "\n" + "\n\n".join(slide_blocks) + "\n\n" + caption_line
        keyboard = {
            "inline_keyboard": [
                [
                    {
                        "text": "Approve Content & Generate Images",
                        "callback_data": f"cgen:{generation_id}",
                    }
                ],
                [
                    {
                        "text": "Edit Slide Content",
                        "callback_data": f"cedit:{generation_id}",
                    },
                    {
                        "text": "Regenerate New Topic",
                        "callback_data": f"cregen:{generation_id}",
                    },
                ],
                [{"text": "Cancel", "callback_data": f"canc:{generation_id}"}],
            ]
        }
        return full_text[:4090], keyboard

    async def send_carousel_draft_to_telegram(
        self,
        generation_id: str,
        script: CarouselComparisonScript,
        *,
        chat_id: str | None = None,
    ) -> int:
        """Send researched 10-slide Carousel text script for human approval before rendering PNGs."""
        target_chat = (chat_id or self.settings.primary_telegram_chat_id).strip()
        if not target_chat:
            raise RuntimeError("No TELEGRAM_ALLOWED_CHAT_ID configured.")
        text, keyboard = self.build_carousel_draft_message_and_keyboard(generation_id, script)
        try:
            factory = get_session_factory()
            async with factory() as session:
                rec = await GenerationRepository(session).get_generation(generation_id)
                if rec and rec.plans_json:
                    note = (json.loads(rec.plans_json).get("content_plan") or {}).get(
                        "insight_strategy_note"
                    )
                    if note:
                        text = f"<i>{html.escape(str(note))}</i>\n\n{text}"
        except Exception:
            pass
        resp = await self.send_message(target_chat, text, reply_markup=keyboard)
        return int((resp.get("result") or {}).get("message_id") or 0)

    async def send_message(
        self,
        chat_id: str,
        text: str,
        *,
        reply_markup: dict[str, Any] | None = None,
        disable_web_page_preview: bool = True,
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "chat_id": chat_id,
            "text": text[:4096],
            "parse_mode": "HTML",
            "disable_web_page_preview": disable_web_page_preview,
        }
        if reply_markup is not None:
            payload["reply_markup"] = reply_markup
        return await self._api_call("sendMessage", json_body=payload)

    async def send_digest_to_telegram(
        self,
        digest_id: str,
        *,
        chat_id: str | None = None,
    ) -> int:
        """Send a persisted NewsDigestRecord to the authorized Telegram chat."""
        target_chat = (chat_id or self.settings.primary_telegram_chat_id).strip()
        if not target_chat:
            raise RuntimeError("No TELEGRAM_ALLOWED_CHAT_ID configured.")

        factory = get_session_factory()
        async with factory() as session:
            repo = GenerationRepository(session)
            digest = await repo.get_news_digest(digest_id)
            if not digest:
                raise RuntimeError(f"Digest '{digest_id}' not found.")
            text, keyboard = self.build_digest_message_and_keyboard(digest)

        resp = await self.send_message(target_chat, text, reply_markup=keyboard)
        msg_id = int((resp.get("result") or {}).get("message_id") or 0)

        async with factory() as session:
            repo = GenerationRepository(session)
            await repo.update_digest_telegram_info(
                digest_id,
                status="sent",
                telegram_chat_id=target_chat,
                telegram_message_id=msg_id or None,
            )
        return msg_id

    @staticmethod
    def parse_custom_ist_datetime(
        raw_text: str,
        *,
        now_ist: datetime | None = None,
    ) -> datetime:
        """Parse flexible IST time/date input into a future UTC datetime."""
        cleaned = " ".join((raw_text or "").strip().split())
        if not cleaned:
            raise ValueError("Please provide a schedule time.")

        ref_ist = (now_ist or datetime.now(IST_TZ)).astimezone(IST_TZ)
        low = cleaned.lower()

        target_date = ref_ist.date()
        time_part = cleaned

        if low.startswith("tomorrow "):
            target_date = ref_ist.date() + timedelta(days=1)
            time_part = cleaned[9:].strip()
        elif low.startswith("tom "):
            target_date = ref_ist.date() + timedelta(days=1)
            time_part = cleaned[4:].strip()
        elif low.startswith("today "):
            target_date = ref_ist.date()
            time_part = cleaned[6:].strip()
        else:
            date_match = re.match(r"^(\d{4}-\d{2}-\d{2})\s+(.+)$", cleaned)
            if date_match:
                try:
                    target_date = datetime.strptime(
                        date_match.group(1), "%Y-%m-%d"
                    ).date()
                except ValueError as exc:
                    raise ValueError("Invalid date. Use YYYY-MM-DD.") from exc
                time_part = date_match.group(2).strip()

        parsed_time = None
        for fmt in ("%H:%M", "%I:%M %p", "%I %p", "%I:%M%p", "%I%p"):
            try:
                parsed_time = datetime.strptime(time_part.upper(), fmt).time()
                break
            except ValueError:
                continue

        if parsed_time is None:
            raise ValueError(f"Could not understand time '{cleaned}'.")

        dt_ist = datetime.combine(target_date, parsed_time, tzinfo=IST_TZ)
        if dt_ist <= ref_ist:
            raise ValueError(
                f"{dt_ist.strftime('%Y-%m-%d %H:%M IST')} is already in the past."
            )
        return dt_ist.astimezone(timezone.utc)

    @staticmethod
    def build_idea_review_message_and_keyboard(
        review_id: str,
        idea: str,
        result: IdeaReviewResult,
    ) -> tuple[str, dict[str, Any]]:
        """Format data-grounded Idea Review report with one-click Story & Carousel launch buttons."""
        hooks_lines = "\n".join(
            f"  {idx}. {html.escape(h)}"
            for idx, h in enumerate(result.upgraded_hooks, start=1)
        )
        imp_lines = "\n".join(f"• {html.escape(i)}" for i in result.improvements)
        dup_block = (
            f"\n<b>Duplicate Alert:</b> {html.escape(result.duplicate_warning)}\n"
            if result.duplicate_warning.strip()
            else ""
        )
        text = (
            f"<b>Idea Review</b> (<code>{html.escape(review_id)}</code>)\n"
            f"<b>Idea:</b> <i>{html.escape(idea[:180])}</i>\n\n"
            f"<b>Verdict:</b> {html.escape(result.verdict)} (<b>{result.predicted_score:.1f}/10</b>)\n"
            f"<b>Best Format:</b> {html.escape(result.recommended_format)}\n"
            f"<i>{html.escape(result.format_reason)}</i>\n\n"
            f"<b>Performance Feedback:</b>\n{html.escape(result.data_backed_reasoning)}\n"
            f"{dup_block}\n"
            f"<b>Upgraded Hooks:</b>\n{hooks_lines}\n\n"
            f"<b>Suggested Tweaks:</b>\n{imp_lines}"
        )
        keyboard = {
            "inline_keyboard": [
                [
                    {
                        "text": "🚀 Create Learning Story",
                        "callback_data": f"rev_learn:{review_id}",
                    }
                ],
                [
                    {
                        "text": "📊 Create 10-Slide Carousel",
                        "callback_data": f"rev_car:{review_id}",
                    }
                ],
            ]
        }
        return text, keyboard

    @staticmethod
    def build_learning_digest_message_and_keyboard(
        digest_id: str,
        candidates: list[LearningTopicCandidate],
    ) -> tuple[str, dict[str, Any]]:
        """Format Top-5 AI Learning Story topics and inline selection buttons."""
        lines = [
            "<b>Today's Top 5 Learning Story Topics</b>",
            "<i>AI-researched &amp; non-repeating (9:16 dynamic visual + IOTA Academy logo)</i>\n",
        ]
        buttons: list[list[dict[str, str]]] = []
        row: list[dict[str, str]] = []
        for item in candidates:
            lines.append(
                f"<b>{item.rank}. [{html.escape(item.domain)}] {html.escape(item.topic_title)}</b>\n"
                f"<i>{html.escape(item.key_takeaway)}</i>\n"
                f"Visual Idea: {html.escape(item.suggested_visual_style)}\n"
            )
            row.append(
                {
                    "text": f"#{item.rank} Story",
                    "callback_data": f"lpick:{digest_id}:{item.rank}",
                }
            )
            if len(row) == 3:
                buttons.append(row)
                row = []
        if row:
            buttons.append(row)
        buttons.append(
            [{"text": "🔄 Refresh 5 Topics", "callback_data": f"lref:{digest_id}"}]
        )
        lines.append("Select a topic below to generate your Learning Story:")
        return "\n".join(lines), {"inline_keyboard": buttons}

    async def send_learning_digest_to_telegram(
        self,
        digest_id: str,
        candidates: list[LearningTopicCandidate],
        *,
        chat_id: str | None = None,
    ) -> int:
        """Send Top-5 Learning Story topics to the authorized Telegram chat."""
        target_chat = (chat_id or self.settings.primary_telegram_chat_id).strip()
        if not target_chat:
            raise RuntimeError("No TELEGRAM_ALLOWED_CHAT_ID configured.")

        text, keyboard = self.build_learning_digest_message_and_keyboard(
            digest_id, candidates
        )
        resp = await self.send_message(target_chat, text, reply_markup=keyboard)
        msg_id = int((resp.get("result") or {}).get("message_id") or 0)

        factory = get_session_factory()
        async with factory() as session:
            repo = GenerationRepository(session)
            await repo.update_learning_digest_telegram_info(
                digest_id,
                status="sent",
                telegram_chat_id=target_chat,
                telegram_message_id=msg_id or None,
            )
        return msg_id

    async def send_learning_story_preview_to_telegram(
        self,
        *,
        generation_id: str,
        topic: LearningTopicCandidate,
        visual_plan: LearningVisualPlan,
        image_bytes: bytes,
        chat_id: str | None = None,
    ) -> int:
        """Send generated 9:16 Learning Story PNG preview for approval/publish."""
        target_chat = (chat_id or self.settings.primary_telegram_chat_id).strip()
        if not target_chat:
            raise RuntimeError("No TELEGRAM_ALLOWED_CHAT_ID configured.")

        caption = (
            f"<b>Learning Story Preview</b> (<code>{html.escape(generation_id)}</code>)\n"
            f"Track: <b>{html.escape(topic.domain)}</b>\n"
            f"Topic: <b>{html.escape(topic.topic_title)}</b>\n"
            f"Layout: <i>{html.escape(visual_plan.layout_concept[:180])}</i>"
        )[:1024]

        keyboard = {
            "inline_keyboard": [
                [
                    {
                        "text": "✅ Approve & Publish Story",
                        "callback_data": f"appr:{generation_id}",
                    }
                ],
                [
                    {
                        "text": "⏰ Schedule Story",
                        "callback_data": f"sched:{generation_id}",
                    }
                ],
                [
                    {
                        "text": "✏️ Edit Image",
                        "callback_data": f"ledit:{generation_id}",
                    },
                    {
                        "text": "🔄 Regenerate Design",
                        "callback_data": f"lregen:{generation_id}",
                    },
                ],
                [
                    {
                        "text": "❌ Cancel",
                        "callback_data": f"canc:{generation_id}",
                    },
                ],
            ]
        }

        resp = await self._api_call(
            "sendPhoto",
            data={
                "chat_id": target_chat,
                "caption": caption,
                "parse_mode": "HTML",
                "reply_markup": json.dumps(keyboard),
            },
            files={"photo": ("learning_story.png", image_bytes, "image/png")},
        )
        msg_id = int((resp.get("result") or {}).get("message_id") or 0)

        factory = get_session_factory()
        async with factory() as session:
            repo = GenerationRepository(session)
            await repo.update_generation_automation(
                generation_id,
                telegram_review_message_id=msg_id or None,
            )
        return msg_id

    async def _send_single_photo(
        self,
        *,
        chat_id: str,
        image_uri: str,
        caption: str,
        reply_markup: dict[str, Any] | None = None,
    ) -> int:
        safe_caption = caption[:1024]
        if image_uri.startswith("https://") or image_uri.startswith("http://"):
            payload: dict[str, Any] = {
                "chat_id": chat_id,
                "photo": image_uri,
                "caption": safe_caption,
                "parse_mode": "HTML",
            }
            if reply_markup is not None:
                payload["reply_markup"] = reply_markup
            try:
                resp = await self._api_call("sendPhoto", json_body=payload)
                return int((resp.get("result") or {}).get("message_id") or 0)
            except Exception as exc:
                logger.warning("URL sendPhoto failed, falling back to bytes upload: %s", exc)

        img_bytes = await self.storage.fetch_image_bytes(image_uri)
        form_data: dict[str, Any] = {
            "chat_id": chat_id,
            "caption": safe_caption,
            "parse_mode": "HTML",
        }
        if reply_markup is not None:
            form_data["reply_markup"] = json.dumps(reply_markup)
        resp = await self._api_call(
            "sendPhoto",
            data=form_data,
            files={"photo": ("story.png", img_bytes, "image/png")},
        )
        return int((resp.get("result") or {}).get("message_id") or 0)

    async def _send_hd_document(
        self, *, chat_id: str, image_uri: str, filename: str, caption: str
    ) -> None:
        """Send uncompressed 1080x1920 PNG as a Telegram document (URL-first for speed)."""
        try:
            if image_uri.startswith(("https://", "http://")):
                try:
                    await self._api_call(
                        "sendDocument",
                        json_body={
                            "chat_id": chat_id,
                            "document": image_uri,
                            "caption": caption[:1024],
                            "disable_notification": True,
                        },
                    )
                    return
                except Exception as url_exc:
                    logger.debug("URL sendDocument fallback to multipart upload: %s", url_exc)

            img_bytes = await self.storage.fetch_image_bytes(image_uri)
            await self._api_call(
                "sendDocument",
                data={
                    "chat_id": chat_id,
                    "caption": caption[:1024],
                    "disable_notification": "true",
                },
                files={"document": (filename, img_bytes, "image/png")},
                timeout_seconds=60.0,
            )
        except Exception as exc:
            logger.debug("Optional HD document send skipped: %s", exc)

    async def _send_carousel_album(
        self, *, chat_id: str, image_uris: list[str]
    ) -> None:
        if all(u.startswith(("https://", "http://")) for u in image_uris):
            media = [{"type": "photo", "media": uri} for uri in image_uris]
            try:
                await self._api_call(
                    "sendMediaGroup",
                    json_body={"chat_id": chat_id, "media": media},
                )
                return
            except Exception as exc:
                logger.warning("URL sendMediaGroup failed, falling back to multipart: %s", exc)

        media_entries = []
        files_map: dict[str, Any] = {}
        for idx, uri in enumerate(image_uris, start=1):
            field_name = f"slide_{idx}"
            raw = await self.storage.fetch_image_bytes(uri)
            media_entries.append({"type": "photo", "media": f"attach://{field_name}"})
            files_map[field_name] = (f"slide_{idx}.png", raw, "image/png")

        await self._api_call(
            "sendMediaGroup",
            data={"chat_id": chat_id, "media": json.dumps(media_entries)},
            files=files_map,
        )

    @staticmethod
    def _format_insights_report(summary: CarouselPerformanceSummary) -> str:
        """Render a concise HTML Telegram report of Instagram post & domain performance."""
        if summary.total_tracked == 0:
            note = (
                f"\n\n<i>Note: {html.escape(summary.sync_warning)}</i>"
                if summary.sync_warning
                else ""
            )
            return (
                "<b>Instagram Carousel Insights Report</b>\n\n"
                "No published Instagram carousels found yet to score."
                f"{note}"
            )

        mode_label = (
            "Full Insights (Reach, Views, Saved, Shares)"
            if summary.insights_mode == "full_insights"
            else "Basic Engagement Fallback (Likes & Comments)"
        )
        lines: list[str] = [
            f"<b>Instagram Carousel Insights Report</b>",
            f"Mode: <b>{html.escape(mode_label)}</b>",
            f"Tracked Carousels: <b>{summary.total_tracked}</b> | Mature Scored (48h+): <b>{summary.mature_scored_count}</b>",
        ]
        if summary.sync_warning and summary.insights_mode != "full_insights":
            lines.append(f"<i>Note: {html.escape(summary.sync_warning)}</i>")

        if summary.domain_rankings:
            lines.append("\n<b>Top Role Tracks (Avg Score):</b>")
            for dom, avg_sc, cnt in summary.domain_rankings[:5]:
                lines.append(
                    f"• {html.escape(dom)}: <b>{avg_sc}</b> ({cnt} carousel{'s' if cnt != 1 else ''})"
                )

        if summary.recent_posts:
            lines.append("\n<b>Top Performing Carousels:</b>")
            for idx, post in enumerate(summary.recent_posts[:5], start=1):
                title = html.escape(post.topic_title[:75])
                dom = html.escape(post.domain)
                if post.reach > 0:
                    stats = (
                        f"Reach {post.reach:,} | Views {post.views:,} | "
                        f"Saved {post.saved:,} ({post.save_rate_pct}%) | Shares {post.shares:,}"
                    )
                else:
                    stats = f"Likes {post.likes:,} | Comments {post.comments:,}"
                lines.append(
                    f"{idx}. <b>{title}</b> [{dom}]\n   {stats} | Score: <b>{post.engagement_score}</b>"
                )

        if not summary.has_enough_data:
            lines.append(
                "\n<i>Carousel 70/30 winner weighting activates automatically once 5+ posts reach 48h maturity.</i>"
            )
        return "\n".join(lines)

    @staticmethod
    def _review_keyboard(
        generation_id: str,
        content_type: str,
        *,
        is_story_editorial: bool = False,
    ) -> dict[str, Any]:
        if content_type == "story":
            rows: list[list[dict[str, str]]] = [
                [
                    {
                        "text": "Approve & Post Story",
                        "callback_data": f"appr:{generation_id}",
                    }
                ],
                [
                    {
                        "text": "⏰ Schedule Story",
                        "callback_data": f"sched:{generation_id}",
                    }
                ],
            ]
            if is_story_editorial:
                rows.append(
                    [
                        {
                            "text": "Switch Style",
                            "callback_data": f"swsty:{generation_id}",
                        },
                        {
                            "text": "New AI Visual",
                            "callback_data": f"swai:{generation_id}",
                        },
                    ]
                )
            rows.append(
                [
                    {"text": "Edit Image", "callback_data": f"edimg:{generation_id}"},
                    {"text": "Cancel", "callback_data": f"canc:{generation_id}"},
                ]
            )
            return {"inline_keyboard": rows}
        return {
            "inline_keyboard": [
                [
                    {
                        "text": "Approve & Post Carousel",
                        "callback_data": f"appr:{generation_id}",
                    }
                ],
                [
                    {"text": "Edit Image", "callback_data": f"edimg:{generation_id}"},
                    {"text": "Edit Caption", "callback_data": f"edcap:{generation_id}"},
                ],
                [{"text": "Cancel", "callback_data": f"canc:{generation_id}"}],
            ]
        }

    async def send_generation_review(
        self,
        generation_id: str,
        *,
        caption_only: bool = False,
    ) -> None:
        """Send Step 5 generated image(s) + caption + Approve/Edit/Cancel buttons to Telegram."""
        factory = get_session_factory()
        async with factory() as session:
            repo = GenerationRepository(session)
            record = await repo.get_generation(generation_id)
            if not record:
                return
            chat_id = (record.telegram_chat_id or self.settings.primary_telegram_chat_id).strip()
            if not chat_id:
                return
            news_meta = (
                json.loads(record.news_meta_json) if record.news_meta_json else None
            )
            completed_imgs = [
                img
                for img in sorted(record.images, key=lambda x: x.slide_number)
                if img.status == "completed" and img.final_image_path
            ]

            if record.status == "failed" or not completed_imgs:
                await repo.update_generation_automation(
                    generation_id, approval_status="rejected"
                )
                err = html.escape(record.error or "Image generation failed.")
                await self.send_message(
                    chat_id,
                    f"<b>Generation failed</b> (<code>{html.escape(generation_id)}</code>)\n"
                    f"Reason: {err}\n\nRun /news to pick another story.",
                )
                return

            content_type = record.content_type
            ig_caption = (record.ig_caption or "").strip()
            plans_blob = json.loads(record.plans_json) if record.plans_json else {}
            is_story_editorial = bool(
                content_type == "story"
                and (plans_blob.get("content_plan") or {}).get("story_editorial")
            )
            source_line = ""
            if news_meta:
                s_name = html.escape(news_meta.get("source_name") or "")
                s_url = html.escape(news_meta.get("source_url") or "", quote=True)
                s_title = html.escape(news_meta.get("title") or "")
                source_line = f"\n\n<b>Source:</b> {s_name} · <a href=\"{s_url}\">Original Article</a>\n<b>Topic:</b> {s_title}"

        keyboard = self._review_keyboard(
            generation_id, content_type, is_story_editorial=is_story_editorial
        )
        msg_id = 0

        if content_type == "story" and not caption_only:
            photo_uri = completed_imgs[0].final_image_path or ""
            review_caption = (
                f"<b>Story Preview Ready</b> (<code>{html.escape(generation_id)}</code>)"
                f"{source_line}\n\n"
                "Note: Instagram Stories do not attach an external feed caption — please verify the on-image headline and source before posting."
            )
            msg_id = await self._send_single_photo(
                chat_id=chat_id,
                image_uri=photo_uri,
                caption=review_caption,
                reply_markup=keyboard,
            )
            if self.settings.telegram_send_hd_document and photo_uri:
                await self._send_hd_document(
                    chat_id=chat_id,
                    image_uri=photo_uri,
                    filename=f"{generation_id}_story_1080x1920.png",
                    caption="Full HD uncompressed PNG (1080x1920)",
                )
        else:
            if not caption_only:
                image_uris = [img.final_image_path or "" for img in completed_imgs]
                if len(image_uris) == 1:
                    await self._send_single_photo(
                        chat_id=chat_id,
                        image_uri=image_uris[0],
                        caption=f"<b>Slide 1 Ready</b> (<code>{html.escape(generation_id)}</code>)",
                    )
                else:
                    await self._send_carousel_album(chat_id=chat_id, image_uris=image_uris)

            caption_preview = html.escape(ig_caption or "(No caption generated)")
            review_text = (
                f"<b>{content_type.title()} Review</b> (<code>{html.escape(generation_id)}</code>)"
                f"{source_line}\n\n"
                f"<b>Instagram Caption:</b>\n<pre>{caption_preview[:2500]}</pre>"
            )
            resp = await self.send_message(chat_id, review_text, reply_markup=keyboard)
            msg_id = int((resp.get("result") or {}).get("message_id") or 0)

        async with factory() as session:
            repo = GenerationRepository(session)
            await repo.update_generation_automation(
                generation_id,
                approval_status="pending_review",
                telegram_review_message_id=msg_id or None,
            )

    async def _default_start_news_generation(
        self,
        *,
        news_item_id: str,
        news_snapshot: NewsSourceSnapshot,
        content_type: str,
        image_count: int,
        chat_id: str,
    ) -> str:
        from app.services.generation_service import GenerationService

        factory = get_session_factory()
        async with factory() as session:
            service = GenerationService(session, settings=self.settings)
            resp = await service.create_news_generation(
                news_item_id=news_item_id,
                news_snapshot=news_snapshot,
                content_type=content_type,  # type: ignore[arg-type]
                image_count=image_count,
                telegram_chat_id=chat_id,
            )
            return resp.generation_id

    async def _default_regenerate_slide(
        self,
        *,
        generation_id: str,
        slide_number: int,
        correction_instructions: str,
    ) -> None:
        from app.services.generation_service import GenerationService

        factory = get_session_factory()
        async with factory() as session:
            service = GenerationService(session, settings=self.settings)
            await service.regenerate_slide(
                generation_id=generation_id,
                slide_number=slide_number,
                correction_instructions=correction_instructions,
                edit_current_image=True,
            )

    async def _handle_callback_query(self, callback: dict[str, Any]) -> None:
        cb_id = str(callback.get("id") or "")
        data = str(callback.get("data") or "")
        msg = callback.get("message") or {}
        chat_id = str((msg.get("chat") or {}).get("id") or "")
        message_id = msg.get("message_id")

        if chat_id not in self.settings.allowed_telegram_chat_ids:
            logger.warning("Ignored unauthorized Telegram callback from chat_id=%s", chat_id)
            return

        async def _ack(text: str = "", alert: bool = False) -> None:
            try:
                await self._api_call(
                    "answerCallbackQuery",
                    json_body={
                        "callback_query_id": cb_id,
                        "text": text[:190],
                        "show_alert": alert,
                    },
                )
            except Exception as exc:
                logger.warning("Failed answerCallbackQuery: %s", exc)

        parts = data.split(":")
        action = parts[0] if parts else ""

        if action == "pick" and len(parts) == 4:
            _, digest_id, rank_str, content_type = parts
            if content_type == "carousel":
                await _ack(
                    "News digest creates Stories (9:16) only. Use /carousel for educational carousels.",
                    alert=True,
                )
                return
            if content_type != "story" or not rank_str.isdigit():
                await _ack("Invalid selection.", alert=True)
                return
            rank = int(rank_str)

            factory = get_session_factory()
            async with factory() as session:
                repo = GenerationRepository(session)
                item = await repo.get_news_item_by_rank(digest_id, rank)
                if not item:
                    await _ack("News item not found.", alert=True)
                    return
                claimed = await repo.claim_news_item_for_generation(item.id)
                if not claimed:
                    await _ack(
                        f"Story #{rank} was already picked or processed.",
                        alert=True,
                    )
                    return
                facts = json.loads(item.verified_facts_json or "[]")
                snapshot = NewsSourceSnapshot(
                    news_item_id=item.id,
                    rank=item.rank,
                    category=item.category,  # type: ignore[arg-type]
                    title=item.title,
                    source_name=item.source_name,
                    source_url=item.source_url,
                    published_at=item.published_at.isoformat(),
                    verified_facts=facts,
                    why_relevant=item.why_relevant,
                    official_image_url=item.image_url,
                )
                item_id = item.id

            image_count = (
                1 if content_type == "story" else self.settings.default_carousel_slide_count
            )
            await _ack(f"Starting {content_type} generation for #{rank}...")
            starter = self._generation_starter or self._default_start_news_generation
            try:
                gen_id = await starter(
                    news_item_id=item_id,
                    news_snapshot=snapshot,
                    content_type=content_type,
                    image_count=image_count,
                    chat_id=chat_id,
                )
                await self.send_message(
                    chat_id,
                    f"<b>Generating {content_type.title()}</b> for News #{rank} "
                    f"(<code>{html.escape(gen_id)}</code>)\n"
                    f"<i>{html.escape(snapshot.title)}</i>\n\nI will send the preview here once ready.",
                )
            except Exception as exc:
                async with factory() as session:
                    repo = GenerationRepository(session)
                    await repo.update_news_item_status(item_id, "available")
                err = html.escape(exc.user_message if isinstance(exc, AppError) else str(exc))
                await self.send_message(
                    chat_id,
                    f"<b>Could not start generation:</b> {err}",
                )
            return

        if action == "refresh":
            await _ack("Fetching fresh AI, IT & Data news...")
            await self._trigger_and_send_digest(chat_id=chat_id, trigger_source="telegram_refresh")
            return

        if action == "lpick" and len(parts) == 3 and parts[2].isdigit():
            digest_id = parts[1]
            rank = int(parts[2])
            lock_key = f"lpick:{chat_id}"
            if lock_key in self._active_render_locks:
                await _ack("A Learning Story is already generating. Please wait...", alert=True)
                return
            self._active_render_locks.add(lock_key)
            await _ack(f"Generating Learning Story #{rank}...")
            await self.send_message(
                chat_id,
                f"⏳ <b>Generating Learning Story #{rank}...</b>\n"
                "Designing visual layout, Please wait.",
            )
  
            async def _run_lpick() -> None:
                try:
                    gen_id, topic, visual_plan, img_bytes = (
                        await self.learning_service.generate_story_from_digest_rank(
                            digest_id=digest_id,
                            rank=rank,
                            telegram_chat_id=chat_id,
                        )
                    )
                    await self.send_learning_story_preview_to_telegram(
                        generation_id=gen_id,
                        topic=topic,
                        visual_plan=visual_plan,
                        image_bytes=img_bytes,
                        chat_id=chat_id,
                    )
                except Exception as exc:
                    err = html.escape(exc.user_message if isinstance(exc, AppError) else str(exc))
                    await self.send_message(chat_id, f"<b>Learning Story generation failed:</b> {err}")
                finally:
                    self._active_render_locks.discard(lock_key)

            task = asyncio.create_task(_run_lpick())
            self._background_tasks.add(task)
            task.add_done_callback(self._background_tasks.discard)
            return

        if action == "lref" and len(parts) == 2:
            old_digest_id = parts[1]
            await _ack("Researching 5 fresh learning topics...")
            try:
                extra_avoid: list[str] = []
                factory = get_session_factory()
                async with factory() as session:
                    repo = GenerationRepository(session)
                    old_dig = await repo.get_learning_digest(old_digest_id)
                    if old_dig and old_dig.topics_json:
                        for item in json.loads(old_dig.topics_json):
                            if isinstance(item, dict) and item.get("topic_title"):
                                extra_avoid.append(str(item["topic_title"]))
                rec, candidates = await self.learning_service.create_learning_digest(
                    trigger_source="telegram_refresh",
                    telegram_chat_id=chat_id,
                    extra_avoid_topics=extra_avoid,
                )
                await self.send_learning_digest_to_telegram(rec.id, candidates, chat_id=chat_id)
            except Exception as exc:
                err = html.escape(exc.user_message if isinstance(exc, AppError) else str(exc))
                await self.send_message(chat_id, f"<b>Learning topic refresh failed:</b> {err}")
            return

        if action == "lregen" and len(parts) == 2:
            old_gen_id = parts[1]
            lock_key = f"lpick:{chat_id}"
            if lock_key in self._active_render_locks:
                await _ack("A Learning Story is already generating. Please wait...", alert=True)
                return
            self._active_render_locks.add(lock_key)
            await _ack("Creating a brand-new visual layout...")
            await self.send_message(
                chat_id,
                f"⏳ <b>Regenerating Learning Story design</b> (<code>{html.escape(old_gen_id)}</code>)...\n"
                "Creating a fresh visual layout and rendering 9:16 image. Please wait.",
            )

            async def _run_lregen() -> None:
                try:
                    gen_id, topic, visual_plan, img_bytes = (
                        await self.learning_service.regenerate_story_design(
                            old_gen_id,
                            telegram_chat_id=chat_id,
                        )
                    )
                    await self.send_learning_story_preview_to_telegram(
                        generation_id=gen_id,
                        topic=topic,
                        visual_plan=visual_plan,
                        image_bytes=img_bytes,
                        chat_id=chat_id,
                    )
                except Exception as exc:
                    err = html.escape(exc.user_message if isinstance(exc, AppError) else str(exc))
                    await self.send_message(chat_id, f"<b>Learning Story regeneration failed:</b> {err}")
                finally:
                    self._active_render_locks.discard(lock_key)

            task = asyncio.create_task(_run_lregen())
            self._background_tasks.add(task)
            task.add_done_callback(self._background_tasks.discard)
            return

        if action == "ledit" and len(parts) == 2:
            gen_id = parts[1]
            await _ack("Send your image edit instructions.")
            factory = get_session_factory()
            async with factory() as session:
                repo = GenerationRepository(session)
                await repo.set_telegram_pending_action(
                    chat_id=chat_id,
                    pending_action="awaiting_learning_image_edit",
                    target_generation_id=gen_id,
                    target_slide_number=1,
                )
            await self.send_message(
                chat_id,
                f"<b>Edit Learning Story Image</b> (<code>{html.escape(gen_id)}</code>)\n"
                "Reply with what you would like to change in this image (for example: "
                "<i>\"Use a plain white background\"</i>, <i>\"Make the title bold and larger\"</i>, "
                "<i>\"Add a short SQL example\"</i>, or <i>\"Fix the second bullet point\"</i>).\n\n"
                "Send /cancel to abort.",
            )
            return

        if action == "appr" and len(parts) == 2:
            gen_id = parts[1]
            await _ack("Publishing to Instagram...")
            if message_id:
                try:
                    await self._api_call(
                        "editMessageReplyMarkup",
                        json_body={
                            "chat_id": chat_id,
                            "message_id": message_id,
                            "reply_markup": {"inline_keyboard": []},
                        },
                    )
                except Exception:
                    pass

            try:
                pub_res = await self.ig_publisher.publish_generation(gen_id)
                await self.send_message(
                    chat_id,
                    f"<b>Published to Instagram ({html.escape(pub_res.content_type.title())})</b>\n"
                    f"Generation: <code>{html.escape(gen_id)}</code>\n"
                    f"IG Media ID: <code>{html.escape(pub_res.ig_media_id or '')}</code>\n"
                    f"{html.escape(pub_res.message)}",
                )
            except Exception as exc:
                err = html.escape(exc.user_message if isinstance(exc, AppError) else str(exc))
                retry_type = "story"
                is_story_ed = False
                factory = get_session_factory()
                async with factory() as session:
                    rec = await GenerationRepository(session).get_generation(gen_id)
                    if rec:
                        retry_type = rec.content_type
                        plans_blob = json.loads(rec.plans_json) if rec.plans_json else {}
                        is_story_ed = bool(
                            retry_type == "story"
                            and (plans_blob.get("content_plan") or {}).get("story_editorial")
                        )
                await self.send_message(
                    chat_id,
                    f"<b>Instagram Publish Failed</b> (<code>{html.escape(gen_id)}</code>)\n"
                    f"Error: {err}\n\nYou can retry or inspect settings.",
                    reply_markup=self._review_keyboard(
                        gen_id, retry_type, is_story_editorial=is_story_ed
                    ),
                )
            return

        if action == "swsty" and len(parts) == 2:
            gen_id = parts[1]
            if gen_id in self._active_render_locks:
                await _ack("Already updating this Story, please wait...")
                return
            self._active_render_locks.add(gen_id)
            try:
                await _ack("Switching Story layout style...")
                factory = get_session_factory()
                async with factory() as session:
                    repo = GenerationRepository(session)
                    record = await repo.get_generation(gen_id)
                    if not record or not record.plans_json:
                        await self.send_message(chat_id, "Story plan not found.")
                        return
                    if record.ig_publish_status == "published":
                        await self.send_message(
                            chat_id,
                            f"Generation <code>{html.escape(gen_id)}</code> is already published to Instagram and cannot be modified.",
                        )
                        return
                    plans_blob = json.loads(record.plans_json)
                    cp_data = plans_blob.get("content_plan") or {}
                    se_raw = cp_data.get("story_editorial")
                    if not se_raw:
                        await self.send_message(
                            chat_id, "Style switching is available for editorial Story cards only."
                        )
                        return
                    spec = resolve_story_spec(StoryEditorialSpec.model_validate(se_raw))
                    cur_idx = next(
                        (
                            i
                            for i, t in enumerate(STORY_STYLE_THEMES)
                            if t["layout_archetype"] == spec.layout_archetype
                            and t["bg_color"].upper() == spec.bg_color.upper()
                        ),
                        next(
                            (
                                i
                                for i, t in enumerate(STORY_STYLE_THEMES)
                                if t["layout_archetype"] == spec.layout_archetype
                            ),
                            0,
                        ),
                    )
                    nxt = STORY_STYLE_THEMES[(cur_idx + 1) % len(STORY_STYLE_THEMES)]
                    updated_spec = spec.model_copy(
                        update={
                            "template_style": None,
                            "layout_archetype": nxt["layout_archetype"],
                            "font_pair": nxt["font_pair"],
                            "bg_color": nxt["bg_color"],
                            "text_color": nxt["text_color"],
                            "body_color": nxt["body_color"],
                            "accent_color": nxt["accent_color"],
                            "hero_height_pct": nxt["hero_height_pct"],
                            "text_align": nxt["text_align"],
                        }
                    )
                    cp_data["story_editorial"] = updated_spec.model_dump()
                    plans_blob["content_plan"] = cp_data

                    slide_1 = next((i for i in record.images if i.slide_number == 1), None)
                    hero_uri = (
                        (slide_1.original_generated_path or slide_1.final_image_path)
                        if slide_1
                        else None
                    )
                    if not hero_uri:
                        await self.send_message(chat_id, "Hero image missing for re-render.")
                        return

                    hero_bytes = await self.storage.fetch_image_bytes(hero_uri)
                    w, h = self.settings.get_dimensions("story")
                    renderer = StoryEditorialRenderer(self.settings)
                    new_png = await renderer.render_story_card(
                        spec=updated_spec,
                        hero_image_bytes=hero_bytes,
                        target_width=w,
                        target_height=h,
                    )
                    new_url = await self.storage.upload_slide_bytes(gen_id, 1, new_png)
                    await repo.save_generation_plans(
                        gen_id,
                        content_plan=cp_data,
                        design_system=plans_blob.get("design_system") or {},
                        visual_plans=plans_blob.get("visual_plans") or [],
                    )
                    await repo.update_slide_image(
                        gen_id, 1, status="completed", final_image_path=new_url, clear_error=True
                    )

                await self.send_generation_review(gen_id)
            finally:
                self._active_render_locks.discard(gen_id)
            return

        if action == "swai" and len(parts) == 2:
            gen_id = parts[1]
            if gen_id in self._active_render_locks:
                await _ack("Already updating this Story, please wait...")
                return
            factory = get_session_factory()
            async with factory() as session:
                rec = await GenerationRepository(session).get_generation(gen_id)
                if rec and rec.ig_publish_status == "published":
                    await _ack("Already published to Instagram. Locked.", alert=True)
                    return
            self._active_render_locks.add(gen_id)
            await _ack("Generating a fresh AI editorial visual...")
            await self.send_message(
                chat_id,
                f"Generating a new clean visual for <code>{html.escape(gen_id)}</code>...",
            )
            from app.workers.generation_worker import run_single_slide_regeneration

            try:
                await run_single_slide_regeneration(
                    generation_id=gen_id,
                    slide_number=1,
                    correction_instructions=None,
                    edit_current_image=False,
                    settings=self.settings,
                )
            except Exception as exc:
                err = html.escape(exc.user_message if isinstance(exc, AppError) else str(exc))
                await self.send_message(chat_id, f"<b>Visual refresh failed:</b> {err}")
            finally:
                self._active_render_locks.discard(gen_id)
            return

        if action == "edimg" and len(parts) == 2:
            gen_id = parts[1]
            factory = get_session_factory()
            async with factory() as session:
                repo = GenerationRepository(session)
                record = await repo.get_generation(gen_id)
                if not record:
                    await _ack("Generation not found.", alert=True)
                    return
                if record.ig_publish_status == "published":
                    await _ack("Already published to Instagram. Editing is locked.", alert=True)
                    return
                if record.content_type == "story" or record.image_count == 1:
                    await repo.set_telegram_pending_action(
                        chat_id=chat_id,
                        pending_action="awaiting_image_edit",
                        target_generation_id=gen_id,
                        target_slide_number=1,
                    )
                    await repo.update_generation_automation(
                        gen_id, approval_status="awaiting_edit"
                    )
                    await _ack("Send your edit instruction.")
                    await self.send_message(
                        chat_id,
                        f"<b>Edit Story Image</b> (<code>{html.escape(gen_id)}</code>)\n"
                        "Reply with ANY design, spacing, text, or visual instruction, for example:\n"
                        "• <i>reduce spacing and increase text size</i>\n"
                        "• <i>use serif font and a warm cream theme</i>\n"
                        "• <i>change the top photo to a dark server room</i>\n"
                        "Send /cancel to abort.",
                    )
                else:
                    await _ack("Choose a slide or All Slides to edit.")
                    slide_btns = [
                        {
                            "text": f"Slide {img.slide_number}",
                            "callback_data": f"edsl:{gen_id}:{img.slide_number}",
                        }
                        for img in sorted(record.images, key=lambda x: x.slide_number)
                    ]
                    rows = [slide_btns[i : i + 3] for i in range(0, len(slide_btns), 3)]
                    if self._is_comparison_carousel(record):
                        rows.insert(
                            0,
                            [
                                {
                                    "text": "All Slides (Font / Icons / Global Fix)",
                                    "callback_data": f"edsl:{gen_id}:0",
                                }
                            ],
                        )
                    await self.send_message(
                        chat_id,
                        f"Which slide of <code>{html.escape(gen_id)}</code> do you want to edit?",
                        reply_markup={"inline_keyboard": rows},
                    )
            return

        if action == "edsl" and len(parts) == 3 and parts[2].isdigit():
            _, gen_id, slide_str = parts
            slide_num = int(slide_str)
            factory = get_session_factory()
            async with factory() as session:
                repo = GenerationRepository(session)
                await repo.set_telegram_pending_action(
                    chat_id=chat_id,
                    pending_action="awaiting_image_edit",
                    target_generation_id=gen_id,
                    target_slide_number=slide_num,
                )
                await repo.update_generation_automation(
                    gen_id, approval_status="awaiting_edit"
                )
            if slide_num == 0:
                await _ack("Reply with your global edit instruction.")
                await self.send_message(
                    chat_id,
                    f"<b>Edit ALL Slides</b> (<code>{html.escape(gen_id)}</code>)\n"
                    "Reply with ANY design or multi-slide change, for example:\n"
                    "• <i>change font style to serif / rounded / condensed tech</i>\n"
                    "• <i>make cross and check icons bold / circle badge / thin</i>\n"
                    "• <i>increase or decrease text size</i>\n"
                    "• <i>make the phrasing simpler across all slides</i>\n"
                    "Send /cancel to abort.",
                )
            else:
                await _ack(f"Reply with changes for Slide {slide_num}.")
                await self.send_message(
                    chat_id,
                    f"<b>Edit Slide {slide_num}</b> (<code>{html.escape(gen_id)}</code>)\n"
                    "Reply with what to change in this slide (or font/icon styling across all slides). Send /cancel to abort.",
                )
            return

        if action == "edcap" and len(parts) == 2:
            gen_id = parts[1]
            factory = get_session_factory()
            async with factory() as session:
                repo = GenerationRepository(session)
                rec = await repo.get_generation(gen_id)
                if rec and rec.ig_publish_status == "published":
                    await _ack("Already published to Instagram. Editing is locked.", alert=True)
                    return
                await repo.set_telegram_pending_action(
                    chat_id=chat_id,
                    pending_action="awaiting_caption_edit",
                    target_generation_id=gen_id,
                    target_slide_number=None,
                )
                await repo.update_generation_automation(
                    gen_id, approval_status="awaiting_edit"
                )
            await _ack("Reply with your new caption or tap Generate.")
            await self.send_message(
                chat_id,
                f"<b>Edit Instagram Caption</b> (<code>{html.escape(gen_id)}</code>)\n"
                "Reply with:\n"
                "• Your exact new caption text, <b>OR</b>\n"
                "• Instructions like <i>make it punchier with emojis and no hashtags</i>, <b>OR</b>\n"
                "• Tap <b>Generate New AI Caption</b> below.\n"
                "Send /cancel to abort.",
                reply_markup={
                    "inline_keyboard": [
                        [
                            {
                                "text": "Generate New AI Caption",
                                "callback_data": f"capai:{gen_id}",
                            }
                        ]
                    ]
                },
            )
            return

        if action == "capai" and len(parts) == 2:
            gen_id = parts[1]
            await _ack("Generating a fresh AI caption...")
            factory = get_session_factory()
            async with factory() as session:
                repo = GenerationRepository(session)
                rec = await repo.get_generation(gen_id)
                if not rec:
                    await self.send_message(chat_id, "Generation not found.")
                    return
                if rec.ig_publish_status == "published":
                    await self.send_message(chat_id, "Already published to Instagram.")
                    return
                await repo.set_telegram_pending_action(
                    chat_id=chat_id, pending_action=None
                )
                is_comp = self._is_comparison_carousel(rec)
                current_caption = rec.ig_caption or ""
                news_meta = rec.news_meta_json or ""

            try:
                if is_comp:
                    await self.carousel_service.rewrite_carousel_caption(
                        gen_id,
                        "Write a brand-new, engaging, emoji-rich Instagram caption tailored directly to the 10-slide Carousel content.",
                    )
                else:
                    rewrite_prompt = (
                        "Write a fresh, engaging Instagram caption with natural emojis grounded in this context.\n\n"
                        f"Current Caption:\n{current_caption}\n\nContext:\n{news_meta[:1200]}"
                    )
                    rewritten = await self.gemini.generate_structured(
                        prompt=rewrite_prompt,
                        response_schema=CaptionRewriteOutput,
                        model=self.settings.text_model,
                        temperature=0.5,
                        thinking_budget=0,
                    )
                    new_cap = CarouselResearchService.format_caption_with_handle(
                        rewritten.instagram_caption,
                        rewritten.hashtags,
                        brand_handle=self.settings.carousel_brand_handle,
                    )
                    async with factory() as session:
                        await GenerationRepository(session).update_generation_automation(
                            gen_id, ig_caption=new_cap, approval_status="pending_review"
                        )
                await self.send_generation_review(gen_id, caption_only=True)
            except Exception as exc:
                err = html.escape(exc.user_message if isinstance(exc, AppError) else str(exc))
                await self.send_message(chat_id, f"<b>Caption generation failed:</b> {err}")
            return

        if action == "cgen" and len(parts) == 2:
            gen_id = parts[1]
            if gen_id in self._active_render_locks:
                await _ack("Rendering Carousel slides, please wait...")
                return
            factory = get_session_factory()
            async with factory() as session:
                rec = await GenerationRepository(session).get_generation(gen_id)
                if not rec:
                    await _ack("Carousel draft not found.", alert=True)
                    return
                if rec.ig_publish_status == "published":
                    await _ack("Already published to Instagram.", alert=True)
                    return
            self._active_render_locks.add(gen_id)
            await _ack("Generating all 10 Carousel slides...")
            await self.send_message(
                chat_id,
                f"Rendering all 10 comparison slides for <code>{html.escape(gen_id)}</code>...",
            )
            try:
                await self.carousel_service.render_carousel_slides(gen_id)
                await self.send_generation_review(gen_id)
            except Exception as exc:
                err = html.escape(exc.user_message if isinstance(exc, AppError) else str(exc))
                await self.send_message(chat_id, f"<b>Carousel render failed:</b> {err}")
            finally:
                self._active_render_locks.discard(gen_id)
            return

        if action == "cregen" and len(parts) == 2:
            gen_id = parts[1]
            if gen_id in self._active_render_locks:
                await _ack("Already updating this draft, please wait...")
                return
            self._active_render_locks.add(gen_id)
            await _ack("Researching a brand-new Carousel topic...")
            try:
                new_script = await self.carousel_service.regenerate_carousel_draft(gen_id)
                await self.send_carousel_draft_to_telegram(gen_id, new_script, chat_id=chat_id)
            except Exception as exc:
                err = html.escape(exc.user_message if isinstance(exc, AppError) else str(exc))
                await self.send_message(chat_id, f"<b>Topic regeneration failed:</b> {err}")
            finally:
                self._active_render_locks.discard(gen_id)
            return

        if action == "cedit" and len(parts) == 2:
            gen_id = parts[1]
            factory = get_session_factory()
            async with factory() as session:
                repo = GenerationRepository(session)
                rec = await repo.get_generation(gen_id)
                if not rec:
                    await _ack("Draft not found.", alert=True)
                    return
                if rec.ig_publish_status == "published":
                    await _ack("Already published to Instagram. Editing is locked.", alert=True)
                    return
                await repo.set_telegram_pending_action(
                    chat_id=chat_id,
                    pending_action="awaiting_carousel_content_edit",
                    target_generation_id=gen_id,
                    target_slide_number=None,
                )
                await repo.update_generation_automation(
                    gen_id, approval_status="awaiting_content_edit"
                )
            await _ack("Reply with your script changes.")
            await self.send_message(
                chat_id,
                f"<b>Edit Carousel Content</b> (<code>{html.escape(gen_id)}</code>)\n"
                "Reply with what to change (Slide 10 CTA stays locked), for example:\n"
                "• <i>add practical SQL or Excel examples to Slide 3 and Slide 5</i>\n"
                "• <i>use simpler, beginner-friendly phrasing for MIS Executive</i>\n"
                "Send /cancel to abort.",
            )
            return

        if action == "canc" and len(parts) == 2:
            gen_id = parts[1]
            factory = get_session_factory()
            async with factory() as session:
                repo = GenerationRepository(session)
                await repo.update_generation_automation(
                    gen_id, approval_status="rejected"
                )
                await repo.set_telegram_pending_action(
                    chat_id=chat_id, pending_action=None
                )
            if message_id:
                try:
                    await self._api_call(
                        "editMessageReplyMarkup",
                        json_body={
                            "chat_id": chat_id,
                            "message_id": message_id,
                            "reply_markup": {"inline_keyboard": []},
                        },
                    )
                except Exception:
                    pass
            await _ack("Cancelled.")
            await self.send_message(
                chat_id,
                f"Cancelled <code>{html.escape(gen_id)}</code>. Nothing was posted to Instagram.",
            )
            return

        if action == "sched" and len(parts) == 2:
            gen_id = parts[1]
            factory = get_session_factory()
            async with factory() as session:
                repo = GenerationRepository(session)
                rec = await repo.get_generation(gen_id)
                if not rec:
                    await _ack("Story record not found.", alert=True)
                    return
                if rec.ig_publish_status == "published":
                    await _ack("This Story is already published to Instagram.", alert=True)
                    return
                await repo.set_telegram_pending_action(
                    chat_id=chat_id,
                    pending_action="awaiting_story_schedule_time",
                    target_generation_id=gen_id,
                    target_slide_number=1,
                )
            await _ack("Enter your custom IST schedule time.")
            now_ist_str = datetime.now(IST_TZ).strftime("%Y-%m-%d %H:%M IST")
            await self.send_message(
                chat_id,
                f"<b>Schedule Story</b> (<code>{html.escape(gen_id)}</code>)\n"
                f"Current IST time: <b>{now_ist_str}</b>\n\n"
                "Reply with the IST date/time when you want to publish this Story:\n"
                "• <code>17:00</code> or <code>5:30 PM</code> (today)\n"
                "• <code>Tomorrow 10:00 AM</code> or <code>Tomorrow 17:00</code>\n"
                "• <code>2026-12-10 17:00</code>\n\n"
                "Send /cancel to abort.",
            )
            return

        if action == "unsched" and len(parts) == 2:
            gen_id = parts[1]
            factory = get_session_factory()
            async with factory() as session:
                repo = GenerationRepository(session)
                cancelled = await repo.cancel_scheduled_generation(gen_id)
            if not cancelled:
                await _ack("Schedule was already cancelled or published.", alert=True)
                return
            try:
                from app.workers.scheduled_publish_worker import (
                    get_scheduled_publish_worker,
                )

                get_scheduled_publish_worker(self.settings).wake()
            except Exception as exc:
                logger.warning("Failed to wake scheduled publish worker (telegram cancel): %s", exc)
            await _ack("Schedule cancelled.")
            if message_id:
                try:
                    await self._api_call(
                        "editMessageReplyMarkup",
                        json_body={
                            "chat_id": chat_id,
                            "message_id": message_id,
                            "reply_markup": {"inline_keyboard": []},
                        },
                    )
                except Exception:
                    pass
            await self.send_message(
                chat_id,
                f"Cancelled scheduled publish for <code>{html.escape(gen_id)}</code>.",
            )
            return

        if action == "rev_learn" and len(parts) == 2:
            review_id = parts[1]
            cached = self.idea_review_service.get_cached_review(review_id)
            if not cached:
                await _ack("Review session expired. Please run /review again.", alert=True)
                return
            lock_key = f"lpick:{chat_id}"
            if lock_key in self._active_render_locks:
                await _ack("A Learning Story is already generating. Please wait...", alert=True)
                return
            self._active_render_locks.add(lock_key)
            await _ack("Creating Learning Story from reviewed idea...")
            topic_hint = cached.result.refined_topic_prompt or cached.original_idea
            await self.send_message(
                chat_id,
                f"⏳ <b>Creating Learning Story</b> from your reviewed idea:\n"
                f"<i>{html.escape(topic_hint[:150])}</i>",
            )

            async def _run_rev_learn() -> None:
                try:
                    gen_id, topic, visual_plan, img_bytes = (
                        await self.learning_service.generate_story_for_custom_topic(
                            topic_hint=topic_hint,
                            telegram_chat_id=chat_id,
                        )
                    )
                    await self.send_learning_story_preview_to_telegram(
                        generation_id=gen_id,
                        topic=topic,
                        visual_plan=visual_plan,
                        image_bytes=img_bytes,
                        chat_id=chat_id,
                    )
                except Exception as exc:
                    err = html.escape(exc.user_message if isinstance(exc, AppError) else str(exc))
                    await self.send_message(chat_id, f"<b>Learning Story generation failed:</b> {err}")
                finally:
                    self._active_render_locks.discard(lock_key)

            task = asyncio.create_task(_run_rev_learn())
            self._background_tasks.add(task)
            task.add_done_callback(self._background_tasks.discard)
            return

        if action == "rev_car" and len(parts) == 2:
            review_id = parts[1]
            cached = self.idea_review_service.get_cached_review(review_id)
            if not cached:
                await _ack("Review session expired. Please run /review again.", alert=True)
                return
            await _ack("Researching 10-slide Carousel draft...")
            topic_hint = cached.result.refined_topic_prompt or cached.original_idea
            await self.send_message(
                chat_id,
                f"⏳ <b>Researching 10-Slide Carousel</b> from your reviewed idea:\n"
                f"<i>{html.escape(topic_hint[:150])}</i>",
            )
            try:
                gen_id, script = await self.carousel_service.create_carousel_draft(
                    chat_id=chat_id,
                    topic_hint=topic_hint,
                )
                await self.send_carousel_draft_to_telegram(gen_id, script, chat_id=chat_id)
            except Exception as exc:
                err = html.escape(exc.user_message if isinstance(exc, AppError) else str(exc))
                await self.send_message(chat_id, f"<b>Carousel Research Notice:</b> {err}")
            return

        await _ack("Unknown action.")

    async def _trigger_and_send_digest(
        self,
        *,
        chat_id: str,
        trigger_source: str,
        focus_hint: str | None = None,
    ) -> str | None:
        factory = get_session_factory()
        try:
            async with factory() as session:
                repo = GenerationRepository(session)
                digest = await self.news_service.create_daily_digest(
                    repo,
                    trigger_source=trigger_source,
                    telegram_chat_id=chat_id,
                    focus_hint=focus_hint,
                )
            await self.send_digest_to_telegram(digest.id, chat_id=chat_id)
            return digest.id
        except Exception as exc:
            err = html.escape(exc.user_message if isinstance(exc, AppError) else str(exc))
            await self.send_message(
                chat_id,
                f"<b>News Research Notice:</b> {err}",
            )
            return None

    async def _handle_text_message(self, message: dict[str, Any]) -> None:
        chat_id = str((message.get("chat") or {}).get("id") or "")
        text = (message.get("text") or "").strip()
        if not chat_id or not text:
            return
        if chat_id not in self.settings.allowed_telegram_chat_ids:
            logger.warning("Ignored unauthorized Telegram message from chat_id=%s", chat_id)
            return

        lower = text.lower()
        if lower.startswith("/start") or lower.startswith("/help"):
            await self.send_message(
                chat_id,
                "<b>Instagram AI Automation Bot</b>\n\n"
                "Commands:\n"
                "• /news — Verified daily AI, IT, Tech &amp; Data news digest (Stories 9:16)\n"
                "• /news &lt;topic&gt; — Prioritize a news topic\n"
                "• /learn — Research Top-5 Learning Story topics (SQL, Python, Power BI, DS, Interviews)\n"
                "• /learn &lt;topic&gt; — Generate a dynamic Learning Story directly on a topic\n"
                "• /carousel — Research a fresh 10-slide comparison Carousel (Data/Business Analytics, MIS, Data Science, Tech Jobs)\n"
                "• /carousel &lt;topic&gt; — Focus Carousel research on a specific topic\n"
                "• /review &lt;idea&gt; — Review a post/story/carousel idea against past IG performance\n"
                "• /scheduled — View &amp; manage upcoming scheduled Instagram Stories\n"
                "• /insights — View top-performing Instagram Carousels &amp; Reach/Saves stats\n"
                "• /status — Check scheduler, presenter assets &amp; Instagram publishing config\n"
                "• /cancel — Cancel an active edit or schedule prompt",
            )
            return

        if lower == "/cancel":
            factory = get_session_factory()
            async with factory() as session:
                repo = GenerationRepository(session)
                await repo.set_telegram_pending_action(
                    chat_id=chat_id, pending_action=None
                )
            await self.send_message(chat_id, "Cleared any pending edit action.")
            return

        if lower == "/status":
            ig_state = (
                "Enabled & Configured"
                if (self.settings.instagram_enabled and self.settings.has_instagram_config)
                else ("DEV_MOCK_MODE Simulation" if self.settings.dev_mock_mode else "Disabled / Missing Token")
            )
            sched_state = (
                f"Enabled ({self.settings.daily_news_time_ist} IST)"
                if self.settings.daily_news_scheduler_enabled
                else "Disabled"
            )
            learn_sched_state = (
                f"Enabled ({self.settings.learning_story_time_ist} IST)"
                if self.settings.learning_story_scheduler_enabled
                else "Disabled"
            )
            has_wrong = self.settings.resolve_carousel_wrong_person_path() is not None
            has_right = self.settings.resolve_carousel_right_person_path() is not None
            assets_state = (
                "Ready (wrong_pose + right_pose)"
                if (has_wrong and has_right)
                else "Missing pose PNG(s) in app/assets/carousel/"
            )
            now_ist = datetime.now(IST_TZ).strftime("%Y-%m-%d %H:%M IST")
            await self.send_message(
                chat_id,
                f"<b>Automation Status</b> ({now_ist})\n"
                f"• Daily News Scheduler (Stories): <b>{html.escape(sched_state)}</b>\n"
                f"• Daily Learning Story Scheduler: <b>{html.escape(learn_sched_state)}</b>\n"
                f"• Instagram Publisher: <b>{html.escape(ig_state)}</b>\n"
                f"• Carousel Format: <b>{self.settings.default_carousel_slide_count} Slides Comparison</b>\n"
                f"• Carousel Presenter Assets: <b>{html.escape(assets_state)}</b>\n"
                f"• News Freshness Window: <b>{self.settings.news_freshness_hours}h</b>",
            )
            return

        if lower == "/scheduled":
            factory = get_session_factory()
            async with factory() as session:
                repo = GenerationRepository(session)
                scheduled_items = await repo.list_scheduled_generations()
            if not scheduled_items:
                await self.send_message(
                    chat_id,
                    "<b>Scheduled Stories</b>\n\nNo Stories are currently scheduled.",
                )
                return
            lines = ["<b>Scheduled Stories Queue</b>\n"]
            buttons: list[list[dict[str, str]]] = []
            for idx, item in enumerate(scheduled_items, start=1):
                ist_str = (
                    item.scheduled_publish_at.astimezone(IST_TZ).strftime("%Y-%m-%d %H:%M IST")
                    if item.scheduled_publish_at
                    else "Unknown"
                )
                kind = "Learning" if item.trigger_source == "learning_story" else "News"
                title = (item.original_input or "").strip()[:75]
                lines.append(
                    f"<b>{idx}. [{kind}]</b> <code>{html.escape(item.id)}</code>\n"
                    f"Time: <b>{html.escape(ist_str)}</b>\n"
                    f"Topic: <i>{html.escape(title)}</i>\n"
                )
                buttons.append(
                    [
                        {
                            "text": f"❌ Cancel #{idx} ({item.id[:12]})",
                            "callback_data": f"unsched:{item.id}",
                        }
                    ]
                )
            await self.send_message(
                chat_id,
                "\n".join(lines),
                reply_markup={"inline_keyboard": buttons},
            )
            return

        if lower.startswith("/review"):
            idea = text[7:].strip()
            if not idea:
                factory = get_session_factory()
                async with factory() as session:
                    repo = GenerationRepository(session)
                    await repo.set_telegram_pending_action(
                        chat_id=chat_id,
                        pending_action="awaiting_idea_review",
                        target_generation_id="review_idea",
                        target_slide_number=1,
                    )
                await self.send_message(
                    chat_id,
                    "<b>Idea Reviewer</b>\n"
                    "Send your post, Story, or Carousel idea and I will evaluate it against our past Instagram performance.\n\n"
                    "Send /cancel to abort.",
                )
                return

            await self.send_message(
                chat_id,
                "Reviewing your idea against past Instagram performance &amp; topic history...",
            )
            try:
                review_id, result = await self.idea_review_service.review_idea(idea)
                msg_text, kb = self.build_idea_review_message_and_keyboard(
                    review_id, idea, result
                )
                await self.send_message(chat_id, msg_text, reply_markup=kb)
            except Exception as exc:
                err = html.escape(exc.user_message if isinstance(exc, AppError) else str(exc))
                await self.send_message(chat_id, f"<b>Idea Review Notice:</b> {err}")
            return

        if lower.startswith("/insights"):
            await self.send_message(
                chat_id,
                "Syncing Instagram Carousel performance insights...",
            )
            summary = await self.insights_service.get_performance_summary(force_sync=True)
            await self.send_message(chat_id, self._format_insights_report(summary))
            return

        if lower.startswith("/news"):
            focus = text[5:].strip() or None
            status_msg = (
                f"Searching verified news sources for <b>{html.escape(focus)}</b>..."
                if focus
                else "Searching verified AI, IT, Tech &amp; Data sources for Stories..."
            )
            await self.send_message(chat_id, status_msg)
            await self._trigger_and_send_digest(
                chat_id=chat_id,
                trigger_source="telegram_cmd",
                focus_hint=focus,
            )
            return

        if lower.startswith("/learn"):
            topic_hint = text[6:].strip() or None
            if topic_hint:
                await self.send_message(
                    chat_id,
                    f"Researching &amp; designing Learning Story for <b>{html.escape(topic_hint)}</b>...",
                )
                try:
                    gen_id, topic, visual_plan, img_bytes = (
                        await self.learning_service.generate_story_for_custom_topic(
                            topic_hint=topic_hint,
                            telegram_chat_id=chat_id,
                        )
                    )
                    await self.send_learning_story_preview_to_telegram(
                        generation_id=gen_id,
                        topic=topic,
                        visual_plan=visual_plan,
                        image_bytes=img_bytes,
                        chat_id=chat_id,
                    )
                except Exception as exc:
                    err = html.escape(exc.user_message if isinstance(exc, AppError) else str(exc))
                    await self.send_message(chat_id, f"<b>Learning Story Notice:</b> {err}")
                return

            await self.send_message(
                chat_id,
                "Researching Top-5 Learning Story topics...",
            )
            try:
                rec, candidates = await self.learning_service.create_learning_digest(
                    trigger_source="telegram_cmd",
                    telegram_chat_id=chat_id,
                )
                await self.send_learning_digest_to_telegram(rec.id, candidates, chat_id=chat_id)
            except Exception as exc:
                err = html.escape(exc.user_message if isinstance(exc, AppError) else str(exc))
                await self.send_message(chat_id, f"<b>Learning Digest Notice:</b> {err}")
            return

        if lower.startswith("/carousel"):
            topic_hint = text[9:].strip() or None
            await self.send_message(
                chat_id,
                "Researching Carousel topic...",
            )
            try:
                gen_id, script = await self.carousel_service.create_carousel_draft(
                    chat_id=chat_id,
                    topic_hint=topic_hint,
                )
                await self.send_carousel_draft_to_telegram(gen_id, script, chat_id=chat_id)
            except Exception as exc:
                err = html.escape(exc.user_message if isinstance(exc, AppError) else str(exc))
                await self.send_message(chat_id, f"<b>Carousel Research Notice:</b> {err}")
            return

        # Check active conversational edit state
        factory = get_session_factory()
        async with factory() as session:
            repo = GenerationRepository(session)
            state = await repo.get_telegram_chat_state(chat_id)
            if not state or not state.pending_action or not state.target_generation_id:
                await self.send_message(
                    chat_id,
                    "Use /news to get today's verified news digest, or /help for commands.",
                )
                return
            pending_action = state.pending_action
            gen_id = state.target_generation_id
            slide_num = state.target_slide_number if state.target_slide_number is not None else 1
            await repo.set_telegram_pending_action(chat_id=chat_id, pending_action=None)

        if pending_action == "awaiting_idea_review":
            await self.send_message(
                chat_id,
                "Reviewing your idea against past Instagram performance &amp; topic history...",
            )
            try:
                review_id, result = await self.idea_review_service.review_idea(text)
                msg_text, kb = self.build_idea_review_message_and_keyboard(
                    review_id, text, result
                )
                await self.send_message(chat_id, msg_text, reply_markup=kb)
            except Exception as exc:
                err = html.escape(exc.user_message if isinstance(exc, AppError) else str(exc))
                await self.send_message(chat_id, f"<b>Idea Review Notice:</b> {err}")
            return

        if pending_action == "awaiting_story_schedule_time":
            try:
                utc_dt = self.parse_custom_ist_datetime(text)
            except ValueError as exc:
                factory = get_session_factory()
                async with factory() as session:
                    repo = GenerationRepository(session)
                    await repo.set_telegram_pending_action(
                        chat_id=chat_id,
                        pending_action="awaiting_story_schedule_time",
                        target_generation_id=gen_id,
                        target_slide_number=1,
                    )
                await self.send_message(
                    chat_id,
                    f"<b>Invalid Schedule Time:</b> {html.escape(str(exc))}\n\n"
                    "Try formats like <code>17:00</code>, <code>5:30 PM</code>, "
                    "<code>Tomorrow 10:00 AM</code>, or <code>2026-12-10 17:00</code>.\n"
                    "Send /cancel to abort.",
                )
                return

            factory = get_session_factory()
            async with factory() as session:
                repo = GenerationRepository(session)
                scheduled_rec = await repo.schedule_generation(
                    gen_id, scheduled_publish_at=utc_dt
                )
            if not scheduled_rec:
                await self.send_message(chat_id, "Could not find this Story to schedule.")
                return
            try:
                from app.workers.scheduled_publish_worker import (
                    get_scheduled_publish_worker,
                )

                get_scheduled_publish_worker(self.settings).wake()
            except Exception as exc:
                logger.warning("Failed to wake scheduled publish worker (telegram schedule): %s", exc)
            if scheduled_rec.telegram_review_message_id:
                try:
                    await self._api_call(
                        "editMessageReplyMarkup",
                        json_body={
                            "chat_id": chat_id,
                            "message_id": scheduled_rec.telegram_review_message_id,
                            "reply_markup": {"inline_keyboard": []},
                        },
                    )
                except Exception:
                    pass
            ist_display = utc_dt.astimezone(IST_TZ).strftime("%Y-%m-%d %H:%M IST")
            await self.send_message(
                chat_id,
                f"⏰ <b>Story Scheduled!</b>\n"
                f"Generation: <code>{html.escape(gen_id)}</code>\n"
                f"Publish Time: <b>{html.escape(ist_display)}</b>\n\n"
                "Use /scheduled to view or cancel upcoming stories.",
            )
            return

        if pending_action == "awaiting_learning_image_edit":
            await self.send_message(
                chat_id,
                f"⏳ <b>Applying your edits</b> to Learning Story (<code>{html.escape(gen_id)}</code>)...\n"
                "Generating the updated 9:16 image. Please wait.",
            )
            try:
                new_gen_id, topic, visual_plan, img_bytes = (
                    await self.learning_service.edit_story_image(
                        gen_id,
                        edit_instruction=text,
                        telegram_chat_id=chat_id,
                    )
                )
                await self.send_learning_story_preview_to_telegram(
                    generation_id=new_gen_id,
                    topic=topic,
                    visual_plan=visual_plan,
                    image_bytes=img_bytes,
                    chat_id=chat_id,
                )
            except Exception as exc:
                err = html.escape(exc.user_message if isinstance(exc, AppError) else str(exc))
                await self.send_message(chat_id, f"<b>Learning Story edit failed:</b> {err}")
            return

        if pending_action == "awaiting_carousel_content_edit":
            await self.send_message(
                chat_id,
                f"Updating draft content for <code>{html.escape(gen_id)}</code>...",
            )
            try:
                updated_script, _ = await self.carousel_service.edit_carousel_script(
                    gen_id, text
                )
                async with factory() as session:
                    await GenerationRepository(session).update_generation_automation(
                        gen_id, approval_status="awaiting_content_approval"
                    )
                await self.send_carousel_draft_to_telegram(
                    gen_id, updated_script, chat_id=chat_id
                )
            except Exception as exc:
                err = html.escape(exc.user_message if isinstance(exc, AppError) else str(exc))
                await self.send_message(chat_id, f"<b>Draft edit failed:</b> {err}")
            return

        if pending_action == "awaiting_image_edit":
            async with factory() as session:
                rec = await GenerationRepository(session).get_generation(gen_id)
                is_comparison_carousel = self._is_comparison_carousel(rec)

            target_label = "ALL Carousel slides" if slide_num == 0 else f"Slide {slide_num}"
            await self.send_message(
                chat_id,
                f"Updating {target_label} for <code>{html.escape(gen_id)}</code>...",
            )
            if is_comparison_carousel and self._slide_regenerator is None:
                try:
                    _, edit_res = await self.carousel_service.edit_carousel_script(
                        gen_id,
                        text,
                        target_slide_number=slide_num,
                    )
                    if slide_num == 0 or edit_res.apply_to_all_slides:
                        render_targets = None
                    else:
                        edited = [n for n in edit_res.edited_slide_numbers if 1 <= n <= 10]
                        render_targets = edited or [slide_num]
                    await self.carousel_service.render_carousel_slides(
                        gen_id, slide_numbers=render_targets
                    )
                    await self.send_generation_review(gen_id)
                except Exception as exc:
                    err = html.escape(exc.user_message if isinstance(exc, AppError) else str(exc))
                    await self.send_message(chat_id, f"<b>Slide edit failed:</b> {err}")
                return

            regenerator = self._slide_regenerator or self._default_regenerate_slide
            try:
                await regenerator(
                    generation_id=gen_id,
                    slide_number=max(1, slide_num),
                    correction_instructions=text,
                )
            except Exception as exc:
                err = html.escape(exc.user_message if isinstance(exc, AppError) else str(exc))
                await self.send_message(
                    chat_id,
                    f"<b>Slide edit failed:</b> {err}",
                )
            return

        if pending_action == "awaiting_caption_edit":
            async with factory() as session:
                repo = GenerationRepository(session)
                record = await repo.get_generation(gen_id)
                if not record:
                    await self.send_message(chat_id, "Generation not found.")
                    return
                current_caption = record.ig_caption or ""
                news_meta = record.news_meta_json or ""
                is_comparison_carousel = self._is_comparison_carousel(record)

            if is_comparison_carousel:
                if self._wants_ai_caption_rewrite(text):
                    instruction = text[4:].strip() if lower.startswith("/ai ") else text.strip()
                    await self.carousel_service.rewrite_carousel_caption(
                        gen_id,
                        instruction or "Write a fresh, emoji-rich engaging caption matching the Carousel slides.",
                    )
                    await self.send_generation_review(gen_id, caption_only=True)
                    return
                new_caption = CarouselResearchService.format_caption_with_handle(
                    text, brand_handle=self.settings.carousel_brand_handle
                )
            else:
                new_caption = text
                if self._wants_ai_caption_rewrite(text):
                    instruction = text[4:].strip() if lower.startswith("/ai ") else text.strip()
                    rewrite_prompt = (
                        "Rewrite this Instagram caption faithfully following the user instruction with natural emojis. "
                        "Strictly preserve verified facts and never invent fake stats or sources.\n\n"
                        f"Instruction: {instruction}\n\n"
                        f"Current Caption:\n{current_caption}\n\n"
                        f"Verified News Context:\n{news_meta[:1200]}"
                    )
                    rewritten = await self.gemini.generate_structured(
                        prompt=rewrite_prompt,
                        response_schema=CaptionRewriteOutput,
                        model=self.settings.text_model,
                        temperature=0.4,
                        thinking_budget=0,
                    )
                    tags = " ".join(
                        t if t.startswith("#") else f"#{t.lstrip('#')}"
                        for t in rewritten.hashtags
                    )
                    new_caption = (
                        f"{rewritten.instagram_caption.strip()}\n\n{tags}".strip()
                        if tags
                        else rewritten.instagram_caption.strip()
                    )

            async with factory() as session:
                repo = GenerationRepository(session)
                await repo.update_generation_automation(
                    gen_id,
                    ig_caption=new_caption,
                    approval_status="pending_review",
                )
            await self.send_generation_review(gen_id, caption_only=True)

    async def process_update(self, update: dict[str, Any]) -> None:
        """Process a single Telegram update object (message or callback_query)."""
        if "callback_query" in update:
            await self._handle_callback_query(update["callback_query"])
        elif "message" in update:
            await self._handle_text_message(update["message"])

    async def poll_once(
        self,
        client: httpx.AsyncClient | None = None,
        *,
        run_inline: bool = False,
    ) -> int:
        """Fetch and dispatch one batch of Telegram updates; returns processed count."""
        factory = get_session_factory()
        async with factory() as session:
            repo = GenerationRepository(session)
            offset = await repo.get_telegram_polling_offset()

        params = {
            "offset": offset,
            "timeout": self.settings.telegram_poll_timeout_seconds,
            "allowed_updates": ["message", "callback_query"],
        }
        url = self._bot_api_url("getUpdates")
        active_client = client or self._external_client
        if active_client is not None:
            resp = await active_client.post(url, json=params)
        else:
            async with httpx.AsyncClient(
                timeout=httpx.Timeout(self.settings.telegram_poll_timeout_seconds + 10.0)
            ) as tmp:
                resp = await tmp.post(url, json=params)

        payload = resp.json()
        if resp.status_code >= 400 or not payload.get("ok"):
            raise RuntimeError(
                f"Telegram getUpdates failed: {payload.get('description') or resp.status_code}"
            )

        updates = payload.get("result") or []
        max_update_id = 0
        for upd in updates:
            uid = int(upd.get("update_id") or 0)
            if uid > max_update_id:
                max_update_id = uid
            # Persist cursor BEFORE running heavy work so restart never replays the same update
            if max_update_id > 0:
                async with factory() as session:
                    repo = GenerationRepository(session)
                    await repo.set_telegram_polling_offset(max_update_id + 1)

            coro = self.process_update(upd)
            if run_inline or self._external_client is not None:
                await coro
            else:
                self._spawn_background(coro, name=f"tg_upd_{uid}")

        return len(updates)

    async def _polling_loop(self) -> None:
        logger.info("Telegram polling loop started.")
        backoff = 2.0
        while not self._stop_event.is_set():
            try:
                async with httpx.AsyncClient(
                    timeout=httpx.Timeout(self.settings.telegram_poll_timeout_seconds + 10.0)
                ) as client:
                    while not self._stop_event.is_set():
                        await self.poll_once(client=client)
                        backoff = 2.0
            except asyncio.CancelledError:
                break
            except Exception as exc:
                logger.warning("Telegram polling error (retrying in %.1fs): %s", backoff, exc)
                try:
                    await asyncio.wait_for(self._stop_event.wait(), timeout=backoff)
                except asyncio.TimeoutError:
                    pass
                backoff = min(30.0, backoff * 2.0)
        logger.info("Telegram polling loop stopped.")

    def start_polling(self) -> None:
        """Start background Telegram long-polling loop if enabled and configured."""
        if not self.settings.telegram_enabled or not self.settings.has_telegram_config:
            logger.info(
                "Telegram bot polling not started (telegram_enabled=%s, configured=%s).",
                self.settings.telegram_enabled,
                self.settings.has_telegram_config,
            )
            return
        if self._polling_task is not None and not self._polling_task.done():
            return
        self._stop_event.clear()
        self._polling_task = asyncio.create_task(
            self._polling_loop(), name="telegram_bot_poller"
        )

    async def shutdown(self) -> None:
        """Stop polling loop and pending background handlers gracefully."""
        self._stop_event.set()
        tasks: list[asyncio.Task[Any]] = []
        if self._polling_task and not self._polling_task.done():
            self._polling_task.cancel()
            tasks.append(self._polling_task)
        for task in list(self._background_tasks):
            if not task.done():
                task.cancel()
                tasks.append(task)
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
        await self._close_shared_client()
        self._polling_task = None
        self._background_tasks.clear()


_telegram_bot_service: TelegramBotService | None = None


def get_telegram_bot_service(settings: Settings | None = None) -> TelegramBotService:
    global _telegram_bot_service
    if _telegram_bot_service is None:
        _telegram_bot_service = TelegramBotService(settings=settings)
    elif settings is not None and _telegram_bot_service.settings is not settings:
        _telegram_bot_service.configure(settings)
    return _telegram_bot_service
