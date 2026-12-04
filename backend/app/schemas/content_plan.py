"""Pydantic schemas for content understanding and structured content planning."""

from typing import Literal, Optional

from pydantic import BaseModel, Field

from app.schemas.request import ContentType

ContentMode = Literal["creative", "script"]


class ContentUnderstanding(BaseModel):
    """Structured analysis of the user's input."""

    mode: ContentMode = Field(
        description="Whether the input is a short creative brief ('creative') or a detailed/slide-wise script ('script')."
    )
    topic: str = Field(description="Core topic of the Instagram post or story.")
    content_intent: str = Field(
        description="Primary communicative intent (e.g., educate, persuade, inspire, showcase product)."
    )
    target_audience: str = Field(
        description="Inferred target audience for the content."
    )
    language: str = Field(
        default="English",
        description="Language of the user input; generated text must match this language.",
    )
    tone: str = Field(
        description="Tone of voice (e.g., authoritative, minimalist luxury, playful, conversational)."
    )
    content_category: str = Field(
        description="Domain category (e.g., technology, skincare, fitness, business, food, lifestyle)."
    )
    main_message: str = Field(description="Single core takeaway the audience should remember.")
    desired_outcome: str = Field(description="What the creator wants the viewer to think or do.")
    cta: Optional[str] = Field(
        default=None,
        description="Call to action ONLY if explicitly requested or provided in the user input; otherwise null.",
    )
    has_explicit_slides: bool = Field(
        default=False,
        description="True if the user explicitly structured the input into numbered or separated slides.",
    )
    detected_slide_count: Optional[int] = Field(
        default=None,
        description="Number of explicit slides detected in the user's input, if any.",
    )


class SlidePlan(BaseModel):
    """Structured content plan for a single Instagram carousel slide or story frame."""

    slide_number: int = Field(..., ge=1, le=10)
    slide_role: str = Field(
        description="Narrative role of the slide (e.g., Hook, Problem, Key insight, Solution, CTA)."
    )
    headline: str = Field(
        description="Short, punchy, legible headline to render on the image (max ~8 words)."
    )
    supporting_text: str = Field(
        description="Concise supporting copy for the slide (max ~24 words for scannability)."
    )
    key_message: str = Field(
        description="Internal summary of the point this slide conveys."
    )
    cta: Optional[str] = Field(
        default=None,
        description=(
            "Short CTA ONLY if explicitly requested or present in the user's input; otherwise null. "
            "Never invent generic CTAs like 'Swipe up', 'Link in bio', or 'Learn more'."
        ),
    )
    content_notes: str = Field(
        default="",
        description="Important facts or wording from the user input that must be preserved.",
    )
    visual_direction: str = Field(
        default="",
        description="Brief high-level visual direction matching this slide's message.",
    )


class ContentPlan(BaseModel):
    """Complete multi-slide content plan returned by the content planner."""

    title: str
    content_type: ContentType
    language: str = "English"
    topic: str
    audience: str
    tone: str
    objective: str
    total_slides: int = Field(..., ge=1, le=10)
    content_summary: str
    brand_name: Optional[str] = Field(
        default=None,
        description="Brand handle or name if mentioned in the user input or instructions.",
    )
    instagram_caption: Optional[str] = Field(
        default=None,
        description="Engaging, strictly factual Instagram post caption (especially for Carousel posts).",
    )
    hashtags: list[str] = Field(
        default_factory=list,
        description="5 to 8 relevant topic hashtags without extra prose.",
    )
    slides: list[SlidePlan]


class ContentAnalysisAndPlan(BaseModel):
    """Combined single-call output for content understanding and slide planning."""

    understanding: ContentUnderstanding
    content_plan: ContentPlan
