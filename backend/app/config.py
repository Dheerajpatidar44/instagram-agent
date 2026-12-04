"""Application configuration loaded from environment variables."""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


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

    # Database & Media Storage (Cloudinary)
    database_url: str = Field(
        default="sqlite+aiosqlite:///./instagram_agent.db", alias="DATABASE_URL"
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

    def get_dimensions(
        self, content_type: Literal["carousel", "story"]
    ) -> tuple[int, int]:
        if content_type == "carousel":
            return self.carousel_width, self.carousel_height
        return self.story_width, self.story_height

    def get_aspect_ratio(self, content_type: Literal["carousel", "story"]) -> str:
        return "4:5" if content_type == "carousel" else "9:16"


@lru_cache
def get_settings() -> Settings:
    """Return cached settings instance."""
    return Settings()
