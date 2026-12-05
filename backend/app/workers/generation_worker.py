"""Background execution runners for full workflow and single-slide regeneration."""

import json
from pathlib import Path

from app.config import Settings, get_settings
from app.database.repository import GenerationRepository
from app.database.session import get_session_factory
from app.graph.state import GenerationState
from app.graph.workflow import build_generation_workflow
from app.image_processing.story_editorial_renderer import StoryEditorialRenderer
from app.image_processing.validator import ImageValidator
from app.prompts.correction import (
    build_corrected_image_prompt,
    build_edit_image_prompt,
    build_fresh_story_visual_prompt,
    build_story_smart_edit_prompt,
)
from app.schemas.content_plan import (
    ContentPlan,
    FreshStoryVisualPrompt,
    StoryEditDecision,
)
from app.schemas.design_system import DesignSystem
from app.schemas.request import NormalizedGenerationRequest
from app.schemas.visual_plan import ReferenceMetadata, SlideVisualPlan
from app.services.compositor_service import CompositorService
from app.services.gemini_service import GeminiService
from app.services.image_generation_service import ImageGenerationService
from app.services.quality_service import QualityReviewService
from app.services.reference_service import ReferenceService
from app.services.storage_service import StorageService
from app.utils.errors import AppError
from app.utils.logging import get_logger

logger = get_logger(__name__)


async def _notify_telegram_if_needed(generation_id: str, settings: Settings | None = None) -> None:
    """Send Step 5 Telegram review preview when a telegram-triggered job/edit completes."""
    cfg = settings or get_settings()
    if not (cfg.telegram_enabled and cfg.has_telegram_config):
        return
    try:
        from app.services.telegram_bot_service import get_telegram_bot_service

        await get_telegram_bot_service(cfg).send_generation_review(generation_id)
    except Exception:
        logger.exception("Failed sending Telegram review for generation %s", generation_id)


async def run_generation_workflow(request: NormalizedGenerationRequest) -> None:
    """Execute the full LangGraph generation pipeline for a queued job."""
    workflow = build_generation_workflow()

    initial_state: GenerationState = {
        "generation_id": request.generation_id,
        "original_input": request.original_input,
        "content_type": request.content_type,
        "requested_image_count": request.requested_image_count,
        "target_width": request.target_width,
        "target_height": request.target_height,
        "aspect_ratio": request.aspect_ratio,
        "reference_images": request.reference_files,
        "news_item_id": request.news_item_id,
        "news_meta": request.news_meta,
        "official_image_bytes": request.official_image_bytes,
        "trigger_source": request.trigger_source,
        "telegram_chat_id": request.telegram_chat_id,
        "errors": [],
        "fatal_error": None,
        "status": "processing",
        "current_stage": "Preparing content",
        "progress": 2,
    }

    try:
        await workflow.ainvoke(initial_state)
    except Exception:
        logger.exception("Workflow execution crashed for %s", request.generation_id)
        factory = get_session_factory()
        async with factory() as session:
            repo = GenerationRepository(session)
            await repo.update_generation_status(
                request.generation_id,
                status="failed",
                current_stage="Failed",
                progress=100,
                error="Unexpected workflow execution error.",
            )
    if request.trigger_source == "telegram":
        await _notify_telegram_if_needed(request.generation_id)


