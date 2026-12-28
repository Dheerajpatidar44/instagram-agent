"""Daily IST background scheduler for Top-5 AI Learning Story topic research and Telegram delivery."""

import asyncio
from datetime import datetime
from typing import TYPE_CHECKING

from app.config import Settings, get_settings
from app.database.repository import GenerationRepository
from app.database.session import get_session_factory
from app.services.learning_story_service import LearningStoryService
from app.services.news_research_service import IST_TZ
from app.utils.logging import get_logger
from app.workers.daily_news_scheduler import parse_hhmm, seconds_until_next_ist_run

if TYPE_CHECKING:
    from app.services.telegram_bot_service import TelegramBotService

logger = get_logger(__name__)


class LearningStoryScheduler:
    """Runs once per day at configured IST time to research Top-5 learning topics and send to Telegram."""

    def __init__(
        self,
        settings: Settings | None = None,
        *,
        learning_service: LearningStoryService | None = None,
        telegram_service: "TelegramBotService | None" = None,
    ) -> None:
        self.settings = settings or get_settings()
        self.learning_service = learning_service or LearningStoryService(settings=self.settings)
        self._telegram_service = telegram_service
        self._task: asyncio.Task[None] | None = None
        self._stop_event = asyncio.Event()

    def configure(self, settings: Settings) -> None:
        self.settings = settings
        self.learning_service.configure(settings)

    def _get_telegram(self) -> "TelegramBotService":
        if self._telegram_service is None:
            from app.services.telegram_bot_service import get_telegram_bot_service

            self._telegram_service = get_telegram_bot_service(self.settings)
        return self._telegram_service

    async def check_and_run_due_digest(
        self, *, now_ist: datetime | None = None
    ) -> str | None:
        """Execute today's learning topic digest once if schedule time has passed."""
        current = now_ist or datetime.now(IST_TZ)
        target_hour, target_minute = parse_hhmm(self.settings.learning_story_time_ist)
        if (current.hour, current.minute) < (target_hour, target_minute):
            return None

        today_str = current.strftime("%Y-%m-%d")
        factory = get_session_factory()
        async with factory() as session:
            repo = GenerationRepository(session)
            if await repo.has_learning_scheduler_digest_for_date(today_str):
                return None

        chat_id = self.settings.primary_telegram_chat_id
        record, candidates = await self.learning_service.create_learning_digest(
            trigger_source="scheduler",
            telegram_chat_id=chat_id or None,
            digest_date=today_str,
        )

        if self.settings.telegram_enabled and self.settings.has_telegram_config:
            await self._get_telegram().send_learning_digest_to_telegram(
                record.id,
                candidates,
                chat_id=chat_id or None,
            )
        return record.id

    def start(self) -> None:
        if not self.settings.learning_story_scheduler_enabled:
            logger.info("Learning story scheduler disabled.")
            return
        if self._task and not self._task.done():
            return
        self._stop_event.clear()
        self._task = asyncio.create_task(self._run_loop(), name="learning-story-scheduler")
        logger.info(
            "Learning story scheduler started (IST time=%s).",
            self.settings.learning_story_time_ist,
        )

    async def _run_loop(self) -> None:
        while not self._stop_event.is_set():
            sleep_seconds = 300.0
            try:
                now_ist = datetime.now(IST_TZ)
                await self.check_and_run_due_digest(now_ist=now_ist)
                target_hour, target_minute = parse_hhmm(self.settings.learning_story_time_ist)
                handled_today = (now_ist.hour, now_ist.minute) >= (target_hour, target_minute)
                sleep_seconds = seconds_until_next_ist_run(
                    datetime.now(IST_TZ),
                    self.settings.learning_story_time_ist,
                    already_handled_today=handled_today,
                )
            except asyncio.CancelledError:
                break
            except Exception as exc:
                logger.exception(
                    "Learning story scheduler tick failed (backing off 300s): %s", exc
                )
                sleep_seconds = 300.0
            try:
                await asyncio.wait_for(self._stop_event.wait(), timeout=sleep_seconds)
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


_learning_scheduler_singleton: LearningStoryScheduler | None = None


def get_learning_story_scheduler(
    settings: Settings | None = None,
) -> LearningStoryScheduler:
    global _learning_scheduler_singleton
    if _learning_scheduler_singleton is None:
        _learning_scheduler_singleton = LearningStoryScheduler(settings=settings)
    elif settings is not None:
        _learning_scheduler_singleton.configure(settings)
    return _learning_scheduler_singleton
