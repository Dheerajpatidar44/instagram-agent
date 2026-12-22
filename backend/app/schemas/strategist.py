"""Free-form Pydantic schemas for the Autonomous AI Content Creator."""

from typing import Literal, Optional

from pydantic import BaseModel, Field


IotaAudienceSegment = Literal[
    "college_students",
    "freshers",
    "job_seekers",
    "working_professionals",
    "aspiring_analysts_ai_learners",
]
CityTier = Literal["tier_1", "tier_2", "tier_1_and_2"]


class AlgorithmForecast(BaseModel):
    calibration_status: Literal["calibrated", "insufficient_history"]
    mature_posts_used: int = 0
    audience_segment: IotaAudienceSegment
    city_tier: CityTier
    reach_potential: float = Field(..., ge=0.0, le=10.0)
    save_potential: float = Field(..., ge=0.0, le=10.0)
    share_potential: float = Field(..., ge=0.0, le=10.0)
    follow_potential: float = Field(..., ge=0.0, le=10.0)
    optimization_tip: str = ""


class CreativeConceptProposal(BaseModel):
    rank: int = Field(..., ge=1, le=5)
    domain: str = Field(..., min_length=2)
    topic_title: str = Field(..., min_length=4)
    recommended_medium: Literal["single_post", "carousel"]
    suggested_slides: int = Field(..., ge=1, le=10)
    creative_angle: str = Field(..., min_length=10)
    why_it_will_perform: str = Field(..., min_length=10)
    hook_options: list[str] = Field(..., min_length=1)
    forecast: Optional[AlgorithmForecast] = None


class AutonomousIdeasOutput(BaseModel):
    ideas: list[CreativeConceptProposal] = Field(..., min_length=1, max_length=5)


class AutonomousSlidePlan(BaseModel):
    slide_number: int = Field(..., ge=1, le=10)
    purpose: str = Field(..., min_length=2)
    visual_direction: str = Field(..., min_length=10)
    on_image_copy: list[str] = Field(default_factory=list)
    image_generation_prompt: str = Field(..., min_length=20)


class AutonomousPostPlan(BaseModel):
    domain: str = Field(..., min_length=2)
    title: str = Field(..., min_length=4)
    medium: Literal["single_post", "carousel"]
    overall_aesthetic: str = Field(..., min_length=10)
    slides: list[AutonomousSlidePlan] = Field(..., min_length=1, max_length=10)
    instagram_caption: str = Field(..., min_length=10)
    hashtags: list[str] = Field(default_factory=list)
    self_critique_note: str = Field(..., min_length=10)
    forecast: Optional[AlgorithmForecast] = None


ReferenceMode = Literal["auto", "person", "template"]
ResolvedReferenceRole = Literal["person", "template", "style"]
ReferenceSlideScope = Literal["all", "cover", "inner"]


class ReferenceImageAnalysis(BaseModel):
    detected_mode: ResolvedReferenceRole
    confidence: float = Field(..., ge=0.0, le=1.0)
    subject_or_layout_blueprint: str = Field(..., min_length=10)
    how_to_use: str = Field(..., min_length=5)


class SingleReferenceItemAnalysis(BaseModel):
    image_index: int = Field(..., ge=1, le=4)
    detected_mode: ResolvedReferenceRole
    confidence: float = Field(..., ge=0.0, le=1.0)
    slide_scope: ReferenceSlideScope = "all"
    subject_or_layout_blueprint: str = Field(..., min_length=10)
    how_to_use: str = Field(..., min_length=5)


class MultiReferenceImageAnalysis(BaseModel):
    items: list[SingleReferenceItemAnalysis] = Field(..., min_length=1, max_length=4)
    combined_direction: str = Field(..., min_length=10)


class CreativePostQCResult(BaseModel):
    passed: bool
    spelling_ok: bool
    text_fidelity_ok: bool
    visual_richness_ok: bool
    reference_fidelity_ok: bool
    ui_artifacts_clean: bool = True
    no_extra_text_ok: bool = True
    qc_status: Literal["passed", "needs_review", "qc_skipped"] = "passed"
    readability_score: float = Field(..., ge=0.0, le=10.0)
    issues: list[str] = Field(default_factory=list)
    fix_instruction: str = Field(default="")


# API Request Models
class AutonomousIdeasRequest(BaseModel):
    count: int = Field(default=3, ge=3, le=5)
    focus_hint: Optional[str] = Field(default=None, max_length=240)


class AutonomousDraftRequest(BaseModel):
    topic: Optional[str] = Field(default=None, max_length=400)
    preferred_medium: Literal["auto", "single_post", "carousel"] = "auto"


class RefineAutonomousDraftRequest(BaseModel):
    instruction: str = Field(..., min_length=2, max_length=1500)


class RepurposeGenerationRequest(BaseModel):
    instruction: Optional[str] = Field(default=None, max_length=600)


class EditSlideImageRequest(BaseModel):
    instruction: Optional[str] = Field(default=None, max_length=1000)


class ExactRecreateResponse(BaseModel):
    generation_id: str
    image_uri: str
    qc_status: Literal["passed", "needs_review", "qc_skipped"] = "passed"
    qc_issues: list[str] = Field(default_factory=list)


class SlideEditResponse(BaseModel):
    generation_id: str
    slide_number: int
    image_uri: str
    qc_status: Literal["passed", "needs_review", "qc_skipped"] = "passed"
    qc_issues: list[str] = Field(default_factory=list)


class RecreatedCaptionOutput(BaseModel):
    """Concise, medium-length, strictly slide-grounded Instagram caption."""

    caption: str = Field(
        description=(
            "Medium-length (50-90 words, 3-5 short lines) Instagram caption grounded strictly "
            "in the attached carousel slides. Hook -> crisp relatable summary -> short CTA. "
            "No invented facts, no fluff, no hashtags inside this field."
        )
    )
    hashtags: list[str] = Field(
        default_factory=list,
        max_length=8,
        description="5 to 7 clean, relevant hashtags without spaces (include #).",
    )
