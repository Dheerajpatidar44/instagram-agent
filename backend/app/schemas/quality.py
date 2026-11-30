"""Pydantic schemas for AI visual quality review and correction decisions."""

from typing import Literal

from pydantic import BaseModel, Field

SlideReviewStatus = Literal["pass", "needs_correction", "warning"]
SeverityLevel = Literal["low", "medium", "high"]
CorrectionAction = Literal[
    "none",
    "recompose_text_position",
    "recompose_text_fit",
    "update_content",
    "regenerate_image",
    "adjust_composition",
]


class SlideReview(BaseModel):
    """Quality review assessment for an individual composed slide."""

    slide_number: int = Field(..., ge=1, le=10)
    status: SlideReviewStatus
    score: float = Field(..., ge=0.0, le=10.0)
    issues: list[str] = Field(default_factory=list)
    severity: SeverityLevel = "low"
    correction_action: CorrectionAction = "none"
    correction_instructions: str = ""


class QualityReview(BaseModel):
    """Batch quality review across the generated Instagram slide set."""

    overall_status: SlideReviewStatus
    overall_score: float = Field(..., ge=0.0, le=10.0)
    summary: str
    issues: list[str] = Field(default_factory=list)
    slides: list[SlideReview] = Field(default_factory=list)
