"""Modular LangGraph nodes orchestrating the Cloudinary-backed generation pipeline."""

import asyncio
from pathlib import Path
from typing import Any

from app.agents.visual_planner import DesignAndVisualPlannerAgent
from app.config import Settings, get_settings
from app.database.repository import GenerationRepository
from app.database.session import get_session_factory
from app.graph.state import GenerationState
from app.image_processing.story_editorial_renderer import (
    StoryEditorialRenderer,
    detect_hero_image_tone,
    pick_next_rotated_theme,
)
from app.image_processing.validator import ImageValidator
from app.prompts.correction import build_corrected_image_prompt
from app.schemas.quality import QualityReview, SlideReview
from app.services.compositor_service import CompositorService
from app.services.gemini_service import GeminiService
from app.services.image_generation_service import ImageGenerationService
from app.services.quality_service import QualityReviewService
from app.services.reference_service import ReferenceService
from app.services.storage_service import StorageService
from app.utils.errors import AppError
from app.utils.logging import get_logger

logger = get_logger(__name__)


def _format_instagram_caption(content_plan: Any, news_meta: Any | None = None) -> str:
    """Format Instagram post caption + hashtags cleanly for Telegram review and IG publishing."""
    parts: list[str] = []
    raw_caption = (getattr(content_plan, "instagram_caption", None) or "").strip()
    if raw_caption:
        parts.append(raw_caption)
    elif news_meta is not None:
        parts.append(f"{news_meta.title}\n\nSource: {news_meta.source_name}")
    else:
        parts.append(getattr(content_plan, "title", "").strip())

    raw_tags = list(getattr(content_plan, "hashtags", None) or [])
    normalized_tags = [
        tag if tag.startswith("#") else f"#{tag.lstrip('#')}"
        for tag in (t.strip() for t in raw_tags)
        if tag
    ]
    if normalized_tags:
        parts.append(" ".join(normalized_tags[:10]))
    return "\n\n".join(p for p in parts if p).strip()


