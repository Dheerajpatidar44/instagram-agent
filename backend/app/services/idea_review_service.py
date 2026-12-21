"""Service for reviewing post/story/carousel ideas against past Instagram performance and topic history."""

from collections import OrderedDict
from dataclasses import dataclass

from app.config import Settings, get_settings
from app.database.repository import GenerationRepository
from app.database.session import get_session_factory
from app.prompts.idea_review import build_idea_review_prompt
from app.schemas.idea_review import IdeaReviewResult
from app.services.gemini_service import GeminiService
from app.services.instagram_insights_service import (
    CarouselPerformanceSummary,
    InstagramInsightsService,
)
from app.utils.errors import ValidationAppError
from app.utils.file_utils import generate_prefixed_id
from app.utils.logging import get_logger

logger = get_logger(__name__)

_MAX_REVIEW_CACHE = 100


@dataclass(slots=True)
class CachedIdeaReview:
    review_id: str
    original_idea: str
    result: IdeaReviewResult


class IdeaReviewService:
    """Evaluates post ideas using real IG insights, DB topic history, and Gemini structured analysis."""

    def __init__(
        self,
        *,
        settings: Settings | None = None,
        gemini: GeminiService | None = None,
        insights_service: InstagramInsightsService | None = None,
    ) -> None:
        self.settings = settings or get_settings()
        self.gemini = gemini or GeminiService(self.settings)
        self.insights_service = insights_service or InstagramInsightsService(self.settings)
        self._cache: OrderedDict[str, CachedIdeaReview] = OrderedDict()

    def configure(self, settings: Settings) -> None:
        self.settings = settings
        self.gemini.settings = settings
        self.insights_service.settings = settings

    def get_cached_review(self, review_id: str) -> CachedIdeaReview | None:
        return self._cache.get(review_id)

    def _store_cached_review(
        self, review_id: str, original_idea: str, result: IdeaReviewResult
    ) -> None:
        self._cache[review_id] = CachedIdeaReview(
            review_id=review_id,
            original_idea=original_idea,
            result=result,
        )
        while len(self._cache) > _MAX_REVIEW_CACHE:
            self._cache.popitem(last=False)

    @staticmethod
    def format_performance_context(summary: CarouselPerformanceSummary | None) -> str:
        if summary is None or summary.total_tracked == 0:
            return "No published Instagram post metrics tracked yet."

        lines = [
            f"Tracked Posts: {summary.total_tracked} | Mature Scored (48h+): {summary.mature_scored_count} | Insights Mode: {summary.insights_mode}",
        ]
        if summary.domain_rankings:
            lines.append("Domain Rankings (avg engagement score):")
            for dom, avg_score, cnt in summary.domain_rankings:
                lines.append(f"  - {dom}: {avg_score} ({cnt} posts)")

        if summary.top_winners:
            lines.append("Top Performing Posts:")
            for item in summary.top_winners[:5]:
                lines.append(
                    f"  - [{item.domain}] '{item.topic_title}' | Reach={item.reach}, Saved={item.saved} ({item.save_rate_pct}%), Shares={item.shares}, Comments={item.comments}, Score={item.engagement_score}"
                )

        if summary.weak_performers:
            lines.append("Lower Performing Posts:")
            for item in summary.weak_performers[:3]:
                lines.append(
                    f"  - [{item.domain}] '{item.topic_title}' | Reach={item.reach}, Saved={item.saved}, Shares={item.shares}, Score={item.engagement_score}"
                )
        return "\n".join(lines)

    async def review_idea(self, idea: str) -> tuple[str, IdeaReviewResult]:
        """Review a user's post/story/carousel idea and return (review_id, IdeaReviewResult)."""
        clean_idea = " ".join((idea or "").strip().split())
        if not clean_idea:
            raise ValidationAppError(
                "Idea text cannot be empty.",
                user_message="Please provide a post, story, or carousel idea to review.",
            )

        summary: CarouselPerformanceSummary | None = None
        try:
            summary = await self.insights_service.get_performance_summary(force_sync=False)
        except Exception as exc:
            logger.warning("Could not load IG insights for /review: %s", exc)

        factory = get_session_factory()
        async with factory() as session:
            repo = GenerationRepository(session)
            learning_recent = await repo.get_recent_learning_topics(limit=30)
            carousel_recent = await repo.get_recent_carousel_topics(limit=25)

        learning_titles = [
            f"[{t.get('domain') or 'Learning'}] {t['topic_title']}"
            for t in learning_recent
            if t.get("topic_title")
        ]
        carousel_titles = [
            f"[{t.get('domain') or 'Carousel'}] {t['topic_title']}"
            for t in carousel_recent
            if t.get("topic_title")
        ]

        review_id = generate_prefixed_id("rev")

        if self.settings.dev_mock_mode:
            is_deep = len(clean_idea.split()) >= 7 or any(
                w in clean_idea.lower() for w in ("mistakes", "roadmap", "guide", "steps", "carousel")
            )
            fmt = "Carousel (10 Slides)" if is_deep else "Learning Story (9:16)"
            result = IdeaReviewResult(
                verdict="Strong Bet",
                predicted_score=8.2,
                recommended_format=fmt,
                format_reason=(
                    "Multi-point career/comparison ideas drive higher Saves as a 10-slide Carousel."
                    if fmt.startswith("Carousel")
                    else "Crisp single concepts perform best as a fast, readable 9:16 Learning Story."
                ),
                data_backed_reasoning=(
                    f"Evaluated against {summary.total_tracked} tracked posts."
                    if summary and summary.total_tracked > 0
                    else "No historical IG insights available yet; scored on clarity and Save/Share potential."
                ),
                upgraded_hooks=[
                    f"{clean_idea[:60]} — Explained Simply",
                    f"Stop Making This Mistake: {clean_idea[:50]}",
                ],
                refined_topic_prompt=clean_idea,
                improvements=[
                    "Keep language simple and beginner-friendly for freshers.",
                    "Include a concrete real-world takeaway so learners save it.",
                ],
                duplicate_warning="",
            )
            self._store_cached_review(review_id, clean_idea, result)
            return review_id, result

        perf_context = self.format_performance_context(summary)
        prompt = build_idea_review_prompt(
            idea=clean_idea,
            performance_context=perf_context,
            recent_learning_topics=learning_titles,
            recent_carousel_topics=carousel_titles,
        )
        result = await self.gemini.generate_structured(
            prompt=prompt,
            response_schema=IdeaReviewResult,
            model=self.settings.text_model,
            temperature=0.35,
        )
        self._store_cached_review(review_id, clean_idea, result)
        return review_id, result
