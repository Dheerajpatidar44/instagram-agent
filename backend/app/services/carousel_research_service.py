"""Orchestrator for zero-hardcoding Carousel content research, user approval, and 10-slide rendering."""

import asyncio
import json
import re
from datetime import datetime, timezone
from typing import Any

from app.config import Settings, get_settings
from app.database.models import GenerationRecord
from app.database.repository import GenerationRepository
from app.database.session import get_session_factory
from app.image_processing.carousel_comparison_renderer import CarouselComparisonRenderer
from app.image_processing.validator import ImageValidator
from app.prompts.carousel_comparison import (
    CAROUSEL_ROLE_PILLARS,
    build_carousel_caption_rewrite_prompt,
    build_carousel_script_edit_prompt,
    build_carousel_script_prompt,
    build_carousel_topic_pitch_prompt,
)
from app.schemas.carousel_comparison import (
    CarouselComparisonScript,
    CarouselDesignSpec,
    CarouselScriptEditResult,
    CarouselTopicPitch,
    ComparisonSlideItem,
)
from app.schemas.news import CaptionRewriteOutput
from app.services.gemini_service import GeminiService
from app.services.instagram_insights_service import (
    CarouselPerformanceSummary,
    InstagramInsightsService,
)
from app.services.storage_service import StorageService
from app.utils.errors import AppError, ConflictAppError, NotFoundAppError
from app.utils.file_utils import generate_prefixed_id
from app.utils.logging import get_logger

logger = get_logger(__name__)

_EMOJI_STRIP_RE = re.compile(r"[❌✅✗✓📌🔥🚀💡👉👇]+")


