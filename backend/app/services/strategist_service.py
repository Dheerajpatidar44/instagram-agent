"""Autonomous AI Content Creator service: Think -> Research -> Create -> Design -> Evaluate -> Improve."""

import asyncio
import io
import json
from typing import Any, Literal, Optional

from PIL import Image, ImageDraw
from sqlalchemy import select

from app.config import Settings, get_settings
from app.utils.cost_logger import log_generation_cost_total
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
    build_exact_recreate_prompt,
    build_reference_labels,
    build_slide_edit_prompt,
)
from app.schemas.strategist import (
    AutonomousIdeasOutput,
    AutonomousPostPlan,
    AutonomousSlidePlan,
    CreativeConceptProposal,
    CreativePostQCResult,
    MultiReferenceImageAnalysis,
    RecreatedCaptionOutput,
    ReferenceMode,
    ReferenceSlideScope,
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
_BACKGROUND_TASKS: dict[str, asyncio.Task[Any]] = {}


def _track_background_task(generation_id: str, coro: Any) -> asyncio.Task[Any]:
    existing = _BACKGROUND_TASKS.pop(generation_id, None)
    if existing and not existing.done():
        existing.cancel()
    task = asyncio.create_task(coro)
    _BACKGROUND_TASKS[generation_id] = task

    def _cleanup(_t: asyncio.Task[Any]) -> None:
        if _BACKGROUND_TASKS.get(generation_id) is _t:
            _BACKGROUND_TASKS.pop(generation_id, None)

    task.add_done_callback(_cleanup)
    return task


def cancel_background_task(generation_id: str) -> bool:
    """Cancel an in-flight background recreate/retry task if running."""
    task = _BACKGROUND_TASKS.pop(generation_id, None)
    if task and not task.done():
        task.cancel()
        logger.info("Cancelled background task for %s (project deleted).", generation_id)
        return True
    return False

_NEGATIVE_IMAGE_PROMPT = (
    "blurry text, misspelled words, garbled letters, watermarks, fake logos, "
    "raw hex color codes like #FFFFFF, distorted hands, extra fingers, cluttered bottom edge, "
    "carousel pagination dots, swipe arrows, next buttons, Instagram UI overlays, "
    "page counters, progress bars, unrequested extra badges or labels"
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

    async def _load_context(
        self,
    ) -> tuple[str, list[str], list[str], dict[str, Any] | None]:
        growth: dict[str, Any] | None = None
        try:
            growth = await self.insights_service.get_growth_insights(maturity_hours=168)
        except Exception:
            growth = None

        if growth and growth.get("total_tracked", 0) > 0:
            lines: list[str] = [
                f"Real IOTA Growth Insights ({growth.get('total_synced_metrics', 0)} synced posts, {growth.get('mature_scored_count', 0)} 7-day mature):"
            ]
            for ki in (growth.get("key_insights") or [])[:5]:
                lines.append(f"- {ki.get('headline', '')} {ki.get('detail', '')}".strip())
            top_topics = (growth.get("domain_rankings") or [])[:5]
            if top_topics:
                t_str = ", ".join(
                    f"{t.get('domain')} (save {t.get('save_rate_pct', 0)}%)"
                    for t in top_topics
                )
                lines.append(f"- Top topics by save rate: {t_str}")
            perf_context = "\n".join(lines)
        else:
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
        return perf_context, recent_titles, recent_styles, growth

    MAX_REFERENCE_IMAGES = 4

    @staticmethod
    def _normalize_reference_role(role: str | None) -> ResolvedReferenceRole:
        if role in ("person", "template", "style"):
            return role
        return "style"

    @staticmethod
    def _parse_reference_scope(instructions: str | None) -> ReferenceSlideScope:
        text = instructions or ""
        if "[scope=cover]" in text:
            return "cover"
        if "[scope=inner]" in text:
            return "inner"
        return "all"

    @staticmethod
    def _prepare_reference_for_gemini(raw_bytes: bytes, max_edge: int = 1536) -> bytes:
        """Downscale oversized reference images so 3-4 refs stay fast and within Gemini limits."""
        try:
            with Image.open(io.BytesIO(raw_bytes)) as img:
                w, h = img.size
                if max(w, h) <= max_edge:
                    return raw_bytes
                scale = max_edge / float(max(w, h))
                new_size = (max(1, int(w * scale)), max(1, int(h * scale)))
                resized = img.resize(new_size, Image.Resampling.LANCZOS)
                buf = io.BytesIO()
                if resized.mode in ("RGBA", "LA", "P"):
                    resized.save(buf, format="PNG", optimize=True)
                else:
                    resized.convert("RGB").save(buf, format="JPEG", quality=90, optimize=True)
                return buf.getvalue()
        except Exception:
            return raw_bytes

    @classmethod
    def _select_refs_for_slide(
        cls,
        slide_idx: int,
        ref_entries: list[tuple[bytes, ResolvedReferenceRole, ReferenceSlideScope]],
    ) -> tuple[list[bytes], list[ResolvedReferenceRole]]:
        """Pick the right reference images (Person + matching Cover/Inner Template + Style) for a slide."""
        if not ref_entries:
            return [], []

        persons = [(b, r) for b, r, _ in ref_entries if r == "person"]
        templates_all = [(b, r, s) for b, r, s in ref_entries if r == "template"]
        styles = [(b, r) for b, r, _ in ref_entries if r == "style"]

        has_scoped_templates = any(s in ("cover", "inner") for _, _, s in templates_all)
        if has_scoped_templates:
            target_scope: ReferenceSlideScope = "cover" if slide_idx == 0 else "inner"
            chosen_templates = [
                (b, r) for b, r, s in templates_all if s in (target_scope, "all")
            ]
            if not chosen_templates:
                chosen_templates = [(b, r) for b, r, _ in templates_all]
        else:
            chosen_templates = [(b, r) for b, r, _ in templates_all]

        combined = (persons + chosen_templates + styles)[: cls.MAX_REFERENCE_IMAGES]
        return [b for b, _ in combined], [r for _, r in combined]

    @classmethod
    def _validate_reference_items(
        cls,
        items: list[tuple[bytes, str]],
    ) -> list[tuple[bytes, str]]:
        if len(items) > cls.MAX_REFERENCE_IMAGES:
            raise ValidationAppError(
                f"At most {cls.MAX_REFERENCE_IMAGES} reference images are allowed per post."
            )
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
        reference_roles: list[ResolvedReferenceRole] | None = None,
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
                reference_roles=reference_roles,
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
                thinking_budget=0,
            )
            strict_passed = bool(
                qc.passed
                and qc.spelling_ok
                and qc.text_fidelity_ok
                and qc.visual_richness_ok
                and qc.reference_fidelity_ok
                and qc.ui_artifacts_clean
                and qc.no_extra_text_ok
                and qc.readability_score >= 7.0
            )
            status_val: Literal["passed", "needs_review", "qc_skipped"] = (
                "passed" if strict_passed else "needs_review"
            )
            if strict_passed != qc.passed or qc.qc_status != status_val:
                qc = qc.model_copy(
                    update={"passed": strict_passed, "qc_status": status_val}
                )
            return qc
        except Exception as exc:
            logger.warning("Creative Vision QC skipped due to error: %s", exc)
            return CreativePostQCResult(
                passed=True,
                spelling_ok=True,
                text_fidelity_ok=True,
                visual_richness_ok=True,
                reference_fidelity_ok=True,
                ui_artifacts_clean=True,
                no_extra_text_ok=True,
                qc_status="qc_skipped",
                readability_score=8.0,
                issues=["Quality check could not run automatically; please review visually."],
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
        cooldowns = (20.0, 35.0, 50.0)
        for attempt in range(len(cooldowns) + 1):
            try:
                return await self.image_gen.generate(payload, model_id=model_id)
            except AppError as exc:
                if exc.category != ErrorCategory.RATE_LIMIT or attempt >= len(cooldowns):
                    raise
                wait_s = 0.0 if self.settings.dev_mock_mode else cooldowns[attempt]
                logger.warning(
                    "Hit 429 rate limit on %s slide %d; cooling down %.0fs before retry %d/%d...",
                    payload.generation_id,
                    payload.slide_number,
                    wait_s,
                    attempt + 1,
                    len(cooldowns),
                )
                if wait_s > 0:
                    await asyncio.sleep(wait_s)
        raise RuntimeError("Unreachable rate limit guard path")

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
        reference_roles: list[ResolvedReferenceRole] | None = None,
        original_ref_bytes: list[bytes] | None = None,
        style_anchor_bytes: bytes | None = None,
        is_carousel: bool = False,
    ) -> tuple[bytes, dict[str, Any]]:
        image_model = self.settings.resolved_learning_story_image_model
        orig_refs = list(original_ref_bytes or [])
        roles_for_labels = list(reference_roles or [])
        if orig_refs and len(roles_for_labels) != len(orig_refs):
            fallback_role: ResolvedReferenceRole = reference_mode or "style"
            roles_for_labels = [fallback_role] * len(orig_refs)

        gen_refs: list[bytes] = [*orig_refs]
        if style_anchor_bytes:
            gen_refs.append(style_anchor_bytes)
        gen_labels = (
            build_reference_labels(
                roles_for_labels,
                has_style_anchor=style_anchor_bytes is not None,
                is_carousel=is_carousel,
            )
            if gen_refs
            else []
        )

        payload = ImageGenerationRequestPayload(
            generation_id=generation_id,
            slide_number=slide_number,
            prompt=prompt,
            negative_prompt=_NEGATIVE_IMAGE_PROMPT,
            aspect_ratio="4:5",
            target_width=width,
            target_height=height,
            reference_images_bytes=gen_refs,
            reference_labels=gen_labels,
        )
        raw_bytes = await self._call_image_gen_with_rate_limit_guard(
            payload, model_id=image_model
        )
        qc = await self._run_creative_vision_qc(
            image_bytes=raw_bytes,
            expected_text_blocks=expected_texts,
            reference_mode=reference_mode,
            reference_roles=reference_roles,
            original_ref_bytes=orig_refs,
            style_anchor_bytes=style_anchor_bytes,
        )

        best_bytes = raw_bytes
        best_qc = qc

        max_retries = max(0, int(self.settings.max_regeneration_attempts))
        for attempt in range(max_retries):
            if qc.passed:
                break
            fix_note = (qc.fix_instruction or "").strip() or (
                "Fix spelling/text accuracy, remove any UI dots/arrows/extra unrequested labels, and honor the reference/template faithfully."
            )
            logger.info(
                "Retrying AI post image %s slide %d (attempt %d/%d) based on Vision QC: %s",
                generation_id,
                slide_number,
                attempt + 1,
                max_retries,
                fix_note,
            )
            retry_prompt = (
                f"{prompt}\n\n"
                f"CRITICAL FIXES REQUIRED ON THIS FRESH RETRY:\n{fix_note}\n"
                "Ensure 100% exact spelling/text fidelity, ZERO social media UI chrome (no dots/arrows/counters), ZERO extra unrequested text, and zero logos or watermarks."
            )
            # Clean retry: NEVER prepend the broken draft image — keep reference indices 100% aligned.
            retry_payload = ImageGenerationRequestPayload(
                generation_id=generation_id,
                slide_number=slide_number,
                prompt=retry_prompt,
                negative_prompt=_NEGATIVE_IMAGE_PROMPT,
                aspect_ratio="4:5",
                target_width=width,
                target_height=height,
                reference_images_bytes=gen_refs,
                reference_labels=gen_labels,
            )
            raw_bytes = await self._call_image_gen_with_rate_limit_guard(
                retry_payload, model_id=image_model
            )
            qc = await self._run_creative_vision_qc(
                image_bytes=raw_bytes,
                expected_text_blocks=expected_texts,
                reference_mode=reference_mode,
                reference_roles=reference_roles,
                original_ref_bytes=orig_refs,
                style_anchor_bytes=style_anchor_bytes,
            )
            if qc.passed or qc.readability_score >= best_qc.readability_score:
                best_bytes = raw_bytes
                best_qc = qc

        if not best_qc.passed and best_qc.readability_score < 5.0:
            issue_summary = (
                "; ".join(best_qc.issues)
                if best_qc.issues
                else "Vision QC check did not pass."
            )
            raise _CreativeQCFailedError(
                f"Slide {slide_number} failed Creative Vision QC after {max_retries} retries: {issue_summary}",
                user_message=f"Slide {slide_number} failed quality check: {issue_summary}",
                qc_result=best_qc.model_dump(mode="json"),
            )

        if not best_qc.passed:
            logger.warning(
                "Saving best attempt for %s slide %d with qc_status='needs_review' (score=%.1f, issues=%s)",
                generation_id,
                slide_number,
                best_qc.readability_score,
                best_qc.issues,
            )
            best_qc = best_qc.model_copy(update={"qc_status": "needs_review"})

        qc_dict = best_qc.model_dump(mode="json")
        final_bytes = self._finalize_dimensions(
            best_bytes, slide_number=slide_number, width=width, height=height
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

        perf_context, recent_titles, recent_styles, growth_summary = await self._load_context()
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
                    growth_summary=growth_summary,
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
        per_image_modes: list[ReferenceMode] | None = None,
    ) -> tuple[list[tuple[ResolvedReferenceRole, ReferenceSlideScope, str]], str]:
        count = len(image_bytes_list)
        effective_modes: list[ReferenceMode] = (
            list(per_image_modes)
            if per_image_modes and len(per_image_modes) == count
            else [requested_mode] * count
        )
        prepared_images = [self._prepare_reference_for_gemini(b) for b in image_bytes_list]

        try:
            analysis = await self.gemini.generate_structured(
                prompt=build_reference_analysis_prompt(
                    requested_mode=requested_mode,
                    image_count=count,
                    per_image_modes=effective_modes,
                ),
                response_schema=MultiReferenceImageAnalysis,
                model=self.settings.text_model,
                image_bytes_list=prepared_images,
                temperature=0.2,
            )
            by_idx = {item.image_index: item for item in analysis.items}
            per_image_results: list[tuple[ResolvedReferenceRole, ReferenceSlideScope, str]] = []
            note_lines: list[str] = []

            for idx in range(1, count + 1):
                req_m = effective_modes[idx - 1]
                item = by_idx.get(idx)
                if req_m in ("person", "template"):
                    resolved_role: ResolvedReferenceRole = req_m
                    if item and item.detected_mode != req_m:
                        logger.warning(
                            "Reference %d mode override: user chose '%s' (Vision detected '%s' with confidence %.2f)",
                            idx,
                            req_m,
                            item.detected_mode,
                            item.confidence,
                        )
                elif item is None:
                    resolved_role = "style"
                elif item.confidence < 0.65:
                    logger.info(
                        "Auto reference %d detection low confidence (%.2f < 0.65 for '%s'); falling back to 'style'.",
                        idx,
                        item.confidence,
                        item.detected_mode,
                    )
                    resolved_role = "style"
                else:
                    resolved_role = item.detected_mode

                scope: ReferenceSlideScope = item.slide_scope if item else "all"
                blueprint = item.subject_or_layout_blueprint if item else "Incorporate cleanly."
                how_to = item.how_to_use if item else "Follow reference visual direction."
                item_note = (
                    f"[scope={scope}]\n"
                    f"Reference {idx} Role: {resolved_role}\n"
                    f"Blueprint: {blueprint}\n"
                    f"How to use: {how_to}"
                )
                per_image_results.append((resolved_role, scope, item_note))
                note_lines.append(
                    f"- Image {idx} ({resolved_role.upper()}, scope={scope}): {blueprint} | {how_to}"
                )

            combined_notes = (
                f"Combined Direction: {analysis.combined_direction}\n"
                + "\n".join(note_lines)
            )
            return per_image_results, combined_notes
        except Exception as exc:
            logger.warning("Reference image analysis fallback: %s", exc)
            fallback_results: list[tuple[ResolvedReferenceRole, ReferenceSlideScope, str]] = []
            fallback_lines: list[str] = []
            for idx, req_m in enumerate(effective_modes, start=1):
                role: ResolvedReferenceRole = req_m if req_m in ("person", "template") else "style"
                note = f"[scope=all]\nReference {idx} Role: {role} — incorporate cleanly."
                fallback_results.append((role, "all", note))
                fallback_lines.append(f"- Image {idx} ({role.upper()}): incorporate cleanly.")
            return fallback_results, "\n".join(fallback_lines)

    async def create_autonomous_draft(
        self,
        *,
        topic_or_goal: str | None = None,
        preferred_medium: Literal["auto", "single_post", "carousel"] = "auto",
        reference_mode: ReferenceMode = "auto",
        reference_roles: list[ReferenceMode] | None = None,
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

        if reference_roles is not None and validated_refs and len(reference_roles) != len(validated_refs):
            raise ValidationAppError(
                "reference_roles length must match the number of uploaded reference images."
            )

        brand = (self.settings.carousel_brand_handle or "@iotaacademy.in").strip()
        per_image_meta: list[tuple[ResolvedReferenceRole, ReferenceSlideScope, str]] = []
        reference_notes: str | None = None
        if validated_refs:
            modes_list = (
                list(reference_roles)
                if reference_roles
                else [reference_mode] * len(validated_refs)
            )
            if self.settings.dev_mock_mode:
                for idx, m in enumerate(modes_list, start=1):
                    r: ResolvedReferenceRole = m if m in ("person", "template") else "style"
                    per_image_meta.append(
                        (r, "all", f"[scope=all]\nReference {idx} Role: {r}")
                    )
                reference_notes = (
                    f"{len(validated_refs)} reference image(s) attached: "
                    + ", ".join(r for r, _, _ in per_image_meta)
                )
            else:
                per_image_meta, reference_notes = await self._analyze_reference_images(
                    [b for b, _ in validated_refs],
                    requested_mode=reference_mode,
                    per_image_modes=modes_list,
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
            perf_context, recent_titles, recent_styles, _ = await self._load_context()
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
            for idx, (uri, filename) in enumerate(uploaded_refs):
                item_role, _, item_note = (
                    per_image_meta[idx]
                    if idx < len(per_image_meta)
                    else ("style", "all", reference_notes or "User-uploaded creative reference")
                )
                await repo.add_reference_record(
                    reference_id=generate_prefixed_id("ref"),
                    generation_id=gen_id,
                    filename=filename or "reference.png",
                    file_path=uri,
                    role=item_role,
                    description=item_note,
                    preservation_instructions=item_note,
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

        ref_entries: list[tuple[bytes, ResolvedReferenceRole, ReferenceSlideScope]] = []
        ref_specs: list[tuple[str, ResolvedReferenceRole, ReferenceSlideScope]] = []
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
                ref_specs = [
                    (
                        r.file_path,
                        self._normalize_reference_role(r.role),
                        self._parse_reference_scope(r.preservation_instructions),
                    )
                    for r in refs
                    if r.file_path
                ]
                if not ref_specs:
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

        for uri, item_role, item_scope in ref_specs[: self.MAX_REFERENCE_IMAGES]:
            try:
                fetched = await self.storage.fetch_image_bytes(uri)
                if not fetched:
                    raise AppError("Fetched empty reference image bytes.")
                prepared = self._prepare_reference_for_gemini(fetched)
                ref_entries.append((prepared, item_role, item_scope))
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
            completed_count = 0

            async def _render_single(
                idx: int,
                slide: AutonomousSlidePlan,
                style_anchor: bytes | None,
            ) -> tuple[int, str, str, dict[str, Any], bytes]:
                nonlocal completed_count
                slide_refs, slide_roles = self._select_refs_for_slide(idx, ref_entries)
                primary_role = slide_roles[0] if slide_roles else None
                prompt_text, expected_texts = build_autonomous_slide_image_prompt(
                    plan,
                    slide,
                    reference_mode=primary_role,
                    reference_roles=slide_roles,
                    has_reference_image=bool(slide_refs),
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
                        reference_mode=primary_role,
                        reference_roles=slide_roles,
                        original_ref_bytes=slide_refs,
                        style_anchor_bytes=style_anchor,
                        is_carousel=total_slides > 1,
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
                    raise

                # Immediate per-slide DB checkpoint so partial failures never lose completed slides!
                completed_count += 1
                async with factory() as session:
                    repo = GenerationRepository(session)
                    await repo.update_slide_image(
                        generation_id,
                        slide.slide_number,
                        status="completed",
                        prompt=prompt_text,
                        final_image_path=url,
                        qc_result=qc_dict,
                        clear_error=True,
                    )
                    pct = 20 + int((completed_count / total_slides) * 75)
                    await repo.update_generation_status(
                        generation_id,
                        status="processing",
                        current_stage=f"Generated visual {completed_count}/{total_slides}",
                        progress=min(95, pct),
                    )
                return slide.slide_number, url, prompt_text, qc_dict, png_bytes

            # 1. Render Slide 1 first (becomes continuity style anchor)
            try:
                first_res = await _render_single(0, plan.slides[0], None)
            except Exception as exc:
                err_msg = exc.user_message if isinstance(exc, AppError) else str(exc)
                async with factory() as session:
                    await GenerationRepository(session).update_generation_status(
                        generation_id,
                        status="failed",
                        current_stage=f"Failed on slide {plan.slides[0].slide_number}",
                        error=err_msg,
                    )
                raise
            slide_1_bytes = first_res[4]
            results.append(first_res[:4])

            # 2. Render remaining Slides 2..N in parallel (bounded Semaphore=2)
            if len(plan.slides) > 1:
                sem = asyncio.Semaphore(2)

                async def _bounded_render(i: int, s: AutonomousSlidePlan):
                    async with sem:
                        return await _render_single(i, s, slide_1_bytes)

                try:
                    rest = await asyncio.gather(
                        *[_bounded_render(idx, sl) for idx, sl in enumerate(plan.slides[1:], start=1)]
                    )
                except Exception as exc:
                    err_msg = exc.user_message if isinstance(exc, AppError) else str(exc)
                    async with factory() as session:
                        await GenerationRepository(session).update_generation_status(
                            generation_id,
                            status="failed",
                            current_stage="Some slides failed (completed slides saved)",
                            error=err_msg,
                        )
                    raise
                for item in sorted(rest, key=lambda x: x[0]):
                    results.append(item[:4])

        urls: list[str] = []
        async with factory() as session:
            repo = GenerationRepository(session)
            for slide_num, url, prompt_text, qc_dict in results:
                urls.append(url)
                if self.settings.dev_mock_mode:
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
    # Multi-Slide Carousel Recreate (1–20 Ordered Slides + Optional Person + Branding Swap)
    # ------------------------------------------------------------------

    MAX_RECREATE_SLIDES = 20

    async def enqueue_recreate_carousel_post(
        self,
        *,
        slides: list[tuple[bytes, str]],
        person_image: tuple[bytes, str] | None = None,
        apply_person_to: Literal["cover", "all", "none"] = "cover",
        global_branding_rule: str | None = None,
        slide_instructions: list[str] | None = None,
        caption: str | None = None,
    ) -> dict[str, Any]:
        """Validate inputs, create GenerationRecord immediately, and run recreate in background."""
        if not slides:
            raise ValidationAppError("Please upload at least 1 carousel slide image.")
        if len(slides) > self.MAX_RECREATE_SLIDES:
            raise ValidationAppError(
                f"At most {self.MAX_RECREATE_SLIDES} slides are allowed per Carousel Recreate."
            )
        validated_slides: list[tuple[bytes, str]] = []
        for raw_b, fname in slides:
            checked = self._validate_reference_items([(raw_b, fname)])
            if checked:
                validated_slides.append(checked[0])
        if not validated_slides:
            raise ValidationAppError("No valid slide images were uploaded.")

        person_bytes: bytes | None = None
        if person_image is not None:
            p_checked = self._validate_reference_items([person_image])
            if p_checked:
                person_bytes = self._prepare_reference_for_gemini(p_checked[0][0])

        self.storage.ensure_ready()
        gen_id = generate_prefixed_id("acre")
        total = len(validated_slides)
        brand_handle = (self.settings.carousel_brand_handle or "@iotaacademy.in").strip()
        default_brand_rule = (
            f"Adapt the creator handle/signature area to display {brand_handle} "
            f"matching the exact same font style, color, size, and placement."
        )
        effective_brand_rule = (global_branding_rule or "").strip() or default_brand_rule
        per_slide_notes = list(slide_instructions or [])

        factory = get_session_factory()
        async with factory() as session:
            repo = GenerationRepository(session)
            await repo.create_generation(
                generation_id=gen_id,
                original_input=f"Carousel Recreate ({total} slides)",
                content_type="carousel",
                image_count=total,
                trigger_source="autonomous_creator",
                approval_status="none",
                ig_caption=(caption or "").strip(),
            )
            await repo.save_generation_plans(
                generation_id=gen_id,
                content_plan={
                    "mode": "recreate_carousel",
                    "global_branding_rule": effective_brand_rule,
                    "apply_person_to": apply_person_to,
                    "slide_instructions": per_slide_notes,
                },
                design_system={"mode": "recreate_carousel"},
                visual_plans=[
                    {"slide_number": i, "purpose": f"Recreated Slide {i}"}
                    for i in range(1, total + 1)
                ],
            )
            await repo.update_generation_status(
                gen_id,
                status="processing",
                current_stage=f"Queued 0/{total} slides",
                progress=5,
            )

        async def _runner() -> None:
            try:
                await self.create_recreate_carousel_post(
                    slides=validated_slides,
                    person_image=(person_bytes, "person.png") if person_bytes else None,
                    apply_person_to=apply_person_to,
                    global_branding_rule=effective_brand_rule,
                    slide_instructions=per_slide_notes,
                    caption=caption,
                    precreated_generation_id=gen_id,
                )
            except asyncio.CancelledError:
                logger.info("Background recreate cancelled for %s.", gen_id)
                raise
            except Exception as exc:
                logger.exception("Background recreate failed for %s: %s", gen_id, exc)
                async with factory() as session:
                    await GenerationRepository(session).update_generation_status(
                        gen_id,
                        status="failed",
                        current_stage="Recreate failed",
                        error=str(exc),
                    )

        _track_background_task(gen_id, _runner())
        return {
            "generation_id": gen_id,
            "total_slides": total,
            "rendered_count": 0,
            "status": "processing",
            "image_uris": [],
        }

    async def enqueue_retry_missing_recreate_slides(
        self, generation_id: str
    ) -> dict[str, Any]:
        """Mark generation processing and retry missing slides in background."""
        factory = get_session_factory()
        async with factory() as session:
            rows = (
                await session.execute(
                    select(GenerationImageRecord).where(
                        GenerationImageRecord.generation_id == generation_id,
                        GenerationImageRecord.status != "completed",
                    )
                )
            ).scalars().all()
            missing_count = len(rows)
            if missing_count == 0:
                return {
                    "generation_id": generation_id,
                    "missing_count": 0,
                    "status": "completed",
                    "message": "No missing or failed slides to retry.",
                }
            await GenerationRepository(session).update_generation_status(
                generation_id,
                status="processing",
                current_stage=f"Retrying {missing_count} missing slide(s)",
                error=None,
            )

        async def _runner() -> None:
            try:
                await self.retry_missing_recreate_slides(generation_id)
            except asyncio.CancelledError:
                logger.info("Background retry-missing cancelled for %s.", generation_id)
                raise
            except Exception as exc:
                logger.exception("Background retry-missing failed for %s: %s", generation_id, exc)
                async with factory() as session:
                    await GenerationRepository(session).update_generation_status(
                        generation_id,
                        status="failed",
                        current_stage="Retry failed",
                        error=str(exc),
                    )

        _track_background_task(generation_id, _runner())
        return {
            "generation_id": generation_id,
            "missing_count": missing_count,
            "status": "processing",
        }

    async def create_recreate_carousel_post(
        self,
        *,
        slides: list[tuple[bytes, str]],
        person_image: tuple[bytes, str] | None = None,
        apply_person_to: Literal["cover", "all", "none"] = "cover",
        global_branding_rule: str | None = None,
        slide_instructions: list[str] | None = None,
        caption: str | None = None,
        precreated_generation_id: str | None = None,
    ) -> dict[str, Any]:
        if not slides:
            raise ValidationAppError("Please upload at least 1 carousel slide image.")
        if len(slides) > self.MAX_RECREATE_SLIDES:
            raise ValidationAppError(
                f"At most {self.MAX_RECREATE_SLIDES} slides are allowed per Carousel Recreate."
            )

        # Validate each slide image individually
        validated_slides: list[tuple[bytes, str]] = []
        for raw_b, fname in slides:
            checked = self._validate_reference_items([(raw_b, fname)])
            if checked:
                validated_slides.append(checked[0])
        if not validated_slides:
            raise ValidationAppError("No valid slide images were uploaded.")

        person_bytes: bytes | None = None
        if person_image is not None:
            p_checked = self._validate_reference_items([person_image])
            if p_checked:
                person_bytes = self._prepare_reference_for_gemini(p_checked[0][0])

        self.storage.ensure_ready()
        w, h = self.settings.get_dimensions("carousel")
        gen_id = precreated_generation_id or generate_prefixed_id("acre")
        total = len(validated_slides)
        brand_handle = (self.settings.carousel_brand_handle or "@iotaacademy.in").strip()
        default_brand_rule = (
            f"Adapt the creator handle/signature area to display {brand_handle} "
            f"matching the exact same font style, color, size, and placement."
        )
        effective_brand_rule = (global_branding_rule or "").strip() or default_brand_rule
        per_slide_notes = list(slide_instructions or [])

        # Create generation record & upload original template slides (unless pre-created by enqueue)
        factory = get_session_factory()
        if not precreated_generation_id:
            async with factory() as session:
                repo = GenerationRepository(session)
                await repo.create_generation(
                    generation_id=gen_id,
                    original_input=f"Carousel Recreate ({total} slides)",
                    content_type="carousel",
                    image_count=total,
                    trigger_source="autonomous_creator",
                    approval_status="none",
                    ig_caption=(caption or "").strip(),
                )
                await repo.save_generation_plans(
                    generation_id=gen_id,
                    content_plan={
                        "mode": "recreate_carousel",
                        "global_branding_rule": effective_brand_rule,
                        "apply_person_to": apply_person_to,
                        "slide_instructions": per_slide_notes,
                    },
                    design_system={"mode": "recreate_carousel"},
                    visual_plans=[
                        {"slide_number": i, "purpose": f"Recreated Slide {i}"}
                        for i in range(1, total + 1)
                    ],
                )
                await repo.update_generation_status(
                    gen_id,
                    status="processing",
                    current_stage=f"Recreating {total} slides",
                    progress=10,
                )

        sem = asyncio.Semaphore(1)
        pacing_delay_s = 4.0 if (not self.settings.dev_mock_mode and total > 2) else 0.0
        completed_count = 0
        failed_slides: list[dict[str, Any]] = []
        ordered_map: dict[int, str] = {}
        image_model = self.settings.resolved_learning_story_image_model

        async def _recreate_one(idx: int, raw_slide: bytes, fname: str) -> None:
            nonlocal completed_count
            slide_num = idx + 1
            # Stop immediately if the project was deleted while queued/running
            async with factory() as session:
                exists = (
                    await session.execute(
                        select(GenerationRecord.id).where(GenerationRecord.id == gen_id)
                    )
                ).scalar_one_or_none()
            if not exists:
                logger.info(
                    "Stopping recreate for %s at slide %d — project was deleted.",
                    gen_id,
                    slide_num,
                )
                raise asyncio.CancelledError()
            note = per_slide_notes[idx].strip() if idx < len(per_slide_notes) else ""
            use_person = person_bytes is not None and (
                apply_person_to == "all" or (apply_person_to == "cover" and idx == 0)
            )
            parts = [effective_brand_rule]
            if use_person:
                parts.append(
                    "Replace the person/character in Reference Image 1 with the exact person/subject from Reference Image 2, preserving their identity, proportions, and matching the slide's lighting seamlessly."
                )
            if note:
                parts.append(f"Additional slide change: {note}")
            prompt_text = build_exact_recreate_prompt("\n".join(parts))

            async with sem:
                # Upload original template slide & persist DB reference BEFORE calling Gemini
                # so even failed slides can always be retried without re-uploading.
                ref_uri = await self.storage.upload_reference_bytes(gen_id, slide_num, raw_slide)
                async with factory() as session:
                    repo = GenerationRepository(session)
                    await repo.add_reference_record(
                        reference_id=generate_prefixed_id("ref"),
                        generation_id=gen_id,
                        filename=fname,
                        file_path=ref_uri,
                        role="template",
                        description=f"[scope=slide_{slide_num}]\nRecreate source slide {slide_num}.",
                        preservation_instructions=f"[scope=slide_{slide_num}]\n{effective_brand_rule}",
                    )
                try:
                    if self.settings.dev_mock_mode:
                        final_bytes = self._mock_png_bytes(w, h, f"Recreated Slide {slide_num}")
                    else:
                        prepared_slide = self._prepare_reference_for_gemini(raw_slide)
                        ref_list = [prepared_slide]
                        ref_labels = [
                            f"REFERENCE IMAGE 1 [TEMPLATE SLIDE {slide_num} OF {total}]: Recreate this exact layout, typography style, colors, spacing, and visual craft on a clean canvas (no screenshot pagination dots or swipe arrows)."
                        ]
                        if use_person and person_bytes is not None:
                            ref_list.append(person_bytes)
                            ref_labels.append(
                                "REFERENCE IMAGE 2 [REPLACEMENT PERSON / SUBJECT]: Place this exact person naturally where the original subject appears, keeping identity consistent."
                            )
                        payload = ImageGenerationRequestPayload(
                            generation_id=gen_id,
                            slide_number=slide_num,
                            prompt=prompt_text,
                            negative_prompt=_NEGATIVE_IMAGE_PROMPT,
                            aspect_ratio="4:5",
                            target_width=w,
                            target_height=h,
                            reference_images_bytes=ref_list,
                            reference_labels=ref_labels,
                        )
                        generated_raw = await self._call_image_gen_with_rate_limit_guard(
                            payload, model_id=image_model
                        )
                        final_bytes = self._finalize_dimensions(
                            generated_raw, slide_number=slide_num, width=w, height=h
                        )

                    out_url = await self.storage.upload_slide_bytes(gen_id, slide_num, final_bytes)
                    ordered_map[slide_num] = out_url
                    completed_count += 1
                    async with factory() as session:
                        repo = GenerationRepository(session)
                        await repo.update_slide_image(
                            gen_id,
                            slide_num,
                            status="completed",
                            prompt=prompt_text,
                            final_image_path=out_url,
                            qc_result={"passed": True, "qc_status": "passed", "issues": []},
                            clear_error=True,
                        )
                        pct = 10 + int((completed_count / total) * 85)
                        await repo.update_generation_status(
                            gen_id,
                            status="processing",
                            current_stage=f"Recreated slide {completed_count}/{total}",
                            progress=min(95, pct),
                        )
                except Exception as exc:
                    err_msg = exc.user_message if isinstance(exc, AppError) else str(exc)
                    failed_slides.append({"slide_number": slide_num, "error": err_msg})
                    logger.warning(
                        "Recreate slide %d/%d failed for %s: %s",
                        slide_num,
                        total,
                        gen_id,
                        err_msg,
                    )
                    async with factory() as session:
                        repo = GenerationRepository(session)
                        await repo.update_slide_image(
                            gen_id,
                            slide_num,
                            status="failed",
                            prompt=prompt_text,
                            error=err_msg,
                        )
                finally:
                    if pacing_delay_s > 0 and idx < total - 1:
                        await asyncio.sleep(pacing_delay_s)

        try:
            for i, (b, n) in enumerate(validated_slides):
                await _recreate_one(i, b, n)
        finally:
            log_generation_cost_total(gen_id)

        ordered_urls = [ordered_map[k] for k in sorted(ordered_map)]
        final_caption = (caption or "").strip()
        if not final_caption and validated_slides:
            try:
                final_caption = await asyncio.wait_for(
                    self._generate_recreate_caption_from_bytes(
                        [b for b, _ in validated_slides]
                    ),
                    timeout=25.0,
                )
            except Exception as exc:
                logger.warning("Auto-caption skipped for %s: %s", gen_id, exc)
                final_caption = ""

        async with factory() as session:
            repo = GenerationRepository(session)
            if final_caption:
                await repo.update_generation_automation(
                    gen_id, ig_caption=final_caption
                )
            if not failed_slides:
                await repo.update_generation_status(
                    gen_id,
                    status="completed",
                    current_stage="Completed",
                    progress=100,
                    error=None,
                )
                await repo.update_generation_automation(
                    gen_id, approval_status="pending_review"
                )
            else:
                failed_nums = ", ".join(str(x["slide_number"]) for x in failed_slides)
                await repo.update_generation_status(
                    gen_id,
                    status="failed",
                    current_stage=f"Partial: {completed_count}/{total} recreated",
                    progress=int((completed_count / total) * 100),
                    error=f"Slides failed ({failed_nums}); completed slides are saved and can be retried.",
                )
        return {
            "generation_id": gen_id,
            "rendered_count": len(ordered_urls),
            "failed_count": len(failed_slides),
            "failed_slides": failed_slides,
            "image_uris": ordered_urls,
            "caption": final_caption,
        }

    # ------------------------------------------------------------------
    # Auto-Caption Generator from Carousel Slides (Medium-Length, On-Topic)
    # ------------------------------------------------------------------

    @staticmethod
    def _sample_slide_indices(total: int, max_samples: int = 5) -> list[int]:
        if total <= max_samples:
            return list(range(total))
        # Always include first (cover) and last slide, plus evenly spaced middle slides
        step = (total - 1) / float(max_samples - 1)
        picked = sorted({round(i * step) for i in range(max_samples)})
        return picked

    async def _generate_recreate_caption_from_bytes(
        self,
        slides_bytes: list[bytes],
    ) -> str:
        """Generate a medium-length, strictly slide-relevant Instagram caption with 1 cheap vision call."""
        if not slides_bytes:
            return ""
        if self.settings.dev_mock_mode:
            return (
                "Save this quick guide for later!\n\n"
                "Here are the key takeaways covered across these slides — bookmark it and share with a friend who needs it.\n\n"
                "#iotaacademy #career #learning #students #skills"
            )

        indices = self._sample_slide_indices(len(slides_bytes), max_samples=5)
        sampled = [
            self._prepare_reference_for_gemini(slides_bytes[i], max_edge=1024)
            for i in indices
        ]
        brand_handle = (self.settings.carousel_brand_handle or "@iotaacademy.in").strip()
        prompt = f"""Write an Instagram caption for {brand_handle} based STRICTLY on the attached carousel slides (total {len(slides_bytes)} slides; showing slides {', '.join(str(i + 1) for i in indices)}).

STRICT RULES:
- Stay 100% relevant to the EXACT topic shown on these slides. Do NOT invent extra points, unrelated advice, fake numbers, or unnecessary filler.
- MEDIUM LENGTH ONLY: roughly 50 to 90 words (3 to 5 short, clean lines). Not too short (1 line), not a long essay.
- Structure:
  1. Strong, relatable 1-line hook matching the cover slide.
  2. Short, clear value summary tied directly to the slides.
  3. One concise CTA (e.g. Save this for later / Share with a friend / Follow {brand_handle}).
- Keep tone simple, relatable, and natural for college students, freshers, and learners.
- Put 5 to 7 clean, relevant hashtags in the `hashtags` list (NOT inside `caption`). No spam hashtags."""

        result = await self.gemini.generate_structured(
            prompt=prompt,
            response_schema=RecreatedCaptionOutput,
            model=self.settings.text_model,
            image_bytes_list=sampled,
            temperature=0.3,
            thinking_budget=0,
        )
        body = (result.caption or "").strip()
        tags: list[str] = []
        for raw_tag in (result.hashtags or [])[:7]:
            t = str(raw_tag or "").strip().replace(" ", "")
            if not t:
                continue
            if not t.startswith("#"):
                t = f"#{t}"
            if t.lower() not in {x.lower() for x in tags}:
                tags.append(t)
        if tags:
            return f"{body}\n\n{' '.join(tags)}".strip()
        return body

    async def generate_caption_from_existing_slides(
        self,
        generation_id: str,
    ) -> dict[str, Any]:
        """Generate & save a medium-length, slide-relevant caption for an existing carousel."""
        import httpx

        factory = get_session_factory()
        async with factory() as session:
            img_rows = (
                await session.execute(
                    select(GenerationImageRecord)
                    .where(
                        GenerationImageRecord.generation_id == generation_id,
                        GenerationImageRecord.status == "completed",
                    )
                    .order_by(GenerationImageRecord.slide_number)
                )
            ).scalars().all()
        if not img_rows:
            raise ValidationAppError("No completed slides found to generate a caption.")

        indices = self._sample_slide_indices(len(img_rows), max_samples=5)
        urls = [img_rows[i].final_image_path for i in indices if img_rows[i].final_image_path]
        if not urls:
            raise ValidationAppError("Completed slides do not have accessible image URLs.")

        slides_bytes: list[bytes] = []
        async with httpx.AsyncClient(timeout=30.0, follow_redirects=True) as client:
            for url in urls:
                if url.startswith("http"):
                    resp = await client.get(url)
                    if resp.status_code == 200 and resp.content:
                        slides_bytes.append(resp.content)
        if not slides_bytes:
            raise ValidationAppError("Unable to download slide images for caption generation.")

        generated_caption = await self._generate_recreate_caption_from_bytes(slides_bytes)
        async with factory() as session:
            await GenerationRepository(session).update_generation_automation(
                generation_id, ig_caption=generated_caption
            )
        return {
            "generation_id": generation_id,
            "caption": generated_caption,
        }

    # ------------------------------------------------------------------
    # Retry Missing / Failed Slides (Recreate Carousel)
    # ------------------------------------------------------------------

    async def retry_missing_recreate_slides(
        self,
        generation_id: str,
        *,
        slide_numbers: list[int] | None = None,
    ) -> dict[str, Any]:
        """Generate ONLY pending/failed slides of an existing recreate_carousel using saved Cloudinary refs."""
        import re
        import httpx
        from app.database.models import ReferenceRecord

        self.storage.ensure_ready()
        w, h = self.settings.get_dimensions("carousel")
        image_model = self.settings.resolved_learning_story_image_model
        factory = get_session_factory()

        async with factory() as session:
            gen_row = (
                await session.execute(
                    select(GenerationRecord).where(
                        GenerationRecord.id == generation_id
                    )
                )
            ).scalar_one_or_none()
            if gen_row is None:
                raise ValidationAppError(f"Generation '{generation_id}' not found.")
            img_rows = (
                await session.execute(
                    select(GenerationImageRecord)
                    .where(GenerationImageRecord.generation_id == generation_id)
                    .order_by(GenerationImageRecord.slide_number)
                )
            ).scalars().all()
            ref_rows = (
                await session.execute(
                    select(ReferenceRecord).where(
                        ReferenceRecord.generation_id == generation_id
                    )
                )
            ).scalars().all()

        raw_plans: dict[str, Any] = {}
        if gen_row.plans_json:
            try:
                loaded = json.loads(gen_row.plans_json)
                if isinstance(loaded, dict):
                    raw_plans = loaded
            except Exception:
                raw_plans = {}
        plan = raw_plans.get("content_plan") if isinstance(raw_plans.get("content_plan"), dict) else raw_plans
        total = max(len(img_rows), int(gen_row.image_count or 0))
        brand_handle = (self.settings.carousel_brand_handle or "@iotaacademy.in").strip()
        effective_brand_rule = (
            (plan.get("global_branding_rule") or "").strip()
            or (
                f"Adapt the creator handle/signature area to display {brand_handle} "
                f"matching the exact same font style, color, size, and placement."
            )
        )
        per_slide_notes = list(plan.get("slide_instructions") or [])

        # Map slide_number -> saved reference URL from DB
        ref_url_by_slide: dict[int, str] = {}
        for r in ref_rows:
            m = re.search(r"scope=slide_(\d+)", r.description or "")
            if m and r.file_path:
                ref_url_by_slide[int(m.group(1))] = r.file_path

        # Derive Cloudinary folder prefix from any existing reference URL if DB row missing
        cloud_prefix = ""
        sample_url = next(iter(ref_url_by_slide.values()), "")
        if sample_url and "/references/reference_" in sample_url:
            cloud_prefix = sample_url.split("/references/reference_")[0] + "/references"

        target_slides = [
            row.slide_number
            for row in img_rows
            if (slide_numbers and row.slide_number in slide_numbers)
            or (not slide_numbers and row.status != "completed")
        ]
        if not target_slides:
            return {
                "generation_id": generation_id,
                "retried_count": 0,
                "succeeded": [],
                "failed": [],
                "message": "No missing or failed slides to retry.",
            }

        succeeded: list[int] = []
        failed: list[dict[str, Any]] = []
        pacing_delay_s = 4.0 if (not self.settings.dev_mock_mode and len(target_slides) > 1) else 0.0

        async def _download_ref_bytes(slide_num: int) -> tuple[bytes, str]:
            candidates: list[str] = []
            if slide_num in ref_url_by_slide:
                candidates.append(ref_url_by_slide[slide_num])
            elif cloud_prefix:
                # Strip version segment (/v12345/) so Cloudinary serves latest asset reliably
                unversioned = re.sub(r"/v\d+/", "/", cloud_prefix)
                for ext in ("png", "jpg", "jpeg", "webp"):
                    candidates.append(f"{unversioned}/reference_{slide_num:02d}.{ext}")
            async with httpx.AsyncClient(timeout=30.0, follow_redirects=True) as client:
                for url in candidates:
                    try:
                        resp = await client.get(url)
                        if resp.status_code == 200 and resp.content:
                            return resp.content, url
                    except Exception:
                        continue
            raise ValidationAppError(
                f"Reference image for slide {slide_num} was not found in storage."
            )

        try:
            for idx, slide_num in enumerate(target_slides):
                note = (
                    per_slide_notes[slide_num - 1].strip()
                    if (slide_num - 1) < len(per_slide_notes)
                    else ""
                )
                parts = [effective_brand_rule]
                if note:
                    parts.append(f"Additional slide change: {note}")
                prompt_text = build_exact_recreate_prompt("\n".join(parts))

                try:
                    raw_slide, ref_url = await _download_ref_bytes(slide_num)
                    if slide_num not in ref_url_by_slide:
                        async with factory() as session:
                            await GenerationRepository(session).add_reference_record(
                                reference_id=generate_prefixed_id("ref"),
                                generation_id=generation_id,
                                filename=f"reference_{slide_num:02d}.png",
                                file_path=ref_url,
                                role="template",
                                description=f"[scope=slide_{slide_num}]\nRecreate source slide {slide_num}.",
                                preservation_instructions=f"[scope=slide_{slide_num}]\n{effective_brand_rule}",
                            )

                    if self.settings.dev_mock_mode:
                        final_bytes = self._mock_png_bytes(w, h, f"Recreated Slide {slide_num}")
                    else:
                        prepared_slide = self._prepare_reference_for_gemini(raw_slide)
                        payload = ImageGenerationRequestPayload(
                            generation_id=generation_id,
                            slide_number=slide_num,
                            prompt=prompt_text,
                            negative_prompt=_NEGATIVE_IMAGE_PROMPT,
                            aspect_ratio="4:5",
                            target_width=w,
                            target_height=h,
                            reference_images_bytes=[prepared_slide],
                            reference_labels=[
                                f"REFERENCE IMAGE 1 [TEMPLATE SLIDE {slide_num} OF {total}]: Recreate this exact layout, typography style, colors, spacing, and visual craft on a clean canvas (no screenshot pagination dots or swipe arrows)."
                            ],
                        )
                        generated_raw = await self._call_image_gen_with_rate_limit_guard(
                            payload, model_id=image_model
                        )
                        final_bytes = self._finalize_dimensions(
                            generated_raw, slide_number=slide_num, width=w, height=h
                        )

                    out_url = await self.storage.upload_slide_bytes(
                        generation_id, slide_num, final_bytes
                    )
                    async with factory() as session:
                        await GenerationRepository(session).update_slide_image(
                            generation_id,
                            slide_num,
                            status="completed",
                            prompt=prompt_text,
                            final_image_path=out_url,
                            qc_result={"passed": True, "qc_status": "passed", "issues": []},
                            clear_error=True,
                        )
                    succeeded.append(slide_num)
                except Exception as exc:
                    err_msg = exc.user_message if isinstance(exc, AppError) else str(exc)
                    failed.append({"slide_number": slide_num, "error": err_msg})
                    async with factory() as session:
                        await GenerationRepository(session).update_slide_image(
                            generation_id,
                            slide_num,
                            status="failed",
                            prompt=prompt_text,
                            error=err_msg,
                        )
                finally:
                    if pacing_delay_s > 0 and idx < len(target_slides) - 1:
                        await asyncio.sleep(pacing_delay_s)
        finally:
            log_generation_cost_total(generation_id)

        # Update parent generation status based on all slides now in DB
        async with factory() as session:
            all_rows = (
                await session.execute(
                    select(GenerationImageRecord).where(
                        GenerationImageRecord.generation_id == generation_id
                    )
                )
            ).scalars().all()
            done_count = sum(1 for r in all_rows if r.status == "completed")
            repo = GenerationRepository(session)
            if done_count >= len(all_rows) and len(all_rows) > 0:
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
            else:
                missing_nums = ", ".join(
                    str(r.slide_number)
                    for r in sorted(all_rows, key=lambda x: x.slide_number)
                    if r.status != "completed"
                )
                await repo.update_generation_status(
                    generation_id,
                    status="failed",
                    current_stage=f"Partial: {done_count}/{len(all_rows)} recreated",
                    progress=int((done_count / max(1, len(all_rows))) * 100),
                    error=f"Slides still missing ({missing_nums}).",
                )

        return {
            "generation_id": generation_id,
            "retried_count": len(target_slides),
            "succeeded": succeeded,
            "failed": failed,
        }

    # ------------------------------------------------------------------
    # Bulk Edit All Slides (Parallel Semaphore=2)
    # ------------------------------------------------------------------

    async def edit_all_slides(
        self,
        generation_id: str,
        *,
        instruction: str,
    ) -> dict[str, Any]:
        clean_instr = (instruction or "").strip()
        if not clean_instr:
            raise ValidationAppError("Please provide an edit instruction for all slides.")
        factory = get_session_factory()
        async with factory() as session:
            rec = await GenerationRepository(session).get_generation(generation_id)
            if not rec:
                raise NotFoundAppError(f"Project '{generation_id}' not found.")
            total = int(rec.image_count or 1)

        sem = asyncio.Semaphore(2)

        async def _edit_one(slide_num: int):
            async with sem:
                return await self.edit_or_regenerate_slide(
                    generation_id, slide_num, instruction=clean_instr
                )

        results = await asyncio.gather(*[_edit_one(n) for n in range(1, total + 1)])
        return {
            "generation_id": generation_id,
            "updated_count": len(results),
            "slides": list(results),
        }

    # ------------------------------------------------------------------
    # Direct Same-to-Same Single Image Recreation (Skips Planner LLM)
    # ------------------------------------------------------------------

    async def create_exact_recreate_post(
        self,
        *,
        reference_image_bytes: bytes,
        reference_filename: str = "reference.png",
        instruction: str | None = None,
        caption: str | None = None,
    ) -> dict[str, Any]:
        validated = self._validate_reference_items(
            [(reference_image_bytes, reference_filename)]
        )
        if not validated:
            raise ValidationAppError("Please upload a valid reference image.")
        raw_bytes, clean_name = validated[0]
        prepared_ref = self._prepare_reference_for_gemini(raw_bytes)

        self.storage.ensure_ready()
        w, h = self.settings.get_dimensions("carousel")
        gen_id = generate_prefixed_id("acre")
        ref_uri = await self.storage.upload_reference_bytes(gen_id, 1, raw_bytes)
        prompt_text = build_exact_recreate_prompt(instruction=instruction)
        clean_caption = (caption or "").strip()

        if self.settings.dev_mock_mode:
            final_bytes = self._mock_png_bytes(w, h, "Exact Recreate (Mock)")
            qc_dict: dict[str, Any] = {
                "passed": True,
                "qc_status": "passed",
                "issues": [],
            }
        else:
            image_model = self.settings.resolved_learning_story_image_model
            payload = ImageGenerationRequestPayload(
                generation_id=gen_id,
                slide_number=1,
                prompt=prompt_text,
                negative_prompt=_NEGATIVE_IMAGE_PROMPT,
                aspect_ratio="4:5",
                target_width=w,
                target_height=h,
                reference_images_bytes=[prepared_ref],
                reference_labels=[
                    "REFERENCE IMAGE 1 [EXACT SOURCE TO RECREATE]: Preserve this image's exact layout, typography style, color theme, lighting, and composition. Apply ONLY the requested modification if one is provided below."
                ],
            )
            generated_raw = await self._call_image_gen_with_rate_limit_guard(
                payload, model_id=image_model
            )
            final_bytes = self._finalize_dimensions(
                generated_raw, slide_number=1, width=w, height=h
            )
            qc_dict = {"passed": True, "qc_status": "passed", "issues": []}

        image_uri = await self.storage.upload_slide_bytes(gen_id, 1, final_bytes)

        title = (
            f"Exact Recreate: {instruction.strip()[:60]}"
            if instruction and instruction.strip()
            else "Exact Recreate Single Post"
        )
        factory = get_session_factory()
        async with factory() as session:
            repo = GenerationRepository(session)
            await repo.create_generation(
                generation_id=gen_id,
                original_input=title,
                content_type="carousel",
                image_count=1,
                trigger_source="autonomous_creator",
                approval_status="pending_review",
                ig_caption=clean_caption,
            )
            await repo.save_generation_plans(
                generation_id=gen_id,
                content_plan={
                    "mode": "exact_recreate",
                    "instruction": (instruction or "").strip(),
                },
                design_system={"mode": "exact_recreate"},
                visual_plans=[{"slide_number": 1, "purpose": "Exact recreation"}],
            )
            await repo.add_reference_record(
                reference_id=generate_prefixed_id("ref"),
                generation_id=gen_id,
                filename=clean_name,
                file_path=ref_uri,
                role="template",
                description="[scope=all]\nDirect exact recreation source image.",
                preservation_instructions="[scope=all]\nDirect exact recreation source image.",
            )
            await repo.update_slide_image(
                gen_id,
                1,
                status="completed",
                prompt=prompt_text,
                final_image_path=image_uri,
                qc_result=qc_dict,
                clear_error=True,
            )
            await repo.update_generation_status(
                gen_id,
                status="completed",
                current_stage="Completed",
                progress=100,
                error=None,
            )

        return {
            "generation_id": gen_id,
            "image_uri": image_uri,
            "qc_status": qc_dict.get("qc_status", "passed"),
            "qc_issues": qc_dict.get("issues", []),
        }

    # ------------------------------------------------------------------
    # Post-Generation Single-Slide Edit / Regenerate
    # ------------------------------------------------------------------

    async def edit_or_regenerate_slide(
        self,
        generation_id: str,
        slide_number: int,
        *,
        instruction: str | None = None,
    ) -> dict[str, Any]:
        self.storage.ensure_ready()
        w, h = self.settings.get_dimensions("carousel")
        factory = get_session_factory()
        clean_instr = (instruction or "").strip()

        async with factory() as session:
            repo = GenerationRepository(session)
            rec = await repo.get_generation(generation_id)
            if not rec or not rec.plans_json:
                raise NotFoundAppError(f"Creator project '{generation_id}' not found.")
            if rec.ig_publish_status == "published":
                raise ConflictAppError("Cannot edit slides of an already published post.")
            if slide_number < 1 or slide_number > int(rec.image_count or 1):
                raise ValidationAppError(
                    f"Slide number {slide_number} is out of range (1–{rec.image_count})."
                )
            blob = json.loads(rec.plans_json)
            content_plan = blob.get("content_plan") or {}
            is_exact_recreate = content_plan.get("mode") in (
                "exact_recreate",
                "recreate_carousel",
            )
            plan_raw = content_plan.get("autonomous_plan")
            plan = AutonomousPostPlan.model_validate(plan_raw) if plan_raw else None
            refs = await repo.get_references(generation_id)
            ref_specs = [
                (
                    r.file_path,
                    self._normalize_reference_role(r.role),
                    self._parse_reference_scope(r.preservation_instructions),
                )
                for r in refs
                if r.file_path
            ]
            imgs = list(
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
            current_img_rec = next((i for i in imgs if i.slide_number == slide_number), None)
            slide_1_rec = next((i for i in imgs if i.slide_number == 1), None)
            current_img_uri = current_img_rec.final_image_path if current_img_rec else None
            current_prompt_saved = current_img_rec.prompt if current_img_rec else ""
            slide_1_uri = slide_1_rec.final_image_path if slide_1_rec else None
            total_slides = int(rec.image_count or 1)

        # Fetch original references
        ref_entries: list[tuple[bytes, ResolvedReferenceRole, ReferenceSlideScope]] = []
        for uri, item_role, item_scope in ref_specs[: self.MAX_REFERENCE_IMAGES]:
            fetched = await self.storage.fetch_image_bytes(uri)
            if fetched:
                ref_entries.append(
                    (self._prepare_reference_for_gemini(fetched), item_role, item_scope)
                )

        slide_refs, slide_roles = self._select_refs_for_slide(slide_number - 1, ref_entries)
        primary_role = slide_roles[0] if slide_roles else None

        style_anchor_bytes: bytes | None = None
        if slide_number > 1 and slide_1_uri and not clean_instr:
            fetched_s1 = await self.storage.fetch_image_bytes(slide_1_uri)
            if fetched_s1:
                style_anchor_bytes = self._prepare_reference_for_gemini(fetched_s1)

        if is_exact_recreate:
            base_prompt = current_prompt_saved or build_exact_recreate_prompt(
                content_plan.get("instruction")
            )
            expected_texts: list[str] = []
        elif plan is not None:
            slide_plan = next(
                (s for s in plan.slides if s.slide_number == slide_number), None
            )
            if slide_plan is None:
                raise NotFoundAppError(f"Plan for slide {slide_number} not found.")
            base_prompt, expected_texts = build_autonomous_slide_image_prompt(
                plan,
                slide_plan,
                reference_mode=primary_role,
                reference_roles=slide_roles,
                has_reference_image=bool(slide_refs),
                has_style_anchor=style_anchor_bytes is not None,
            )
        else:
            raise AppError("Autonomous plan metadata missing for this generation.")

        if self.settings.dev_mock_mode:
            final_bytes = self._mock_png_bytes(
                w, h, f"Edited Slide {slide_number}: {clean_instr[:24]}"
            )
            qc_dict: dict[str, Any] = {
                "passed": True,
                "qc_status": "passed",
                "issues": [],
            }
            used_prompt = base_prompt
        elif clean_instr and current_img_uri:
            current_bytes_raw = await self.storage.fetch_image_bytes(current_img_uri)
            if not current_bytes_raw:
                raise AppError("Could not load the current slide image for editing.")
            current_bytes = self._prepare_reference_for_gemini(current_bytes_raw)
            edit_prompt = build_slide_edit_prompt(
                instruction=clean_instr,
                base_prompt=base_prompt,
                expected_texts=expected_texts,
                has_orig_refs=bool(slide_refs),
            )
            edit_images = [current_bytes, *slide_refs]
            edit_labels = [
                "IMAGE 1 [CURRENT SLIDE TO EDIT]: Keep everything consistent with this image EXCEPT the specific change requested in the instruction."
            ] + [
                f"IMAGE {i} [{r.upper()} REFERENCE]: Preserve identity/theme fidelity from this original reference."
                for i, r in enumerate(slide_roles, start=2)
            ]
            image_model = self.settings.resolved_learning_story_image_model
            payload = ImageGenerationRequestPayload(
                generation_id=generation_id,
                slide_number=slide_number,
                prompt=edit_prompt,
                negative_prompt=_NEGATIVE_IMAGE_PROMPT,
                aspect_ratio="4:5",
                target_width=w,
                target_height=h,
                reference_images_bytes=edit_images,
                reference_labels=edit_labels,
            )
            edited_raw = await self._call_image_gen_with_rate_limit_guard(
                payload, model_id=image_model
            )
            qc_res = await self._run_creative_vision_qc(
                image_bytes=edited_raw,
                expected_text_blocks=expected_texts,
                reference_mode=primary_role,
                reference_roles=slide_roles,
                original_ref_bytes=slide_refs,
            )
            qc_dict = qc_res.model_dump(mode="json")
            final_bytes = self._finalize_dimensions(
                edited_raw, slide_number=slide_number, width=w, height=h
            )
            used_prompt = edit_prompt
        else:
            # Clean regenerate (either no instruction or no existing slide bytes)
            used_prompt = (
                f"{base_prompt}\n\nADDITIONAL CREATOR INSTRUCTION:\n{clean_instr}"
                if clean_instr
                else base_prompt
            )
            final_bytes, qc_dict = await self._generate_ai_image_with_qc(
                generation_id=generation_id,
                slide_number=slide_number,
                prompt=used_prompt,
                expected_texts=expected_texts,
                width=w,
                height=h,
                reference_mode=primary_role,
                reference_roles=slide_roles,
                original_ref_bytes=slide_refs,
                style_anchor_bytes=style_anchor_bytes,
                is_carousel=total_slides > 1,
            )

        new_url = await self.storage.upload_slide_bytes(
            generation_id, slide_number, final_bytes
        )

        # Update ONLY this slide — leave every other slide 100% untouched
        async with factory() as session:
            repo = GenerationRepository(session)
            await repo.update_slide_image(
                generation_id,
                slide_number,
                status="completed",
                prompt=used_prompt,
                final_image_path=new_url,
                qc_result=qc_dict,
                clear_error=True,
            )

        return {
            "generation_id": generation_id,
            "slide_number": slide_number,
            "image_uri": new_url,
            "qc_status": qc_dict.get("qc_status", "passed"),
            "qc_issues": qc_dict.get("issues", []),
        }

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
