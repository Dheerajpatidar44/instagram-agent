"""Pydantic schemas for zero-hardcoding AI Learning Story research, visual planning, and QC."""

from pydantic import BaseModel, Field


class LearningTopicCandidate(BaseModel):
    """Single researched learning topic candidate in a Top-5 digest."""

    rank: int = Field(ge=1, le=5, description="Position 1 to 5 in the digest.")
    domain: str = Field(
        description="Learning track such as SQL, Python, Power BI, Excel & MIS, Data Science, or Interview Q&A."
    )
    topic_title: str = Field(
        description="Concise topic headline (max 12 words), e.g., 'Why SQL Indexes Speed Up Queries' or 'What is Multicollinearity?'."
    )
    hook_question: str = Field(
        description="Short curiosity hook or interview question for the Story header."
    )
    key_takeaway: str = Field(
        description="1-2 sentence accurate, beginner-friendly technical explanation."
    )
    core_facts: list[str] = Field(
        default_factory=list,
        description="2 to 3 verified technical facts, syntax snippets, or comparison points.",
    )
    suggested_visual_style: str = Field(
        description="Free-form description of the visual format best suited for this topic (no fixed template)."
    )


class LearningTopicDigestBundle(BaseModel):
    """Top-5 diverse learning topic candidates researched by Gemini."""

    items: list[LearningTopicCandidate] = Field(min_length=5, max_length=5)


class LearningVisualPlan(BaseModel):
    """Dynamic visual art direction and image prompt synthesized for a single Learning Story."""

    domain: str
    topic_title: str
    layout_concept: str = Field(
        description="Free-form visual layout concept invented by AI specifically for this topic."
    )
    exact_text_blocks: list[str] = Field(
        description="Exact short text strings to be rendered on the Story (title + body, 45-60 words total)."
    )
    image_generation_prompt: str = Field(
        description="Self-contained 9:16 editorial study-note prompt for Gemini native image generation with bottom 10-12% clean safe zone and zero logos."
    )
    negative_prompt: str = Field(
        default=(
            "black background, dark background, dark mode, charcoal background, navy background, "
            "night theme, gradients, vignettes, paper texture, off-white tint, card drop shadows, "
            "hex color codes printed as text, #FFFFFF, #F59E0B, #0284C7, #10B981, "
            "brand logos, watermarks, IOTA Academy text, blurry text, misspelled words, "
            "cut-off letters, dark cluttered background, 3D photorealistic clutter, "
            "elements or text in the bottom 10-12% margin"
        )
    )
    story_caption: str = Field(
        default="",
        description="Optional short caption or context note for internal/Telegram preview.",
    )


class LearningStoryQCResult(BaseModel):
    """Multimodal Gemini Vision quality check result for generated Learning Story artwork."""

    passed: bool = Field(
        description="True only if background is pure solid flat white, zero hex codes appear as text, spelling is accurate, and bottom logo zone is clean."
    )
    light_background_ok: bool = Field(
        default=True,
        description="True if the canvas background is uniform pure solid flat white from top to bottom, False if dark, tinted, or gradient.",
    )
    no_hex_codes_ok: bool = Field(
        default=True,
        description="True if NO hex color codes (such as #0284C7, #F59E0B, #FFFFFF) appear anywhere as visible text on the image.",
    )
    spelling_ok: bool = Field(
        description="True if all rendered words match expected spelling with no garbled characters."
    )
    bottom_safe_zone_clean: bool = Field(
        description="True if the bottom 18% of the vertical image is clean/empty enough for the brand logo overlay."
    )
    readability_score: float = Field(
        ge=0.0, le=10.0, description="Visual clarity and typography readability score (0-10)."
    )
    issues: list[str] = Field(
        default_factory=list,
        description="Specific visual, spelling, clipping, or safe-zone issues detected.",
    )
    fix_instruction: str = Field(
        default="",
        description="Concrete correction instruction if regeneration is needed.",
    )
