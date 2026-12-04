"""Pydantic schemas for request validation and normalization."""

from typing import Literal, Optional

from pydantic import BaseModel, Field

from app.schemas.news import NewsSourceSnapshot

ContentType = Literal["carousel", "story"]
TriggerSource = Literal["web", "telegram", "scheduler", "api"]


class UploadedReferenceInput(BaseModel):
    """Validated reference file metadata captured during upload."""

    reference_id: str
    original_filename: str
    safe_filename: str
    file_path: str
    mime_type: str
    size_bytes: int


class NormalizedGenerationRequest(BaseModel):
    """Validated and normalized generation request passed into the workflow."""

    generation_id: str
    original_input: str = Field(..., min_length=3)
    content_type: ContentType
    requested_image_count: int = Field(..., ge=1, le=10)
    target_width: int
    target_height: int
    aspect_ratio: str
    reference_files: list[UploadedReferenceInput] = Field(default_factory=list)
    trigger_source: TriggerSource = "web"
    telegram_chat_id: Optional[str] = None
    news_item_id: Optional[str] = None
    news_meta: Optional[NewsSourceSnapshot] = None
    official_image_bytes: Optional[bytes] = Field(default=None, exclude=True)


class RegenerateSlideRequest(BaseModel):
    """Optional payload for regenerating or editing a single slide."""

    correction_instructions: Optional[str] = Field(default=None, max_length=1000)
    edit_current_image: bool = Field(default=True)
