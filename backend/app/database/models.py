"""SQLAlchemy ORM models for generations, generated images, and reference uploads."""

from datetime import datetime, timezone

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    pass


class GenerationRecord(Base):
    """Represents a single Instagram Carousel or Story generation job."""

    __tablename__ = "generations"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    original_input: Mapped[str] = mapped_column(Text, nullable=False)
    content_type: Mapped[str] = mapped_column(String(32), nullable=False)
    image_count: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="queued", nullable=False)
    current_stage: Mapped[str] = mapped_column(
        String(64), default="Preparing content", nullable=False
    )
    progress: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    plans_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    qc_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    news_item_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    news_meta_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    trigger_source: Mapped[str] = mapped_column(String(32), default="web", nullable=False)
    telegram_chat_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    telegram_review_message_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    approval_status: Mapped[str] = mapped_column(String(32), default="none", nullable=False)
    ig_caption: Mapped[str | None] = mapped_column(Text, nullable=True)
    ig_publish_status: Mapped[str] = mapped_column(
        String(32), default="not_published", nullable=False
    )
    ig_container_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    ig_media_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    ig_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    ig_published_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    scheduled_publish_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True, index=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False
    )

    images: Mapped[list["GenerationImageRecord"]] = relationship(
        back_populates="generation",
        cascade="all, delete-orphan",
        order_by="GenerationImageRecord.slide_number",
    )
    references: Mapped[list["ReferenceRecord"]] = relationship(
        back_populates="generation",
        cascade="all, delete-orphan",
    )


class GenerationImageRecord(Base):
    """Represents one slide/frame within a generation job."""

    __tablename__ = "generation_images"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    generation_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("generations.id", ondelete="CASCADE"), index=True
    )
    slide_number: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="pending", nullable=False)
    prompt: Mapped[str | None] = mapped_column(Text, nullable=True)
    original_generated_path: Mapped[str | None] = mapped_column(Text, nullable=True)
    final_image_path: Mapped[str | None] = mapped_column(Text, nullable=True)
    qc_result: Mapped[str | None] = mapped_column(Text, nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False
    )

    generation: Mapped["GenerationRecord"] = relationship(back_populates="images")


class ReferenceRecord(Base):
    """Represents an uploaded reference image associated with a generation."""

    __tablename__ = "references"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    generation_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("generations.id", ondelete="CASCADE"), index=True
    )
    filename: Mapped[str] = mapped_column(String(255), nullable=False)
    file_path: Mapped[str] = mapped_column(Text, nullable=False)
    role: Mapped[str | None] = mapped_column(String(64), nullable=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    preservation_instructions: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )

    generation: Mapped["GenerationRecord"] = relationship(back_populates="references")


class NewsDigestRecord(Base):
    """Represents a daily AI/IT/Tech/Data verified news digest sent for review."""

    __tablename__ = "news_digests"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    digest_date: Mapped[str] = mapped_column(String(16), nullable=False, index=True)
    trigger_source: Mapped[str] = mapped_column(String(32), nullable=False)
    telegram_chat_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    telegram_message_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    status: Mapped[str] = mapped_column(String(32), default="created", nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )

    items: Mapped[list["NewsItemRecord"]] = relationship(
        back_populates="digest",
        cascade="all, delete-orphan",
        order_by="NewsItemRecord.rank",
    )


class NewsItemRecord(Base):
    """Represents a single verified news candidate within a digest."""

    __tablename__ = "news_items"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    digest_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("news_digests.id", ondelete="CASCADE"), index=True
    )
    rank: Mapped[int] = mapped_column(Integer, nullable=False)
    category: Mapped[str] = mapped_column(String(32), nullable=False)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    source_name: Mapped[str] = mapped_column(String(128), nullable=False)
    source_domain: Mapped[str] = mapped_column(String(128), nullable=False)
    source_url: Mapped[str] = mapped_column(Text, nullable=False, index=True)
    canonical_url: Mapped[str] = mapped_column(Text, nullable=False, index=True)
    published_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    summary: Mapped[str] = mapped_column(Text, default="", nullable=False)
    verified_facts_json: Mapped[str] = mapped_column(Text, default="[]", nullable=False)
    why_relevant: Mapped[str] = mapped_column(Text, default="", nullable=False)
    image_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(32), default="available", nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )

    digest: Mapped["NewsDigestRecord"] = relationship(back_populates="items")


class TelegramChatStateRecord(Base):
    """Persists Telegram polling cursor and interactive multi-step edit state."""

    __tablename__ = "telegram_chat_states"

    chat_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    pending_action: Mapped[str | None] = mapped_column(String(64), nullable=True)
    target_generation_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    target_slide_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    last_update_id: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False
    )


