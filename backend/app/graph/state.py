"""Typed LangGraph GenerationState definition."""

from typing import Any, Literal, TypedDict

from app.schemas.content_plan import ContentPlan, ContentUnderstanding
from app.schemas.design_system import DesignSystem
from app.schemas.news import NewsSourceSnapshot
from app.schemas.quality import QualityReview
from app.schemas.request import ContentType, UploadedReferenceInput
from app.schemas.visual_plan import ReferenceMetadata, SlideVisualPlan


class GenerationState(TypedDict, total=False):
    """Shared typed state passed across LangGraph workflow nodes."""

    generation_id: str
    original_input: str
    content_type: ContentType
    requested_image_count: int
    target_width: int
    target_height: int
    aspect_ratio: str
    language: str

    reference_images: list[UploadedReferenceInput]
    reference_metadata: list[ReferenceMetadata]
    reference_bytes_map: dict[str, bytes]
    news_item_id: str | None
    news_meta: NewsSourceSnapshot | None
    official_image_bytes: bytes | None
    trigger_source: str
    telegram_chat_id: str | None

    content_understanding: ContentUnderstanding | None
    content_plan: ContentPlan | None
    design_system: DesignSystem | None
    visual_plans: list[SlideVisualPlan]

    image_generation_status: dict[int, str]
    generated_images: dict[int, bytes | str]
    composition_results: dict[int, dict[str, Any]]
    validation_results: dict[int, dict[str, Any]]
    quality_results: QualityReview | None

    correction_attempts: int
    final_images: dict[int, str]
    final_image_bytes: dict[int, bytes]
    errors: list[str]
    fatal_error: str | None
    progress: int
    status: Literal[
        "queued",
        "processing",
        "completed",
        "partially_completed",
        "failed",
    ]
    current_stage: str
