"""Pydantic schemas for content understanding and structured content planning."""

from typing import Literal, Optional

from pydantic import BaseModel, Field

from app.schemas.request import ContentType

ContentMode = Literal["creative", "script"]

StoryEditorialTemplate = Literal[
    "dark_hero_fade",
    "light_editorial_split",
    "dark_centered_visual",
]

StoryLayoutArchetype = Literal[
    "top_fade_editorial",
    "split_editorial",
    "inset_framed_card",
    "centered_showcase",
    "full_bleed_overlay",
]

StoryFontPair = Literal[
    "modern_sans",
    "condensed_tech",
    "editorial_serif",
    "punchy_geometric",
]


class StoryEditorialSpec(BaseModel):
    """Dynamic AI-chosen editorial design tokens, copy, and top-visual brief for Stories."""

    template_style: Optional[StoryEditorialTemplate] = None
    layout_archetype: StoryLayoutArchetype = "top_fade_editorial"
    font_pair: StoryFontPair = "modern_sans"
    bg_color: str = Field(default="#050E26", description="Hex background color (e.g. #050E26, #F7F3EE, #111827, #06282E).")
    text_color: str = Field(default="#FFFFFF", description="Hex headline text color with strong contrast against bg_color.")
    body_color: str = Field(default="#FFFFFF", description="Hex body copy text color (#FFFFFF on dark backgrounds, dark ink on light).")
    accent_color: str = Field(default="#00E5FF", description="Hex accent color for highlighted words and badges.")
    hero_height_pct: int = Field(default=46, ge=28, le=68, description="Top visual height percentage (28-68%).")
    headline_size_px: int = Field(default=88, ge=54, le=124, description="Headline font size in px on 1080w canvas.")
    body_size_px: int = Field(default=44, ge=30, le=62, description="Body font size in px on 1080w canvas.")
    content_gap_px: int = Field(default=26, ge=8, le=72, description="Vertical gap between headline, pill, and body in px.")
    logo_gap_px: int = Field(default=48, ge=16, le=160, description="Vertical gap between body text divider and logo.")
    logo_bottom_margin_px: int = Field(default=105, ge=40, le=240, description="Bottom safe-zone margin below logo.")
    text_align: Literal["left", "center"] = "left"

    headline: str = Field(
        description="Punchy 4-9 word editorial headline with zero source tags."
    )
    headline_highlights: list[str] = Field(
        default_factory=list,
        description="1 to 3 exact substrings inside `headline` to emphasize in `accent_color`.",
    )
    callout_pill: Optional[str] = Field(
        default=None,
        description=(
            "Optional 2-5 word metric/partner ribbon ONLY if grounded in verified facts "
            "(e.g., '$480M Venture with Accenture'); otherwise null."
        ),
    )
    body_paragraphs: list[str] = Field(
        default_factory=list,
        description="1 or 2 crisp paragraphs totaling <= 60 words strictly grounded in verified facts.",
    )
    body_highlights: list[str] = Field(
        default_factory=list,
        description="1 to 3 exact metric/entity phrases inside `body_paragraphs` to highlight.",
    )
    top_visual_prompt: str = Field(
        description=(
            "Text-free, subject-specific editorial visual prompt depicting the real news topic "
            "(product, hardware, people, workplace, or clean studio visual) when an official "
            "article photo is not used; zero baked-in text, logos, or generic geometric shapes."
        )
    )


class FreshStoryVisualPrompt(BaseModel):
    """Gemini-crafted fresh news-grounded visual brief for New AI Visual refreshes."""

    visual_prompt: str = Field(
        description=(
            "Rich, subject-specific, text-free editorial image prompt directly illustrating the "
            "verified news article without repeating previous generic imagery."
        )
    )
    negative_prompt: str = Field(
        default="text, watermark, logo, split box, low resolution, wireframe cube, neon diagonal lines, cement, construction site",
        description="Comma-separated elements to avoid in image generation.",
    )
    scene_angle: str = Field(
        description="Short 3-6 word summary of the fresh visual concept chosen."
    )


class StoryEditDecision(BaseModel):
    """Structured routing & design update plan produced from a user's Telegram Edit Image prompt."""

    edit_visual: bool = Field(
        default=False,
        description="True ONLY if the user requested changing or regenerating the visual/photo artwork.",
    )
    edit_layout_or_text: bool = Field(
        default=True,
        description="True if spacing, font sizes, font family, colors, layout archetype, headline, or body copy changed.",
    )
    visual_correction_prompt: str = Field(
        default="",
        description="Targeted visual edit instruction when `edit_visual` is true.",
    )
    regenerate_fresh_visual: bool = Field(
        default=False,
        description="True if the user asked for a completely new photo/scene rather than editing the existing one.",
    )
    updated_spec: StoryEditorialSpec
    change_summary: str = Field(
        description="Concise 1-line summary of the updates applied."
    )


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
    story_editorial: Optional[StoryEditorialSpec] = Field(
        default=None,
        description="Editorial Story spec rendered deterministically when present.",
    )
    slides: list[SlidePlan]


class ContentAnalysisAndPlan(BaseModel):
    """Combined single-call output for content understanding and slide planning."""

    understanding: ContentUnderstanding
    content_plan: ContentPlan