class InstagramInsightSnapshot(Base):
    """Stores latest Meta Instagram insights & engagement metrics for published media."""

    __tablename__ = "ig_post_metrics"

    ig_media_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    generation_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    media_type: Mapped[str] = mapped_column(String(32), default="CAROUSEL_ALBUM", nullable=False)
    media_product_type: Mapped[str] = mapped_column(String(32), default="FEED", nullable=False)
    normalized_format: Mapped[str] = mapped_column(String(24), default="carousel", nullable=False, index=True)
    source_origin: Mapped[str] = mapped_column(String(24), default="unknown", nullable=False, index=True)
    domain: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    domain_override: Mapped[str | None] = mapped_column(String(64), nullable=True)
    topic_classified_by: Mapped[str] = mapped_column(String(24), default="keyword", nullable=False)
    topic_title: Mapped[str | None] = mapped_column(String(255), nullable=True)
    caption_excerpt: Mapped[str | None] = mapped_column(Text, nullable=True)
    thumbnail_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    permalink: Mapped[str | None] = mapped_column(Text, nullable=True)
    published_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    views: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    reach: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    likes: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    comments: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    saved: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    shares: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    total_interactions: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    engagement_score: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    insights_source: Mapped[str] = mapped_column(
        String(32), default="basic_media", nullable=False
    )
    next_refresh_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True, index=True
    )
    last_sync_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    fetched_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )


class InstagramInsightHistory(Base):
    """Immutable milestone snapshots (24h, 72h, 7d, 30d) for historical post performance."""

    __tablename__ = "ig_post_metric_snapshots"
    __table_args__ = (
        UniqueConstraint("ig_media_id", "snapshot_window", name="uq_ig_metric_snapshot_window"),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    ig_media_id: Mapped[str] = mapped_column(
        String(128),
        ForeignKey("ig_post_metrics.ig_media_id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    snapshot_window: Mapped[str] = mapped_column(String(16), nullable=False)
    views: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    reach: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    likes: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    comments: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    saved: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    shares: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    total_interactions: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    save_rate_pct: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    share_rate_pct: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    post_age_hours: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    captured_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )


class InstagramInsightSyncState(Base):
    """Tracks paginated Instagram media discovery & adaptive background sync state."""

    __tablename__ = "ig_insight_sync_state"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default="default")
    sync_status: Mapped[str] = mapped_column(String(24), default="idle", nullable=False)
    backfill_completed: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    discovery_cursor: Mapped[str | None] = mapped_column(Text, nullable=True)
    rate_limit_reset_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    last_api_usage_pct: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    total_discovered: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    total_synced: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    followers_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    ig_media_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    last_sync_started_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    last_sync_completed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)


class LearningDigestRecord(Base):
    """Represents a Top-5 AI-researched Learning Story topic digest sent for selection."""

    __tablename__ = "learning_digests"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    digest_date: Mapped[str] = mapped_column(String(16), nullable=False, index=True)
    trigger_source: Mapped[str] = mapped_column(String(32), nullable=False)
    telegram_chat_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    telegram_message_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    topics_json: Mapped[str] = mapped_column(Text, default="[]", nullable=False)
    selected_rank: Mapped[int | None] = mapped_column(Integer, nullable=True)
    status: Mapped[str] = mapped_column(String(32), default="created", nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )


class PollBatchRecord(Base):
    """Stores generated Instagram Story Poll batches for copy-paste and tracking."""

    __tablename__ = "poll_batches"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    batch_date: Mapped[str] = mapped_column(String(16), nullable=False, index=True)
    topic_hint: Mapped[str | None] = mapped_column(String(240), nullable=True)
    option_mode: Mapped[str] = mapped_column(
        String(32), default="auto_mix", nullable=False
    )
    polls_json: Mapped[str] = mapped_column(Text, default="[]", nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )


class AutoDmSettingsRecord(Base):
    """Stores persistent per-account configuration for Instagram Auto DM & Reminder automation."""

    __tablename__ = "auto_dm_settings"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    instagram_account_id: Mapped[str] = mapped_column(
        String(64), unique=True, index=True, nullable=False
    )
    is_enabled: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    welcome_message: Mapped[str] = mapped_column(Text, nullable=False)
    welcome_buttons_json: Mapped[str] = mapped_column(Text, default="[]", nullable=False)
    reminder_enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    reminder_delay_minutes: Mapped[int] = mapped_column(
        Integer, default=1380, nullable=False
    )
    reminder_message: Mapped[str] = mapped_column(Text, nullable=False)
    reminder_buttons_json: Mapped[str] = mapped_column(Text, default="[]", nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False
    )


class AutoDmUserStateRecord(Base):
    """Tracks one-time welcome & reminder lifecycle per Instagram-scoped user ID."""

    __tablename__ = "auto_dm_user_states"
    __table_args__ = (
        UniqueConstraint(
            "instagram_account_id",
            "instagram_scoped_user_id",
            name="uq_auto_dm_account_user",
        ),
        Index("ix_auto_dm_reminder_due", "reminder_status", "reminder_scheduled_at"),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    instagram_account_id: Mapped[str] = mapped_column(
        String(64), index=True, nullable=False
    )
    instagram_scoped_user_id: Mapped[str] = mapped_column(
        String(128), index=True, nullable=False
    )
    sender_name: Mapped[str | None] = mapped_column(String(128), nullable=True)
    welcome_message_sent_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    welcome_message_status: Mapped[str] = mapped_column(
        String(32), default="pending", nullable=False
    )
    reminder_status: Mapped[str] = mapped_column(
        String(32), default="none", nullable=False
    )
    reminder_scheduled_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    reminder_sent_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    last_inbound_message_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )
    onboarding_completed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False
    )

    logs: Mapped[list["AutoDmActivityLogRecord"]] = relationship(
        back_populates="user_state",
        cascade="all, delete-orphan",
    )


