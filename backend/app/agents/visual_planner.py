"""Unified and visual planning agents producing content, design system, references, and prompts."""

from typing import Any

from app.agents.content_planner import ContentPlannerAgent
from app.config import Settings, get_settings
from app.prompts.visual_planner import (
    build_unified_planning_prompt,
    build_visual_planning_prompt,
)
from app.schemas.content_plan import ContentPlan, ContentUnderstanding, SlidePlan
from app.schemas.design_system import ColorPalette, DesignSystem
from app.schemas.news import NewsSourceSnapshot
from app.schemas.request import ContentType, UploadedReferenceInput
from app.schemas.visual_plan import (
    DesignAndVisualPlanBundle,
    LeanUnifiedPlanBundle,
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
        ref_bytes: list[bytes] | None = None,
        news_meta: NewsSourceSnapshot | None = None,
        hero_tone_hint: str | None = None,
        recent_story_themes: list[dict[str, Any]] | None = None,
        recommended_theme: dict[str, Any] | None = None,
    ) -> UnifiedPlanBundle:
        """Execute a single lean multimodal Gemini call and hydrate full downstream structures."""
        prompt = build_unified_planning_prompt(
            original_input=original_input,
            content_type=content_type,
            requested_image_count=requested_image_count,
            aspect_ratio=aspect_ratio,
            width=width,
            height=height,
            reference_files=reference_files,
            news_meta=news_meta,
            hero_tone_hint=hero_tone_hint,
            recent_story_themes=recent_story_themes,
            recommended_theme=recommended_theme,
        )

        loaded_bytes = (
            ref_bytes
            if ref_bytes is not None
            else await self.reference_service.load_all_reference_bytes(reference_files)
        )

        lean = await self.gemini.generate_structured(
            prompt=prompt,
            response_schema=LeanUnifiedPlanBundle,
            model=self.settings.text_model,
            image_bytes_list=loaded_bytes or None,
            temperature=0.35,
            thinking_budget=self.settings.planner_thinking_budget,
        )

        hydrated = self._hydrate_lean_bundle(
            lean,
            original_input=original_input,
            content_type=content_type,
            requested_image_count=requested_image_count,
            aspect_ratio=aspect_ratio,
            reference_files=reference_files,
        )
        return hydrated

    def _hydrate_lean_bundle(
        self,
        lean: LeanUnifiedPlanBundle,
        *,
        original_input: str,
        content_type: ContentType,
        requested_image_count: int,
        aspect_ratio: str,
        reference_files: list[UploadedReferenceInput],
    ) -> UnifiedPlanBundle:
        """Expand compact LLM output into full ContentPlan, DesignSystem, and SlideVisualPlan models."""
        slide_plans = [
            SlidePlan(
                slide_number=s.slide_number,
                slide_role="Frame" if content_type == "story" else "Slide",
                headline=s.headline,
                supporting_text=s.supporting_text,
                key_message=s.headline,
                cta=s.cta,
                visual_direction=s.image_prompt[:180],
            )
            for s in lean.slides
        ]
        raw_content_plan = ContentPlan(
            title=lean.title,
            content_type=content_type,
            language=lean.language,
            topic=lean.title,
            audience="Instagram audience",
            tone=lean.tone,
            objective="Deliver high-impact Instagram visuals aligned with the user prompt.",
            total_slides=requested_image_count,
            content_summary=original_input.strip()[:280],
            instagram_caption=lean.instagram_caption,
            hashtags=list(lean.hashtags or []),
            story_editorial=lean.story_editorial,
            slides=slide_plans,
        )
        normalized_plan = ContentPlannerAgent._enforce_exact_slide_count(
            raw_content_plan,
            content_type=content_type,
            requested_image_count=requested_image_count,
        )

        design_system = DesignSystem(
            design_theme=lean.design_theme,
            design_description=lean.design_description,
            color_palette=ColorPalette(
                primary=lean.primary_color,
                secondary=lean.primary_color,
                accent=lean.accent_color,
                background=lean.background_color,
                surface=lean.background_color,
                text_primary=lean.text_color,
                text_secondary=lean.text_color,
            ),
            background_style=lean.design_description,
            typography_style="Natural integrated editorial typography matching user intent",
            visual_art_style=lean.visual_art_style,
            lighting_style=lean.lighting_style,
            composition_rules="Unified full-frame composition",
            spacing_rules="Balanced visual breathing room",
            branding_rules="Include brand mark only when explicitly requested",
            visual_consistency_rules=f"Cohesive {lean.design_theme} aesthetic across frames",
            text_rendering_rules="Integrate text seamlessly only when requested",
            negative_visual_rules="No unrequested badges, watermarks, or split text boxes",
        )

        resolved_refs = self.reference_service.attach_paths_to_metadata(
            reference_files, lean.references
        )

        raw_visuals = [
            SlideVisualPlan(
                slide_number=s.slide_number,
                visual_concept=s.headline,
                subject=s.headline,
                environment=lean.design_description,
                composition="Unified full-frame composition",
                camera_view="Editorial framing",
                lighting=lean.lighting_style,
                background=lean.design_description,
                color_palette=f"{lean.primary_color}, {lean.accent_color}, {lean.background_color}",
                typography_direction="Integrated typography" if s.render_text_in_image else "No text",
                text_safe_area="bottom",
                image_prompt=(
                    lean.story_editorial.top_visual_prompt
                    if (content_type == "story" and s.slide_number == 1 and lean.story_editorial is not None)
                    else s.image_prompt
                ),
                negative_prompt=s.negative_prompt,
                layout_type="editorial",
                aspect_ratio=(
                    ("9:16" if lean.story_editorial.layout_archetype == "full_bleed_overlay" else "4:3")
                    if (content_type == "story" and s.slide_number == 1 and lean.story_editorial is not None)
                    else aspect_ratio
                ),
                render_text_in_image=(
                    False
                    if (content_type == "story" and s.slide_number == 1 and lean.story_editorial is not None)
                    else s.render_text_in_image
                ),
                use_reference_ids=s.use_reference_ids,
            )
            for s in lean.slides
        ]
        normalized_visuals = self._normalize_visual_plans(
            raw_visuals,
            content_plan=normalized_plan,
            aspect_ratio=aspect_ratio,
        )

        understanding = ContentUnderstanding(
            mode=lean.mode,
            topic=lean.title,
            content_intent="Create Instagram visual assets",
            target_audience="Instagram audience",
            language=lean.language,
            tone=lean.tone,
            content_category="creative",
            main_message=lean.title,
            desired_outcome="Engaging visual delivery",
            cta=next((s.cta for s in lean.slides if s.cta), None),
        )

        return UnifiedPlanBundle(
            understanding=understanding,
            content_plan=normalized_plan,
            design_system=design_system,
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
                target_ratio = (
                    vp.aspect_ratio
                    if (
                        idx == 1
                        and content_plan.story_editorial is not None
                        and content_plan.content_type == "story"
                        and vp.aspect_ratio
                    )
                    else aspect_ratio
                )
                vp = vp.model_copy(
                    update={"slide_number": idx, "aspect_ratio": target_ratio}
                )
            result.append(vp)

        return result
