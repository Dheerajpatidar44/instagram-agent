"""Pydantic schemas for API responses."""

from datetime import datetime
from typing import Any, Literal, Optional

from pydantic import BaseModel, Field

from app.schemas.news import NewsSourceSnapshot
from app.schemas.quality import QualityReview

GenerationStatus = Literal[
    "queued",
    "processing",
    "completed",
    "partially_completed",
    "failed",
]

ImageItemStatus = Literal[
    "pending",
    "generating",
    "generated",
    "composing",
    "reviewing",
    "completed",
    "failed",
]


class HealthResponse(BaseModel):
    status: str
    app: str
    dev_mock_mode: bool
    api_key_configured: bool
    cloudinary_configured: bool = False
    telegram_configured: bool = False
    instagram_configured: bool = False
    daily_news_scheduler_enabled: bool = False
    auth_mode: str = "gemini_developer_api"
    text_model: str
    image_model: str
    quality_review_model: str


class CreateGenerationResponse(BaseModel):
    generation_id: str
    status: str


class GenerationStatusResponse(BaseModel):
    generation_id: str
    status: GenerationStatus
    current_stage: str
    progress: int = Field(..., ge=0, le=100)
    content_type: str
    requested_images: int
    completed_images: int
    pending_images: int
    failed_images: int
    errors: list[str] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime


class SlideResultItem(BaseModel):
    image_id: str
    slide_number: int
    status: ImageItemStatus
    image_url: Optional[str] = None
    download_url: Optional[str] = None
    quality_status: Optional[str] = None
    quality_score: Optional[float] = None
    quality_issues: list[str] = Field(default_factory=list)
    headline: Optional[str] = None
    supporting_text: Optional[str] = None
    layout_type: Optional[str] = None
    error: Optional[str] = None


class GenerationResultsResponse(BaseModel):
    generation_id: str
    status: GenerationStatus
    current_stage: str
    content_type: str
    requested_images: int
    completed_images: int
    failed_images: int
    images: list[SlideResultItem]
    image_statuses: dict[int, str]
    quality_results: Optional[QualityReview] = None
    content_plan: Optional[dict[str, Any]] = None
    design_system: Optional[dict[str, Any]] = None
    news_source: Optional[NewsSourceSnapshot] = None
    ig_caption: Optional[str] = None
    approval_status: Optional[str] = None
    ig_publish_status: Optional[str] = None
    ig_media_id: Optional[str] = None
    errors: list[str] = Field(default_factory=list)
    download_all_url: Optional[str] = None


class RegenerateSlideResponse(BaseModel):
    generation_id: str
    slide_number: int
    status: str
    message: str


class ProjectSummaryItem(BaseModel):
    generation_id: str
    title: str
    prompt_preview: str
    content_type: str
    status: GenerationStatus
    current_stage: str
    requested_images: int
    completed_images: int
    failed_images: int
    thumbnail_url: Optional[str] = None
    approval_status: Optional[str] = None
    ig_publish_status: Optional[str] = None
    ig_media_id: Optional[str] = None
    created_at: datetime
    updated_at: datetime


class ProjectListResponse(BaseModel):
    items: list[ProjectSummaryItem]
    total: int


class DeleteGenerationResponse(BaseModel):
    generation_id: str
    deleted: bool