class WorkflowNodes:
    """Encapsulates modular async LangGraph nodes backed by Cloudinary and SQLite."""

    def __init__(
        self,
        *,
        settings: Settings | None = None,
        storage: StorageService | None = None,
        gemini: GeminiService | None = None,
        image_gen: ImageGenerationService | None = None,
        compositor: CompositorService | None = None,
        quality_service: QualityReviewService | None = None,
        reference_service: ReferenceService | None = None,
    ) -> None:
        self.settings = settings or get_settings()
        self.storage = storage or StorageService(self.settings)
        self.gemini = gemini or GeminiService(self.settings)
        self.reference_service = reference_service or ReferenceService(
            self.storage, self.settings
        )
        self.visual_planner = DesignAndVisualPlannerAgent(
            self.gemini, self.reference_service, self.settings
        )
        self.image_gen = image_gen or ImageGenerationService(self.storage, self.settings)
        self.compositor = compositor or CompositorService(self.storage, self.settings)
        self.story_renderer = StoryEditorialRenderer(self.settings)
        self.quality_service = quality_service or QualityReviewService(
            self.gemini, self.settings
        )

    async def _update_job(
        self,
        generation_id: str,
        *,
        status: str | None = None,
        stage: str | None = None,
        progress: int | None = None,
        error: str | None = None,
    ) -> None:
        factory = get_session_factory()
        async with factory() as session:
            repo = GenerationRepository(session)
            await repo.update_generation_status(
                generation_id,
                status=status,
                current_stage=stage,
                progress=progress,
                error=error,
            )

    async def _update_slide(
        self,
        generation_id: str,
        slide_number: int,
        **kwargs: Any,
    ) -> None:
        factory = get_session_factory()
        async with factory() as session:
            repo = GenerationRepository(session)
            await repo.update_slide_image(generation_id, slide_number, **kwargs)

    async def validate_input_node(self, state: GenerationState) -> dict[str, Any]:
        gen_id = state["generation_id"]
        await self._update_job(
            gen_id, status="processing", stage="Preparing content", progress=5
        )

        errors = list(state.get("errors") or [])
        original_input = (state.get("original_input") or "").strip()
        content_type = state.get("content_type")
        count = state.get("requested_image_count", 0)

        if len(original_input) < 3:
            msg = "Content input must be at least 3 characters long."
            return {
                "errors": [*errors, msg],
                "fatal_error": msg,
                "status": "failed",
                "current_stage": "Failed",
                "progress": 100,
            }

        if len(original_input) > self.settings.max_content_length:
            msg = f"Content input exceeds {self.settings.max_content_length} characters."
            return {
                "errors": [*errors, msg],
                "fatal_error": msg,
                "status": "failed",
                "current_stage": "Failed",
                "progress": 100,
            }

        if content_type not in ("carousel", "story"):
            msg = f"Unsupported content format '{content_type}'."
            return {
                "errors": [*errors, msg],
                "fatal_error": msg,
                "status": "failed",
                "current_stage": "Failed",
                "progress": 100,
            }

        min_count = 2 if content_type == "carousel" else 1
        if count < min_count or count > 10:
            msg = f"Image count for {content_type} must be between {min_count} and 10."
            return {
                "errors": [*errors, msg],
                "fatal_error": msg,
                "status": "failed",
                "current_stage": "Failed",
                "progress": 100,
            }

        w, h = self.settings.get_dimensions(content_type)
        ratio = self.settings.get_aspect_ratio(content_type)

        return {
            "original_input": original_input,
            "target_width": w,
            "target_height": h,
            "aspect_ratio": ratio,
            "image_generation_status": {i: "pending" for i in range(1, count + 1)},
            "generated_images": {},
            "composition_results": {},
            "validation_results": {},
            "final_images": {},
            "final_image_bytes": {},
            "correction_attempts": 0,
            "status": "processing",
            "current_stage": "Preparing content",
            "progress": 10,
        }

    async def plan_generation_node(self, state: GenerationState) -> dict[str, Any]:
        """Single multimodal Gemini call producing content plan, design system, references, and slide prompts."""
        gen_id = state["generation_id"]
        await self._update_job(gen_id, stage="Planning visuals", progress=22)

        try:
            ref_files = list(state.get("reference_images") or [])
            ref_bytes_list = await self.reference_service.load_all_reference_bytes(ref_files)
            ref_bytes_map = {
                ref.reference_id: raw
                for ref, raw in zip(ref_files, ref_bytes_list)
            }

            news_meta = state.get("news_meta")
            official_bytes = state.get("official_image_bytes")
            hero_tone_hint = (
                detect_hero_image_tone(official_bytes) if official_bytes else None
            )
            recent_story_themes: list[dict[str, Any]] = []
            recommended_theme: dict[str, Any] | None = None
            if state.get("content_type") == "story" and news_meta is not None:
                factory = get_session_factory()
                async with factory() as session:
                    repo = GenerationRepository(session)
                    recent_story_themes = await repo.get_recent_story_themes(limit=5)
                recommended_theme = pick_next_rotated_theme(
                    recent_story_themes, hero_tone_hint=hero_tone_hint
                )

            bundle = await self.visual_planner.plan_unified(
                original_input=state["original_input"],
                content_type=state["content_type"],
                requested_image_count=state["requested_image_count"],
                width=state["target_width"],
                height=state["target_height"],
                aspect_ratio=state["aspect_ratio"],
                reference_files=ref_files,
                ref_bytes=ref_bytes_list,
                news_meta=news_meta,
                hero_tone_hint=hero_tone_hint,
                recent_story_themes=recent_story_themes,
                recommended_theme=recommended_theme,
            )

            formatted_caption = _format_instagram_caption(bundle.content_plan, news_meta)

            factory = get_session_factory()
            async with factory() as session:
                repo = GenerationRepository(session)
                await repo.save_generation_plans(
                    gen_id,
                    content_plan=bundle.content_plan.model_dump(),
                    design_system=bundle.design_system.model_dump(),
                    visual_plans=[vp.model_dump() for vp in bundle.visual_plans],
                )
                if formatted_caption:
                    await repo.update_generation_automation(
                        gen_id, ig_caption=formatted_caption
                    )
                for ref in bundle.references:
                    await repo.update_reference_metadata(
                        ref.reference_id,
                        role=ref.inferred_role,
                        description=ref.description,
                        preservation_instructions=ref.preservation_instructions,
                    )
                for vp in bundle.visual_plans:
                    await repo.update_slide_image(
                        gen_id,
                        vp.slide_number,
                        prompt=vp.image_prompt,
                    )

            await self._update_job(gen_id, stage="Generating images", progress=40)
            return {
                "content_understanding": bundle.understanding,
                "content_plan": bundle.content_plan,
                "language": bundle.content_plan.language,
                "design_system": bundle.design_system,
                "reference_metadata": bundle.references,
                "reference_bytes_map": ref_bytes_map,
                "visual_plans": bundle.visual_plans,
                "current_stage": "Generating images",
                "progress": 40,
            }
        except AppError as exc:
            logger.error("Unified planning error (%s): %s", gen_id, exc.message)
            return {
                "errors": [*list(state.get("errors") or []), exc.user_message],
                "fatal_error": exc.user_message,
                "status": "failed",
            }
        except Exception:
            logger.exception("Unexpected error in plan_generation_node (%s)", gen_id)
            msg = "Failed to plan generation."
            return {
                "errors": [*list(state.get("errors") or []), msg],
                "fatal_error": msg,
                "status": "failed",
            }

    async def generate_images_node(self, state: GenerationState) -> dict[str, Any]:
        """Stream each slide end-to-end in parallel: generate -> fit -> validate -> Cloudinary -> DB."""
        gen_id = state["generation_id"]
        visual_plans = state.get("visual_plans") or []
        ref_meta = state.get("reference_metadata") or []
        ref_bytes_map = dict(state.get("reference_bytes_map") or {})
        total = max(1, len(visual_plans))

        statuses = dict(state.get("image_generation_status") or {})
        generated: dict[int, bytes | str] = dict(state.get("generated_images") or {})
        final_images = dict(state.get("final_images") or {})
        final_image_bytes = dict(state.get("final_image_bytes") or {})
        validation_results: dict[int, dict[str, Any]] = {}
        errors = list(state.get("errors") or [])
        completed_count = 0
        lock = asyncio.Lock()

        async def _get_ref_bytes(slide_num: int, use_ids: list[str]) -> list[bytes]:
            if ref_bytes_map:
                id_set = set(use_ids)
                selected: list[bytes] = []
                for ref in ref_meta:
                    if ref.reference_id in id_set or slide_num in ref.apply_to_slides:
                        raw = ref_bytes_map.get(ref.reference_id)
                        if raw is not None:
                            selected.append(raw)
                return selected
            return await self.reference_service.load_reference_bytes_for_slide(
                slide_num, use_ids, ref_meta
            )

        async def _generate_one(vp: Any) -> None:
            nonlocal completed_count
            slide_num = vp.slide_number
            statuses[slide_num] = "generating"
            await self._update_slide(gen_id, slide_num, status="generating", clear_error=True)

            ref_bytes = await _get_ref_bytes(slide_num, vp.use_reference_ids)
            payload = self.image_gen.build_request(
                generation_id=gen_id,
                slide_number=slide_num,
                prompt=vp.image_prompt,
                negative_prompt=vp.negative_prompt,
                aspect_ratio=vp.aspect_ratio,
                target_width=state["target_width"],
                target_height=state["target_height"],
                reference_images_bytes=ref_bytes,
            )

            try:
                content_plan = state.get("content_plan")
                story_spec = (
                    getattr(content_plan, "story_editorial", None)
                    if content_plan is not None
                    else None
                )
                is_story_editorial = (
                    state.get("content_type") == "story"
                    and story_spec is not None
                    and slide_num == 1
                )

                hero_url: str | None = None
                if is_story_editorial:
                    official_bytes = state.get("official_image_bytes")
                    if official_bytes:
                        raw_bytes = bytes(official_bytes)
                    else:
                        raw_output = await self.image_gen.generate(payload)
                        raw_bytes = (
                            raw_output.read_bytes()
                            if isinstance(raw_output, Path)
                            else bytes(raw_output)
                        )
                    hero_url = await self.storage.upload_image_bytes(
                        generation_id=gen_id,
                        public_name=f"hero_{slide_num}",
                        image_bytes=raw_bytes,
                    )
                    final_bytes = await self.story_renderer.render_story_card(
                        spec=story_spec,
                        hero_image_bytes=raw_bytes,
                        target_width=state["target_width"],
                        target_height=state["target_height"],
                    )
                else:
                    raw_output = await self.image_gen.generate(payload)
                    raw_bytes = (
                        raw_output.read_bytes()
                        if isinstance(raw_output, Path)
                        else bytes(raw_output)
                    )
                    final_bytes = self.compositor.finalize_slide_bytes(
                        raw_bytes=raw_bytes,
                        slide_number=slide_num,
                        target_width=state["target_width"],
                        target_height=state["target_height"],
                        content_type=state.get("content_type"),
                    )
                val = ImageValidator.validate_image_bytes(
                    slide_number=slide_num,
                    image_bytes=final_bytes,
                    expected_width=state["target_width"],
                    expected_height=state["target_height"],
                )
                val_entry = {
                    "passed": val.passed,
                    "errors": val.errors,
                    "width": val.width,
                    "height": val.height,
                    "file_size_bytes": val.file_size_bytes,
                }
                if not val.passed:
                    msg = f"Slide {slide_num}: " + "; ".join(val.errors)
                    async with lock:
                        statuses[slide_num] = "failed"
                        validation_results[slide_num] = val_entry
                        errors.append(msg)
                        completed_count += 1
                    await self._update_slide(gen_id, slide_num, status="failed", error=msg)
                    return

                stored_url = await self.storage.upload_slide_bytes(
                    gen_id, slide_num, final_bytes
                )
                async with lock:
                    generated[slide_num] = raw_bytes
                    final_images[slide_num] = stored_url
                    final_image_bytes[slide_num] = final_bytes
                    validation_results[slide_num] = val_entry
                    statuses[slide_num] = "completed"
                    completed_count += 1
                    pct = 40 + int((completed_count / total) * 52)
                await self._update_slide(
                    gen_id,
                    slide_num,
                    status="completed",
                    original_generated_path=hero_url,
                    final_image_path=stored_url,
                    clear_error=True,
                )
                await self._update_job(gen_id, stage="Generating images", progress=pct)
            except AppError as exc:
                async with lock:
                    statuses[slide_num] = "failed"
                    errors.append(f"Slide {slide_num}: {exc.user_message}")
                    completed_count += 1
                await self._update_slide(
                    gen_id,
                    slide_num,
                    status="failed",
                    error=exc.user_message,
                )
            except Exception:
                logger.exception("Unexpected error generating slide %d", slide_num)
                msg = f"Slide {slide_num}: Unexpected image generation error."
                async with lock:
                    statuses[slide_num] = "failed"
                    errors.append(msg)
                    completed_count += 1
                await self._update_slide(gen_id, slide_num, status="failed", error=msg)

        await asyncio.gather(*(_generate_one(vp) for vp in visual_plans))

        return {
            "image_generation_status": statuses,
            "generated_images": generated,
            "final_images": final_images,
            "final_image_bytes": final_image_bytes,
            "validation_results": validation_results,
            "errors": errors,
            "current_stage": "Finalizing",
            "progress": 94,
        }

    async def finalize_dimensions_node(self, state: GenerationState) -> dict[str, Any]:
        """Fit generated images to exact dimensions, validate in memory, and upload to Cloudinary."""
        gen_id = state["generation_id"]
        await self._update_job(gen_id, stage="Validating images", progress=84)

        generated = dict(state.get("generated_images") or {})
        statuses = dict(state.get("image_generation_status") or {})
        final_images = dict(state.get("final_images") or {})
        final_image_bytes = dict(state.get("final_image_bytes") or {})
        validation_results: dict[int, dict[str, Any]] = {}
        errors = list(state.get("errors") or [])

        for slide_num, raw_item in generated.items():
            try:
                raw_bytes = (
                    raw_item.read_bytes()
                    if isinstance(raw_item, Path)
                    else (
                        await self.storage.fetch_image_bytes(raw_item)
                        if isinstance(raw_item, str)
                        else bytes(raw_item)
                    )
                )
                final_bytes = self.compositor.finalize_slide_bytes(
                    raw_bytes=raw_bytes,
                    slide_number=slide_num,
                    target_width=state["target_width"],
                    target_height=state["target_height"],
                    content_type=state.get("content_type"),
                )
                val = ImageValidator.validate_image_bytes(
                    slide_number=slide_num,
                    image_bytes=final_bytes,
                    expected_width=state["target_width"],
                    expected_height=state["target_height"],
                )
                validation_results[slide_num] = {
                    "passed": val.passed,
                    "errors": val.errors,
                    "width": val.width,
                    "height": val.height,
                    "file_size_bytes": val.file_size_bytes,
                }
                if val.passed:
                    stored_url = await self.storage.upload_slide_bytes(
                        gen_id, slide_num, final_bytes
                    )
                    final_images[slide_num] = stored_url
                    final_image_bytes[slide_num] = final_bytes
                    await self._update_slide(
                        gen_id,
                        slide_num,
                        final_image_path=stored_url,
                    )
                else:
                    statuses[slide_num] = "failed"
                    msg = f"Slide {slide_num}: " + "; ".join(val.errors)
                    errors.append(msg)
                    await self._update_slide(gen_id, slide_num, status="failed", error=msg)
            except AppError as exc:
                statuses[slide_num] = "failed"
                errors.append(f"Slide {slide_num}: {exc.user_message}")
                await self._update_slide(
                    gen_id, slide_num, status="failed", error=exc.user_message
                )

        return {
            "image_generation_status": statuses,
            "final_images": final_images,
            "final_image_bytes": final_image_bytes,
            "validation_results": validation_results,
            "errors": errors,
            "progress": 90,
        }

    async def review_quality_node(self, state: GenerationState) -> dict[str, Any]:
        """Optional multimodal Gemini AI quality review when ENABLE_AI_QUALITY_REVIEW=true."""
        gen_id = state["generation_id"]
        await self._update_job(gen_id, stage="Reviewing quality", progress=92)

        final_images = state.get("final_images") or {}
        if not final_images:
            return {"quality_results": None, "progress": 94}

        content_plan = state["content_plan"]
        design_system = state["design_system"]
        assert content_plan is not None and design_system is not None

        cached_bytes = state.get("final_image_bytes") or {}
        slide_bytes: dict[int, bytes] = {}
        for num, uri in final_images.items():
            if num in cached_bytes:
                slide_bytes[num] = cached_bytes[num]
            else:
                slide_bytes[num] = await self.storage.fetch_image_bytes(uri)

        review = await self.quality_service.review_slides(
            content_plan=content_plan,
            design_system=design_system,
            slide_image_bytes=slide_bytes,
        )

        factory = get_session_factory()
        async with factory() as session:
            repo = GenerationRepository(session)
            await repo.save_generation_qc(gen_id, review.model_dump())

        for slide_review in review.slides:
            await self._update_slide(
                gen_id,
                slide_review.slide_number,
                qc_result=slide_review.model_dump(),
            )

        return {"quality_results": review, "progress": 94}

    async def correct_images_node(self, state: GenerationState) -> dict[str, Any]:
        """Optional single-pass targeted image correction when AI QC flags a defect."""
        gen_id = state["generation_id"]
        await self._update_job(gen_id, stage="Refining images", progress=96)

        attempts = state.get("correction_attempts", 0) + 1
        content_plan = state["content_plan"]
        design_system = state["design_system"]
        assert content_plan is not None and design_system is not None

        visual_by_num = {vp.slide_number: vp for vp in (state.get("visual_plans") or [])}
        slide_by_num = {s.slide_number: s for s in content_plan.slides}
        ref_meta = state.get("reference_metadata") or []

        generated = dict(state.get("generated_images") or {})
        final_images = dict(state.get("final_images") or {})
        final_image_bytes = dict(state.get("final_image_bytes") or {})
        validation_results = dict(state.get("validation_results") or {})
        statuses = dict(state.get("image_generation_status") or {})
        errors = list(state.get("errors") or [])

        quality: QualityReview | None = state.get("quality_results")
        slides_to_fix: list[SlideReview] = (
            [
                s
                for s in quality.slides
                if s.status == "needs_correction" and s.correction_action != "none"
            ]
            if quality
            else []
        )

        for item in slides_to_fix:
            s_num = item.slide_number
            vp = visual_by_num.get(s_num)
            sp = slide_by_num.get(s_num)
            if not vp or not sp:
                continue

            try:
                corrected_prompt = build_corrected_image_prompt(
                    visual_plan=vp,
                    slide_plan=sp,
                    design_system=design_system,
                    correction_instructions=item.correction_instructions
                    or "; ".join(item.issues)
                    or "Improve visual clarity and text legibility.",
                )
                ref_bytes = await self.reference_service.load_reference_bytes_for_slide(
                    s_num, vp.use_reference_ids, ref_meta
                )
                payload = self.image_gen.build_request(
                    generation_id=gen_id,
                    slide_number=s_num,
                    prompt=corrected_prompt,
                    negative_prompt=vp.negative_prompt,
                    aspect_ratio=vp.aspect_ratio,
                    target_width=state["target_width"],
                    target_height=state["target_height"],
                    reference_images_bytes=ref_bytes,
                )
                new_output = await self.image_gen.generate(payload)
                new_raw_bytes = (
                    new_output.read_bytes()
                    if isinstance(new_output, Path)
                    else bytes(new_output)
                )
                generated[s_num] = new_raw_bytes
                final_bytes = self.compositor.finalize_slide_bytes(
                    raw_bytes=new_raw_bytes,
                    slide_number=s_num,
                    target_width=state["target_width"],
                    target_height=state["target_height"],
                    content_type=state.get("content_type"),
                )
                val = ImageValidator.validate_image_bytes(
                    slide_number=s_num,
                    image_bytes=final_bytes,
                    expected_width=state["target_width"],
                    expected_height=state["target_height"],
                )
                validation_results[s_num] = {
                    "passed": val.passed,
                    "errors": val.errors,
                    "width": val.width,
                    "height": val.height,
                    "file_size_bytes": val.file_size_bytes,
                }
                if val.passed:
                    stored_url = await self.storage.upload_slide_bytes(
                        gen_id, s_num, final_bytes
                    )
                    final_images[s_num] = stored_url
                    final_image_bytes[s_num] = final_bytes
                    await self._update_slide(
                        gen_id,
                        s_num,
                        final_image_path=stored_url,
                    )
            except AppError as exc:
                errors.append(f"Correction for slide {s_num}: {exc.user_message}")
                statuses[s_num] = "completed"

        return {
            "correction_attempts": attempts,
            "generated_images": generated,
            "final_images": final_images,
            "final_image_bytes": final_image_bytes,
            "validation_results": validation_results,
            "image_generation_status": statuses,
            "errors": errors,
        }

    async def finalize_node(self, state: GenerationState) -> dict[str, Any]:
        """Finalize generation status, mark completed slides, and persist terminal state."""
        gen_id = state["generation_id"]
        await self._update_job(gen_id, stage="Finalizing", progress=98)

        statuses = dict(state.get("image_generation_status") or {})
        final_images = state.get("final_images") or {}
        errors = list(state.get("errors") or [])
        requested = state.get("requested_image_count", 0)

        for slide_num in final_images.keys():
            statuses[slide_num] = "completed"
            await self._update_slide(gen_id, slide_num, status="completed")

        completed_count = sum(1 for v in statuses.values() if v == "completed")

        if state.get("fatal_error") or completed_count == 0:
            terminal_status = "failed"
        elif completed_count < requested:
            terminal_status = "partially_completed"
        else:
            terminal_status = "completed"

        error_summary = "; ".join(errors) if errors else None
        await self._update_job(
            gen_id,
            status=terminal_status,
            stage="Completed" if terminal_status != "failed" else "Failed",
            progress=100,
            error=error_summary,
        )

        news_item_id = state.get("news_item_id")
        if news_item_id:
            factory = get_session_factory()
            async with factory() as session:
                repo = GenerationRepository(session)
                await repo.update_news_item_status(
                    news_item_id,
                    "generated" if terminal_status != "failed" else "available",
                )

        return {
            "image_generation_status": statuses,
            "status": terminal_status,
            "current_stage": "Completed" if terminal_status != "failed" else "Failed",
            "progress": 100,
        }
