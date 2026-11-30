"""Unified and visual planning agents producing content, design system, references, and prompts."""

from app.agents.content_planner import ContentPlannerAgent
from app.config import Settings, get_settings
from app.prompts.visual_planner import (
    build_unified_planning_prompt,
    build_visual_planning_prompt,
)
from app.schemas.content_plan import ContentPlan
from app.schemas.request import ContentType, UploadedReferenceInput
from app.schemas.visual_plan import (
    DesignAndVisualPlanBundle,
    SlideVisualPlan,
    UnifiedPlanBundle,
)
from app.services.gemini_service import GeminiService
from app.services.reference_service import ReferenceService


class DesignAndVisualPlannerAgent:
    """Generates Global Design System, Reference Roles, and all SlideVisualPlans."""

    def __init__(
        self,
        gemini: GeminiService | None = None,
        reference_service: ReferenceService | None = None,
        settings: Settings | None = None,
    ) -> None:
        self.settings = settings or get_settings()
        self.gemini = gemini or GeminiService(self.settings)
        self.reference_service = reference_service or ReferenceService(settings=self.settings)

    async def plan_unified(
        self,
        *,
        original_input: str,
        content_type: ContentType,
        requested_image_count: int,
        width: int,
        height: int,
        aspect_ratio: str,
        reference_files: list[UploadedReferenceInput],
    ) -> UnifiedPlanBundle:
        """Execute a single multimodal Gemini call for content, design system, references, and visual prompts."""
        prompt = build_unified_planning_prompt(
            original_input=original_input,
            content_type=content_type,
            requested_image_count=requested_image_count,
            aspect_ratio=aspect_ratio,
            width=width,
            height=height,
            reference_files=reference_files,
        )

        ref_bytes = await self.reference_service.load_all_reference_bytes(reference_files)

        bundle = await self.gemini.generate_structured(
            prompt=prompt,
            response_schema=UnifiedPlanBundle,
            model=self.settings.text_model,
            image_bytes_list=ref_bytes or None,
            temperature=0.35,
        )

        normalized_plan = ContentPlannerAgent._enforce_exact_slide_count(
            bundle.content_plan,
            content_type=content_type,
            requested_image_count=requested_image_count,
        )
        resolved_refs = self.reference_service.attach_paths_to_metadata(
            reference_files, bundle.references
        )
        normalized_visuals = self._normalize_visual_plans(
            bundle.visual_plans,
            content_plan=normalized_plan,
            aspect_ratio=aspect_ratio,
        )

        return UnifiedPlanBundle(
            understanding=bundle.understanding,
            content_plan=normalized_plan,
            design_system=bundle.design_system,
            references=resolved_refs,
            visual_plans=normalized_visuals,
        )

    async def plan_design_and_visuals(
        self,
        *,
        original_input: str,
        content_plan: ContentPlan,
        content_type: ContentType,
        width: int,
        height: int,
        aspect_ratio: str,
        reference_files: list[UploadedReferenceInput],
    ) -> DesignAndVisualPlanBundle:
        prompt = build_visual_planning_prompt(
            original_input=original_input,
            content_plan=content_plan,
            content_type=content_type,
            aspect_ratio=aspect_ratio,
            width=width,
            height=height,
            reference_files=reference_files,
        )

        ref_bytes = await self.reference_service.load_all_reference_bytes(reference_files)

        bundle = await self.gemini.generate_structured(
            prompt=prompt,
            response_schema=DesignAndVisualPlanBundle,
            model=self.settings.text_model,
            image_bytes_list=ref_bytes or None,
            temperature=0.4,
        )

        resolved_refs = self.reference_service.attach_paths_to_metadata(
            reference_files, bundle.references
        )
        normalized_visuals = self._normalize_visual_plans(
            bundle.visual_plans,
            content_plan=content_plan,
            aspect_ratio=aspect_ratio,
        )

        return DesignAndVisualPlanBundle(
            design_system=bundle.design_system,
            references=resolved_refs,
            visual_plans=normalized_visuals,
        )

    @staticmethod
    def _normalize_visual_plans(
        visual_plans: list[SlideVisualPlan],
        *,
        content_plan: ContentPlan,
        aspect_ratio: str,
    ) -> list[SlideVisualPlan]:
        """Ensure exactly one visual plan per slide in sequential order."""
        by_num = {vp.slide_number: vp for vp in visual_plans}
        result: list[SlideVisualPlan] = []
        layouts = ["hero", "split", "centered_visual", "editorial", "comparison", "cta"]

        for idx, slide in enumerate(content_plan.slides, start=1):
            vp = by_num.get(idx)
            if vp is None and idx - 1 < len(visual_plans):
                vp = visual_plans[idx - 1]

            if vp is None:
                fallback_layout = layouts[(idx - 1) % len(layouts)]
                vp = SlideVisualPlan(
                    slide_number=idx,
                    visual_concept=slide.visual_direction or slide.headline,
                    subject=slide.visual_direction or slide.key_message,
                    environment="Clean editorial studio setting",
                    composition=f"Balanced {fallback_layout} composition",
                    camera_view="Medium editorial framing",
                    lighting="Soft directional studio lighting",
                    background="Clean subtle backdrop matching global palette",
                    color_palette="Aligned with global design system",
                    typography_direction="Clean editorial typography only if requested",
                    text_safe_area="bottom",
                    image_prompt=(
                        f"{slide.visual_direction or slide.key_message}, editorial studio composition, "
                        "clean visual scene, no unrequested badges or watermarks."
                    ),
                    negative_prompt="watermark, blurry, distorted, random text",
                    layout_type=fallback_layout,  # type: ignore[arg-type]
                    aspect_ratio=aspect_ratio,
                    render_text_in_image=False,
                    reference_instructions="",
                    use_reference_ids=[],
                )
            else:
                vp = vp.model_copy(
                    update={"slide_number": idx, "aspect_ratio": aspect_ratio}
                )
            result.append(vp)

        return result
