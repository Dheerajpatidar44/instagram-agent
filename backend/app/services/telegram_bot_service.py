"""Interactive Telegram Bot service for news digests, story/carousel selection, review, and approval."""

import asyncio
import html
import json
from datetime import datetime, timezone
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
from app.schemas.content_plan import StoryEditorialSpec
from app.schemas.news import CaptionRewriteOutput, NewsSourceSnapshot
from app.services.gemini_service import GeminiService
from app.services.instagram_publisher_service import InstagramPublisherService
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
        ig_publisher: InstagramPublisherService | None = None,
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
        """Format daily news digest HTML message and per-item Story/Carousel buttons."""
        lines = [
            f"<b>Verified Daily Tech &amp; AI Digest ({html.escape(digest.digest_date)})</b>",
            "<i>Fresh from trusted AI, IT, Tech &amp; Data sources:</i>\n",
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
                    },
                    {
                        "text": f"#{item.rank} Carousel (4:5)",
                        "callback_data": f"pick:{digest.id}:{item.rank}:carousel",
                    },
                ]
            )

        lines.append("\nSelect any story below to generate your Instagram visual:")
        keyboard_rows.append(
            [{"text": "Refresh Latest News", "callback_data": f"refresh:{digest.id}"}]
        )
        return "\n\n".join(lines)[:4090], {"inline_keyboard": keyboard_rows}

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
        """Send uncompressed 1080x1920 PNG as a Telegram document so text stays crisp."""
        try:
            img_bytes = await self.storage.fetch_image_bytes(image_uri)
            await self._api_call(
                "sendDocument",
                data={
                    "chat_id": chat_id,
                    "caption": caption[:1024],
                    "disable_notification": "true",
                },
                files={"document": (filename, img_bytes, "image/png")},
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
                ]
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
            if content_type not in ("story", "carousel") or not rank_str.isdigit():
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
                        "• <i>space kam kro, text bada kro</i>\n"
                        "• <i>font serif rakho aur cream theme karo</i>\n"
                        "• <i>upar ki photo change karke dark server room lagao</i>\n"
                        "Send /cancel to abort.",
                    )
                else:
                    await _ack("Choose a slide to edit.")
                    slide_btns = [
                        {
                            "text": f"Slide {img.slide_number}",
                            "callback_data": f"edsl:{gen_id}:{img.slide_number}",
                        }
                        for img in sorted(record.images, key=lambda x: x.slide_number)
                    ]
                    rows = [slide_btns[i : i + 3] for i in range(0, len(slide_btns), 3)]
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
            await _ack(f"Reply with changes for Slide {slide_num}.")
            await self.send_message(
                chat_id,
                f"<b>Edit Slide {slide_num}</b> (<code>{html.escape(gen_id)}</code>)\n"
                "Reply with what to change in this slide image, or send /cancel to abort.",
            )
            return

        if action == "edcap" and len(parts) == 2:
            gen_id = parts[1]
            factory = get_session_factory()
            async with factory() as session:
                repo = GenerationRepository(session)
                await repo.set_telegram_pending_action(
                    chat_id=chat_id,
                    pending_action="awaiting_caption_edit",
                    target_generation_id=gen_id,
                    target_slide_number=None,
                )
                await repo.update_generation_automation(
                    gen_id, approval_status="awaiting_edit"
                )
            await _ack("Reply with your new caption.")
            await self.send_message(
                chat_id,
                f"<b>Edit Instagram Caption</b> (<code>{html.escape(gen_id)}</code>)\n"
                "Reply with:\n"
                "• The exact new caption + hashtags, <b>OR</b>\n"
                "• <code>/ai make it shorter and punchier</code> to rewrite with AI.\n"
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
                "<b>Instagram Tech News Automation Bot</b>\n\n"
                "Commands:\n"
                "• /news — Fetch verified daily AI, IT, Tech &amp; Data news now\n"
                "• /news &lt;topic&gt; — Prioritize a topic (e.g. <code>/news AI agents</code>)\n"
                "• /status — Check scheduler &amp; Instagram publishing config\n"
                "• /cancel — Cancel an active image or caption edit prompt",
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
            now_ist = datetime.now(IST_TZ).strftime("%Y-%m-%d %H:%M IST")
            await self.send_message(
                chat_id,
                f"<b>Automation Status</b> ({now_ist})\n"
                f"• Daily News Scheduler: <b>{html.escape(sched_state)}</b>\n"
                f"• Instagram Publisher: <b>{html.escape(ig_state)}</b>\n"
                f"• Default Carousel Slides: <b>{self.settings.default_carousel_slide_count}</b>\n"
                f"• News Freshness Window: <b>{self.settings.news_freshness_hours}h</b>",
            )
            return

        if lower.startswith("/news"):
            focus = text[5:].strip() or None
            await self.send_message(
                chat_id,
                "Searching verified AI, IT, Tech &amp; Data sources...",
            )
            await self._trigger_and_send_digest(
                chat_id=chat_id,
                trigger_source="telegram_cmd",
                focus_hint=focus,
            )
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
            slide_num = state.target_slide_number or 1
            await repo.set_telegram_pending_action(chat_id=chat_id, pending_action=None)

        if pending_action == "awaiting_image_edit":
            await self.send_message(
                chat_id,
                f"Regenerating Slide {slide_num} for <code>{html.escape(gen_id)}</code>...",
            )
            regenerator = self._slide_regenerator or self._default_regenerate_slide
            try:
                await regenerator(
                    generation_id=gen_id,
                    slide_number=slide_num,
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

            new_caption = text
            if lower.startswith("/ai "):
                instruction = text[4:].strip()
                rewrite_prompt = (
                    "Rewrite this Instagram Carousel caption faithfully following the user instruction. "
                    "Strictly preserve verified facts and never invent fake stats or sources.\n\n"
                    f"Instruction: {instruction}\n\n"
                    f"Current Caption:\n{current_caption}\n\n"
                    f"Verified News Context:\n{news_meta[:1200]}"
                )
                rewritten = await self.gemini.generate_structured(
                    prompt=rewrite_prompt,
                    response_schema=CaptionRewriteOutput,
                    model=self.settings.text_model,
                    temperature=0.3,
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
