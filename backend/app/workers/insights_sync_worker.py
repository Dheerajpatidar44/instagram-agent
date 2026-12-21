"""Background worker for non-blocking paginated Instagram Insights discovery & tiered refresh."""

import asyncio
from typing import Optional

from app.config import Settings, get_settings
from app.services.instagram_insights_service import InstagramInsightsService
from app.utils.logging import get_logger

logger = get_logger(__name__)


class InsightsSyncWorker:
    """Periodically syncs Instagram media insights in the background without blocking dashboard reads."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()
        self._task: Optional[asyncio.Task[None]] = None
        self._manual_task: Optional[asyncio.Task[None]] = None
        self._lock = asyncio.Lock()
        self._stop_event = asyncio.Event()

    def start(self) -> None:
        if not (
            self.settings.instagram_insights_enabled
            and self.settings.instagram_enabled
            and self.settings.has_instagram_config
        ):
            logger.info("Insights sync worker disabled (Instagram insights/config not active).")
            return
        if self._task is None or self._task.done():
            self._stop_event.clear()
            self._task = asyncio.create_task(self._run_loop())
            logger.info("Instagram insights sync worker started.")

    def trigger_now(self) -> bool:
        """Schedule an immediate non-blocking background sync if not already running."""
        if self._lock.locked():
            return False
        if self._manual_task is not None and not self._manual_task.done():
            return False
        self._manual_task = asyncio.create_task(self._run_once())
        return True

    async def _run_once(self) -> None:
        if self._lock.locked():
            return
        async with self._lock:
            try:
                svc = InstagramInsightsService(settings=get_settings())
                res = await svc.sync_account_insights(max_pages=20, max_refresh_items=100)
                logger.info("Background insights sync finished: %s", res)
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                logger.warning("Background insights sync error: %s", exc)

    async def _run_loop(self) -> None:
        # Short initial delay so startup stays instant
        try:
            await asyncio.wait_for(self._stop_event.wait(), timeout=15.0)
            return
        except asyncio.TimeoutError:
            pass

        while not self._stop_event.is_set():
            await self._run_once()
            try:
                await asyncio.wait_for(self._stop_event.wait(), timeout=3600.0)
            except asyncio.TimeoutError:
                continue

    async def shutdown(self) -> None:
        self._stop_event.set()
        for task in (self._manual_task, self._task):
            if task and not task.done():
                task.cancel()
                try:
                    await task
                except asyncio.CancelledError:
                    pass
        self._manual_task = None
        self._task = None


_worker: Optional[InsightsSyncWorker] = None


def get_insights_sync_worker(settings: Settings | None = None) -> InsightsSyncWorker:
    global _worker
    if _worker is None:
        _worker = InsightsSyncWorker(settings=settings)
    return _worker