class CarouselResearchService:
    """Manages non-repeating 10-slide educational Carousel research, editing, and image rendering."""

    def __init__(
        self,
        *,
        settings: Settings | None = None,
        gemini: GeminiService | None = None,
        storage: StorageService | None = None,
        renderer: CarouselComparisonRenderer | None = None,
        insights_service: InstagramInsightsService | None = None,
    ) -> None:
        self.settings = settings or get_settings()
        self.gemini = gemini or GeminiService(self.settings)
        self.storage = storage or StorageService(self.settings)
        self.renderer = renderer or CarouselComparisonRenderer(self.settings)
        self.insights_service = insights_service or InstagramInsightsService(self.settings)

    def configure(self, settings: Settings) -> None:
        self.settings = settings
        self.gemini.settings = settings
        self.storage.settings = settings
        self.renderer.settings = settings
        self.insights_service.settings = settings

    @staticmethod
    def select_next_role_pillar(
        recent_topics: list[dict[str, str]],
        topic_hint: str | None = None,
        performance_summary: CarouselPerformanceSummary | None = None,
    ) -> dict[str, str]:
        """Rotate across role tracks with 70/30 performance exploitation when insights exist."""
        if topic_hint and topic_hint.strip():
            hint_low = topic_hint.lower()
            for pillar in CAROUSEL_ROLE_PILLARS:
                dom_words = [w for w in pillar["domain"].lower().split() if len(w) > 2]
                if any(w in hint_low for w in dom_words):
                    return dict(pillar)

        recent_domains = [t.get("domain", "").lower() for t in recent_topics]
        last_domain = recent_domains[0] if recent_domains else ""

        def _recency_rank(pillar: dict[str, str]) -> tuple[int, int]:
            dom = pillar["domain"].lower()
            try:
                last_seen = recent_domains.index(dom)
                recency_penalty = len(recent_domains) - last_seen
            except ValueError:
                recency_penalty = 0
            idx = CAROUSEL_ROLE_PILLARS.index(pillar)
            return (recency_penalty, idx)

        exploit_slot = (len(recent_topics) % 10) < 7
        if (
            exploit_slot
            and performance_summary is not None
            and performance_summary.has_enough_data
            and performance_summary.domain_rankings
        ):
            score_map = {
                dom.lower(): avg_score
                for dom, avg_score, _cnt in performance_summary.domain_rankings
            }
            candidates = [
                p for p in CAROUSEL_ROLE_PILLARS if p["domain"].lower() != last_domain
            ] or list(CAROUSEL_ROLE_PILLARS)

            def _exploit_rank(pillar: dict[str, str]) -> tuple[float, int, int]:
                dom = pillar["domain"].lower()
                perf = score_map.get(dom, 0.0)
                rec_pen, idx = _recency_rank(pillar)
                # Higher performance wins; slight recency tie-breaker prevents staleness
                return (-perf, rec_pen, idx)

            return dict(min(candidates, key=_exploit_rank))

        return dict(min(CAROUSEL_ROLE_PILLARS, key=_recency_rank))

    @staticmethod
    def _format_performance_context(
        summary: CarouselPerformanceSummary | None,
        chosen_domain: str,
        *,
        exploit_slot: bool,
    ) -> tuple[str | None, str | None]:
        """Build prompt guidance & concise Telegram attribution from Instagram insights."""
        if summary is None or not summary.top_winners:
            return None, None

        lines: list[str] = [
            "Live Instagram Performance Feedback (USE TO GUIDE DEPTH & ANGLE — NEVER REPEAT TOPICS):"
        ]
        for idx, item in enumerate(summary.top_winners[:3], start=1):
            metrics_str = (
                f"Reach {item.reach:,}, Views {item.views:,}, Saved {item.saved:,} ({item.save_rate_pct}%), Shares {item.shares:,}"
                if item.reach > 0
                else f"Likes {item.likes:,}, Comments {item.comments:,}"
            )
            lines.append(
                f"- Top Winner #{idx} [{item.domain}]: \"{item.topic_title}\" ({metrics_str})"
            )

        if summary.weak_performers:
            weak_titles = "; ".join(
                f'"{w.topic_title}" (Reach {w.reach:,}, Saved {w.saved:,})'
                for w in summary.weak_performers[:2]
            )
            lines.append(
                f"- Lower-Performing Angles (avoid generic/low-utility framing like these): {weak_titles}"
            )

        lines.append(
            "- STRICT ANTI-REPEAT RULE: NEVER repeat, copy, or paraphrase any winning or recent topic above. "
            "Use the top-performing Carousels as inspiration to create a RELATED, BRAND-NEW topic "
            "(matching their simplicity, beginner-friendly clarity, and relatable pain points)."
        )

        top_win = summary.top_winners[0]
        mode_tag = "70% winner-track focus" if (summary.has_enough_data and exploit_slot) else "30% fresh exploration"
        if summary.domain_rankings:
            lead_dom, lead_score, _ = summary.domain_rankings[0]
            note = (
                f"Insight-guided ({mode_tag}): Track={chosen_domain}; "
                f"Top performer={lead_dom} (Score {lead_score}, Best Reach {top_win.reach:,}, Saved {top_win.saved:,})"
            )
        else:
            note = (
                f"Insight-guided: Top post \"{top_win.topic_title[:60]}\" "
                f"(Reach {top_win.reach:,}, Saved {top_win.saved:,})"
            )
        return "\n".join(lines), note

    @staticmethod
    def _clean_slide_copy(text: str) -> str:
        cleaned = _EMOJI_STRIP_RE.sub("", text or "")
        cleaned = cleaned.replace("**", "").replace("`", "")
        return " ".join(cleaned.split()).strip()

    def enforce_cta_slide(
        self, script: CarouselComparisonScript, *, lock_brand_colors: bool = False
    ) -> CarouselComparisonScript:
        """Guarantee exact 10 slides, footer handle default, and Slide 10 locked to signature CTA."""
        cleaned_slides: list[ComparisonSlideItem] = []
        content_pool = [s for s in script.slides if s.slide_number < 10]
        if len(content_pool) < 9:
            content_pool = list(script.slides[:9])

        for idx in range(1, 10):
            src = content_pool[idx - 1]
            cleaned_slides.append(
                ComparisonSlideItem(
                    slide_number=idx,
                    concept_title=self._clean_slide_copy(src.concept_title) or f"Point {idx}",
                    wrong_text=self._clean_slide_copy(src.wrong_text),
                    right_text=self._clean_slide_copy(src.right_text),
                )
            )

        cleaned_slides.append(
            ComparisonSlideItem(
                slide_number=10,
                concept_title="Follow CTA",
                wrong_text=self.settings.carousel_cta_wrong_text.strip(),
                right_text=self.settings.carousel_cta_right_text.strip(),
            )
        )
        design_spec = script.design_spec or CarouselDesignSpec()
        handle = (design_spec.footer_handle or "").strip() or (
            self.settings.carousel_brand_handle or "@iotaacademy.in"
        ).strip()
        ds_updates: dict[str, Any] = {"footer_handle": handle}
        if lock_brand_colors:
            ds_updates.update(
                {
                    "wrong_color": "#D91414",
                    "right_color": "#149E1A",
                    "footer_color": "#111827",
                }
            )
        design_spec = design_spec.model_copy(update=ds_updates)
        return script.model_copy(update={"slides": cleaned_slides, "design_spec": design_spec})

    @staticmethod
    def format_caption_with_handle(
        raw_caption: str,
        hashtags: list[str] | None = None,
        *,
        brand_handle: str = "@iotaacademy.in",
    ) -> str:
        """Format engaging caption body + optional hashtags + separate trailing brand handle line."""
        handle = (brand_handle or "").strip()
        body_lines = [
            line.rstrip()
            for line in (raw_caption or "").splitlines()
            if not (handle and line.strip().lower() == handle.lower())
        ]
        body = "\n".join(body_lines).strip()
        tags = " ".join(
            tag if tag.startswith("#") else f"#{tag.lstrip('#')}"
            for tag in (t.strip() for t in (hashtags or []))
            if tag
        )
        parts = [body]
        if tags:
            parts.append(tags)
        if handle:
            parts.append(handle)
        return "\n\n".join(p for p in parts if p).strip()

    def format_instagram_caption(self, script: CarouselComparisonScript) -> str:
        return self.format_caption_with_handle(
            script.instagram_caption,
            script.hashtags,
            brand_handle=self.settings.carousel_brand_handle,
        )

    async def _research_script(
        self,
        *,
        recent_topics: list[dict[str, str]],
        topic_hint: str | None = None,
        extra_avoid: list[str] | None = None,
    ) -> tuple[CarouselComparisonScript, str | None]:
        avoid = [t["topic_title"] for t in recent_topics if t.get("topic_title")]
        if extra_avoid:
            avoid = [*extra_avoid, *avoid]

        perf_summary: CarouselPerformanceSummary | None = None
        if self.settings.instagram_insights_enabled:
            try:
                perf_summary = await self.insights_service.get_performance_summary(
                    sync_if_stale=True
                )
            except Exception as exc:
                logger.debug("Carousel insights lookup skipped safely: %s", exc)

        pillar = self.select_next_role_pillar(
            recent_topics,
            topic_hint=topic_hint,
            performance_summary=perf_summary,
        )
        exploit_slot = (len(recent_topics) % 10) < 7
        perf_context, strategy_note = self._format_performance_context(
            perf_summary, pillar["domain"], exploit_slot=exploit_slot
        )

        pitch_prompt = build_carousel_topic_pitch_prompt(
            target_domain=pillar["domain"],
            domain_focus=pillar["focus"],
            avoid_topics=avoid,
            topic_hint=topic_hint,
            performance_context=perf_context,
        )
        pitch = await self.gemini.generate_structured(
            prompt=pitch_prompt,
            response_schema=CarouselTopicPitch,
            model=self.settings.text_model,
            temperature=0.65,
            thinking_budget=0,
        )

        # Alternate organically so hashtags aren't forced onto every single Carousel post
        include_hashtags = (len(recent_topics) % 2 == 0)
        script_prompt = build_carousel_script_prompt(
            pitch=pitch,
            cta_wrong_text=self.settings.carousel_cta_wrong_text.strip(),
            cta_right_text=self.settings.carousel_cta_right_text.strip(),
            brand_handle=self.settings.carousel_brand_handle.strip(),
            include_hashtags_hint=include_hashtags,
        )
        raw_script = await self.gemini.generate_structured(
            prompt=script_prompt,
            response_schema=CarouselComparisonScript,
            model=self.settings.text_model,
            temperature=0.45,
            thinking_budget=0,
        )
        return self.enforce_cta_slide(raw_script, lock_brand_colors=True), strategy_note

    @staticmethod
    def _build_plans_blob(script: CarouselComparisonScript) -> tuple[dict[str, Any], dict[str, Any], list[dict[str, Any]]]:
        slides_payload = [
            {
                "slide_number": s.slide_number,
                "slide_role": "CTA" if s.slide_number == 10 else s.concept_title,
                "headline": s.wrong_text,
                "supporting_text": s.right_text,
                "key_message": s.concept_title,
                "cta": s.right_text if s.slide_number == 10 else None,
                "visual_direction": "Fixed presenter wrong/right split comparison on white canvas",
            }
            for s in script.slides
        ]
        content_plan = {
            "title": script.topic_title,
            "content_type": "carousel",
            "language": "English",
            "topic": script.topic_title,
            "audience": script.target_audience_segment,
            "tone": "Practical mentor comparison",
            "objective": script.hook_summary,
            "total_slides": 10,
            "content_summary": script.hook_summary,
            "instagram_caption": script.instagram_caption,
            "hashtags": script.hashtags,
            "slides": slides_payload,
            "carousel_comparison": script.model_dump(),
        }
        visual_plans = [
            {
                "slide_number": s.slide_number,
                "visual_concept": s.concept_title,
                "subject": s.concept_title,
                "environment": "Clean crisp white comparison card",
                "composition": "Left fixed wrong/right presenter poses, right bold red X and green check copy",
                "camera_view": "Front portrait",
                "lighting": "Bright studio light",
                "background": "#FFFFFF",
                "color_palette": f"#FFFFFF, {script.design_spec.wrong_color}, {script.design_spec.right_color}",
                "typography_direction": script.design_spec.font_pair,
                "text_safe_area": "right",
                "image_prompt": f"Comparison slide {s.slide_number}: {s.concept_title}",
                "negative_prompt": "",
                "layout_type": "comparison_split",
                "aspect_ratio": "4:5",
                "render_text_in_image": False,
                "use_reference_ids": [],
            }
            for s in script.slides
        ]
        return content_plan, {"design_theme": "Comparison White Minimal"}, visual_plans

    async def create_carousel_draft(
        self,
        *,
        chat_id: str | None = None,
        topic_hint: str | None = None,
    ) -> tuple[str, CarouselComparisonScript]:
        """Research a brand-new 10-slide script, persist draft in DB, and return (gen_id, script)."""
        factory = get_session_factory()
        async with factory() as session:
            repo = GenerationRepository(session)
            recent = await repo.get_recent_carousel_topics(limit=25)

        script, strategy_note = await self._research_script(
            recent_topics=recent, topic_hint=topic_hint
        )
        gen_id = generate_prefixed_id("car")
        content_plan, design_sys, visual_plans = self._build_plans_blob(script)
        if strategy_note:
            content_plan["insight_strategy_note"] = strategy_note
        caption = self.format_instagram_caption(script)

        async with factory() as session:
            repo = GenerationRepository(session)
            await repo.create_generation(
                generation_id=gen_id,
                original_input=f"[{script.domain}] {script.topic_title}",
                content_type="carousel",
                image_count=10,
                trigger_source="telegram_carousel",
                telegram_chat_id=chat_id,
                approval_status="awaiting_content_approval",
                ig_caption=caption,
            )
            await self._save_plans_with_comparison(
                repo, gen_id, content_plan, design_sys, visual_plans, script
            )
        return gen_id, script

    async def regenerate_carousel_draft(
        self, generation_id: str, *, topic_hint: str | None = None
    ) -> CarouselComparisonScript:
        """Research a fresh topic & 10-slide script replacing an unrendered draft."""
        factory = get_session_factory()
        async with factory() as session:
            repo = GenerationRepository(session)
            rec = await repo.get_generation(generation_id)
            if not rec:
                raise NotFoundAppError(f"Carousel draft '{generation_id}' not found.")
            if rec.ig_publish_status == "published":
                raise ConflictAppError("Already published to Instagram.")
            recent = await repo.get_recent_carousel_topics(limit=25)
            prev_title = ""
            if rec.plans_json:
                try:
                    prev_title = (json.loads(rec.plans_json).get("carousel_comparison") or {}).get("topic_title", "")
                except Exception:
                    pass

        script, strategy_note = await self._research_script(
            recent_topics=recent,
            topic_hint=topic_hint,
            extra_avoid=[prev_title] if prev_title else None,
        )
        content_plan, design_sys, visual_plans = self._build_plans_blob(script)
        if strategy_note:
            content_plan["insight_strategy_note"] = strategy_note
        caption = self.format_instagram_caption(script)
        async with factory() as session:
            repo = GenerationRepository(session)
            await self._save_plans_with_comparison(
                repo, generation_id, content_plan, design_sys, visual_plans, script
            )
            await repo.update_generation_automation(
                generation_id,
                ig_caption=caption,
                approval_status="awaiting_content_approval",
            )
        return script

    async def edit_carousel_script(
        self,
        generation_id: str,
        user_instruction: str,
        *,
        target_slide_number: int | None = None,
    ) -> tuple[CarouselComparisonScript, CarouselScriptEditResult]:
        """Update draft, global design_spec, or comparison slides cleanly from user instructions."""
        factory = get_session_factory()
        async with factory() as session:
            repo = GenerationRepository(session)
            rec = await repo.get_generation(generation_id)
            if not rec or not rec.plans_json:
                raise NotFoundAppError(f"Carousel script '{generation_id}' not found.")
            if rec.ig_publish_status == "published":
                raise ConflictAppError("Already published to Instagram. Editing is locked.")
            blob = json.loads(rec.plans_json)
            comp_raw = blob.get("carousel_comparison") or (blob.get("content_plan") or {}).get("carousel_comparison")
            if not comp_raw:
                raise AppError("Carousel comparison script metadata missing.")
            current_script = CarouselComparisonScript.model_validate(comp_raw)

        edit_prompt = build_carousel_script_edit_prompt(
            current_script=current_script,
            user_instruction=user_instruction,
            cta_wrong_text=self.settings.carousel_cta_wrong_text.strip(),
            cta_right_text=self.settings.carousel_cta_right_text.strip(),
            target_slide_number=target_slide_number,
        )
        edit_res = await self.gemini.generate_structured(
            prompt=edit_prompt,
            response_schema=CarouselScriptEditResult,
            model=self.settings.text_model,
            temperature=0.25,
            thinking_budget=0,
        )
        low_inst = (user_instruction or "").lower()
        explicit_custom_color = any(
            c in low_inst
            for c in ("blue", "navy", "black", "purple", "violet", "orange", "yellow", "pink", "teal", "#")
        )
        updated_script = self.enforce_cta_slide(
            edit_res.updated_script,
            lock_brand_colors=not explicit_custom_color,
        )
        if updated_script.design_spec != current_script.design_spec:
            edit_res = edit_res.model_copy(update={"apply_to_all_slides": True})
        content_plan, design_sys, visual_plans = self._build_plans_blob(updated_script)
        caption = self.format_instagram_caption(updated_script)

        async with factory() as session:
            repo = GenerationRepository(session)
            await self._save_plans_with_comparison(
                repo, generation_id, content_plan, design_sys, visual_plans, updated_script
            )
            await repo.update_generation_automation(generation_id, ig_caption=caption)
        return updated_script, edit_res

    async def rewrite_carousel_caption(
        self,
        generation_id: str,
        user_instruction: str,
    ) -> str:
        """Generate or rewrite a grounded, emoji-rich Carousel caption ending with @iotaacademy.in."""
        factory = get_session_factory()
        async with factory() as session:
            repo = GenerationRepository(session)
            rec = await repo.get_generation(generation_id)
            if not rec:
                raise NotFoundAppError(f"Carousel '{generation_id}' not found.")
            blob = json.loads(rec.plans_json) if rec.plans_json else {}
            comp_raw = blob.get("carousel_comparison") or (
                blob.get("content_plan") or {}
            ).get("carousel_comparison")
            current_caption = (rec.ig_caption or "").strip()

        # Non-comparison carousels (e.g. recreate_carousel / autonomous creator)
        if not comp_raw:
            if not current_caption:
                from app.services.strategist_service import StrategistService

                strategist = StrategistService(settings=self.settings)
                res = await strategist.generate_caption_from_existing_slides(generation_id)
                return res["caption"]

            brand_handle = (self.settings.carousel_brand_handle or "@iotaacademy.in").strip()
            generic_prompt = f"""Rewrite the following Instagram caption for {brand_handle} following the user's instruction.

CURRENT CAPTION:
{current_caption}

USER INSTRUCTION:
{user_instruction or 'Keep it punchy, relatable, and medium length.'}

STRICT RULES:
- Stay 100% grounded in the topic of the current caption. Do NOT invent unrelated points or fluff.
- Keep it MEDIUM LENGTH (50-90 words, 3-5 short clean lines).
- Put 5-7 relevant hashtags in `hashtags` (NOT inside `instagram_caption`)."""
            rewritten = await self.gemini.generate_structured(
                prompt=generic_prompt,
                response_schema=CaptionRewriteOutput,
                model=self.settings.text_model,
                temperature=0.45,
                thinking_budget=0,
            )
            body = rewritten.instagram_caption.strip()
            tags: list[str] = []
            for raw_tag in (rewritten.hashtags or [])[:7]:
                t = str(raw_tag or "").strip().replace(" ", "")
                if not t:
                    continue
                if not t.startswith("#"):
                    t = f"#{t}"
                if t.lower() not in {x.lower() for x in tags}:
                    tags.append(t)
            formatted = f"{body}\n\n{' '.join(tags)}".strip() if tags else body
            async with factory() as session:
                await GenerationRepository(session).update_generation_automation(
                    generation_id,
                    ig_caption=formatted,
                )
            return formatted

        script = CarouselComparisonScript.model_validate(comp_raw)

        prompt = build_carousel_caption_rewrite_prompt(
            script=script,
            current_caption=current_caption,
            user_instruction=user_instruction,
            brand_handle=self.settings.carousel_brand_handle.strip(),
        )
        rewritten = await self.gemini.generate_structured(
            prompt=prompt,
            response_schema=CaptionRewriteOutput,
            model=self.settings.text_model,
            temperature=0.5,
            thinking_budget=0,
        )
        updated_script = script.model_copy(
            update={
                "instagram_caption": rewritten.instagram_caption.strip(),
                "hashtags": list(rewritten.hashtags or []),
            }
        )
        formatted = self.format_instagram_caption(updated_script)
        content_plan, design_sys, visual_plans = self._build_plans_blob(updated_script)

        async with factory() as session:
            repo = GenerationRepository(session)
            await self._save_plans_with_comparison(
                repo, generation_id, content_plan, design_sys, visual_plans, updated_script
            )
            await repo.update_generation_automation(
                generation_id,
                ig_caption=formatted,
                approval_status="pending_review",
            )
        return formatted

    async def render_carousel_slides(
        self,
        generation_id: str,
        *,
        slide_numbers: list[int] | None = None,
    ) -> list[str]:
        """Render all 10 (or selected) slides with fixed presenter cutouts + design_spec."""
        self.storage.ensure_ready()
        wrong_bytes, right_bytes = self.renderer.load_presenter_images()
        w, h = self.settings.get_dimensions("carousel")

        factory = get_session_factory()
        async with factory() as session:
            repo = GenerationRepository(session)
            rec = await repo.get_generation(generation_id)
            if not rec or not rec.plans_json:
                raise NotFoundAppError(f"Carousel generation '{generation_id}' not found.")
            blob = json.loads(rec.plans_json)
            comp_raw = blob.get("carousel_comparison") or (blob.get("content_plan") or {}).get("carousel_comparison")
            script = CarouselComparisonScript.model_validate(comp_raw)
            await repo.update_generation_status(
                generation_id, status="processing", current_stage="Rendering comparison slides", progress=25
            )

        target_set = set(slide_numbers) if slide_numbers else {s.slide_number for s in script.slides}
        to_render = [s for s in script.slides if s.slide_number in target_set]

        rendered_map = await self.renderer.render_slides_batch(
            slides=to_render,
            wrong_pose_bytes=wrong_bytes,
            right_pose_bytes=right_bytes,
            design_spec=script.design_spec,
            target_width=w,
            target_height=h,
        )

        urls: list[str] = []

        async def _validate_and_upload(slide_num: int, png_bytes: bytes) -> tuple[int, str]:
            val = ImageValidator.validate_image_bytes(
                slide_number=slide_num,
                image_bytes=png_bytes,
                expected_width=w,
                expected_height=h,
            )
            if not val.passed:
                raise AppError(f"Carousel Slide {slide_num} failed validation: {'; '.join(val.errors)}")
            url = await self.storage.upload_slide_bytes(generation_id, slide_num, png_bytes)
            return slide_num, url

        uploaded = await asyncio.gather(
            *(_validate_and_upload(num, data) for num, data in sorted(rendered_map.items()))
        )

        async with factory() as session:
            repo = GenerationRepository(session)
            for slide_num, url in uploaded:
                urls.append(url)
                await repo.update_slide_image(
                    generation_id,
                    slide_num,
                    status="completed",
                    final_image_path=url,
                    clear_error=True,
                )
            await repo.update_generation_status(
                generation_id, status="completed", current_stage="Completed", progress=100, error=None
            )
            await repo.update_generation_automation(
                generation_id, approval_status="pending_review"
            )
        return urls

    @staticmethod
    async def _save_plans_with_comparison(
        repo: GenerationRepository,
        generation_id: str,
        content_plan: dict[str, Any],
        design_system: dict[str, Any],
        visual_plans: list[dict[str, Any]],
        script: CarouselComparisonScript,
    ) -> None:
        rec = await repo.session.get(GenerationRecord, generation_id)
        if not rec:
            return
        rec.plans_json = json.dumps(
            {
                "content_plan": content_plan,
                "design_system": design_system,
                "visual_plans": visual_plans,
                "carousel_comparison": script.model_dump(),
            },
            ensure_ascii=False,
        )
        rec.updated_at = datetime.now(timezone.utc)
        await repo.session.commit()
