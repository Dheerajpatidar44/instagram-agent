"""Async SQLite session management and engine initialization."""

from collections.abc import AsyncGenerator

from sqlalchemy import text
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.config import get_settings
from app.database.models import Base

_engine: AsyncEngine | None = None
_session_factory: async_sessionmaker[AsyncSession] | None = None


def _normalize_sqlite_url(url: str) -> str:
    if url.startswith("sqlite:///") and not url.startswith("sqlite+aiosqlite:///"):
        return url.replace("sqlite:///", "sqlite+aiosqlite:///", 1)
    return url


def get_engine() -> AsyncEngine:
    global _engine
    if _engine is None:
        settings = get_settings()
        db_url = _normalize_sqlite_url(settings.database_url)
        _engine = create_async_engine(db_url, echo=False, future=True)
    return _engine


def get_session_factory() -> async_sessionmaker[AsyncSession]:
    global _session_factory
    if _session_factory is None:
        _session_factory = async_sessionmaker(
            bind=get_engine(),
            class_=AsyncSession,
            expire_on_commit=False,
        )
    return _session_factory


def reset_engine() -> None:
    """Reset cached engine and session factory (primarily for tests)."""
    global _engine, _session_factory
    _engine = None
    _session_factory = None


async def init_db() -> None:
    """Create all database tables and safely add new columns if missing."""
    engine = get_engine()
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        res = await conn.execute(text("PRAGMA table_info(generations)"))
        existing_cols = {row[1] for row in res.fetchall()}
        if "plans_json" not in existing_cols:
            await conn.execute(text("ALTER TABLE generations ADD COLUMN plans_json TEXT"))
        if "qc_json" not in existing_cols:
            await conn.execute(text("ALTER TABLE generations ADD COLUMN qc_json TEXT"))
        if "additional_instructions" in existing_cols:
            await conn.execute(text("ALTER TABLE generations DROP COLUMN additional_instructions"))

        generation_migrations = {
            "news_item_id": "TEXT",
            "news_meta_json": "TEXT",
            "trigger_source": "TEXT NOT NULL DEFAULT 'web'",
            "telegram_chat_id": "TEXT",
            "telegram_review_message_id": "INTEGER",
            "approval_status": "TEXT NOT NULL DEFAULT 'none'",
            "ig_caption": "TEXT",
            "ig_publish_status": "TEXT NOT NULL DEFAULT 'not_published'",
            "ig_container_id": "TEXT",
            "ig_media_id": "TEXT",
            "ig_error": "TEXT",
            "ig_published_at": "DATETIME",
        }
        for col_name, col_ddl in generation_migrations.items():
            if col_name not in existing_cols:
                await conn.execute(
                    text(f"ALTER TABLE generations ADD COLUMN {col_name} {col_ddl}")
                )


async def get_db_session() -> AsyncGenerator[AsyncSession, None]:
    """FastAPI dependency yielding an async database session."""
    factory = get_session_factory()
    async with factory() as session:
        yield session
