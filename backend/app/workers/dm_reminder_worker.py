"""Background worker that polls and sends eligible Instagram Auto DM reminders."""

import asyncio
from datetime import datetime, timedelta, timezone

from app.config import Settings, get_settings
from app.services.auto_dm_service import AutoDmService
from app.utils.logging import get_logger

logger = get_logger(__name__)


class DmReminderWorker:
    """Polls due Auto DM reminders from PostgreSQL and sends eligible ones safely."""

    def __init__(
        self,
        settings: Settings | None = None,
        *,
        auto_dm_service: AutoDmService | None = None,
    ) -> None:
        self.settings = settings or get_settings()
        self.auto_dm_service = auto_dm_service or AutoDmService(self.settings)
        self._task: asyncio.Task[None] | None = None
        self._stop_event = asyncio.Event()
        self._last_cleanup_at: datetime | None = None

    def configure(self, settings: Settings) -> None:
        self.settings = settings
        self.auto_dm_service.settings = settings

    def start(self) -> None:
        if not self.settings.dm_automation_worker_enabled:
            logger.info("DM reminder worker disabled by configuration.")
            return
        if self._task is not None and not self._task.done():
            return
        self._stop_event.clear()
        self._task = asyncio.create_task(self._run_loop(), name="dm_reminder_worker")
        logger.info(
            "DM reminder worker started (poll_interval=%ss).",
            self.settings.dm_reminder_poll_interval_seconds,
        )

    async def shutdown(self) -> None:
        self._stop_event.set()
        if self._task is not None:
            try:
                await asyncio.wait_for(self._task, timeout=5.0)
            except asyncio.TimeoutError:
                self._task.cancel()
            except Exception:
                pass
            self._task = None

    async def _run_loop(self) -> None:
        interval = max(5, int(self.settings.dm_reminder_poll_interval_seconds))
        while not self._stop_event.is_set():
            try:
                await self.auto_dm_service.process_due_reminders()
                now = datetime.now(timezone.utc)
                if (
                    self._last_cleanup_at is None
                    or now - self._last_cleanup_at >= timedelta(hours=24)
                ):
                    purged_logs, purged_hooks = await self.auto_dm_service.purge_old_logs(
                        retention_days=30, now_utc=now
                    )
                    self._last_cleanup_at = now
                    if purged_logs or purged_hooks:
                        logger.info(
                            "Auto DM 30-day retention cleanup: purged %d logs, %d webhook events.",
                            purged_logs,
                            purged_hooks,
                        )
            except Exception as exc:
                logger.warning("DM reminder worker tick failed: %s", exc)
            try:
                await asyncio.wait_for(self._stop_event.wait(), timeout=float(interval))
            except asyncio.TimeoutError:
                continue


_dm_reminder_worker: DmReminderWorker | None = None


def get_dm_reminder_worker(settings: Settings | None = None) -> DmReminderWorker:
    global _dm_reminder_worker
    if _dm_reminder_worker is None:
        _dm_reminder_worker = DmReminderWorker(settings=settings)
    elif settings is not None:
        _dm_reminder_worker.configure(settings)
    return _dm_reminder_worker
