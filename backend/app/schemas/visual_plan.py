"""Pydantic schemas for reference image metadata and per-slide visual plans."""

from typing import Literal

from pydantic import BaseModel, Field

from app.schemas.content_plan import ContentPlan, ContentUnderstanding
from app.schemas.design_system import DesignSystem

LayoutType = Literal[
    "hero",
    "split",
    "centered_visual",
    "editorial",
    "comparison",
    "cta",
]

TextSafeArea = Literal[
    "top",
    "bottom",
    "center",
    "left",
    "right",
    "top_and_bottom",
]

ReferenceRole = Literal[
    "product",
    "person_character",
    "brand",
    "logo",
    "style",
    "composition",
    "environment",
    "other",
]


class ReferenceMetadata(BaseModel):
    """Structured interpretation and usage plan for an uploaded reference image."""

    reference_id: str
    filename: str
    file_path: str = ""
    inferred_role: ReferenceRole
    description: str
    preservation_instructions: str
    apply_to_slides: list[int] = Field(
        default_factory=list,
        description="Slide numbers where this reference should be applied; empty if global/style only.",
    )


class SlideVisualPlan(BaseModel):
    """Production-ready visual and layout plan for a single slide."""

    slide_number: int = Field(..., ge=1, le=10)
    visual_concept: str
    subject: str
    environment: str
    composition: str
    camera_view: str
    lighting: str
    background: str
    color_palette: str
    typography_direction: str
    text_safe_area: TextSafeArea = Field(
        default="bottom",
        description="General focal balance note; do not split the image into a separate plain box.",
    )
    image_prompt: str = Field(
        description=(
            "Natural, cohesive, art-directed prompt for the AI image generator tailored strictly "
            "to the user's request. Treat the full frame as one unified visual composition—never "
            "a flat plain text block separate from the artwork. When `render_text_in_image` is true, "
            "integrate only the planned user-relevant copy seamlessly into the design; when false, "
            "generate pure visual artwork with no text."
        )
    )
    negative_prompt: str
    layout_type: LayoutType
    aspect_ratio: str
    render_text_in_image: bool = Field(
        default=False,
        description="True only when the user's brief calls for text/copy rendered inside the image.",
    )
    reference_instructions: str = ""
    use_reference_ids: list[str] = Field(
        default_factory=list,
        description="Reference IDs relevant to this specific slide.",
    )


class DesignAndVisualPlanBundle(BaseModel):
    """Single-call output containing the global design system, reference roles, and all slide visual plans."""

    design_system: DesignSystem
    references: list[ReferenceMetadata] = Field(default_factory=list)
    visual_plans: list[SlideVisualPlan]


class UnifiedPlanBundle(BaseModel):
    """Single-call unified planning output combining content, design system, references, and slide prompts."""

    understanding: ContentUnderstanding
    content_plan: ContentPlan
    design_system: DesignSystem
    references: list[ReferenceMetadata] = Field(default_factory=list)
    visual_plans: list[SlideVisualPlan]
