"""Content understanding and slide-by-slide planning agent."""

from app.config import Settings, get_settings
from app.prompts.content_planner import build_content_planner_prompt
from app.schemas.content_plan import ContentAnalysisAndPlan, ContentPlan, SlidePlan
from app.schemas.request import ContentType
from app.services.gemini_service import GeminiService


class ContentPlannerAgent:
    """Produces structured ContentUnderstanding and ContentPlan in a single Gemini call."""

    def __init__(
        self,
        gemini: GeminiService | None = None,
        settings: Settings | None = None,
    ) -> None:
        self.settings = settings or get_settings()
        self.gemini = gemini or GeminiService(self.settings)

    async def plan(
        self,
        *,
        original_input: str,
        content_type: ContentType,
        requested_image_count: int,
    ) -> ContentAnalysisAndPlan:
        prompt = build_content_planner_prompt(
            original_input=original_input,
            content_type=content_type,
            requested_image_count=requested_image_count,
        )
        result = await self.gemini.generate_structured(
            prompt=prompt,
            response_schema=ContentAnalysisAndPlan,
            model=self.settings.text_model,
            temperature=0.35,
        )
        normalized_plan = self._enforce_exact_slide_count(
            result.content_plan,
            content_type=content_type,
            requested_image_count=requested_image_count,
        )
        return ContentAnalysisAndPlan(
            understanding=result.understanding,
            content_plan=normalized_plan,
        )

    @staticmethod
    def _enforce_exact_slide_count(
        plan: ContentPlan,
        *,
        content_type: ContentType,
        requested_image_count: int,
    ) -> ContentPlan:
        """Guarantee exact requested slide count and sequential slide numbers 1..N."""
        slides = list(plan.slides[:requested_image_count])
        while len(slides) < requested_image_count:
            next_num = len(slides) + 1
            slides.append(
                SlidePlan(
                    slide_number=next_num,
                    slide_role="CTA" if next_num == requested_image_count else "Insight",
                    headline=f"Key Point {next_num}",
                    supporting_text=plan.content_summary[:140] or plan.title,
                    key_message=plan.objective,
                    cta="Save this post" if next_num == requested_image_count else None,
                    visual_direction="Clean editorial visual aligned with the theme.",
                )
            )

        renumbered = [
            s.model_copy(update={"slide_number": idx})
            for idx, s in enumerate(slides, start=1)
        ]
        return plan.model_copy(
            update={
                "content_type": content_type,
                "total_slides": requested_image_count,
                "slides": renumbered,
            }
        )
