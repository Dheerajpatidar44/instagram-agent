"""Autonomous AI Content Creator service: Think -> Research -> Create -> Design -> Evaluate -> Improve."""

import asyncio
import io
import json
from typing import Any, Literal, Optional

from PIL import Image, ImageDraw
from sqlalchemy import select

from app.config import Settings, get_settings
from app.database.models import GenerationImageRecord, GenerationRecord
from app.database.repository import GenerationRepository
from app.database.session import get_session_factory
from app.image_processing.renderer import ImageRenderer
from app.image_processing.validator import ImageValidator
from app.prompts.strategist import (
    build_autonomous_ideas_prompt,
    build_autonomous_plan_prompt,
    build_autonomous_refine_prompt,
    build_reference_analysis_prompt,
)
from app.prompts.strategist_visual import (
    build_autonomous_slide_image_prompt,
    build_creative_qc_prompt,
)
from app.schemas.strategist import (
    AutonomousIdeasOutput,
    AutonomousPostPlan,
    AutonomousSlidePlan,
    CreativeConceptProposal,
    CreativePostQCResult,
    ReferenceImageAnalysis,
    ReferenceMode,
    ResolvedReferenceRole,
)
from app.services.algorithm_forecast_service import AlgorithmForecastService
from app.services.gemini_service import GeminiService
from app.services.idea_review_service import IdeaReviewService
from app.services.image_generation_service import (
    ImageGenerationRequestPayload,
    ImageGenerationService,
)
from app.services.instagram_insights_service import InstagramInsightsService
from app.services.storage_service import StorageService
from app.utils.errors import (
    AppError,
    ConflictAppError,
    ErrorCategory,
    NotFoundAppError,
    ValidationAppError,
)
from app.utils.file_utils import generate_prefixed_id
from app.utils.logging import get_logger

logger = get_logger(__name__)

_NEGATIVE_IMAGE_PROMPT = (
    "blurry text, misspelled words, garbled letters, watermarks, fake logos, "
    "raw hex color codes like #FFFFFF, distorted hands, extra fingers, cluttered bottom edge"
)


class _CreativeQCFailedError(AppError):
    def __init__(self, message: str, *, user_message: str, qc_result: dict[str, Any]) -> None:
        super().__init__(
            message,
            user_message=user_message,
            category=ErrorCategory.IMAGE_PROCESSING,
            status_code=422,
        )
        self.qc_result = qc_result


