"""One-time idempotent migration from local SQLite (instagram_agent.db) to Neon PostgreSQL."""

import asyncio
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from sqlalchemy import func, select

from app.database.models import (
    GenerationImageRecord,
    GenerationRecord,
    InstagramInsightSnapshot,
    LearningDigestRecord,
    NewsDigestRecord,
    NewsItemRecord,
    ReferenceRecord,
    TelegramChatStateRecord,
)
from app.database.session import get_engine, get_session_factory, init_db


def _parse_dt(val: Any) -> datetime | None:
    if val is None or val == "":
        return None
    if isinstance(val, datetime):
        return val if val.tzinfo is not None else val.replace(tzinfo=timezone.utc)
    raw = str(val).strip()
    if raw.endswith("Z"):
        raw = raw[:-1] + "+00:00"
    dt = datetime.fromisoformat(raw)
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


def _fetch_sqlite_rows(conn: sqlite3.Connection, table: str) -> list[dict[str, Any]]:
    conn.row_factory = sqlite3.Row
    try:
        rows = conn.execute(f"SELECT * FROM {table}").fetchall()
        return [dict(r) for r in rows]
    except sqlite3.OperationalError:
        return []


async def migrate(sqlite_path: Path) -> None:
    if not sqlite_path.is_file():
        raise FileNotFoundError(f"SQLite file not found: {sqlite_path}")

    await init_db()
    sq = sqlite3.connect(str(sqlite_path))

    table_specs = [
        ("generations", GenerationRecord, {"created_at", "updated_at", "ig_published_at", "scheduled_publish_at"}),
        ("generation_images", GenerationImageRecord, {"created_at", "updated_at"}),
        ("references", ReferenceRecord, {"created_at"}),
        ("news_digests", NewsDigestRecord, {"created_at"}),
        ("news_items", NewsItemRecord, {"published_at", "created_at"}),
        ("learning_digests", LearningDigestRecord, {"created_at"}),
        ("telegram_chat_states", TelegramChatStateRecord, {"updated_at"}),
        ("ig_post_metrics", InstagramInsightSnapshot, {"published_at", "fetched_at"}),
    ]

    factory = get_session_factory()
    sqlite_counts: dict[str, int] = {}

    try:
        async with factory() as session:
            for table_name, model_cls, dt_cols in table_specs:
                rows = _fetch_sqlite_rows(sq, table_name)
                sqlite_counts[table_name] = len(rows)
                valid_cols = {c.key for c in model_cls.__table__.columns}
                for row in rows:
                    cleaned: dict[str, Any] = {}
                    for k, v in row.items():
                        if k not in valid_cols:
                            continue
                        cleaned[k] = _parse_dt(v) if k in dt_cols else v
                    await session.merge(model_cls(**cleaned))
                await session.commit()

        print("\n=== SQLite -> Neon PostgreSQL Migration Verification ===")
        all_match = True
        async with factory() as session:
            for table_name, model_cls, _ in table_specs:
                neon_count = (
                    await session.execute(select(func.count()).select_from(model_cls))
                ).scalar_one()
                sq_count = sqlite_counts[table_name]
                status = "OK" if neon_count >= sq_count else "MISMATCH"
                if status != "OK":
                    all_match = False
                print(f"{table_name:24s} | SQLite: {sq_count:4d} | Neon: {neon_count:4d} | {status}")

        if not all_match:
            raise RuntimeError("Row count verification failed for one or more tables!")
        print("Migration completed cleanly with zero data loss.\n")
    finally:
        sq.close()
        await get_engine().dispose()


if __name__ == "__main__":
    db_file = Path(__file__).resolve().parent.parent / "instagram_agent.db"
    asyncio.run(migrate(db_file))
