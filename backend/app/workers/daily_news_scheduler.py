"""Daily IST background scheduler for verified tech news collection and Telegram delivery."""

import asyncio
from datetime import datetime
from typing import Tuple

from app.config import Settings, get_settings
from app.database.repository import GenerationRepository
from app.database.session import get_session_factory
from app.services.news_research_service import IST_TZ, NewsResearchService
from app.services.telegram_bot_service import (
    TelegramBotService,
    get_telegram_bot_service,
)
from app.utils.logging import get_logger

logger = get_logger(__name__)


def parse_hhmm(time_str: str) -> Tuple[int, int]:
    """Parse 'HH:MM' 24h time string safely, defaulting to 09:00."""
    raw = (time_str or "09:00").strip()
    parts = raw.split(":")
    if len(parts) == 2 and parts[0].isdigit() and parts[1].isdigit():
        hour = int(parts[0])
        minute = int(parts[1])
        if 0 <= hour <= 23 and 0 <= minute <= 59:
            return hour, minute
    return 9, 0


class DailyNewsScheduler:
    """Runs once per day at configured IST time to fetch and send verified news to Telegram."""

    def __init__(
        self,
        settings: Settings | None = None,
        *,
        news_service: NewsResearchService | None = None,
        telegram_service: TelegramBotService | None = None,
    ) -> None:
        self.settings = settings or get_settings()
        self.news_service = news_service or NewsResearchService(settings=self.settings)
        self.telegram_service = telegram_service or get_telegram_bot_service()
        self._task: asyncio.Task[None] | None = None
        self._stop_event = asyncio.Event()

    def configure(self, settings: Settings) -> None:
        self.settings = settings
        self.news_service.settings = settings
        self.telegram_service.configure(settings)

    async def check_and_run_due_digest(
        self, *, now_ist: datetime | None = None
    ) -> str | None:
        """Execute today's verified news digest once if schedule time has passed."""
        current = now_ist or datetime.now(IST_TZ)
        target_hour, target_minute = parse_hhmm(self.settings.daily_news_time_ist)
        if (current.hour, current.minute) < (target_hour, target_minute):
            return None

        today_str = current.strftime("%Y-%m-%d")
        factory = get_session_factory()
        async with factory() as session:
            repo = GenerationRepository(session)
            if await repo.has_scheduler_digest_for_date(today_str):
                return None

            chat_id = self.settings.primary_telegram_chat_id
            digest = await self.news_service.create_daily_digest(
                repo,
                trigger_source="scheduler",
                telegram_chat_id=chat_id or None,
                digest_date=today_str,
            )

        if self.settings.telegram_enabled and self.settings.has_telegram_config:
            await self.telegram_service.send_digest_to_telegram(digest.id)
        return digest.id

    async def _loop(self) -> None:
        logger.info(
            "Daily news scheduler started (target_time=%s IST).",
            self.settings.daily_news_time_ist,
        )
        while not self._stop_event.is_set():
            try:
                await self.check_and_run_due_digest()
            except asyncio.CancelledError:
                break
            except Exception as exc:
                logger.warning("Daily news scheduler iteration failed: %s", exc)
            try:
                await asyncio.wait_for(self._stop_event.wait(), timeout=60.0)
            except asyncio.TimeoutError:
                pass
        logger.info("Daily news scheduler stopped.")

    def start(self) -> None:
        if not self.settings.daily_news_scheduler_enabled:
            logger.info("Daily news scheduler is disabled (DAILY_NEWS_SCHEDULER_ENABLED=false).")
            return
        if self._task is not None and not self._task.done():
            return
        self._stop_event.clear()
        self._task = asyncio.create_task(self._loop(), name="daily_news_scheduler")

    async def shutdown(self) -> None:
        self._stop_event.set()
        if self._task and not self._task.done():
            self._task.cancel()
            await asyncio.gather(self._task, return_exceptions=True)
        self._task = None


_scheduler: DailyNewsScheduler | None = None


def get_daily_news_scheduler(settings: Settings | None = None) -> DailyNewsScheduler:
    global _scheduler
    if _scheduler is None:
        _scheduler = DailyNewsScheduler(settings=settings)
    elif settings is not None and _scheduler.settings is not settings:
        _scheduler.configure(settings)
    return _scheduler
