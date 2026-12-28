"""Background event-driven worker for per-post Instagram Comment-to-DM private replies."""

import asyncio
from datetime import datetime, timedelta, timezone

from app.config import Settings, get_settings
from app.database.repository import GenerationRepository
from app.database.session import get_session_factory
from app.services.comment_dm_service import CommentDmService
from app.utils.logging import get_logger

logger = get_logger(__name__)


def _ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


class CommentDmWorker:
    """Sleeps until woken by a webhook/event or the next due Comment-to-DM delivery."""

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
        self._wake_event = asyncio.Event()
        self._last_cleanup_at: datetime | None = None

    def configure(self, settings: Settings) -> None:
        self.settings = settings
        self.comment_dm_service.settings = settings

    def wake(self) -> None:
        """Signal the worker loop to wake immediately and check due deliveries."""
        self._wake_event.set()

    def start(self) -> None:
        if not self.settings.comment_dm_worker_enabled:
            logger.info("Comment-to-DM worker disabled by configuration.")
            return
        if self._task is not None and not self._task.done():
            return
        self._stop_event.clear()
        self._task = asyncio.create_task(self._run_loop(), name="comment_dm_worker")
        logger.info(
            "Comment-to-DM worker started (event-driven, fallback=%ss, error_backoff=%ss).",
            self.settings.worker_idle_fallback_seconds,
            self.settings.worker_error_backoff_seconds,
        )

    async def shutdown(self) -> None:
        self._stop_event.set()
        self._wake_event.set()
        if self._task is not None:
            try:
                await asyncio.wait_for(self._task, timeout=5.0)
            except asyncio.TimeoutError:
                self._task.cancel()
            except Exception:
                pass
            self._task = None

    async def _compute_sleep_seconds(self, now_utc: datetime) -> float:
        fallback = float(max(60, int(self.settings.worker_idle_fallback_seconds)))
        factory = get_session_factory()
        async with factory() as session:
            repo = GenerationRepository(session)
            next_due = await repo.get_next_due_comment_dm_at()
        if next_due is None:
            return fallback
        delta = (_ensure_utc(next_due) - _ensure_utc(now_utc)).total_seconds()
        return min(fallback, max(1.0, delta))

    async def _wait_for_wake_or_timeout(self, timeout_seconds: float) -> None:
        if self._stop_event.is_set():
            return
        stop_task = asyncio.create_task(self._stop_event.wait())
        wake_task = asyncio.create_task(self._wake_event.wait())
        try:
            done, pending = await asyncio.wait(
                {stop_task, wake_task},
                timeout=max(0.05, float(timeout_seconds)),
                return_when=asyncio.FIRST_COMPLETED,
            )
            for task in pending:
                task.cancel()
            for task in pending:
                try:
                    await task
                except asyncio.CancelledError:
                    pass
            if wake_task in done:
                self._wake_event.clear()
        finally:
            for task in (stop_task, wake_task):
                if not task.done():
                    task.cancel()

    async def _run_loop(self) -> None:
        error_backoff = float(max(30, int(self.settings.worker_error_backoff_seconds)))
        while not self._stop_event.is_set():
            sleep_seconds = error_backoff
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
                sleep_seconds = await self._compute_sleep_seconds(now)
            except asyncio.CancelledError:
                break
            except Exception as exc:
                logger.warning(
                    "Comment-to-DM worker tick failed (backing off %ss): %s",
                    int(error_backoff),
                    exc,
                )
                sleep_seconds = error_backoff
            await self._wait_for_wake_or_timeout(sleep_seconds)


_comment_dm_worker: CommentDmWorker | None = None


def get_comment_dm_worker(settings: Settings | None = None) -> CommentDmWorker:
    global _comment_dm_worker
    if _comment_dm_worker is None:
        _comment_dm_worker = CommentDmWorker(settings=settings)
    elif settings is not None:
        _comment_dm_worker.configure(settings)
    return _comment_dm_worker
