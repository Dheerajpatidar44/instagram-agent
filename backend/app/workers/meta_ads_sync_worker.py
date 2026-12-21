"""Asyncio background worker for non-blocking Meta Ads synchronization."""

import asyncio
from typing import Optional

from app.config import Settings, get_settings
from app.services.meta_ads_sync_service import MetaAdsSyncService
from app.utils.logging import get_logger

logger = get_logger(__name__)

_worker_instance: Optional["MetaAdsSyncWorker"] = None


class MetaAdsSyncWorker:
    """Periodic background worker matching the existing insights_sync_worker lifecycle contract."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()
        self._task: asyncio.Task[None] | None = None
        self._manual_task: asyncio.Task[None] | None = None
        self._stop_event = asyncio.Event()
        self._running = False

    def start(self) -> None:
        if not (self.settings.meta_ads_enabled and self.settings.has_meta_ads_config):
            logger.info(
                "Meta Ads sync worker not started (meta_ads_enabled=%s, configured=%s).",
                self.settings.meta_ads_enabled,
                self.settings.has_meta_ads_config,
            )
            return
        if self._task is not None and not self._task.done():
            return
        self._stop_event.clear()
        self._task = asyncio.create_task(self._run_loop())
        logger.info(
            "Meta Ads sync worker started (interval=%dm).",
            self.settings.meta_ads_sync_interval_minutes,
        )

    async def shutdown(self) -> None:
        self._stop_event.set()
        for task in (self._task, self._manual_task):
            if task is not None and not task.done():
                task.cancel()
                try:
                    await task
                except asyncio.CancelledError:
                    pass
        self._task = None
        self._manual_task = None

    def trigger_now(
        self,
        *,
        account_id: str | None = None,
        sync_type: str = "incremental",
    ) -> bool:
        """Kick off a non-blocking sync immediately if not already running."""
        if self._running:
            return False
        if not self.settings.has_meta_ads_config:
            return False
        self._manual_task = asyncio.create_task(
            self._run_once(account_id=account_id, sync_type=sync_type)
        )
        return True

    async def _run_once(
        self,
        *,
        account_id: str | None = None,
        sync_type: str = "incremental",
    ) -> None:
        if self._running:
            return
        self._running = True
        try:
            service = MetaAdsSyncService(self.settings)
            results = await service.sync_all_configured(
                target_account_id=account_id, sync_type=sync_type
            )
            logger.info("Background Meta Ads sync finished: %s", results)
        except Exception as exc:
            logger.warning("Background Meta Ads sync error: %s", exc)
        finally:
            self._running = False

    async def _run_loop(self) -> None:
        # Initial slight delay so server startup stays snappy
        try:
            await asyncio.wait_for(self._stop_event.wait(), timeout=20.0)
            return
        except asyncio.TimeoutError:
            pass

        interval_sec = max(600, int(self.settings.meta_ads_sync_interval_minutes) * 60)
        while not self._stop_event.is_set():
            await self._run_once(sync_type="incremental")
            try:
                await asyncio.wait_for(self._stop_event.wait(), timeout=interval_sec)
            except asyncio.TimeoutError:
                continue


def get_meta_ads_sync_worker(settings: Settings | None = None) -> MetaAdsSyncWorker:
    global _worker_instance
    if _worker_instance is None:
        _worker_instance = MetaAdsSyncWorker(settings or get_settings())
    return _worker_instance
