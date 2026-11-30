"""In-process asyncio job manager with bounded workflow concurrency."""

import asyncio
from collections.abc import Coroutine
from typing import Any

from app.config import Settings, get_settings
from app.utils.logging import get_logger

logger = get_logger(__name__)


class JobManager:
    """Manages in-process asyncio background tasks with bounded concurrency.

    Limitation: In-process tasks do not survive server restarts; interrupted jobs
    remain in SQLite with their last persisted status/stage.
    """

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()
        self._workflow_semaphore = asyncio.Semaphore(self.settings.max_active_workflows)
        self._tasks: dict[str, asyncio.Task[Any]] = {}

    def enqueue(self, job_key: str, coro: Coroutine[Any, Any, Any]) -> asyncio.Task[Any]:
        """Schedule a background coroutine bounded by max_active_workflows."""
        async def _runner() -> Any:
            async with self._workflow_semaphore:
                try:
                    return await coro
                except asyncio.CancelledError:
                    logger.info("Background job '%s' cancelled.", job_key)
                    raise
                except Exception:
                    logger.exception("Unhandled exception in background job '%s'.", job_key)
                finally:
                    self._tasks.pop(job_key, None)

        task = asyncio.create_task(_runner(), name=f"job_{job_key}")
        self._tasks[job_key] = task
        return task

    def is_running(self, job_key: str) -> bool:
        task = self._tasks.get(job_key)
        return task is not None and not task.done()

    async def shutdown(self) -> None:
        """Cancel active tasks gracefully during application shutdown."""
        pending = [t for t in self._tasks.values() if not t.done()]
        for task in pending:
            task.cancel()
        if pending:
            await asyncio.gather(*pending, return_exceptions=True)
        self._tasks.clear()


_job_manager: JobManager | None = None


def get_job_manager() -> JobManager:
    global _job_manager
    if _job_manager is None:
        _job_manager = JobManager()
    return _job_manager
