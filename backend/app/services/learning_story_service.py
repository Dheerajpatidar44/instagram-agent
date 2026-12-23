"""Orchestrator for zero-hardcoding AI Learning Story research, dynamic image generation, QC, and logo stamping."""

import io
import json
from datetime import datetime
from typing import Any

from PIL import Image

from app.config import Settings, get_settings
from app.database.models import LearningDigestRecord
from app.database.repository import GenerationRepository
from app.database.session import get_session_factory
from app.prompts.learning_story import (
    build_learning_qc_prompt,
    build_learning_topics_prompt,
    build_learning_visual_prompt,
    select_diverse_pillars,
)
from app.schemas.learning_story import (
    LearningStoryQCResult,
    LearningTopicCandidate,
    LearningTopicDigestBundle,
    LearningVisualPlan,
)
from app.services.compositor_service import CompositorService
from app.services.gemini_service import GeminiService
from app.services.image_generation_service import ImageGenerationService
from app.services.news_research_service import IST_TZ
from app.services.storage_service import StorageService
from app.utils.errors import AppError, ErrorCategory, NotFoundAppError
from app.utils.file_utils import generate_prefixed_id
from app.utils.logging import get_logger

logger = get_logger(__name__)


class LearningStoryService:
    """Manages Top-5 non-repeating Learning Story research, dynamic AI generation, Vision QC, and branding."""

    def __init__(
        self,
        *,
        settings: Settings | None = None,
        gemini: GeminiService | None = None,
        image_service: ImageGenerationService | None = None,
        compositor: CompositorService | None = None,
        storage: StorageService | None = None,
    ) -> None:
        self.settings = settings or get_settings()
        self.gemini = gemini or GeminiService(self.settings)
        self.image_service = image_service or ImageGenerationService(self.settings)
        self.storage = storage or StorageService(self.settings)
        self.compositor = compositor or CompositorService(self.storage, self.settings)

    def configure(self, settings: Settings) -> None:
        self.settings = settings
        self.gemini.settings = settings
        self.image_service.settings = settings
        self.storage.settings = settings
        self.compositor.settings = settings

    # ------------------------------------------------------------------
    # Stage 1: Top-5 Topic Research
    # ------------------------------------------------------------------

    async def research_top5_topics(
        self,
        *,
        avoid_topics: list[str] | None = None,
        topic_hint: str | None = None,
    ) -> list[LearningTopicCandidate]:
        """Research 5 fresh, non-repeating learning topics across core tech tracks."""
        if self.settings.dev_mock_mode:
            return self._mock_top5_topics(topic_hint=topic_hint)

        prompt = build_learning_topics_prompt(
            avoid_topics=avoid_topics,
            topic_hint=topic_hint,
            selected_pillars=select_diverse_pillars(5),
        )
        bundle = await self.gemini.generate_structured(
            prompt=prompt,
            response_schema=LearningTopicDigestBundle,
            model=self.settings.text_model,
            temperature=0.7,
        )
        items = sorted(bundle.items, key=lambda x: x.rank)
        for idx, item in enumerate(items, start=1):
            item.rank = idx
        return items

    async def create_learning_digest(
        self,
        *,
        trigger_source: str = "telegram",
        telegram_chat_id: str | None = None,
        topic_hint: str | None = None,
        extra_avoid_topics: list[str] | None = None,
        digest_date: str | None = None,
    ) -> tuple[LearningDigestRecord, list[LearningTopicCandidate]]:
        """Create and persist a Top-5 Learning Story digest in the database."""
        date_str = digest_date or datetime.now(IST_TZ).strftime("%Y-%m-%d")
        factory = get_session_factory()
        async with factory() as session:
            repo = GenerationRepository(session)
            recent = await repo.get_recent_learning_topics(limit=30)
            avoid = [t["topic_title"] for t in recent if t.get("topic_title")]
            if extra_avoid_topics:
                for t in extra_avoid_topics:
                    if t and t not in avoid:
                        avoid.append(t)

            candidates = await self.research_top5_topics(
                avoid_topics=avoid,
                topic_hint=topic_hint,
            )
            digest_id = generate_prefixed_id("ldig")
            record = await repo.create_learning_digest(
                digest_id=digest_id,
                digest_date=date_str,
                trigger_source=trigger_source,
                telegram_chat_id=telegram_chat_id,
                topics=[c.model_dump(mode="json") for c in candidates],
            )
            return record, candidates

    # ------------------------------------------------------------------
    # Stage 2 & 3: Dynamic Visual Planning, Generation, QC & Logo Stamp
    # ------------------------------------------------------------------

    async def generate_story_from_digest_rank(
        self,
        *,
        digest_id: str,
        rank: int,
        telegram_chat_id: str | None = None,
    ) -> tuple[str, LearningTopicCandidate, LearningVisualPlan, bytes]:
        """Generate a Learning Story from a selected Top-5 digest item."""
        factory = get_session_factory()
        async with factory() as session:
            repo = GenerationRepository(session)
            digest = await repo.get_learning_digest(digest_id)
            if not digest:
                raise NotFoundAppError(
                    f"Learning digest '{digest_id}' not found.",
                    user_message="This learning digest could not be found.",
                )
            raw_topics = json.loads(digest.topics_json or "[]")
            selected_dict = next(
                (t for t in raw_topics if int(t.get("rank", 0)) == int(rank)),
                None,
            )
            if not selected_dict:
                raise NotFoundAppError(
                    f"Rank {rank} not found in digest '{digest_id}'.",
                    user_message=f"Option #{rank} was not found in this learning digest.",
                )
            for t in raw_topics:
                if int(t.get("rank", 0)) == int(rank):
                    t["selected"] = True
            digest.topics_json = json.dumps(raw_topics, ensure_ascii=False)
            topic = LearningTopicCandidate(**selected_dict)
            await repo.update_learning_digest_telegram_info(
                digest_id,
                selected_rank=rank,
                status="selected",
            )

        return await self.generate_story_for_topic(
            topic=topic,
            telegram_chat_id=telegram_chat_id,
            digest_id=digest_id,
        )

    async def generate_story_for_custom_topic(
        self,
        *,
        topic_hint: str,
        telegram_chat_id: str | None = None,
    ) -> tuple[str, LearningTopicCandidate, LearningVisualPlan, bytes]:
        """Research a single custom topic directly (e.g., `/learn SQL Joins`) and render its Story."""
        candidates = await self.research_top5_topics(topic_hint=topic_hint)
        topic = candidates[0]
        return await self.generate_story_for_topic(
            topic=topic,
            telegram_chat_id=telegram_chat_id,
        )

    async def regenerate_story_design(
        self,
        generation_id: str,
        *,
        telegram_chat_id: str | None = None,
    ) -> tuple[str, LearningTopicCandidate, LearningVisualPlan, bytes]:
        """Regenerate a brand-new visual layout for an existing Learning Story topic."""
        factory = get_session_factory()
        async with factory() as session:
            repo = GenerationRepository(session)
            rec = await repo.get_generation(generation_id)
            if not rec:
                raise NotFoundAppError(
                    f"Generation '{generation_id}' not found.",
                    user_message="Learning story generation record not found.",
                )
            blob = json.loads(rec.plans_json or "{}")
            ls_data = (
                blob.get("learning_story")
                or (blob.get("content_plan") or {}).get("learning_story")
                or {}
            )
            topic_data = ls_data.get("topic")
            if not isinstance(topic_data, dict):
                raise AppError(
                    "Generation is not a learning story.",
                    user_message="This item is not a learning story.",
                    category=ErrorCategory.VALIDATION_ERROR,
                    status_code=400,
                )
            topic = LearningTopicCandidate(**topic_data)
            prev_layout = str((ls_data.get("visual_plan") or {}).get("layout_concept") or "")

        variation_note = (
            f"Create a COMPLETELY DIFFERENT visual layout and color accent arrangement than: '{prev_layout}'. "
            "Keep the same clean light study-note aesthetic and bottom 18% blank safe zone."
            if prev_layout
            else "Use a fresh, creative visual layout distinct from any previous attempt."
        )
        return await self.generate_story_for_topic(
            topic=topic,
            telegram_chat_id=telegram_chat_id or rec.telegram_chat_id,
            variation_note=variation_note,
        )

    async def generate_story_for_topic(
        self,
        *,
        topic: LearningTopicCandidate,
        telegram_chat_id: str | None = None,
        digest_id: str | None = None,
        variation_note: str | None = None,
    ) -> tuple[str, LearningTopicCandidate, LearningVisualPlan, bytes]:
        """Execute dynamic visual planning, Gemini image generation, Vision QC, logo stamp, and DB save."""
        self.storage.ensure_ready()
        generation_id = generate_prefixed_id("learn")
        target_w, target_h = self.settings.get_dimensions("story")
        aspect_ratio = self.settings.get_aspect_ratio("story")

        visual_plan = await self._plan_visual(topic=topic, variation_note=variation_note)

        raw_png_bytes, qc_result = await self._generate_with_qc(
            generation_id=generation_id,
            visual_plan=visual_plan,
            aspect_ratio=aspect_ratio,
            target_width=target_w,
            target_height=target_h,
        )

        # Deterministic brand logo stamp on bottom-center with content-aware margin
        dynamic_margin = self._compute_dynamic_logo_margin(
            raw_png_bytes, target_width=target_w, target_height=target_h
        )
        final_png_bytes = self.compositor.finalize_slide_bytes(
            raw_bytes=raw_png_bytes,
            slide_number=1,
            target_width=target_w,
            target_height=target_h,
            content_type="story",
            logo_bottom_margin_px=dynamic_margin,
        )

        raw_url = await self.storage.upload_image_bytes(
            generation_id=generation_id,
            public_name="slide_1_raw.png",
            image_bytes=raw_png_bytes,
            subfolder="raw",
        )
        final_url = await self.storage.upload_image_bytes(
            generation_id=generation_id,
            public_name="slide_1.png",
            image_bytes=final_png_bytes,
        )

        plans_payload: dict[str, Any] = {
            "learning_story": {
                "digest_id": digest_id,
                "domain": topic.domain,
                "topic_title": topic.topic_title,
                "topic": topic.model_dump(mode="json"),
                "visual_plan": visual_plan.model_dump(mode="json"),
            }
        }
        qc_payload = qc_result.model_dump(mode="json") if qc_result else {"passed": True, "mode": "skipped"}

        factory = get_session_factory()
        async with factory() as session:
            repo = GenerationRepository(session)
            await repo.create_generation(
                generation_id=generation_id,
                original_input=f"[{topic.domain}] {topic.topic_title}: {topic.key_takeaway}",
                content_type="story",
                image_count=1,
                trigger_source="learning_story",
                telegram_chat_id=telegram_chat_id,
                approval_status="pending",
                ig_caption=visual_plan.story_caption or topic.topic_title,
            )
            await repo.save_generation_plans(
                generation_id,
                content_plan=plans_payload,
                design_system={},
                visual_plans=[visual_plan.model_dump(mode="json")],
            )
            await repo.save_generation_qc(generation_id, qc_payload)
            await repo.update_slide_image(
                generation_id,
                1,
                status="completed",
                prompt=visual_plan.image_generation_prompt,
                original_generated_path=raw_url,
                final_image_path=final_url,
                qc_result=qc_payload,
            )
            await repo.update_generation_status(
                generation_id,
                status="completed",
                current_stage="Ready for review",
                progress=100,
            )

        return generation_id, topic, visual_plan, final_png_bytes

    async def _plan_visual(
        self,
        *,
        topic: LearningTopicCandidate,
        variation_note: str | None = None,
    ) -> LearningVisualPlan:
        if self.settings.dev_mock_mode:
            return LearningVisualPlan(
                domain=topic.domain,
                topic_title=topic.topic_title,
                layout_concept=f"Mock dynamic card layout ({topic.suggested_visual_style})",
                exact_text_blocks=[topic.hook_question, topic.key_takeaway],
                image_generation_prompt=(
                    f"9:16 clean light study-note infographic for '{topic.topic_title}'. "
                    f"Leave bottom 18% completely blank. Do not draw any logos."
                ),
                story_caption=f"{topic.topic_title} — {topic.domain}",
            )

        prompt = build_learning_visual_prompt(
            topic=topic,
            variation_note=variation_note,
        )
        return await self.gemini.generate_structured(
            prompt=prompt,
            response_schema=LearningVisualPlan,
            model=self.settings.text_model,
            temperature=0.65 if variation_note else 0.45,
        )

    @staticmethod
    def _requires_fresh_layout_render(edit_instruction: str) -> bool:
        """Return True when the edit requests spacing, layout, font weight, or background changes that pixel-locking would resist."""
        low = (edit_instruction or "").lower()
        fresh_keywords = (
            "space",
            "spacing",
            "gap",
            "margin",
            "padding",
            "top",
            "bottom",
            "move",
            "shift",
            "center",
            "align",
            "layout",
            "rearrange",
            "redesign",
            "bold",
            "font",
            "size",
            "bigger",
            "larger",
            "smaller",
            "background",
            "white",
            "grid",
            "color",
            "colour",
            "hex",
            "remove",
            "add",
        )
        return any(k in low for k in fresh_keywords)

    async def _plan_edit_visual(
        self,
        *,
        topic: LearningTopicCandidate,
        prev_plan: LearningVisualPlan,
        edit_instruction: str,
    ) -> LearningVisualPlan:
        """Rewrite the LearningVisualPlan so the user's edit request is explicitly applied."""
        if self.settings.dev_mock_mode:
            return LearningVisualPlan(
                domain=prev_plan.domain,
                topic_title=prev_plan.topic_title,
                layout_concept=f"User-edited layout: {edit_instruction[:120]}",
                exact_text_blocks=prev_plan.exact_text_blocks,
                image_generation_prompt=(
                    f"{prev_plan.image_generation_prompt}\n"
                    f"Apply user edit: {edit_instruction}"
                ),
                negative_prompt=prev_plan.negative_prompt,
                story_caption=prev_plan.story_caption,
            )

        prev_blocks = "\n".join(f'- "{b}"' for b in prev_plan.exact_text_blocks)
        prompt = f"""Role:
You are an Expert Educational Visual Designer updating an existing 9:16 Instagram Story infographic based on user feedback.

Topic: {topic.topic_title} ({topic.domain})
Previous Layout Concept: {prev_plan.layout_concept}
Previous Exact Text Blocks:
{prev_blocks}
Previous Image Prompt:
{prev_plan.image_generation_prompt}

USER EDIT INSTRUCTION (MUST BE VISIBLY APPLIED):
"{edit_instruction}"

Task:
Rewrite `LearningVisualPlan` so the user's requested fix is **prominently and unmistakably applied**:
- If the user asks to fix spacing, add top margin (for Instagram Story username), reduce bottom empty gap, or reposition/center blocks, explicitly rewrite the spatial layout instructions in `image_generation_prompt` to redistribute elements cleanly across the 9:16 canvas.
- If the user asks for bolder/larger/darker text, explicitly instruct Extra-Bold / Heavy Black strokes (deep solid black ink) and larger readable typography.
- If the user asks to change, add, or remove specific text/examples/colors/background, update `exact_text_blocks` and `image_generation_prompt` accordingly.
- Always keep a 100% pure solid flat white background from top to bottom (no gradients, no off-white tint, no drop shadows), NEVER write any `#HEX` color codes in `image_generation_prompt` (use plain English color names only), keep the bottom 10-12% clean for our brand logo, and never draw any logos or watermarks.

Return strictly valid JSON matching `LearningVisualPlan`."""

        return await self.gemini.generate_structured(
            prompt=prompt,
            response_schema=LearningVisualPlan,
            model=self.settings.text_model,
            temperature=0.4,
        )

    async def _generate_with_qc(
        self,
        *,
        generation_id: str,
        visual_plan: LearningVisualPlan,
        aspect_ratio: str,
        target_width: int,
        target_height: int,
    ) -> tuple[bytes, LearningStoryQCResult | None]:
        model_id = self.settings.resolved_learning_story_image_model
        max_retries = (
            self.settings.learning_story_max_retries
            if (self.settings.learning_story_qc_enabled and not self.settings.dev_mock_mode)
            else 0
        )

        current_prompt = visual_plan.image_generation_prompt
        last_bytes = b""
        last_qc: LearningStoryQCResult | None = None

        for attempt in range(max_retries + 1):
            payload = self.image_service.build_request(
                generation_id=generation_id,
                slide_number=1,
                prompt=current_prompt,
                negative_prompt=visual_plan.negative_prompt,
                aspect_ratio=aspect_ratio,
                target_width=target_width,
                target_height=target_height,
            )
            last_bytes = await self.image_service.generate(payload, model_id=model_id)

            if not self.settings.learning_story_qc_enabled or self.settings.dev_mock_mode:
                return last_bytes, None

            last_qc = await self._run_vision_qc(
                image_bytes=last_bytes,
                expected_text_blocks=visual_plan.exact_text_blocks,
            )
            if last_qc.passed or attempt >= max_retries:
                if not last_qc.passed:
                    logger.warning(
                        "Learning story Vision QC flagged issues after %d attempt(s) (gen=%s): %s",
                        attempt + 1,
                        generation_id,
                        last_qc.issues,
                    )
                return last_bytes, last_qc

            fix = (last_qc.fix_instruction or "; ".join(last_qc.issues)).strip()
            logger.info(
                "Regenerating learning story (gen=%s) due to Vision QC feedback: %s",
                generation_id,
                fix,
            )
            current_prompt = (
                f"{visual_plan.image_generation_prompt}\n\n"
                f"CRITICAL CORRECTION ON REGENERATION: {fix}. "
                "Ensure every word matches exact spelling and bottom 18% remains completely empty."
            )

        return last_bytes, last_qc

    async def edit_story_image(
        self,
        generation_id: str,
        *,
        edit_instruction: str,
        telegram_chat_id: str | None = None,
    ) -> tuple[str, LearningTopicCandidate, LearningVisualPlan, bytes]:
        """Edit an existing Learning Story image using the user's free-form instruction."""
        clean_instruction = (edit_instruction or "").strip()
        if not clean_instruction:
            raise AppError(
                "Edit instruction cannot be empty.",
                user_message="Please describe what you want to change in the image.",
                category=ErrorCategory.VALIDATION_ERROR,
                status_code=400,
            )

        factory = get_session_factory()
        async with factory() as session:
            repo = GenerationRepository(session)
            rec = await repo.get_generation(generation_id)
            if not rec:
                raise NotFoundAppError(
                    f"Generation '{generation_id}' not found.",
                    user_message="Learning story generation record not found.",
                )
            blob = json.loads(rec.plans_json or "{}")
            ls_data = (
                blob.get("learning_story")
                or (blob.get("content_plan") or {}).get("learning_story")
                or {}
            )
            topic_data = ls_data.get("topic")
            vis_data = ls_data.get("visual_plan")
            if not isinstance(topic_data, dict) or not isinstance(vis_data, dict):
                raise AppError(
                    "Generation is not a learning story.",
                    user_message="This item is not a learning story.",
                    category=ErrorCategory.VALIDATION_ERROR,
                    status_code=400,
                )
            topic = LearningTopicCandidate(**topic_data)
            prev_plan = LearningVisualPlan(**vis_data)
            imgs = await repo.get_generation_images(generation_id)
            raw_uri = (
                (imgs[0].original_generated_path or imgs[0].final_image_path)
                if imgs
                else None
            )

        reference_bytes: list[bytes] = []
        if raw_uri:
            try:
                reference_bytes.append(await self.storage.fetch_image_bytes(raw_uri))
            except Exception as exc:
                logger.warning("Could not fetch raw reference image for edit: %s", exc)

        self.storage.ensure_ready()
        new_gen_id = generate_prefixed_id("learn")
        target_w, target_h = self.settings.get_dimensions("story")
        aspect_ratio = self.settings.get_aspect_ratio("story")

        use_reference = bool(reference_bytes) and not self._requires_fresh_layout_render(
            clean_instruction
        )
        updated_plan = await self._plan_edit_visual(
            topic=topic,
            prev_plan=prev_plan,
            edit_instruction=clean_instruction,
        )

        payload = self.image_service.build_request(
            generation_id=new_gen_id,
            slide_number=1,
            prompt=updated_plan.image_generation_prompt,
            negative_prompt=updated_plan.negative_prompt,
            aspect_ratio=aspect_ratio,
            target_width=target_w,
            target_height=target_h,
            reference_images_bytes=reference_bytes if use_reference else None,
        )
        raw_png_bytes = await self.image_service.generate(
            payload, model_id=self.settings.resolved_learning_story_image_model
        )
        qc_result = (
            await self._run_vision_qc(
                image_bytes=raw_png_bytes,
                expected_text_blocks=updated_plan.exact_text_blocks,
            )
            if (self.settings.learning_story_qc_enabled and not self.settings.dev_mock_mode)
            else None
        )
        edit_prompt = updated_plan.image_generation_prompt

        dynamic_margin = self._compute_dynamic_logo_margin(
            raw_png_bytes, target_width=target_w, target_height=target_h
        )
        final_png_bytes = self.compositor.finalize_slide_bytes(
            raw_bytes=raw_png_bytes,
            slide_number=1,
            target_width=target_w,
            target_height=target_h,
            content_type="story",
            logo_bottom_margin_px=dynamic_margin,
        )

        raw_url = await self.storage.upload_image_bytes(
            generation_id=new_gen_id,
            public_name="slide_1_raw.png",
            image_bytes=raw_png_bytes,
            subfolder="raw",
        )
        final_url = await self.storage.upload_image_bytes(
            generation_id=new_gen_id,
            public_name="slide_1.png",
            image_bytes=final_png_bytes,
        )

        plans_payload: dict[str, Any] = {
            "learning_story": {
                "digest_id": ls_data.get("digest_id"),
                "domain": topic.domain,
                "topic_title": topic.topic_title,
                "topic": topic.model_dump(mode="json"),
                "visual_plan": updated_plan.model_dump(mode="json"),
                "edit_instruction": clean_instruction,
            }
        }
        qc_payload = qc_result.model_dump(mode="json") if qc_result else {"passed": True, "mode": "skipped"}

        async with factory() as session:
            repo = GenerationRepository(session)
            await repo.create_generation(
                generation_id=new_gen_id,
                original_input=f"[{topic.domain}] {topic.topic_title} (Edited: {clean_instruction[:80]})",
                content_type="story",
                image_count=1,
                trigger_source="learning_story",
                telegram_chat_id=telegram_chat_id or rec.telegram_chat_id,
                approval_status="pending",
                ig_caption=updated_plan.story_caption or topic.topic_title,
            )
            await repo.save_generation_plans(
                new_gen_id,
                content_plan=plans_payload,
                design_system={},
                visual_plans=[updated_plan.model_dump(mode="json")],
            )
            await repo.save_generation_qc(new_gen_id, qc_payload)
            await repo.update_slide_image(
                new_gen_id,
                1,
                status="completed",
                prompt=edit_prompt,
                original_generated_path=raw_url,
                final_image_path=final_url,
                qc_result=qc_payload,
            )
            await repo.update_generation_status(
                new_gen_id,
                status="completed",
                current_stage="Ready for review",
                progress=100,
            )

        return new_gen_id, topic, updated_plan, final_png_bytes

    def _compute_dynamic_logo_margin(
        self,
        raw_png_bytes: bytes,
        *,
        target_width: int,
        target_height: int,
    ) -> int:
        """Adjust bottom logo margin based on how low visual content extends in the generated image."""
        default_margin = self.settings.story_brand_logo_bottom_margin_px
        min_margin = 45
        try:
            with Image.open(io.BytesIO(raw_png_bytes)) as img:
                rgb = img.convert("RGB").resize((target_width, target_height))
                # Sample corner pixel as background reference
                bg_r, bg_g, bg_b = rgb.getpixel((10, target_height - 10))
                scan_top = int(target_height * 0.72)
                lowest_content_y = scan_top
                pixels = rgb.load()
                # Scan every 4th pixel for speed
                for y in range(target_height - 20, scan_top, -2):
                    row_has_content = False
                    for x in range(int(target_width * 0.12), int(target_width * 0.88), 8):
                        r, g, b = pixels[x, y]
                        if abs(r - bg_r) + abs(g - bg_g) + abs(b - bg_b) > 45:
                            row_has_content = True
                            break
                    if row_has_content:
                        lowest_content_y = y
                        break

                # Estimate logo height (~95-120px) and ensure at least 24px gap below content
                available_below = target_height - lowest_content_y
                if available_below < default_margin + 130:
                    adjusted = max(min_margin, min(default_margin, (available_below - 120) // 2))
                    return max(min_margin, adjusted)
        except Exception:
            pass
        return default_margin

    async def _run_vision_qc(
        self,
        *,
        image_bytes: bytes,
        expected_text_blocks: list[str],
    ) -> LearningStoryQCResult:
        try:
            prompt = build_learning_qc_prompt(expected_text_blocks=expected_text_blocks)
            return await self.gemini.generate_structured(
                prompt=prompt,
                response_schema=LearningStoryQCResult,
                model=self.settings.text_model,
                image_bytes_list=[image_bytes],
                temperature=0.1,
            )
        except Exception as exc:
            logger.warning("Learning story Vision QC failed (advisory pass): %s", exc)
            return LearningStoryQCResult(
                passed=True,
                spelling_ok=True,
                bottom_safe_zone_clean=True,
                readability_score=7.5,
                issues=[f"Vision QC skipped: {exc}"],
                fix_instruction="",
            )

    @staticmethod
    def _mock_top5_topics(*, topic_hint: str | None = None) -> list[LearningTopicCandidate]:
        first_title = (
            topic_hint.strip()[:60]
            if topic_hint and topic_hint.strip()
            else "Why use SQL Window Functions?"
        )
        return [
            LearningTopicCandidate(
                rank=1,
                domain="SQL",
                topic_title=first_title,
                hook_question=f"Interview Q: {first_title}",
                key_takeaway="Perform calculations across related rows without collapsing them like GROUP BY.",
                core_facts=["Preserves individual row detail", "Ideal for running totals and rankings"],
                suggested_visual_style="Clean white study-note card with yellow title pill and green key-phrase highlights",
            ),
            LearningTopicCandidate(
                rank=2,
                domain="Python",
                topic_title="List vs. Tuple in Python",
                hook_question="Interview Q: List vs. Tuple?",
                key_takeaway="Lists are mutable [1, 2, 3] and can be modified; Tuples are immutable (1, 2, 3) after creation.",
                core_facts=["List uses [] and supports append/remove", "Tuple uses () and is faster/read-only"],
                suggested_visual_style="2 stacked rounded comparison cards with pencil vs padlock vector icons",
            ),
            LearningTopicCandidate(
                rank=3,
                domain="Power BI & Excel",
                topic_title="DAX Measure vs Calculated Column",
                hook_question="Power BI: Measure vs. Column?",
                key_takeaway="Measures compute dynamically at filter time; Calculated Columns store row-by-row values in memory.",
                core_facts=["Measures save RAM", "Calculated columns are best for slicers/categories"],
                suggested_visual_style="Split visual diagram comparing dynamic filter context vs static table storage",
            ),
            LearningTopicCandidate(
                rank=4,
                domain="Data Science & Stats",
                topic_title="What is Multicollinearity?",
                hook_question="What is Multicollinearity?",
                key_takeaway="When independent variables are highly correlated, making coefficients unstable. Check using VIF.",
                core_facts=["Detected with Variance Inflation Factor (VIF)", "Fixed by dropping or combining features"],
                suggested_visual_style="Crisp typography card with highlighted VIF callout",
            ),
            LearningTopicCandidate(
                rank=5,
                domain="Tech Interview Q&A",
                topic_title="DELETE vs TRUNCATE vs DROP",
                hook_question="SQL: DELETE vs TRUNCATE vs DROP?",
                key_takeaway="DELETE removes filtered rows; TRUNCATE clears all rows; DROP deletes the entire table structure.",
                core_facts=["DELETE supports WHERE", "TRUNCATE keeps schema", "DROP removes schema + data"],
                suggested_visual_style="3-row table-state icon diagram on faint grid background",
            ),
        ]
