"""Pydantic schemas for reference image metadata and per-slide visual plans."""

from typing import Literal, Optional

from pydantic import BaseModel, Field

from app.schemas.content_plan import (
    ContentMode,
    ContentPlan,
    ContentUnderstanding,
    StoryEditDecision,
    StoryEditorialSpec,
    StoryEditorialTemplate,
    StoryFontPair,
    StoryLayoutArchetype,
)
from app.schemas.design_system import DesignSystem
from app.schemas.request import ContentType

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


class LeanSlideOutput(BaseModel):
    """Compact per-slide planning schema minimizing LLM output tokens and latency."""

    slide_number: int = Field(..., ge=1, le=10)
    headline: str = Field(description="Short title/caption for UI metadata or slide headline.")
    supporting_text: str = Field(default="", description="Concise supporting copy if applicable.")
    cta: Optional[str] = Field(
        default=None,
        description="Only if explicitly requested by the user; otherwise null.",
    )
    render_text_in_image: bool = Field(
        default=False,
        description="True when the user's brief calls for typography on the image; false for pure visuals.",
    )
    image_prompt: str = Field(
        description=(
            "Rich, self-contained prompt for the image model. Treat the full frame as one unified "
            "composition, integrating any requested copy naturally when render_text_in_image=true."
        )
    )
    negative_prompt: str = Field(default="blurry, distorted, watermark")
    use_reference_ids: list[str] = Field(default_factory=list)


class LeanUnifiedPlanBundle(BaseModel):
    """Ultra-lean single-call planning output converted to UnifiedPlanBundle downstream."""

    mode: ContentMode
    title: str
    language: str = "English"
    tone: str
    design_theme: str
    design_description: str
    primary_color: str = "#18181B"
    accent_color: str = "#F59E0B"
    background_color: str = "#09090B"
    text_color: str = "#FAFAFA"
    visual_art_style: str
    lighting_style: str
    instagram_caption: Optional[str] = Field(
        default=None,
        description="Concise, engaging Instagram caption matching the planned content.",
    )
    hashtags: list[str] = Field(
        default_factory=list,
        description="5 to 8 concise hashtags relevant to the topic.",
    )
    story_editorial: Optional[StoryEditorialSpec] = Field(
        default=None,
        description="Populate ONLY when planning an Instagram Story news editorial card.",
    )
    references: list[ReferenceMetadata] = Field(default_factory=list)
    slides: list[LeanSlideOutput]
