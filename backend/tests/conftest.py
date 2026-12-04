"""Shared pytest fixtures configuring isolated temporary SQLite DB and storage."""

import os
from pathlib import Path

import pytest
import pytest_asyncio

from app.config import get_settings
from app.database.session import init_db, reset_engine
from app.services.storage_service import clear_memory_store


@pytest.fixture
def isolated_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Isolate database, in-memory store, and DEV_MOCK_MODE per test."""
    db_file = tmp_path / "test_agent.db"

    monkeypatch.setenv("DATABASE_URL", f"sqlite+aiosqlite:///{db_file.as_posix()}")
    monkeypatch.setenv("STORAGE_DIR", str(tmp_path / "storage"))
    monkeypatch.setenv("DEV_MOCK_MODE", "true")
    monkeypatch.setenv("GOOGLE_API_KEY", "test-mock-key")
    monkeypatch.setenv("CLOUDINARY_CLOUD_NAME", "")
    monkeypatch.setenv("CLOUDINARY_API_KEY", "")
    monkeypatch.setenv("CLOUDINARY_API_SECRET", "")
    monkeypatch.setenv("CLOUDINARY_URL", "")
    monkeypatch.setenv("MAX_API_RETRIES", "1")
    monkeypatch.setenv("MAX_REGENERATION_ATTEMPTS", "1")
    monkeypatch.setenv("TELEGRAM_ENABLED", "false")
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "")
    monkeypatch.setenv("TELEGRAM_ALLOWED_CHAT_ID", "")
    monkeypatch.setenv("DAILY_NEWS_SCHEDULER_ENABLED", "false")
    monkeypatch.setenv("INSTAGRAM_ENABLED", "false")
    monkeypatch.setenv("INSTAGRAM_IG_USER_ID", "")
    monkeypatch.setenv("INSTAGRAM_ACCESS_TOKEN", "")
    monkeypatch.setenv("STORY_RENDERER_ENGINE", "pillow")

    clear_memory_store()
    get_settings.cache_clear()
    reset_engine()
    yield tmp_path
    clear_memory_store()
    get_settings.cache_clear()
    reset_engine()


@pytest_asyncio.fixture
async def initialized_db(isolated_env: Path):
    await init_db()
    return isolated_env
