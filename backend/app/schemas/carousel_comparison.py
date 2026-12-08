"""Pydantic schemas for the dedicated 10-slide educational comparison Carousel workflow."""

from typing import Literal

from pydantic import BaseModel, Field

CarouselFontPair = Literal[
    "modern_sans",
    "rounded_clean",
    "editorial_serif",
    "condensed_tech",
    "geometric_bold",
]

CarouselIconStyle = Literal[
    "classic_hand",
    "bold_heavy",
    "minimal_thin",
    "badge_circle",
]


class CarouselDesignSpec(BaseModel):
    """Global typography, icon styling, and footer tokens shared across all 10 Carousel slides."""

    font_pair: CarouselFontPair = "rounded_clean"
    icon_style: CarouselIconStyle = "classic_hand"
    icon_stroke_width: int = Field(default=24, ge=10, le=34)
    icon_size_px: int = Field(default=126, ge=64, le=160)
    font_size_px: int = Field(default=66, ge=34, le=84)
    wrong_color: str = "#D91414"
    right_color: str = "#149E1A"
    footer_handle: str = "@iotaacademy.in"
    footer_size_px: int = Field(default=34, ge=20, le=54)
    footer_color: str = "#111827"


class ComparisonSlideItem(BaseModel):
    """Single slide pairing a wrong misconception/habit with the pro job-ready truth."""

    slide_number: int = Field(..., ge=1, le=10)
    concept_title: str = Field(
        description="Short 2-5 word internal/preview concept label (e.g., 'The Range Trap', 'VLOOKUP vs XLOOKUP')."
    )
    wrong_text: str = Field(
        description="Short, relatable beginner mistake or common misconception for the red X half (4-9 words, simple plain English)."
    )
    right_text: str = Field(
        description="Short, practical, easy-to-understand fix for the green checkmark half (5-12 words, simple plain English)."
    )


class CarouselTopicPitch(BaseModel):
    """Stage 1 Gemini topic research pitch anchored to beginners, freshers, and job seekers."""

    domain: str = Field(
        description="Role pillar (e.g., 'Data Analytics', 'Business Analytics', 'MIS Executive', 'Data Science', 'Tech Roles & Interviews')."
    )
    target_audience_segment: str = Field(
        description="Specific segment inside beginners, freshers, or job seekers (e.g., 'Freshers preparing for analyst interviews')."
    )
    topic_title: str = Field(
        description="Sharp educational Carousel theme title with zero fluff."
    )
    target_angle: str = Field(
        description="Why this exact comparison surprises beginners and directly helps clear interviews or excel at work."
    )
    sub_concepts: list[str] = Field(
        min_length=9,
        max_length=9,
        description="Exactly 9 progressive sub-concepts forming Slides 1 through 9.",
    )


class CarouselComparisonScript(BaseModel):
    """Full 10-slide comparison script (Slides 1-9 dynamic content + Slide 10 signature CTA)."""

    domain: str
    topic_title: str
    target_audience_segment: str = "Beginners, freshers & job seekers"
    hook_summary: str = Field(
        description="One-sentence summary of Slide 1's scroll-stopping hook."
    )
    design_spec: CarouselDesignSpec = Field(default_factory=CarouselDesignSpec)
    slides: list[ComparisonSlideItem] = Field(
        min_length=10,
        max_length=10,
        description="Exactly 10 comparison slides ordered 1..10.",
    )
    instagram_caption: str = Field(
        description="Engaging, emoji-rich practical Instagram caption speaking directly to beginners, freshers, and job seekers."
    )
    hashtags: list[str] = Field(
        default_factory=list,
        description="Optional list of 4 to 7 relevant hashtags (leave empty [] on clean organic posts so not every post uses hashtags).",
    )


class CarouselScriptEditResult(BaseModel):
    """Structured update returned after interpreting a user's Telegram edit instructions."""

    updated_script: CarouselComparisonScript
    edited_slide_numbers: list[int] = Field(
        default_factory=list,
        description="Slide numbers (1..10) whose copy changed.",
    )
    apply_to_all_slides: bool = Field(
        default=False,
        description="True whenever global typography, icons, colors, footer, or multi-slide text changed across all slides.",
    )
    change_summary: str = Field(
        description="Short 1-line summary of the script/design changes made."
    )