class AutoDmWebhookEventRecord(Base):
    """Deduplicates retried Meta Instagram Messaging webhook deliveries by mid."""

    __tablename__ = "auto_dm_webhook_events"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    instagram_account_id: Mapped[str] = mapped_column(
        String(64), index=True, nullable=False
    )
    message_id: Mapped[str] = mapped_column(
        String(256), unique=True, index=True, nullable=False
    )
    instagram_scoped_user_id: Mapped[str] = mapped_column(String(128), nullable=False)
    received_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )


class AutoDmActivityLogRecord(Base):
    """Audit log for Auto DM welcome sends, reminder schedules, cancellations, skips, and errors."""

    __tablename__ = "auto_dm_activity_logs"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_state_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("auto_dm_user_states.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    instagram_account_id: Mapped[str] = mapped_column(
        String(64), index=True, nullable=False
    )
    instagram_scoped_user_id: Mapped[str] = mapped_column(
        String(128), index=True, nullable=False
    )
    sender_name: Mapped[str | None] = mapped_column(String(128), nullable=True)
    event_type: Mapped[str] = mapped_column(String(64), nullable=False)
    message_type: Mapped[str | None] = mapped_column(String(32), nullable=True)
    message_id: Mapped[str | None] = mapped_column(String(256), nullable=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    sent_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, index=True, nullable=False
    )

    user_state: Mapped[AutoDmUserStateRecord] = relationship(back_populates="logs")


class CommentDmRuleRecord(Base):
    """Per-post Comment-to-DM automation configuration."""

    __tablename__ = "comment_dm_rules"
    __table_args__ = (
        UniqueConstraint(
            "instagram_account_id",
            "media_id",
            name="uq_comment_dm_account_media",
        ),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    instagram_account_id: Mapped[str] = mapped_column(
        String(64), index=True, nullable=False
    )
    media_id: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    media_caption_preview: Mapped[str | None] = mapped_column(
        String(300), nullable=True
    )
    media_thumbnail_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    media_permalink: Mapped[str | None] = mapped_column(Text, nullable=True)
    media_published_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    is_enabled: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    trigger_mode: Mapped[str] = mapped_column(
        String(32), default="keywords", nullable=False
    )
    match_type: Mapped[str] = mapped_column(
        String(32), default="contains", nullable=False
    )
    keywords_json: Mapped[str] = mapped_column(Text, default="[]", nullable=False)
    include_replies: Mapped[bool] = mapped_column(
        Boolean, default=False, nullable=False
    )
    dm_message: Mapped[str] = mapped_column(Text, nullable=False)
    resources_json: Mapped[str] = mapped_column(Text, default="[]", nullable=False)
    public_reply_enabled: Mapped[bool] = mapped_column(
        Boolean, default=False, nullable=False
    )
    public_reply_messages_json: Mapped[str] = mapped_column(
        Text, default="[]", nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False
    )

    deliveries: Mapped[list["CommentDmDeliveryRecord"]] = relationship(
        back_populates="rule",
        cascade="all, delete-orphan",
    )


class CommentDmDeliveryRecord(Base):
    """Durable outbox & audit log for per-comment private replies."""

    __tablename__ = "comment_dm_deliveries"
    __table_args__ = (
        Index(
            "ix_comment_dm_queue",
            "status",
            "next_retry_at",
            "received_at",
        ),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    rule_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("comment_dm_rules.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    instagram_account_id: Mapped[str] = mapped_column(
        String(64), index=True, nullable=False
    )
    media_id: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    comment_id: Mapped[str] = mapped_column(
        String(128), unique=True, index=True, nullable=False
    )
    commenter_igsid: Mapped[str] = mapped_column(String(128), index=True, nullable=False)
    commenter_username: Mapped[str | None] = mapped_column(String(128), nullable=True)
    comment_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    parent_comment_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    comment_timestamp: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )
    matched_keyword: Mapped[str | None] = mapped_column(String(128), nullable=True)
    message_snapshot: Mapped[str] = mapped_column(Text, nullable=False)
    resources_snapshot_json: Mapped[str] = mapped_column(
        Text, default="[]", nullable=False
    )
    public_reply_snapshot: Mapped[str | None] = mapped_column(Text, nullable=True)
    public_reply_status: Mapped[str] = mapped_column(
        String(32), default="none", nullable=False
    )
    public_reply_id: Mapped[str | None] = mapped_column(String(256), nullable=True)
    public_reply_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(
        String(32), default="queued", index=True, nullable=False
    )
    meta_message_id: Mapped[str | None] = mapped_column(String(256), nullable=True)
    attempt_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    next_retry_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    received_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, index=True, nullable=False
    )
    processing_started_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    sent_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    rule: Mapped[CommentDmRuleRecord] = relationship(back_populates="deliveries")
