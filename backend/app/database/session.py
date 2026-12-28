"""Async Neon PostgreSQL session management and engine initialization."""

from collections.abc import AsyncGenerator
import os
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

from sqlalchemy import event, inspect, text
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.config import get_settings
from app.database.models import Base
from app.utils.errors import ConfigurationAppError, ErrorCategory

_engine: AsyncEngine | None = None
_session_factory: async_sessionmaker[AsyncSession] | None = None


def _normalize_postgres_url(raw_url: str) -> tuple[str, dict[str, Any]]:
    """Normalize a PostgreSQL/Neon connection string for SQLAlchemy + asyncpg + PgBouncer."""
    url = (raw_url or "").strip()
    if not url:
        raise ConfigurationAppError(
            "DATABASE_URL is not configured.",
            user_message="DATABASE_URL is missing. Set your Neon PostgreSQL connection string in .env.",
            category=ErrorCategory.CONFIGURATION_ERROR,
        )

    if url.startswith("postgres://"):
        url = "postgresql+asyncpg://" + url[len("postgres://") :]
    elif url.startswith("postgresql://"):
        url = "postgresql+asyncpg://" + url[len("postgresql://") :]
    elif url.startswith("postgresql+psycopg2://"):
        url = "postgresql+asyncpg://" + url[len("postgresql+psycopg2://") :]
    elif not url.startswith("postgresql+asyncpg://"):
        raise ConfigurationAppError(
            f"Unsupported DATABASE_URL scheme: {url.split(':', 1)[0]}",
            user_message="DATABASE_URL must be a PostgreSQL connection string (postgresql://...).",
            category=ErrorCategory.CONFIGURATION_ERROR,
        )

    parsed = urlparse(url)
    query_pairs = parse_qsl(parsed.query, keep_blank_values=True)

    sslmode = ""
    filtered_pairs: list[tuple[str, str]] = []
    for k, v in query_pairs:
        low_k = k.lower()
        if low_k == "sslmode":
            sslmode = v.lower().strip()
            continue
        if low_k == "channel_binding":
            # asyncpg does not accept channel_binding as a URL query param
            continue
        filtered_pairs.append((k, v))

    clean_query = urlencode(filtered_pairs)
    clean_url = urlunparse(parsed._replace(query=clean_query))

    connect_args: dict[str, Any] = {
        # Required for Neon PgBouncer (-pooler) transaction pooling
        "statement_cache_size": 0,
    }
    host_low = (parsed.hostname or "").lower()
    if sslmode in ("require", "verify-ca", "verify-full") or "neon.tech" in host_low:
        connect_args["ssl"] = "require"

    return clean_url, connect_args


