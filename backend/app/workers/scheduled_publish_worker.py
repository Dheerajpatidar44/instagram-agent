"""Background worker that publishes scheduled Instagram Stories/Carousels at their due IST time."""

import asyncio
import html
from datetime import datetime, timezone
from typing import TYPE_CHECKING

from app.config import Settings, get_settings
from app.database.repository import GenerationRepository
from app.database.session import get_session_factory
from app.services.instagram_publisher_service import InstagramPublisherService
from app.services.news_research_service import IST_TZ
from app.utils.errors import AppError
from app.utils.logging import get_logger

if TYPE_CHECKING:
    from app.services.telegram_bot_service import TelegramBotService

logger = get_logger(__name__)


class ScheduledPublishWorker:
    """Polls due scheduled generations every 30s and publishes them via InstagramPublisherService."""

    def __init__(
        self,
        settings: Settings | None = None,
        *,
        ig_publisher: InstagramPublisherService | None = None,
        telegram_service: "TelegramBotService | None" = None,
    ) -> None:
        self.settings = settings or get_settings()
        self.ig_publisher = ig_publisher or InstagramPublisherService(self.settings)
        self._telegram_service = telegram_service
        self._task: asyncio.Task[None] | None = None
        self._stop_event = asyncio.Event()

    def configure(self, settings: Settings) -> None:
        self.settings = settings
        self.ig_publisher.settings = settings

    def _get_telegram(self) -> "TelegramBotService | None":
        if self._telegram_service is not None:
            return self._telegram_service
        if not (self.settings.telegram_enabled and self.settings.has_telegram_config):
            return None
        from app.services.telegram_bot_service import get_telegram_bot_service

        self._telegram_service = get_telegram_bot_service(self.settings)
        return self._telegram_service

    async def process_due_publications(
        self, *, now_utc: datetime | None = None
    ) -> list[str]:
        """Find and publish all due scheduled generations; return list of published generation IDs."""
        current_utc = now_utc or datetime.now(timezone.utc)
        factory = get_session_factory()
        async with factory() as session:
            repo = GenerationRepository(session)
            due_records = await repo.get_due_scheduled_generations(now_utc=current_utc)

        published_ids: list[str] = []
        telegram = self._get_telegram()
        for rec in due_records:
            chat_id = (rec.telegram_chat_id or self.settings.primary_telegram_chat_id).strip()
            sched_ist = (
                rec.scheduled_publish_at.astimezone(IST_TZ).strftime("%Y-%m-%d %H:%M IST")
                if rec.scheduled_publish_at
                else "Scheduled time"
            )
            try:
                pub_res = await self.ig_publisher.publish_generation(rec.id)
                published_ids.append(rec.id)
                if telegram and chat_id:
                    await telegram.send_message(
                        chat_id,
                        f"<b>Scheduled {html.escape(pub_res.content_type.title())} Published</b>\n"
                        f"Generation: <code>{html.escape(rec.id)}</code>\n"
                        f"Scheduled For: <b>{html.escape(sched_ist)}</b>\n"
                        f"IG Media ID: <code>{html.escape(pub_res.ig_media_id or '')}</code>",
                    )
            except Exception as exc:
                err_msg = html.escape(
                    exc.user_message if isinstance(exc, AppError) else str(exc)
                )
                logger.warning("Scheduled publish failed for %s: %s", rec.id, exc)
                if telegram and chat_id:
                    await telegram.send_message(
                        chat_id,
                        f"<b>Scheduled Publish Failed</b> (<code>{html.escape(rec.id)}</code>)\n"
                        f"Scheduled For: <b>{html.escape(sched_ist)}</b>\n"
                        f"Error: {err_msg}",
                    )
        return published_ids

    def start(self) -> None:
        if self._task and not self._task.done():
            return
        self._stop_event.clear()
        self._task = asyncio.create_task(
            self._run_loop(), name="scheduled-publish-worker"
        )
        logger.info("Scheduled publish worker started (30s interval).")

    async def _run_loop(self) -> None:
        while not self._stop_event.is_set():
            try:
                await self.process_due_publications()
            except asyncio.CancelledError:
                break
            except Exception as exc:
                logger.exception("Scheduled publish worker tick failed: %s", exc)
            try:
                await asyncio.wait_for(self._stop_event.wait(), timeout=30.0)
            except asyncio.TimeoutError:
                continue

    async def shutdown(self) -> None:
        self._stop_event.set()
        if self._task and not self._task.done():
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
        self._task = None


_scheduled_publish_worker: ScheduledPublishWorker | None = None


def get_scheduled_publish_worker(
    settings: Settings | None = None,
) -> ScheduledPublishWorker:
    global _scheduled_publish_worker
    if _scheduled_publish_worker is None:
        _scheduled_publish_worker = ScheduledPublishWorker(settings=settings)
    elif settings is not None:
        _scheduled_publish_worker.configure(settings)
    return _scheduled_publish_worker
