"""Background outbox worker for per-post Instagram Comment-to-DM private replies."""

import asyncio
from datetime import datetime, timedelta, timezone

from app.config import Settings, get_settings
from app.services.comment_dm_service import CommentDmService
from app.utils.logging import get_logger

logger = get_logger(__name__)


class CommentDmWorker:
    """Polls queued Comment-to-DM deliveries and dispatches Meta Private Replies."""

    def __init__(
        self,
        settings: Settings | None = None,
        *,
        comment_dm_service: CommentDmService | None = None,
    ) -> None:
        self.settings = settings or get_settings()
        self.comment_dm_service = comment_dm_service or CommentDmService(self.settings)
        self._task: asyncio.Task[None] | None = None
        self._stop_event = asyncio.Event()
        self._last_cleanup_at: datetime | None = None

    def configure(self, settings: Settings) -> None:
        self.settings = settings
        self.comment_dm_service.settings = settings

    def start(self) -> None:
        if not self.settings.comment_dm_worker_enabled:
            logger.info("Comment-to-DM worker disabled by configuration.")
            return
        if self._task is not None and not self._task.done():
            return
        self._stop_event.clear()
        self._task = asyncio.create_task(self._run_loop(), name="comment_dm_worker")
        logger.info(
            "Comment-to-DM worker started (poll_interval=%ss).",
            self.settings.comment_dm_poll_interval_seconds,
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
        interval = max(3, int(self.settings.comment_dm_poll_interval_seconds))
        while not self._stop_event.is_set():
            try:
                await self.comment_dm_service.process_due_deliveries()
                now = datetime.now(timezone.utc)
                if (
                    self._last_cleanup_at is None
                    or now - self._last_cleanup_at >= timedelta(hours=24)
                ):
                    purged = await self.comment_dm_service.purge_old_deliveries(
                        retention_days=30, now_utc=now
                    )
                    self._last_cleanup_at = now
                    if purged:
                        logger.info(
                            "Comment-to-DM 30-day cleanup purged %d delivery logs.",
                            purged,
                        )
            except Exception as exc:
                logger.warning("Comment-to-DM worker tick failed: %s", exc)
            try:
                await asyncio.wait_for(self._stop_event.wait(), timeout=float(interval))
            except asyncio.TimeoutError:
                continue


_comment_dm_worker: CommentDmWorker | None = None


def get_comment_dm_worker(settings: Settings | None = None) -> CommentDmWorker:
    global _comment_dm_worker
    if _comment_dm_worker is None:
        _comment_dm_worker = CommentDmWorker(settings=settings)
    elif settings is not None:
        _comment_dm_worker.configure(settings)
    return _comment_dm_worker