def get_engine() -> AsyncEngine:
    global _engine
    if _engine is None:
        settings = get_settings()
        clean_url, connect_args = _normalize_postgres_url(settings.database_url)
        _engine = create_async_engine(
            clean_url,
            echo=False,
            future=True,
            pool_pre_ping=True,
            pool_recycle=300,
            pool_size=5,
            max_overflow=10,
            connect_args=connect_args,
        )
        schema_name = (os.getenv("DB_SCHEMA") or "public").strip()
        if schema_name and schema_name.lower() != "public":

            @event.listens_for(_engine.sync_engine, "checkout")
            def _set_schema(dbapi_connection, _record, _proxy) -> None:
                cursor = dbapi_connection.cursor()
                cursor.execute(f"SET search_path TO {schema_name}")
                cursor.close()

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
    """Create all PostgreSQL tables and safely add any missing columns."""
    engine = get_engine()
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

        existing_cols = await conn.run_sync(
            lambda sync_conn: {
                col["name"] for col in inspect(sync_conn).get_columns("generations")
            }
        )
        generation_migrations = {
            "plans_json": "TEXT",
            "qc_json": "TEXT",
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
            "ig_published_at": "TIMESTAMP WITH TIME ZONE",
            "scheduled_publish_at": "TIMESTAMP WITH TIME ZONE",
        }
        for col_name, col_ddl in generation_migrations.items():
            if col_name not in existing_cols:
                await conn.execute(
                    text(f"ALTER TABLE generations ADD COLUMN {col_name} {col_ddl}")
                )

        news_cols = await conn.run_sync(
            lambda sync_conn: {
                col["name"] for col in inspect(sync_conn).get_columns("news_items")
            }
        )
        if news_cols and "image_url" not in news_cols:
            await conn.execute(
                text("ALTER TABLE news_items ADD COLUMN image_url TEXT")
            )

        ts_type = (
            "TIMESTAMP WITH TIME ZONE"
            if conn.dialect.name == "postgresql"
            else "TIMESTAMP"
        )
        ig_cols = await conn.run_sync(
            lambda sync_conn: {
                col["name"] for col in inspect(sync_conn).get_columns("ig_post_metrics")
            }
        )
        ig_migrations = {
            "normalized_format": "VARCHAR(24) NOT NULL DEFAULT 'carousel'",
            "source_origin": "VARCHAR(24) NOT NULL DEFAULT 'unknown'",
            "domain_override": "VARCHAR(64)",
            "topic_classified_by": "VARCHAR(24) NOT NULL DEFAULT 'keyword'",
            "thumbnail_url": "TEXT",
            "next_refresh_at": ts_type,
            "last_sync_error": "TEXT",
        }
        for col_name, col_ddl in ig_migrations.items():
            if ig_cols and col_name not in ig_cols:
                await conn.execute(
                    text(f"ALTER TABLE ig_post_metrics ADD COLUMN {col_name} {col_ddl}")
                )

        sync_cols = await conn.run_sync(
            lambda sync_conn: {
                col["name"] for col in inspect(sync_conn).get_columns("ig_insight_sync_state")
            }
        )
        sync_migrations = {
            "followers_count": "INTEGER NOT NULL DEFAULT 0",
            "ig_media_count": "INTEGER NOT NULL DEFAULT 0",
        }
        for col_name, col_ddl in sync_migrations.items():
            if sync_cols and col_name not in sync_cols:
                await conn.execute(
                    text(f"ALTER TABLE ig_insight_sync_state ADD COLUMN {col_name} {col_ddl}")
                )

        auto_dm_cols = await conn.run_sync(
            lambda sync_conn: {
                col["name"] for col in inspect(sync_conn).get_columns("auto_dm_settings")
            }
        )
        for col_name in ("welcome_buttons_json", "reminder_buttons_json"):
            if auto_dm_cols and col_name not in auto_dm_cols:
                await conn.execute(
                    text(f"ALTER TABLE auto_dm_settings ADD COLUMN {col_name} TEXT NOT NULL DEFAULT '[]'")
                )

        for tbl_name in ("auto_dm_user_states", "auto_dm_activity_logs"):
            tbl_cols = await conn.run_sync(
                lambda sync_conn, t=tbl_name: {
                    col["name"] for col in inspect(sync_conn).get_columns(t)
                }
            )
            if tbl_cols and "sender_name" not in tbl_cols:
                await conn.execute(
                    text(f"ALTER TABLE {tbl_name} ADD COLUMN sender_name VARCHAR(128)")
                )

        cdm_rule_cols = await conn.run_sync(
            lambda sync_conn: {
                col["name"] for col in inspect(sync_conn).get_columns("comment_dm_rules")
            }
        )
        if cdm_rule_cols:
            if "public_reply_enabled" not in cdm_rule_cols:
                await conn.execute(
                    text("ALTER TABLE comment_dm_rules ADD COLUMN public_reply_enabled BOOLEAN NOT NULL DEFAULT FALSE")
                )
            if "public_reply_messages_json" not in cdm_rule_cols:
                await conn.execute(
                    text("ALTER TABLE comment_dm_rules ADD COLUMN public_reply_messages_json TEXT NOT NULL DEFAULT '[]'")
                )

        cdm_del_cols = await conn.run_sync(
            lambda sync_conn: {
                col["name"] for col in inspect(sync_conn).get_columns("comment_dm_deliveries")
            }
        )
        cdm_del_migrations = {
            "public_reply_snapshot": "TEXT",
            "public_reply_status": "VARCHAR(32) NOT NULL DEFAULT 'none'",
            "public_reply_id": "VARCHAR(256)",
            "public_reply_error": "TEXT",
        }
        for col_name, col_ddl in cdm_del_migrations.items():
            if cdm_del_cols and col_name not in cdm_del_cols:
                await conn.execute(
                    text(f"ALTER TABLE comment_dm_deliveries ADD COLUMN {col_name} {col_ddl}")
                )


async def get_db_session() -> AsyncGenerator[AsyncSession, None]:
    """FastAPI dependency yielding an async database session."""
    factory = get_session_factory()
    async with factory() as session:
        yield session