async def run_single_slide_regeneration(
    *,
    generation_id: str,
    slide_number: int,
    correction_instructions: str | None = None,
    edit_current_image: bool = True,
    settings: Settings | None = None,
) -> None:
    """Regenerate only the requested slide while preserving all other slides and plans."""
    cfg = settings or get_settings()
    storage = StorageService(cfg)
    gemini = GeminiService(cfg)
    image_gen = ImageGenerationService(storage, cfg)
    compositor = CompositorService(storage, cfg)
    quality_service = QualityReviewService(gemini, cfg)
    ref_service = ReferenceService(storage, cfg)

    factory = get_session_factory()

    async def _set_slide(**kwargs) -> None:
        async with factory() as session:
            repo = GenerationRepository(session)
            await repo.update_slide_image(generation_id, slide_number, **kwargs)

    try:
        await _set_slide(status="generating", clear_error=True)

        async with factory() as session:
            repo = GenerationRepository(session)
            gen_record = await repo.get_generation(generation_id)
            if not gen_record:
                return
            current_slide_rec = next(
                (i for i in gen_record.images if i.slide_number == slide_number), None
            )
            current_image_uri = current_slide_rec.final_image_path if current_slide_rec else None
            current_hero_uri = (
                current_slide_rec.original_generated_path if current_slide_rec else None
            )
            news_meta_blob = (
                json.loads(gen_record.news_meta_json) if gen_record.news_meta_json else {}
            )
            news_title = (news_meta_blob.get("title") or "").strip() or None
            verified_facts = list(news_meta_blob.get("verified_facts") or [])
            article_excerpt = (news_meta_blob.get("article_excerpt") or "").strip() or None
            plans_blob = json.loads(gen_record.plans_json) if gen_record.plans_json else {}
            content_data = plans_blob.get("content_plan")
            design_data = plans_blob.get("design_system")
            visual_data = plans_blob.get("visual_plans")
            refs = [
                ReferenceMetadata(
                    reference_id=r.id,
                    filename=r.filename,
                    file_path=r.file_path,
                    inferred_role=(r.role or "other"),  # type: ignore[arg-type]
                    description=r.description or "",
                    preservation_instructions=r.preservation_instructions or "",
                    apply_to_slides=[slide_number],
                )
                for r in gen_record.references
            ]

        if not content_data or not design_data or not visual_data:
            raise AppError(
                "Missing persisted plans for regeneration.",
                user_message="Cannot regenerate slide because generation plans are unavailable.",
            )

        content_plan = ContentPlan.model_validate(content_data)
        design_system = DesignSystem.model_validate(design_data)
        visual_plans = [SlideVisualPlan.model_validate(v) for v in visual_data]

        slide_plan = next((s for s in content_plan.slides if s.slide_number == slide_number), None)
        visual_plan = next((v for v in visual_plans if v.slide_number == slide_number), None)
        if not slide_plan or not visual_plan:
            raise AppError(f"Slide {slide_number} not found in saved plans.")

        target_w, target_h = cfg.get_dimensions(content_plan.content_type)
        ref_bytes = await ref_service.load_reference_bytes_for_slide(
            slide_number, visual_plan.use_reference_ids, refs
        )

        is_story_editorial = (
            content_plan.story_editorial is not None
            and content_plan.content_type == "story"
            and slide_number == 1
        )
        base_uri_for_edit = current_hero_uri if (is_story_editorial and current_hero_uri) else current_image_uri
        has_fix_text = bool(correction_instructions and correction_instructions.strip())

        if is_story_editorial and content_plan.story_editorial is not None:
            active_spec = content_plan.story_editorial
            should_edit_visual = not edit_current_image
            regenerate_fresh_visual = not edit_current_image
            visual_fix_prompt = correction_instructions or ""
            visual_negative_prompt = visual_plan.negative_prompt

            if has_fix_text and edit_current_image:
                smart_prompt = build_story_smart_edit_prompt(
                    current_spec=active_spec,
                    user_instruction=correction_instructions or "",
                    verified_facts=verified_facts,
                    news_title=news_title,
                    article_excerpt=article_excerpt,
                )
                decision = await gemini.generate_structured(
                    prompt=smart_prompt,
                    response_schema=StoryEditDecision,
                    model=cfg.text_model,
                    temperature=0.2,
                    thinking_budget=0,
                )
                active_spec = decision.updated_spec.model_copy(update={"template_style": None})
                should_edit_visual = decision.edit_visual or (current_hero_uri is None)
                regenerate_fresh_visual = decision.regenerate_fresh_visual
                visual_fix_prompt = (
                    decision.visual_correction_prompt
                    or correction_instructions
                    or active_spec.top_visual_prompt
                )
                if should_edit_visual and visual_fix_prompt.strip():
                    active_spec = active_spec.model_copy(
                        update={"top_visual_prompt": visual_fix_prompt.strip()}
                    )
                    visual_plan = visual_plan.model_copy(
                        update={"image_prompt": visual_fix_prompt.strip()}
                    )
                    visual_plans = [
                        visual_plan if vp.slide_number == slide_number else vp
                        for vp in visual_plans
                    ]

                updated_cp = content_plan.model_copy(update={"story_editorial": active_spec})
                async with factory() as session:
                    repo = GenerationRepository(session)
                    await repo.save_generation_plans(
                        generation_id,
                        content_plan=updated_cp.model_dump(),
                        design_system=design_system.model_dump(),
                        visual_plans=[vp.model_dump() for vp in visual_plans],
                    )
                content_plan = updated_cp
            elif not edit_current_image:
                fresh_req_prompt = build_fresh_story_visual_prompt(
                    spec=active_spec,
                    news_title=news_title,
                    verified_facts=verified_facts,
                    article_excerpt=article_excerpt,
                )
                if has_fix_text and correction_instructions:
                    fresh_req_prompt += f"\n\nAdditional Visual Guidance: {correction_instructions.strip()}"
                fresh_brief = await gemini.generate_structured(
                    prompt=fresh_req_prompt,
                    response_schema=FreshStoryVisualPrompt,
                    model=cfg.text_model,
                    temperature=0.45,
                    thinking_budget=0,
                )
                visual_fix_prompt = fresh_brief.visual_prompt.strip()
                visual_negative_prompt = fresh_brief.negative_prompt.strip() or visual_negative_prompt
                active_spec = active_spec.model_copy(
                    update={"top_visual_prompt": visual_fix_prompt}
                )
                visual_plan = visual_plan.model_copy(
                    update={
                        "image_prompt": visual_fix_prompt,
                        "negative_prompt": visual_negative_prompt,
                    }
                )
                visual_plans = [
                    visual_plan if vp.slide_number == slide_number else vp
                    for vp in visual_plans
                ]
                updated_cp = content_plan.model_copy(update={"story_editorial": active_spec})
                async with factory() as session:
                    repo = GenerationRepository(session)
                    await repo.save_generation_plans(
                        generation_id,
                        content_plan=updated_cp.model_dump(),
                        design_system=design_system.model_dump(),
                        visual_plans=[vp.model_dump() for vp in visual_plans],
                    )
                content_plan = updated_cp

            if not should_edit_visual and current_hero_uri:
                raw_bytes = await storage.fetch_image_bytes(current_hero_uri)
                new_hero_url = current_hero_uri
                prompt = visual_plan.image_prompt
            else:
                if not regenerate_fresh_visual and current_hero_uri:
                    cur_hero_bytes = await storage.fetch_image_bytes(current_hero_uri)
                    ref_bytes = [cur_hero_bytes, *ref_bytes]
                    prompt = build_edit_image_prompt(
                        correction_instructions=visual_fix_prompt,
                        design_system=design_system,
                        news_title=news_title,
                        verified_facts=verified_facts,
                    )
                else:
                    prompt = (
                        visual_fix_prompt.strip()
                        if visual_fix_prompt and visual_fix_prompt.strip()
                        else active_spec.top_visual_prompt
                    )
                hero_aspect = (
                    "9:16"
                    if active_spec.layout_archetype == "full_bleed_overlay"
                    else (visual_plan.aspect_ratio or "4:3")
                )
                payload = image_gen.build_request(
                    generation_id=generation_id,
                    slide_number=slide_number,
                    prompt=prompt,
                    negative_prompt=visual_negative_prompt,
                    aspect_ratio=hero_aspect,
                    target_width=target_w,
                    target_height=target_h,
                    reference_images_bytes=ref_bytes,
                )
                raw_output = await image_gen.generate(payload)
                raw_bytes = (
                    raw_output.read_bytes()
                    if isinstance(raw_output, Path)
                    else bytes(raw_output)
                )
                new_hero_url = await storage.upload_image_bytes(
                    generation_id=generation_id,
                    public_name=f"hero_{slide_number}",
                    image_bytes=raw_bytes,
                )

            await _set_slide(status="composing", prompt=prompt)
            story_renderer = StoryEditorialRenderer(cfg)
            final_bytes = await story_renderer.render_story_card(
                spec=active_spec,
                hero_image_bytes=raw_bytes,
                target_width=target_w,
                target_height=target_h,
            )
        else:
            should_edit = bool(edit_current_image and has_fix_text and base_uri_for_edit)
            if should_edit:
                current_bytes = await storage.fetch_image_bytes(base_uri_for_edit)  # type: ignore[arg-type]
                ref_bytes = [current_bytes, *ref_bytes]
                prompt = build_edit_image_prompt(
                    correction_instructions=correction_instructions or "",
                    design_system=design_system,
                    news_title=news_title,
                    verified_facts=verified_facts,
                )
            elif has_fix_text:
                prompt = build_corrected_image_prompt(
                    visual_plan=visual_plan,
                    slide_plan=slide_plan,
                    design_system=design_system,
                    correction_instructions=correction_instructions or "",
                )
            else:
                prompt = visual_plan.image_prompt

            payload = image_gen.build_request(
                generation_id=generation_id,
                slide_number=slide_number,
                prompt=prompt,
                negative_prompt=visual_plan.negative_prompt,
                aspect_ratio=visual_plan.aspect_ratio,
                target_width=target_w,
                target_height=target_h,
                reference_images_bytes=ref_bytes,
            )

            raw_output = await image_gen.generate(payload)
            raw_bytes = (
                raw_output.read_bytes()
                if isinstance(raw_output, Path)
                else bytes(raw_output)
            )
            await _set_slide(status="composing", prompt=prompt)
            new_hero_url = None
            final_bytes = compositor.finalize_slide_bytes(
                raw_bytes=raw_bytes,
                slide_number=slide_number,
                target_width=target_w,
                target_height=target_h,
                content_type=content_plan.content_type,
            )
        val = ImageValidator.validate_image_bytes(
            slide_number=slide_number,
            image_bytes=final_bytes,
            expected_width=target_w,
            expected_height=target_h,
        )
        if not val.passed:
            raise AppError(
                "Regenerated image failed validation: " + "; ".join(val.errors),
                user_message="Regenerated image failed validation checks.",
            )

        stored_url = await storage.upload_slide_bytes(
            generation_id, slide_number, final_bytes
        )

        slide_qc = None
        if cfg.enable_ai_quality_review:
            await _set_slide(status="reviewing", final_image_path=stored_url)
            review = await quality_service.review_slides(
                content_plan=content_plan,
                design_system=design_system,
                slide_image_bytes={slide_number: final_bytes},
            )
            slide_qc = next((s for s in review.slides if s.slide_number == slide_number), None)

        await _set_slide(
            status="completed",
            original_generated_path=new_hero_url,
            final_image_path=stored_url,
            qc_result=slide_qc.model_dump() if slide_qc else None,
            clear_error=True,
        )

        async with factory() as session:
            repo = GenerationRepository(session)
            images = await repo.get_generation_images(generation_id)
            completed = sum(1 for i in images if i.status == "completed")
            failed = sum(1 for i in images if i.status == "failed")
            if completed == len(images):
                parent_status = "completed"
            elif completed > 0:
                parent_status = "partially_completed"
            else:
                parent_status = "failed"
            await repo.update_generation_status(
                generation_id,
                status=parent_status,
                current_stage="Completed" if parent_status != "failed" else "Failed",
                progress=100,
                error=None if failed == 0 else f"{failed} slide(s) failed.",
            )
            trigger_source = gen_record.trigger_source

        if trigger_source == "telegram":
            await _notify_telegram_if_needed(generation_id, cfg)

    except AppError as exc:
        logger.error("Slide regeneration failed (%s slide %d): %s", generation_id, slide_number, exc.message)
        await _set_slide(status="failed", error=exc.user_message)
    except Exception:
        logger.exception("Unexpected slide regeneration failure (%s slide %d)", generation_id, slide_number)
        await _set_slide(status="failed", error="Unexpected error regenerating slide.")
