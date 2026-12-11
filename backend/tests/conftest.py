"""Shared pytest fixtures configuring isolated PostgreSQL schema and storage."""

import os
from pathlib import Path

import pytest
import pytest_asyncio
from sqlalchemy import text

from app.config import get_settings
from app.database.session import get_engine, init_db, reset_engine
from app.services.storage_service import clear_memory_store


@pytest.fixture
def isolated_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Isolate PostgreSQL schema, in-memory store, and DEV_MOCK_MODE per test."""
    test_db_url = os.getenv("TEST_DATABASE_URL") or get_settings().database_url
    if test_db_url:
        monkeypatch.setenv("DATABASE_URL", test_db_url)
    monkeypatch.setenv("DB_SCHEMA", "pytest_sandbox")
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
    monkeypatch.setenv("LEARNING_STORY_SCHEDULER_ENABLED", "false")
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
    engine = get_engine()
    async with engine.begin() as conn:
        await conn.execute(text("DROP SCHEMA IF EXISTS pytest_sandbox CASCADE"))
        await conn.execute(text("CREATE SCHEMA pytest_sandbox"))
    await init_db()
    try:
        yield isolated_env
    finally:
        await engine.dispose()
