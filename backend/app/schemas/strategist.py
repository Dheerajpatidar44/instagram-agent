"""Free-form Pydantic schemas for the Autonomous AI Content Creator."""

from typing import Literal, Optional

from pydantic import BaseModel, Field


class CreativeConceptProposal(BaseModel):
    rank: int = Field(..., ge=1, le=5)
    domain: str = Field(..., min_length=2)
    topic_title: str = Field(..., min_length=4)
    recommended_medium: Literal["single_post", "carousel"]
    suggested_slides: int = Field(..., ge=1, le=10)
    creative_angle: str = Field(..., min_length=10)
    why_it_will_perform: str = Field(..., min_length=10)
    hook_options: list[str] = Field(..., min_length=1)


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


ReferenceMode = Literal["auto", "person", "template"]
ResolvedReferenceRole = Literal["person", "template", "style"]


class ReferenceImageAnalysis(BaseModel):
    detected_mode: ResolvedReferenceRole
    confidence: float = Field(..., ge=0.0, le=1.0)
    subject_or_layout_blueprint: str = Field(..., min_length=10)
    how_to_use: str = Field(..., min_length=5)


class CreativePostQCResult(BaseModel):
    passed: bool
    spelling_ok: bool
    text_fidelity_ok: bool
    visual_richness_ok: bool
    reference_fidelity_ok: bool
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