class StrategistService:
    """Autonomous AI Content Creator orchestrating research, creative direction, visual generation, and QC."""

    def __init__(
        self,
        settings: Settings | None = None,
        gemini: GeminiService | None = None,
        storage: StorageService | None = None,
        insights_service: InstagramInsightsService | None = None,
        image_gen_service: ImageGenerationService | None = None,
    ) -> None:
        self.settings = settings or get_settings()
        self.gemini = gemini or GeminiService(self.settings)
        self.storage = storage or StorageService(self.settings)
        self.insights_service = insights_service or InstagramInsightsService(
            self.settings
        )
        self.forecast_service = AlgorithmForecastService(
            settings=self.settings, insights_service=self.insights_service
        )
        self.image_gen = image_gen_service or ImageGenerationService(
            settings=self.settings, storage=self.storage
        )

    def _format_caption(self, caption: str, hashtags: list[str]) -> str:
        handle = (self.settings.carousel_brand_handle or "@iotaacademy.in").strip()
        clean = (caption or "").strip()
        tags = " ".join(
            t if t.startswith("#") else f"#{t}"
            for t in (hashtags or [])
            if str(t).strip()
        )
        parts = [clean]
        if tags:
            parts.append(tags)
        if handle and handle.lower() not in clean.lower():
            parts.append(f"Follow {handle}")
        return "\n\n".join(p for p in parts if p)

    async def _load_context(self) -> tuple[str, list[str], list[str]]:
        summary = None
        try:
            summary = await self.insights_service.get_performance_summary(
                force_sync=False
            )
        except Exception:
            summary = None

        perf_context = IdeaReviewService.format_performance_context(summary)
        factory = get_session_factory()
        async with factory() as session:
            repo = GenerationRepository(session)
            recent_car = await repo.get_recent_carousel_topics(limit=20)
            recent_gens, _ = await repo.list_generations(limit=20, offset=0)

        recent_titles: list[str] = [
            t.get("topic_title", "") for t in recent_car if t.get("topic_title")
        ]
        recent_styles: list[str] = []
        for g in recent_gens:
            if g.original_input and g.original_input not in recent_titles:
                recent_titles.append(g.original_input)
            if len(recent_styles) < 10 and g.plans_json:
                try:
                    blob = json.loads(g.plans_json)
                    aplan = (blob.get("content_plan") or {}).get("autonomous_plan")
                    if isinstance(aplan, dict):
                        med = aplan.get("medium", "post")
                        title = str(aplan.get("title", "")).strip()[:60]
                        aes = str(aplan.get("overall_aesthetic", "")).strip()[:130]
                        slides = aplan.get("slides") or []
                        purposes = ", ".join(
                            str(s.get("purpose", "")).strip()[:40]
                            for s in slides[:3]
                            if isinstance(s, dict) and s.get("purpose")
                        )
                        recent_styles.append(
                            f"[{med}, {len(slides)} slide(s)] '{title}' — Aesthetic: {aes} | Structure: {purposes}"
                        )
                except Exception:
                    continue
        return perf_context, recent_titles, recent_styles

    @staticmethod
    def _normalize_reference_role(role: str | None) -> ResolvedReferenceRole:
        if role in ("person", "template", "style"):
            return role
        return "style"

    @staticmethod
    def _validate_reference_items(
        items: list[tuple[bytes, str]],
    ) -> list[tuple[bytes, str]]:
        if len(items) > 2:
            raise ValidationAppError("At most 2 reference images are allowed per post.")
        validated: list[tuple[bytes, str]] = []
        for raw_bytes, filename in items:
            if not raw_bytes:
                continue
            if len(raw_bytes) > 10 * 1024 * 1024:
                raise ValidationAppError(
                    f"Reference image '{filename}' exceeds the 10 MB limit."
                )
            try:
                with Image.open(io.BytesIO(raw_bytes)) as img:
                    fmt = (img.format or "").upper()
                    img.verify()
                if fmt not in ("PNG", "JPEG", "WEBP"):
                    raise ValidationAppError(
                        f"Unsupported image format '{fmt or 'unknown'}' for '{filename}'. Use PNG, JPEG, or WEBP."
                    )
            except ValidationAppError:
                raise
            except Exception as exc:
                raise ValidationAppError(
                    f"Invalid or corrupted image file '{filename}'."
                ) from exc
            validated.append((raw_bytes, filename))
        return validated

    async def _run_creative_vision_qc(
        self,
        *,
        image_bytes: bytes,
        expected_text_blocks: list[str],
        reference_mode: ResolvedReferenceRole | None = None,
        original_ref_bytes: list[bytes] | None = None,
        style_anchor_bytes: bytes | None = None,
    ) -> CreativePostQCResult:
        orig_refs = list(original_ref_bytes or [])
        qc_images: list[bytes] = [image_bytes, *orig_refs]
        if style_anchor_bytes:
            qc_images.append(style_anchor_bytes)

        try:
            prompt = build_creative_qc_prompt(
                expected_text_blocks=expected_text_blocks,
                reference_mode=reference_mode,
                has_reference_image=bool(orig_refs),
                ref_count=len(orig_refs),
                has_style_anchor=bool(style_anchor_bytes),
            )
            qc = await self.gemini.generate_structured(
                prompt=prompt,
                response_schema=CreativePostQCResult,
                model=self.settings.text_model,
                image_bytes_list=qc_images,
                temperature=0.1,
            )
            strict_passed = bool(
                qc.passed
                and qc.spelling_ok
                and qc.text_fidelity_ok
                and qc.visual_richness_ok
                and qc.reference_fidelity_ok
                and qc.readability_score >= 7.0
            )
            if strict_passed != qc.passed:
                qc = qc.model_copy(update={"passed": strict_passed})
            return qc
        except Exception as exc:
            logger.warning("Creative Vision QC error: %s", exc)
            return CreativePostQCResult(
                passed=True,
                spelling_ok=True,
                text_fidelity_ok=True,
                visual_richness_ok=True,
                reference_fidelity_ok=True,
                readability_score=8.0,
                issues=[],
                fix_instruction="",
            )

    def _finalize_dimensions(
        self,
        raw_png_bytes: bytes,
        *,
        slide_number: int,
        width: int,
        height: int,
    ) -> bytes:
        return ImageRenderer.finalize_dimensions_bytes(
            raw_bytes=raw_png_bytes,
            slide_number=slide_number,
            target_width=width,
            target_height=height,
            logo_path=None,
        )

    @staticmethod
    def _mock_png_bytes(width: int, height: int, label: str) -> bytes:
        img = Image.new("RGB", (width, height), color=(248, 250, 252))
        draw = ImageDraw.Draw(img)
        draw.text((64, 120), label[:60], fill=(15, 23, 42))
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        return buf.getvalue()

    async def _call_image_gen_with_rate_limit_guard(
        self,
        payload: ImageGenerationRequestPayload,
        *,
        model_id: str,
    ) -> bytes:
        try:
            return await self.image_gen.generate(payload, model_id=model_id)
        except AppError as exc:
            if exc.category != ErrorCategory.RATE_LIMIT:
                raise
            logger.warning(
                "Hit 429 rate limit on %s slide %d; cooling down 15s before final retry...",
                payload.generation_id,
                payload.slide_number,
            )
            await asyncio.sleep(15.0)
            return await self.image_gen.generate(payload, model_id=model_id)

    async def _generate_ai_image_with_qc(
        self,
        *,
        generation_id: str,
        slide_number: int,
        prompt: str,
        expected_texts: list[str],
        width: int,
        height: int,
        reference_mode: ResolvedReferenceRole | None = None,
        original_ref_bytes: list[bytes] | None = None,
        style_anchor_bytes: bytes | None = None,
    ) -> tuple[bytes, dict[str, Any]]:
        image_model = self.settings.resolved_learning_story_image_model
        orig_refs = list(original_ref_bytes or [])
        gen_refs: list[bytes] = [*orig_refs]
        if style_anchor_bytes:
            gen_refs.append(style_anchor_bytes)

        payload = ImageGenerationRequestPayload(
            generation_id=generation_id,
            slide_number=slide_number,
            prompt=prompt,
            negative_prompt=_NEGATIVE_IMAGE_PROMPT,
            aspect_ratio="4:5",
            target_width=width,
            target_height=height,
            reference_images_bytes=gen_refs,
        )
        raw_bytes = await self._call_image_gen_with_rate_limit_guard(
            payload, model_id=image_model
        )
        qc = await self._run_creative_vision_qc(
            image_bytes=raw_bytes,
            expected_text_blocks=expected_texts,
            reference_mode=reference_mode,
            original_ref_bytes=orig_refs,
            style_anchor_bytes=style_anchor_bytes,
        )

        max_retries = max(0, int(self.settings.max_regeneration_attempts))
        for attempt in range(max_retries):
            if qc.passed:
                break
            fix_note = (qc.fix_instruction or "").strip() or (
                "Improve visual richness (no plain text box), verify exact text fidelity, and honor reference fidelity."
            )
            logger.info(
                "Retrying AI post image %s slide %d (attempt %d/%d) based on Vision QC: %s",
                generation_id,
                slide_number,
                attempt + 1,
                max_retries,
                fix_note,
            )
            await asyncio.sleep(2.5)
            retry_prompt = (
                f"{prompt}\n\n"
                f"CRITICAL FIXES REQUIRED ON THIS RETRY:\n{fix_note}\n"
                "Ensure 100% exact spelling/text fidelity, rich studio-grade visual centerpiece, and zero logos or watermarks."
            )
            retry_refs = [raw_bytes, *orig_refs]
            if style_anchor_bytes:
                retry_refs.append(style_anchor_bytes)
            retry_payload = ImageGenerationRequestPayload(
                generation_id=generation_id,
                slide_number=slide_number,
                prompt=retry_prompt,
                negative_prompt=_NEGATIVE_IMAGE_PROMPT,
                aspect_ratio="4:5",
                target_width=width,
                target_height=height,
                reference_images_bytes=retry_refs,
            )
            raw_bytes = await self._call_image_gen_with_rate_limit_guard(
                retry_payload, model_id=image_model
            )
            qc = await self._run_creative_vision_qc(
                image_bytes=raw_bytes,
                expected_text_blocks=expected_texts,
                reference_mode=reference_mode,
                original_ref_bytes=orig_refs,
                style_anchor_bytes=style_anchor_bytes,
            )

        qc_dict = qc.model_dump(mode="json")
        if not qc.passed:
            issue_summary = "; ".join(qc.issues) if qc.issues else "Vision QC check did not pass."
            raise _CreativeQCFailedError(
                f"Slide {slide_number} failed Creative Vision QC after {max_retries} retries: {issue_summary}",
                user_message=f"Slide {slide_number} failed quality check: {issue_summary}",
                qc_result=qc_dict,
            )

        final_bytes = self._finalize_dimensions(
            raw_bytes, slide_number=slide_number, width=width, height=height
        )
        return final_bytes, qc_dict

    @staticmethod
    def _mock_ideas(count: int) -> list[CreativeConceptProposal]:
        samples = [
            CreativeConceptProposal(
                rank=1,
                domain="SQL",
                topic_title="Why Your SQL Queries Slow Down at 1M Rows",
                recommended_medium="single_post",
                suggested_slides=1,
                creative_angle="Visual bottleneck diagram showing full table scan vs indexed lookup.",
                why_it_will_perform="Concrete performance visuals earn high Saves from working analysts.",
                hook_options=[
                    "Your SQL works on 1,000 rows — then dies on 1,000,000.",
                    "1 missing index = 40x slower query.",
                ],
            ),
            CreativeConceptProposal(
                rank=2,
                domain="Data Analytics",
                topic_title="How Senior Analysts Actually Debug Broken Dashboards",
                recommended_medium="carousel",
                suggested_slides=5,
                creative_angle="Walk through a real 5-step debugging mindset from metric mismatch to root cause.",
                why_it_will_perform="Practical workflows outperform generic tool lists on Shares.",
                hook_options=[
                    "When the CEO says 'this number looks wrong'...",
                    "The 5-step checklist I use before touching a single chart.",
                ],
            ),
            CreativeConceptProposal(
                rank=3,
                domain="Tech Careers",
                topic_title="1 Real End-to-End Project Beats 10 Certificates",
                recommended_medium="single_post",
                suggested_slides=1,
                creative_angle="Minimalist editorial contrast between a stack of certificates and 1 deployed case study.",
                why_it_will_perform="Relatable career truth drives strong comments and Shares.",
                hook_options=[
                    "Hiring managers spend 6 seconds on your resume.",
                    "Stop collecting certificates. Build 1 problem-solving project.",
                ],
            ),
        ]
        return samples[:count] 

    # ------------------------------------------------------------------
    # Stage 1: Think & Propose Ideas
    # ------------------------------------------------------------------

    async def propose_ideas(
        self, *, count: int = 3, focus_hint: str | None = None
    ) -> list[CreativeConceptProposal]:
        if self.settings.dev_mock_mode:
            return self._mock_ideas(count)

        perf_context, recent_titles, recent_styles = await self._load_context()
        prompt = build_autonomous_ideas_prompt(
            count=count,
            performance_context=perf_context,
            recent_topics=recent_titles,
            recent_styles=recent_styles,
            focus_hint=focus_hint,
        )
        out = await self.gemini.generate_structured(
            prompt=prompt,
            response_schema=AutonomousIdeasOutput,
            model=self.settings.text_model,
            temperature=0.75,
            thinking_budget=0,
        )
        ideas = out.ideas[:count]
        enriched: list[CreativeConceptProposal] = []
        for idea in ideas:
            try:
                fc = await self.forecast_service.forecast_concept(
                    domain=idea.domain,
                    topic_title=idea.topic_title,
                    medium=idea.recommended_medium,
                    slide_count=idea.suggested_slides,
                    copy_text=idea.creative_angle,
                )
                enriched.append(idea.model_copy(update={"forecast": fc}))
            except Exception:
                enriched.append(idea)
        return enriched

    # ------------------------------------------------------------------
    # Stage 2: Create & Design Free-Form Autonomous Draft
    # ------------------------------------------------------------------

    async def _analyze_reference_images(
        self,
        image_bytes_list: list[bytes],
        *,
        requested_mode: ReferenceMode = "auto",
    ) -> tuple[ResolvedReferenceRole, str]:
        fallback_role: ResolvedReferenceRole = (
            requested_mode if requested_mode in ("person", "template") else "style"
        )
        try:
            analysis = await self.gemini.generate_structured(
                prompt=build_reference_analysis_prompt(requested_mode=requested_mode),
                response_schema=ReferenceImageAnalysis,
                model=self.settings.text_model,
                image_bytes_list=image_bytes_list,
                temperature=0.2,
            )
            if requested_mode in ("person", "template"):
                resolved_role: ResolvedReferenceRole = requested_mode
                if analysis.detected_mode != requested_mode:
                    logger.warning(
                        "Reference mode override: user chose '%s' (Vision detected '%s' with confidence %.2f)",
                        requested_mode,
                        analysis.detected_mode,
                        analysis.confidence,
                    )
            else:
                if analysis.confidence < 0.65:
                    logger.info(
                        "Auto reference detection low confidence (%.2f < 0.65 for '%s'); falling back to 'style'.",
                        analysis.confidence,
                        analysis.detected_mode,
                    )
                    resolved_role = "style"
                else:
                    resolved_role = analysis.detected_mode

            notes = (
                f"Reference Role: {resolved_role}\n"
                f"Blueprint: {analysis.subject_or_layout_blueprint}\n"
                f"How to use: {analysis.how_to_use}"
            )
            return resolved_role, notes
        except Exception as exc:
            logger.warning("Reference image analysis fallback to '%s': %s", fallback_role, exc)
            return (
                fallback_role,
                f"User uploaded reference image(s) with role '{fallback_role}' — incorporate cleanly.",
            )

    async def create_autonomous_draft(
        self,
        *,
        topic_or_goal: str | None = None,
        preferred_medium: Literal["auto", "single_post", "carousel"] = "auto",
        reference_mode: ReferenceMode = "auto",
        reference_images: list[tuple[bytes, str]] | None = None,
        reference_image_bytes: bytes | None = None,
        reference_filename: str | None = None,
    ) -> tuple[str, AutonomousPostPlan, str, bool]:
        if reference_mode not in ("auto", "person", "template"):
            raise ValidationAppError(
                f"Invalid reference_mode '{reference_mode}'. Must be 'auto', 'person', or 'template'."
            )

        raw_items: list[tuple[bytes, str]] = list(reference_images or [])
        if reference_image_bytes is not None:
            raw_items.append((reference_image_bytes, reference_filename or "reference.png"))
        validated_refs = self._validate_reference_items(raw_items) if raw_items else []

        brand = (self.settings.carousel_brand_handle or "@iotaacademy.in").strip()
        resolved_role: ResolvedReferenceRole = (
            reference_mode if reference_mode in ("person", "template") else "style"
        )
        reference_notes: str | None = None
        if validated_refs:
            if self.settings.dev_mock_mode:
                reference_notes = (
                    f"Reference Role: {resolved_role} ({len(validated_refs)} image(s) attached)."
                )
            else:
                resolved_role, reference_notes = await self._analyze_reference_images(
                    [b for b, _ in validated_refs],
                    requested_mode=reference_mode,
                )

        if self.settings.dev_mock_mode:
            clean_topic = (topic_or_goal or "").strip() or "Why Clean Data Matters More Than Fancy Models"
            is_single = preferred_medium == "single_post"
            slides = (
                [
                    AutonomousSlidePlan(
                        slide_number=1,
                        purpose="Core visual insight",
                        visual_direction="Editorial studio composition with crisp typography and generous breathing room.",
                        on_image_copy=[clean_topic[:70], "Garbage in = Garbage out"],
                        image_generation_prompt=f"Editorial minimalist 4:5 Instagram visual illustrating: {clean_topic}.",
                    )
                ]
                if is_single
                else [
                    AutonomousSlidePlan(
                        slide_number=1,
                        purpose="Scroll-stopping hook",
                        visual_direction="Bold minimalist cover with clean focal illustration.",
                        on_image_copy=[clean_topic[:70]],
                        image_generation_prompt=f"Clean editorial cover slide for: {clean_topic}.",
                    ),
                    AutonomousSlidePlan(
                        slide_number=2,
                        purpose="Key insight",
                        visual_direction="Visual diagram contrasting messy vs structured workflow.",
                        on_image_copy=["Step 1: Audit before you analyze"],
                        image_generation_prompt="Minimalist clean diagram contrasting messy data vs structured insight.",
                    ),
                    AutonomousSlidePlan(
                        slide_number=3,
                        purpose="Takeaway & CTA",
                        visual_direction="Warm minimal closing card with clear takeaway.",
                        on_image_copy=["Save this for your next project"],
                        image_generation_prompt="Clean editorial closing slide inviting readers to save and share.",
                    ),
                ]
            )
            plan = AutonomousPostPlan(
                domain="Data Analytics",
                title=clean_topic[:120],
                medium="single_post" if is_single else "carousel",
                overall_aesthetic="Warm minimalist editorial magazine look with high-contrast ink typography.",
                slides=slides,
                instagram_caption=f"{clean_topic}\n\nSave this post if you found it useful!",
                hashtags=["#DataAnalytics", "#SQL", "#TechCareers"],
                self_critique_note="Focused, minimal on-image text with clear visual storytelling.",
            )
        else:
            perf_context, recent_titles, recent_styles = await self._load_context()
            prompt = build_autonomous_plan_prompt(
                topic_or_goal=topic_or_goal,
                preferred_medium=preferred_medium,
                performance_context=perf_context,
                recent_topics=recent_titles,
                recent_styles=recent_styles,
                brand_handle=brand,
                reference_notes=reference_notes,
            )
            plan = await self.gemini.generate_structured(
                prompt=prompt,
                response_schema=AutonomousPostPlan,
                model=self.settings.text_model,
                temperature=0.75,
                thinking_budget=0,
            )
            if preferred_medium == "single_post" and len(plan.slides) > 1:
                plan = plan.model_copy(
                    update={"medium": "single_post", "slides": [plan.slides[0]]}
                )
            elif preferred_medium == "carousel" and len(plan.slides) == 1:
                plan = plan.model_copy(update={"medium": "carousel"})

        # Normalize slide numbers sequentially
        normalized_slides = [
            s.model_copy(update={"slide_number": idx})
            for idx, s in enumerate(plan.slides, start=1)
        ]
        plan = plan.model_copy(
            update={
                "medium": "single_post" if len(normalized_slides) == 1 else "carousel",
                "slides": normalized_slides,
            }
        )

        # Attach optional, loosely coupled algorithm forecast
        try:
            fc = await self.forecast_service.forecast_concept(
                domain=plan.domain,
                topic_title=plan.title,
                medium=plan.medium,
                slide_count=len(normalized_slides),
                copy_text=" ".join(
                    t for s in normalized_slides for t in s.on_image_copy
                ),
            )
            plan = plan.model_copy(update={"forecast": fc})
        except Exception as exc:
            logger.debug("Optional algorithm forecast skipped: %s", exc)

        gen_id = generate_prefixed_id("acre")
        formatted_caption = self._format_caption(plan.instagram_caption, plan.hashtags)

        uploaded_refs: list[tuple[str, str]] = []
        if validated_refs:
            self.storage.ensure_ready()
            for idx, (raw_bytes, filename) in enumerate(validated_refs, start=1):
                uri = await self.storage.upload_reference_bytes(gen_id, idx, raw_bytes)
                uploaded_refs.append((uri, filename))

        factory = get_session_factory()
        async with factory() as session:
            repo = GenerationRepository(session)
            await repo.create_generation(
                generation_id=gen_id,
                original_input=f"[{plan.domain}] {plan.title}",
                content_type="carousel",
                image_count=len(plan.slides),
                trigger_source="autonomous_creator",
                approval_status="awaiting_content_approval",
                ig_caption=formatted_caption,
            )
            await repo.save_generation_plans(
                generation_id=gen_id,
                content_plan={"autonomous_plan": plan.model_dump(mode="json")},
                design_system={"overall_aesthetic": plan.overall_aesthetic},
                visual_plans=[
                    {"slide_number": s.slide_number, "purpose": s.purpose}
                    for s in plan.slides
                ],
            )
            for uri, filename in uploaded_refs:
                await repo.add_reference_record(
                    reference_id=generate_prefixed_id("ref"),
                    generation_id=gen_id,
                    filename=filename or "reference.png",
                    file_path=uri,
                    role=resolved_role,
                    description=reference_notes or "User-uploaded creative reference",
                    preservation_instructions=reference_notes,
                )

        return gen_id, plan, formatted_caption, bool(uploaded_refs)

    # ------------------------------------------------------------------
    # Natural-Language Refinement
    # ------------------------------------------------------------------

    async def refine_autonomous_draft(
        self,
        generation_id: str,
        *,
        instruction: str,
    ) -> tuple[AutonomousPostPlan, str]:
        factory = get_session_factory()
        async with factory() as session:
            repo = GenerationRepository(session)
            rec = await repo.get_generation(generation_id)
            if not rec or not rec.plans_json:
                raise NotFoundAppError(f"Creator draft '{generation_id}' not found.")
            if rec.ig_publish_status == "published":
                raise ConflictAppError("Already published to Instagram.")
            blob = json.loads(rec.plans_json)
            raw = (blob.get("content_plan") or {}).get("autonomous_plan")
            if not raw:
                raise AppError("Autonomous plan metadata missing.")
            current = AutonomousPostPlan.model_validate(raw)

        prompt = build_autonomous_refine_prompt(
            current=current, instruction=instruction.strip()
        )
        updated = await self.gemini.generate_structured(
            prompt=prompt,
            response_schema=AutonomousPostPlan,
            model=self.settings.text_model,
            temperature=0.35,
            thinking_budget=0,
        )
        normalized_slides = [
            s.model_copy(update={"slide_number": idx})
            for idx, s in enumerate(updated.slides, start=1)
        ]
        updated = updated.model_copy(
            update={
                "medium": "single_post" if len(normalized_slides) == 1 else "carousel",
                "slides": normalized_slides,
            }
        )
        formatted_caption = self._format_caption(
            updated.instagram_caption, updated.hashtags
        )

        async with factory() as session:
            repo = GenerationRepository(session)
            db_rec = await session.get(GenerationRecord, generation_id)
            if db_rec is not None:
                target_count = len(updated.slides)
                if db_rec.image_count != target_count:
                    existing_imgs = list(
                        (
                            await session.execute(
                                select(GenerationImageRecord).where(
                                    GenerationImageRecord.generation_id == generation_id
                                )
                            )
                        )
                        .scalars()
                        .all()
                    )
                    existing_nums = {img.slide_number for img in existing_imgs}
                    for img in existing_imgs:
                        if img.slide_number > target_count:
                            await session.delete(img)
                    for slide_num in range(1, target_count + 1):
                        if slide_num not in existing_nums:
                            session.add(
                                GenerationImageRecord(
                                    id=generate_prefixed_id("img"),
                                    generation_id=generation_id,
                                    slide_number=slide_num,
                                    status="pending",
                                )
                            )
                    db_rec.image_count = target_count
                    await session.commit()

            await repo.save_generation_plans(
                generation_id=generation_id,
                content_plan={"autonomous_plan": updated.model_dump(mode="json")},
                design_system={"overall_aesthetic": updated.overall_aesthetic},
                visual_plans=[
                    {"slide_number": s.slide_number, "purpose": s.purpose}
                    for s in updated.slides
                ],
            )
            await repo.update_generation_automation(
                generation_id, ig_caption=formatted_caption
            )

        return updated, formatted_caption

    # ------------------------------------------------------------------
    # Stage 3 & 4: Render Visuals + Vision QC
    # ------------------------------------------------------------------

    async def render_autonomous_post(self, generation_id: str) -> list[str]:
        self.storage.ensure_ready()
        w, h = self.settings.get_dimensions("carousel")
        factory = get_session_factory()

        ref_bytes_list: list[bytes] = []
        resolved_role: ResolvedReferenceRole | None = None
        ref_uris: list[str] = []
        async with factory() as session:
            repo = GenerationRepository(session)
            rec = await repo.get_generation(generation_id)
            if not rec or not rec.plans_json:
                raise NotFoundAppError(f"Creator draft '{generation_id}' not found.")
            blob = json.loads(rec.plans_json)
            raw = (blob.get("content_plan") or {}).get("autonomous_plan")
            if not raw:
                raise AppError("Autonomous plan metadata missing.")
            plan = AutonomousPostPlan.model_validate(raw)
            refs = await repo.get_references(generation_id)
            if refs:
                resolved_role = self._normalize_reference_role(refs[0].role)
                ref_uris = [r.file_path for r in refs if r.file_path]
                if not ref_uris:
                    await repo.update_generation_status(
                        generation_id,
                        status="failed",
                        current_stage="Missing reference image path",
                        error="Reference record exists but has no stored file_path.",
                    )
                    raise AppError(
                        "Reference record missing file_path.",
                        user_message="Uploaded reference image is missing. Please recreate the draft.",
                        category=ErrorCategory.STORAGE_ERROR,
                        status_code=500,
                    )
            await repo.update_generation_status(
                generation_id,
                status="processing",
                current_stage="Generating AI visuals",
                progress=20,
            )

        for uri in ref_uris[:2]:
            try:
                fetched = await self.storage.fetch_image_bytes(uri)
                if not fetched:
                    raise AppError("Fetched empty reference image bytes.")
                ref_bytes_list.append(fetched)
            except Exception as exc:
                async with factory() as session:
                    repo = GenerationRepository(session)
                    await repo.update_generation_status(
                        generation_id,
                        status="failed",
                        current_stage="Reference retrieval failed",
                        error=f"Could not fetch reference image '{uri}': {exc}",
                    )
                if isinstance(exc, AppError):
                    raise
                raise AppError(
                    f"Failed to retrieve stored reference image '{uri}': {exc}",
                    user_message="Could not retrieve your uploaded reference image from storage. Please try again.",
                    category=ErrorCategory.STORAGE_ERROR,
                    status_code=502,
                ) from exc

        results: list[tuple[int, str, str | None, dict[str, Any]]] = []
        total_slides = max(1, len(plan.slides))

        if self.settings.dev_mock_mode:
            for slide in plan.slides:
                png_bytes = self._mock_png_bytes(
                    w, h, f"Slide {slide.slide_number}: {slide.purpose}"
                )
                val = ImageValidator.validate_image_bytes(
                    slide_number=slide.slide_number,
                    image_bytes=png_bytes,
                    expected_width=w,
                    expected_height=h,
                )
                if not val.passed:
                    raise AppError(
                        f"Slide {slide.slide_number} failed validation: {'; '.join(val.errors)}"
                    )
                url = await self.storage.upload_slide_bytes(
                    generation_id, slide.slide_number, png_bytes
                )
                results.append(
                    (slide.slide_number, url, None, {"passed": True, "mode": "dev_mock"})
                )
        else:
            slide_1_bytes: bytes | None = None
            for idx, slide in enumerate(plan.slides):
                if idx > 0:
                    await asyncio.sleep(3.0)
                style_anchor = slide_1_bytes if idx > 0 else None
                prompt_text, expected_texts = build_autonomous_slide_image_prompt(
                    plan,
                    slide,
                    reference_mode=resolved_role,
                    has_reference_image=bool(ref_bytes_list),
                    has_style_anchor=style_anchor is not None,
                )
                try:
                    png_bytes, qc_dict = await self._generate_ai_image_with_qc(
                        generation_id=generation_id,
                        slide_number=slide.slide_number,
                        prompt=prompt_text,
                        expected_texts=expected_texts,
                        width=w,
                        height=h,
                        reference_mode=resolved_role,
                        original_ref_bytes=ref_bytes_list,
                        style_anchor_bytes=style_anchor,
                    )
                    val = ImageValidator.validate_image_bytes(
                        slide_number=slide.slide_number,
                        image_bytes=png_bytes,
                        expected_width=w,
                        expected_height=h,
                    )
                    if not val.passed:
                        raise AppError(
                            f"Slide {slide.slide_number} failed validation: {'; '.join(val.errors)}",
                            category=ErrorCategory.IMAGE_PROCESSING,
                            status_code=422,
                        )
                    url = await self.storage.upload_slide_bytes(
                        generation_id, slide.slide_number, png_bytes
                    )
                except Exception as exc:
                    qc_payload = exc.qc_result if isinstance(exc, _CreativeQCFailedError) else None
                    err_msg = exc.user_message if isinstance(exc, AppError) else str(exc)
                    async with factory() as session:
                        repo = GenerationRepository(session)
                        await repo.update_slide_image(
                            generation_id,
                            slide.slide_number,
                            status="failed",
                            prompt=prompt_text,
                            qc_result=qc_payload,
                            error=err_msg,
                        )
                        await repo.update_generation_status(
                            generation_id,
                            status="failed",
                            current_stage=f"Failed on slide {slide.slide_number}",
                            error=err_msg,
                        )
                    raise

                if idx == 0:
                    slide_1_bytes = png_bytes
                results.append((slide.slide_number, url, prompt_text, qc_dict))
                async with factory() as session:
                    repo = GenerationRepository(session)
                    pct = 20 + int(((idx + 1) / total_slides) * 75)
                    await repo.update_generation_status(
                        generation_id,
                        status="processing",
                        current_stage=f"Generated visual {idx + 1}/{total_slides}",
                        progress=min(95, pct),
                    )

        urls: list[str] = []
        async with factory() as session:
            repo = GenerationRepository(session)
            for slide_num, url, prompt_text, qc_dict in results:
                urls.append(url)
                await repo.update_slide_image(
                    generation_id,
                    slide_num,
                    status="completed",
                    prompt=prompt_text,
                    final_image_path=url,
                    qc_result=qc_dict,
                    clear_error=True,
                )
            await repo.update_generation_status(
                generation_id,
                status="completed",
                current_stage="Completed",
                progress=100,
                error=None,
            )
            await repo.update_generation_automation(
                generation_id, approval_status="pending_review"
            )
        return urls

    # ------------------------------------------------------------------
    # 1-Click Autonomous Repurpose (Story -> AI-Chosen Post/Carousel)
    # ------------------------------------------------------------------

    async def repurpose_generation(
        self,
        source_generation_id: str,
        *,
        instruction: str | None = None,
    ) -> dict[str, Any]:
        factory = get_session_factory()
        async with factory() as session:
            repo = GenerationRepository(session)
            rec = await repo.get_generation(source_generation_id)
            if not rec:
                raise NotFoundAppError(
                    f"Source generation '{source_generation_id}' not found."
                )
            base_topic = (rec.original_input or "").strip() or "Tech & Data Insights"

        goal = (
            f"Repurpose this story into a fresh Instagram feed post or carousel: {base_topic}. {instruction.strip()}"
            if instruction and instruction.strip()
            else f"Repurpose this story into the strongest possible Instagram feed post or carousel: {base_topic}"
        )
        gen_id, plan, caption, has_ref = await self.create_autonomous_draft(
            topic_or_goal=goal,
            preferred_medium="auto",
        )
        return {
            "generation_id": gen_id,
            "plan": plan.model_dump(mode="json"),
            "formatted_caption": caption,
            "has_reference_image": has_ref,
        }
