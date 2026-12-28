"""Unit tests for event-driven background workers (no live PostgreSQL required)."""

import asyncio
import time
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.workers.comment_dm_worker import CommentDmWorker
from app.workers.dm_reminder_worker import DmReminderWorker
from app.workers.scheduled_publish_worker import ScheduledPublishWorker


def _make_settings(fallback: int = 7200, backoff: int = 300) -> SimpleNamespace:
    return SimpleNamespace(
        worker_idle_fallback_seconds=fallback,
        worker_error_backoff_seconds=backoff,
        comment_dm_worker_enabled=True,
        dm_automation_worker_enabled=True,
        telegram_enabled=False,
        has_telegram_config=False,
        primary_telegram_chat_id="",
    )


def _mock_session_factory(next_due: datetime | None):
    fake_session = AsyncMock()
    fake_cm = AsyncMock()
    fake_cm.__aenter__.return_value = fake_session
    fake_cm.__aexit__.return_value = False
    fake_factory = MagicMock(return_value=fake_cm)

    fake_repo = MagicMock()
    fake_repo.get_next_due_comment_dm_at = AsyncMock(return_value=next_due)
    fake_repo.get_next_due_dm_reminder_at = AsyncMock(return_value=next_due)
    fake_repo.get_next_scheduled_publish_at = AsyncMock(return_value=next_due)
    return fake_factory, fake_repo


@pytest.mark.parametrize(
    "worker_cls,service_kw,module_path",
    [
        (CommentDmWorker, "comment_dm_service", "app.workers.comment_dm_worker"),
        (DmReminderWorker, "auto_dm_service", "app.workers.dm_reminder_worker"),
        (ScheduledPublishWorker, "ig_publisher", "app.workers.scheduled_publish_worker"),
    ],
)
def test_wake_interrupts_sleep_immediately(worker_cls, service_kw, module_path):
    async def _run():
        worker = worker_cls(settings=_make_settings(), **{service_kw: MagicMock()})

        async def _wake_soon():
            await asyncio.sleep(0.05)
            worker.wake()

        t0 = time.monotonic()
        asyncio.create_task(_wake_soon())
        await worker._wait_for_wake_or_timeout(60.0)
        elapsed = time.monotonic() - t0
        assert elapsed < 0.5
        assert not worker._wake_event.is_set()

    asyncio.run(_run())


@pytest.mark.parametrize(
    "worker_cls,service_kw,module_path",
    [
        (CommentDmWorker, "comment_dm_service", "app.workers.comment_dm_worker"),
        (DmReminderWorker, "auto_dm_service", "app.workers.dm_reminder_worker"),
        (ScheduledPublishWorker, "ig_publisher", "app.workers.scheduled_publish_worker"),
    ],
)
def test_wake_while_busy_is_not_lost(worker_cls, service_kw, module_path):
    async def _run():
        worker = worker_cls(settings=_make_settings(), **{service_kw: MagicMock()})
        # Simulate a webhook/schedule firing while the worker is still processing a tick.
        worker.wake()
        t0 = time.monotonic()
        await worker._wait_for_wake_or_timeout(60.0)
        elapsed = time.monotonic() - t0
        assert elapsed < 0.2
        assert not worker._wake_event.is_set()

    asyncio.run(_run())


@pytest.mark.parametrize(
    "worker_cls,service_kw,module_path",
    [
        (CommentDmWorker, "comment_dm_service", "app.workers.comment_dm_worker"),
        (DmReminderWorker, "auto_dm_service", "app.workers.dm_reminder_worker"),
        (ScheduledPublishWorker, "ig_publisher", "app.workers.scheduled_publish_worker"),
    ],
)
def test_compute_sleep_empty_queue_and_due_times(worker_cls, service_kw, module_path):
    async def _run():
        now = datetime.now(timezone.utc)
        worker = worker_cls(
            settings=_make_settings(fallback=7200, backoff=300),
            **{service_kw: MagicMock()},
        )

        # Empty queue -> full fallback (7200s)
        factory, repo = _mock_session_factory(None)
        with (
            patch(f"{module_path}.get_session_factory", return_value=factory),
            patch(f"{module_path}.GenerationRepository", return_value=repo),
        ):
            assert await worker._compute_sleep_seconds(now) == 7200.0

        # Due in 2.5s -> ~2.5s
        factory, repo = _mock_session_factory(now + timedelta(seconds=2.5))
        with (
            patch(f"{module_path}.get_session_factory", return_value=factory),
            patch(f"{module_path}.GenerationRepository", return_value=repo),
        ):
            sleep_s = await worker._compute_sleep_seconds(now)
            assert 2.0 <= sleep_s <= 3.0

        # Past due -> clamped to 1.0s minimum
        factory, repo = _mock_session_factory(now - timedelta(seconds=10))
        with (
            patch(f"{module_path}.get_session_factory", return_value=factory),
            patch(f"{module_path}.GenerationRepository", return_value=repo),
        ):
            assert await worker._compute_sleep_seconds(now) == 1.0

        # Far future (10h) -> capped at fallback (7200s)
        factory, repo = _mock_session_factory(now + timedelta(hours=10))
        with (
            patch(f"{module_path}.get_session_factory", return_value=factory),
            patch(f"{module_path}.GenerationRepository", return_value=repo),
        ):
            assert await worker._compute_sleep_seconds(now) == 7200.0

    asyncio.run(_run())


def test_worker_db_error_uses_backoff_and_survives():
    async def _run():
        service = MagicMock()
        service.process_due_deliveries = AsyncMock(side_effect=RuntimeError("DB paused"))
        service.purge_old_deliveries = AsyncMock(return_value=0)
        worker = CommentDmWorker(
            settings=_make_settings(fallback=7200, backoff=300),
            comment_dm_service=service,
        )
        observed_timeouts: list[float] = []

        async def _fake_wait(timeout_seconds: float) -> None:
            observed_timeouts.append(timeout_seconds)
            worker._stop_event.set()

        worker._wait_for_wake_or_timeout = _fake_wait  # type: ignore[method-assign]
        await worker._run_loop()
        assert observed_timeouts == [300.0]

    asyncio.run(_run())
