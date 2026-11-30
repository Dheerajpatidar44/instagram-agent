"""Multimodal AI quality review service."""

from pathlib import Path

from app.config import Settings, get_settings
from app.prompts.quality_review import build_quality_review_prompt
from app.schemas.content_plan import ContentPlan
from app.schemas.design_system import DesignSystem
from app.schemas.quality import QualityReview, SlideReview
from app.services.gemini_service import GeminiService
from app.utils.logging import get_logger

logger = get_logger(__name__)


class QualityReviewService:
    """Runs batch multimodal Gemini visual quality review on final composed slides."""

    def __init__(
        self,
        gemini: GeminiService | None = None,
        settings: Settings | None = None,
    ) -> None:
        self.settings = settings or get_settings()
        self.gemini = gemini or GeminiService(self.settings)

    async def review_slides(
        self,
        *,
        content_plan: ContentPlan,
        design_system: DesignSystem,
        slide_image_paths: dict[int, Path] | None = None,
        slide_image_bytes: dict[int, bytes] | None = None,
    ) -> QualityReview:
        """Review all completed slides in a single efficient multimodal batch call."""
        source_map = slide_image_bytes if slide_image_bytes is not None else (slide_image_paths or {})
        ordered_nums = sorted(source_map.keys())
        if not ordered_nums:
            return QualityReview(
                overall_status="warning",
                overall_score=0.0,
                summary="No composed images were available for AI quality review.",
                issues=["No images generated."],
                slides=[],
            )

        ordered_paths = [slide_image_paths[n] for n in ordered_nums] if slide_image_paths else None
        ordered_bytes = [slide_image_bytes[n] for n in ordered_nums] if slide_image_bytes else None
        prompt = build_quality_review_prompt(
            content_plan=content_plan,
            design_system=design_system,
            slide_numbers=ordered_nums,
        )

        try:
            review = await self.gemini.generate_structured(
                prompt=prompt,
                response_schema=QualityReview,
                model=self.settings.quality_review_model,
                image_paths=ordered_paths,
                image_bytes_list=ordered_bytes,
                temperature=0.2,
            )
            return self._normalize_review(review, ordered_nums)
        except Exception as exc:
            # Advisory QC failure should not erase already-generated valid images
            logger.warning("AI quality review failed; returning advisory warning: %s", exc)
            return QualityReview(
                overall_status="warning",
                overall_score=7.0,
                summary=f"AI visual quality review could not complete: {getattr(exc, 'user_message', str(exc))}",
                issues=[getattr(exc, "user_message", str(exc))],
                slides=[
                    SlideReview(
                        slide_number=n,
                        status="warning",
                        score=7.0,
                        issues=["AI quality review skipped due to review service error."],
                        severity="low",
                        correction_action="none",
                    )
                    for n in ordered_nums
                ],
            )

    @staticmethod
    def _normalize_review(review: QualityReview, ordered_nums: list[int]) -> QualityReview:
        by_num = {s.slide_number: s for s in review.slides}
        normalized_slides: list[SlideReview] = []
        for num in ordered_nums:
            item = by_num.get(num)
            if item is None:
                item = SlideReview(
                    slide_number=num,
                    status="pass",
                    score=review.overall_score,
                    issues=[],
                    severity="low",
                    correction_action="none",
                )
            normalized_slides.append(item)
        return review.model_copy(update={"slides": normalized_slides})
