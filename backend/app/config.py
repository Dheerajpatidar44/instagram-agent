"""Application configuration loaded from environment variables."""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


def normalize_instagram_access_token(raw_token: str) -> str:
    """Strip whitespace, quotes, and optional 'Bearer ' prefix from an IG access token."""
    token = (raw_token or "").strip().strip('"').strip("'").strip()
    if token.lower().startswith("bearer "):
        token = token[7:].strip().strip('"').strip("'").strip()
    return token


def is_instagram_login_token(raw_token: str) -> bool:
    """Return True for Instagram API with Instagram Login tokens (IGAA.../IGQV...)."""
    token = normalize_instagram_access_token(raw_token)
    return token.startswith(("IGAA", "IGAAR", "IGQV")) or (
        token.startswith("IG") and len(token) > 15
    )


class Settings(BaseSettings):
    """Centralized configuration for the Instagram AI Image Generation Agent."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # API Credentials & Endpoint Mode (Gemini Developer API vs Vertex AI / Enterprise)
    google_api_key: str = Field(default="", alias="GOOGLE_API_KEY")
    google_genai_use_enterprise: bool | None = Field(
        default=None, alias="GOOGLE_GENAI_USE_ENTERPRISE"
    )
    google_genai_use_vertexai: bool | None = Field(
        default=None, alias="GOOGLE_GENAI_USE_VERTEXAI"
    )
    google_cloud_project: str = Field(default="", alias="GOOGLE_CLOUD_PROJECT")
    google_cloud_location: str = Field(default="", alias="GOOGLE_CLOUD_LOCATION")
    google_genai_api_version: str = Field(
        default="v1", alias="GOOGLE_GENAI_API_VERSION"
    )

    # Model Configuration
    text_model: str = Field(default="gemini-2.5-flash", alias="TEXT_MODEL")
    image_model: str = Field(default="gemini-2.5-flash-image", alias="IMAGE_MODEL")
    quality_review_model: str = Field(
        default="gemini-2.5-flash", alias="QUALITY_REVIEW_MODEL"
    )

    # Development Mode
    dev_mock_mode: bool = Field(default=False, alias="DEV_MOCK_MODE")

    # Concurrency & Retry Settings
    max_active_workflows: int = Field(default=1, ge=1, le=5, alias="MAX_ACTIVE_WORKFLOWS")
    max_concurrent_image_generations: int = Field(
        default=3, ge=1, le=6, alias="MAX_CONCURRENT_IMAGE_GENERATIONS"
    )
    max_regeneration_attempts: int = Field(
        default=1, ge=0, le=3, alias="MAX_REGENERATION_ATTEMPTS"
    )
    enable_ai_quality_review: bool = Field(
        default=False, alias="ENABLE_AI_QUALITY_REVIEW"
    )
    planner_thinking_budget: int = Field(
        default=0, ge=-1, le=24576, alias="PLANNER_THINKING_BUDGET"
    )
    max_api_retries: int = Field(default=2, ge=0, le=5, alias="MAX_API_RETRIES")

    # Upload & Content Validation Limits
    max_reference_images: int = Field(default=5, ge=0, le=10, alias="MAX_REFERENCE_IMAGES")
    max_upload_size_mb: int = Field(default=10, ge=1, le=50, alias="MAX_UPLOAD_SIZE_MB")
    max_content_length: int = Field(default=12000)

    # Output Dimensions
    carousel_width: int = Field(default=1080, ge=256, alias="CAROUSEL_WIDTH")
    carousel_height: int = Field(default=1350, ge=256, alias="CAROUSEL_HEIGHT")
    story_width: int = Field(default=1080, ge=256, alias="STORY_WIDTH")
    story_height: int = Field(default=1920, ge=256, alias="STORY_HEIGHT")

    # Instagram Story Brand Logo Overlay (Story Only)
    story_brand_logo_enabled: bool = Field(
        default=True, alias="STORY_BRAND_LOGO_ENABLED"
    )
    story_brand_logo_path: str = Field(
        default="app/assets/brands/iota_academy_logo.png",
        alias="STORY_BRAND_LOGO_PATH",
    )
    story_brand_logo_width_ratio: float = Field(
        default=0.50, ge=0.15, le=0.90, alias="STORY_BRAND_LOGO_WIDTH_RATIO"
    )
    story_brand_logo_bottom_margin_px: int = Field(
        default=130, ge=20, le=500, alias="STORY_BRAND_LOGO_BOTTOM_MARGIN_PX"
    )

    # Database (Neon PostgreSQL) & Media Storage (Cloudinary)
    database_url: str = Field(
        default="", alias="DATABASE_URL"
    )
    storage_dir: str = Field(default="./storage", alias="STORAGE_DIR")
    cloudinary_url: str = Field(default="", alias="CLOUDINARY_URL")
    cloudinary_cloud_name: str = Field(default="", alias="CLOUDINARY_CLOUD_NAME")
    cloudinary_api_key: str = Field(default="", alias="CLOUDINARY_API_KEY")
    cloudinary_api_secret: str = Field(default="", alias="CLOUDINARY_API_SECRET")
    cloudinary_folder: str = Field(
        default="instagram_agent", alias="CLOUDINARY_FOLDER"
    )
 
    # Server & Security
    frontend_origin: str = Field(
        default="http://localhost:3000", alias="FRONTEND_ORIGIN"
    )
    host: str = Field(default="0.0.0.0", alias="HOST")
    port: int = Field(default=8000, alias="PORT")

    # Verified Daily News Research Settings
    news_freshness_hours: int = Field(
        default=48, ge=1, le=168, alias="NEWS_FRESHNESS_HOURS"
    )
    news_dedup_days: int = Field(default=7, ge=1, le=60, alias="NEWS_DEDUP_DAYS")
    news_shown_cooldown_hours: int = Field(
        default=36, ge=0, le=168, alias="NEWS_SHOWN_COOLDOWN_HOURS"
    )
    news_max_per_domain_in_digest: int = Field(
        default=2, ge=1, le=5, alias="NEWS_MAX_PER_DOMAIN_IN_DIGEST"
    )
    prefer_official_article_image: bool = Field(
        default=True, alias="PREFER_OFFICIAL_ARTICLE_IMAGE"
    )
    default_story_template: str = Field(
        default="dark_hero_fade", alias="DEFAULT_STORY_TEMPLATE"
    )
    story_renderer_engine: str = Field(
        default="auto", alias="STORY_RENDERER_ENGINE"
    )
    story_renderer_dpi_scale: int = Field(
        default=2, ge=1, le=3, alias="STORY_RENDERER_DPI_SCALE"
    )
    telegram_send_hd_document: bool = Field(
        default=True, alias="TELEGRAM_SEND_HD_DOCUMENT"
    )
    news_fetch_timeout_seconds: float = Field(
        default=12.0, ge=2.0, le=60.0, alias="NEWS_FETCH_TIMEOUT_SECONDS"
    )
    news_digest_count: int = Field(default=5, ge=1, le=10, alias="NEWS_DIGEST_COUNT")
    default_carousel_slide_count: int = Field(
        default=10, ge=2, le=10, alias="DEFAULT_CAROUSEL_SLIDE_COUNT"
    )
    carousel_wrong_person_path: str = Field(
        default="app/assets/carousel/wrong_pose.png",
        alias="CAROUSEL_WRONG_PERSON_PATH",
    )
    carousel_right_person_path: str = Field(
        default="app/assets/carousel/right_pose.png",
        alias="CAROUSEL_RIGHT_PERSON_PATH",
    )
    carousel_cta_wrong_text: str = Field(
        default="If you're not following us, you're probably never going to see us again.",
        alias="CAROUSEL_CTA_WRONG_TEXT",
    )
    carousel_cta_right_text: str = Field(
        default="If you are, then Congratulations! You're growing every day...",
        alias="CAROUSEL_CTA_RIGHT_TEXT",
    )
    carousel_brand_handle: str = Field(
        default="@iotaacademy.in",
        alias="CAROUSEL_BRAND_HANDLE",
    )

    # Daily News Scheduler Settings (IST)
    daily_news_scheduler_enabled: bool = Field(
        default=False, alias="DAILY_NEWS_SCHEDULER_ENABLED"
    )
    daily_news_time_ist: str = Field(
        default="09:00", alias="DAILY_NEWS_TIME_IST"
    )

    # Learning Story Pipeline & Scheduler Settings (IST)
    learning_story_scheduler_enabled: bool = Field(
        default=False, alias="LEARNING_STORY_SCHEDULER_ENABLED"
    )
    learning_story_time_ist: str = Field(
        default="17:00", alias="LEARNING_STORY_TIME_IST"
    )
    learning_story_image_model: str = Field(
        default="", alias="LEARNING_STORY_IMAGE_MODEL"
    )
    learning_story_qc_enabled: bool = Field(
        default=True, alias="LEARNING_STORY_QC_ENABLED"
    )
    learning_story_max_retries: int = Field(
        default=1, ge=0, le=3, alias="LEARNING_STORY_MAX_RETRIES"
    )

    # Telegram Interactive Bot Settings
    telegram_enabled: bool = Field(default=False, alias="TELEGRAM_ENABLED")
    telegram_bot_token: str = Field(default="", alias="TELEGRAM_BOT_TOKEN")
    telegram_allowed_chat_id: str = Field(
        default="", alias="TELEGRAM_ALLOWED_CHAT_ID"
    )
    telegram_poll_timeout_seconds: int = Field(
        default=25, ge=5, le=50, alias="TELEGRAM_POLL_TIMEOUT_SECONDS"
    )
    telegram_api_retries: int = Field(
        default=3, ge=0, le=5, alias="TELEGRAM_API_RETRIES"
    )
    telegram_proxy_url: str = Field(
        default="", alias="TELEGRAM_PROXY_URL"
    )

    # Meta / Instagram Graph API Publishing Settings
    instagram_enabled: bool = Field(default=False, alias="INSTAGRAM_ENABLED")
    instagram_ig_user_id: str = Field(default="", alias="INSTAGRAM_IG_USER_ID")
    instagram_access_token: str = Field(default="", alias="INSTAGRAM_ACCESS_TOKEN")
    instagram_graph_api_version: str = Field(
        default="v22.0", alias="INSTAGRAM_GRAPH_API_VERSION"
    )
    instagram_container_poll_timeout_seconds: int = Field(
        default=60, ge=10, le=300, alias="INSTAGRAM_CONTAINER_POLL_TIMEOUT_SECONDS"
    )
    instagram_insights_enabled: bool = Field(
        default=True, alias="INSTAGRAM_INSIGHTS_ENABLED"
    )
    instagram_insights_sync_ttl_hours: int = Field(
        default=6, ge=1, le=72, alias="INSTAGRAM_INSIGHTS_SYNC_TTL_HOURS"
    )
    instagram_insights_min_post_age_hours: int = Field(
        default=48, ge=0, le=168, alias="INSTAGRAM_INSIGHTS_MIN_POST_AGE_HOURS"
    )

    # Instagram Auto DM & Reminder Automation Settings
    instagram_webhook_verify_token: str = Field(
        default="", alias="INSTAGRAM_WEBHOOK_VERIFY_TOKEN"
    )
    instagram_app_secret: str = Field(
        default="", alias="INSTAGRAM_APP_SECRET"
    )
    dm_automation_worker_enabled: bool = Field(
        default=True, alias="DM_AUTOMATION_WORKER_ENABLED"
    )
    dm_reminder_poll_interval_seconds: int = Field(
        default=30, ge=5, le=300, alias="DM_REMINDER_POLL_INTERVAL_SECONDS"
    )
    comment_dm_worker_enabled: bool = Field(
        default=True, alias="COMMENT_DM_WORKER_ENABLED"
    )
    comment_dm_poll_interval_seconds: int = Field(
        default=10, ge=3, le=300, alias="COMMENT_DM_POLL_INTERVAL_SECONDS"
    )

    # Meta Marketing API (Ads Analyzer — separate from Instagram Login IGAA token)
    meta_ads_enabled: bool = Field(default=False, alias="META_ADS_ENABLED")
    meta_ads_access_token: str = Field(default="", alias="META_ADS_ACCESS_TOKEN")
    meta_ads_ad_account_ids: str = Field(default="", alias="META_ADS_AD_ACCOUNT_IDS")
    meta_ads_api_version: str = Field(default="v22.0", alias="META_ADS_API_VERSION")
    meta_ads_sync_interval_minutes: int = Field(
        default=60, ge=10, le=1440, alias="META_ADS_SYNC_INTERVAL_MINUTES"
    )
    meta_ads_backfill_days: int = Field(
        default=90, ge=7, le=365, alias="META_ADS_BACKFILL_DAYS"
    )
    meta_ads_target_cpl: float = Field(default=0.0, ge=0.0, alias="META_ADS_TARGET_CPL")
    meta_ads_min_sample_spend: float = Field(
        default=500.0, ge=0.0, alias="META_ADS_MIN_SAMPLE_SPEND"
    )
    meta_ads_automation_level: int = Field(
        default=1, ge=1, le=3, alias="META_ADS_AUTOMATION_LEVEL"
    )

    # Admin Dashboard Login-Only Auth Settings (optional; Telegram bot unaffected)
    admin_username: str = Field(default="", alias="ADMIN_USERNAME")
    admin_password: str = Field(default="", alias="ADMIN_PASSWORD")
    admin_session_secret: str = Field(default="", alias="ADMIN_SESSION_SECRET")
    admin_session_ttl_hours: int = Field(
        default=24, ge=1, le=720, alias="ADMIN_SESSION_TTL_HOURS"
    )

    @property
    def resolved_learning_story_image_model(self) -> str:
        """Return dedicated learning story image model if set, otherwise fallback to image_model."""
        return (self.learning_story_image_model or "").strip() or self.image_model

    @property
    def storage_path(self) -> Path:
        return Path(self.storage_dir).resolve()

    @property
    def max_upload_size_bytes(self) -> int:
        return self.max_upload_size_mb * 1024 * 1024

    @property
    def has_valid_api_key(self) -> bool:
        key = (self.google_api_key or "").strip()
        return bool(key) and key != "YOUR_API_KEY"

    @property
    def has_cloudinary_config(self) -> bool:
        """True if Cloudinary credentials are configured via CLOUDINARY_URL or explicit keys."""
        if (self.cloudinary_url or "").strip().startswith("cloudinary://"):
            return True
        name = (self.cloudinary_cloud_name or "").strip()
        key = (self.cloudinary_api_key or "").strip()
        secret = (self.cloudinary_api_secret or "").strip()
        return (
            bool(name)
            and bool(key)
            and bool(secret)
            and name != "YOUR_CLOUD_NAME"
            and key != "YOUR_CLOUDINARY_API_KEY"
            and secret != "YOUR_CLOUDINARY_API_SECRET"
        )

    @property
    def use_vertex_ai(self) -> bool:
        """Resolve whether Google Gen AI SDK should target Vertex AI / Enterprise endpoints."""
        if self.google_genai_use_enterprise is not None:
            return self.google_genai_use_enterprise
        if self.google_genai_use_vertexai is not None:
            return self.google_genai_use_vertexai
        return False

    @property
    def auth_mode(self) -> str:
        """Human-readable active authentication and endpoint mode."""
        if self.use_vertex_ai:
            return "vertex_ai_express" if self.has_valid_api_key else "vertex_ai_adc"
        return "gemini_developer_api"

    @property
    def has_auth_configured(self) -> bool:
        """True if an API key is configured, or Vertex AI project is set for ADC."""
        return self.has_valid_api_key or (
            self.use_vertex_ai and bool(self.google_cloud_project.strip())
        )

    @property
    def has_telegram_config(self) -> bool:
        token = (self.telegram_bot_token or "").strip()
        chat_id = (self.telegram_allowed_chat_id or "").strip()
        return (
            bool(token)
            and bool(chat_id)
            and token != "YOUR_TELEGRAM_BOT_TOKEN"
            and chat_id != "YOUR_TELEGRAM_CHAT_ID"
        )

    @property
    def allowed_telegram_chat_ids(self) -> set[str]:
        return {
            part.strip()
            for part in (self.telegram_allowed_chat_id or "").split(",")
            if part.strip()
        }

    @property
    def primary_telegram_chat_id(self) -> str:
        ids = [
            part.strip()
            for part in (self.telegram_allowed_chat_id or "").split(",")
            if part.strip()
        ]
        return ids[0] if ids else ""

    @property
    def parsed_meta_ad_account_ids(self) -> list[str]:
        """Normalize comma-separated Meta Ad Account IDs to 'act_<id>' format."""
        result: list[str] = []
        for raw in (self.meta_ads_ad_account_ids or "").split(","):
            cleaned = raw.strip()
            if not cleaned:
                continue
            if cleaned.startswith("act_"):
                result.append(cleaned)
            elif cleaned.isdigit():
                result.append(f"act_{cleaned}")
            else:
                result.append(f"act_{cleaned}")
        return result

    @property
    def has_meta_ads_config(self) -> bool:
        """True when a non-IGAA Meta Marketing API token and >=1 Ad Account ID are set."""
        token = normalize_instagram_access_token(self.meta_ads_access_token)
        if not token or token == "YOUR_META_ADS_ACCESS_TOKEN":
            return False
        if is_instagram_login_token(token):
            return False
        return bool(self.parsed_meta_ad_account_ids)

    @property
    def has_instagram_config(self) -> bool:
        uid = (self.instagram_ig_user_id or "").strip()
        token = normalize_instagram_access_token(self.instagram_access_token)
        if not token or token == "YOUR_IG_ACCESS_TOKEN":
            return False
        if is_instagram_login_token(token):
            return True
        return bool(uid) and uid != "YOUR_IG_USER_ID"

    def get_dimensions(
        self, content_type: Literal["carousel", "story"]
    ) -> tuple[int, int]:
        if content_type == "carousel":
            return self.carousel_width, self.carousel_height
        return self.story_width, self.story_height

    def get_aspect_ratio(self, content_type: Literal["carousel", "story"]) -> str:
        return "4:5" if content_type == "carousel" else "9:16"

    def resolve_asset_path(self, raw_path: str) -> Path | None:
        """Resolve a configured relative or absolute asset file across working directories."""
        raw = (raw_path or "").strip()
        if not raw:
            return None
        candidate = Path(raw)
        if candidate.is_file():
            return candidate
        backend_root = Path(__file__).resolve().parent.parent
        anchored = (backend_root / candidate).resolve()
        if anchored.is_file():
            return anchored
        return None

    def resolve_story_brand_logo_path(self) -> Path | None:
        """Resolve the Story brand logo PNG path across repository working directories."""
        return self.resolve_asset_path(self.story_brand_logo_path)

    def resolve_carousel_wrong_person_path(self) -> Path | None:
        """Resolve the top-left stressed/wrong presenter image path."""
        return self.resolve_asset_path(self.carousel_wrong_person_path)

    def resolve_carousel_right_person_path(self) -> Path | None:
        """Resolve the bottom-left smiling/right presenter image path."""
        return self.resolve_asset_path(self.carousel_right_person_path)


    # Event-Driven Worker Idle Fallback (seconds; default 2h lets Neon Free Tier scale to zero)
    worker_idle_fallback_seconds: int = Field(
        default=7200, ge=60, le=86400, alias="WORKER_IDLE_FALLBACK_SECONDS"
    )
    worker_error_backoff_seconds: int = Field(
        default=300, ge=30, le=3600, alias="WORKER_ERROR_BACKOFF_SECONDS"
    )

    # Log-only AI Cost Calculation Rates (editable via .env)
    cost_usd_to_inr: float = Field(default=85.0, gt=0, alias="COST_USD_TO_INR")
    cost_text_input_per_1m_usd: float = Field(
        default=0.30, ge=0, alias="COST_TEXT_INPUT_PER_1M_USD"
    )
    cost_text_output_per_1m_usd: float = Field(
        default=2.50, ge=0, alias="COST_TEXT_OUTPUT_PER_1M_USD"
    )
    cost_image_input_per_1m_usd: float = Field(
        default=0.30, ge=0, alias="COST_IMAGE_INPUT_PER_1M_USD"
    )
    cost_image_output_per_1m_usd: float = Field(
        default=30.0, ge=0, alias="COST_IMAGE_OUTPUT_PER_1M_USD"
    )
    cost_image_fallback_per_image_usd: float = Field(
        default=0.039, ge=0, alias="COST_IMAGE_FALLBACK_PER_IMAGE_USD"
    )


@lru_cache
def get_settings() -> Settings:
    """Return cached settings instance."""
    return Settings()
