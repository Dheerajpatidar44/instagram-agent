"""Pydantic schemas for data-grounded Instagram post Idea Reviewer (/review)."""

from typing import Literal

from pydantic import BaseModel, Field


class IdeaReviewResult(BaseModel):
    """Structured review of a user's post/story/carousel idea grounded in past IG performance."""

    verdict: Literal["Strong Bet", "Needs Tweaking", "High Risk / Already Covered"]
    predicted_score: float = Field(ge=1.0, le=10.0)
    recommended_format: Literal["Learning Story (9:16)", "Carousel (10 Slides)"]
    format_reason: str = Field(
        description="Why this idea fits Learning Story vs 10-Slide Carousel best."
    )
    data_backed_reasoning: str = Field(
        description="Honest evaluation citing actual past winners, weak posts, or domain scores when available."
    )
    upgraded_hooks: list[str] = Field(
        min_length=2,
        max_length=3,
        description="2 to 3 stronger, scroll-stopping hooks/titles tailored to the audience.",
    )
    refined_topic_prompt: str = Field(
        description="Concise, refined topic string ready to pass directly to LearningStoryService or CarouselResearchService."
    )
    improvements: list[str] = Field(
        min_length=1,
        max_length=3,
        description="Concrete angle or clarity improvements to maximize Saves and Shares.",
    )
    duplicate_warning: str = Field(
        default="",
        description="Clear warning if a very similar topic was recently published/covered; empty if fresh.",
    )
