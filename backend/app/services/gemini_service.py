"""Google Gemini SDK adapter for structured multimodal text planning and quality review."""

import asyncio
import io
import json
from pathlib import Path
from typing import Any, Type, TypeVar

from google import genai
from google.genai import types
from PIL import Image
from pydantic import BaseModel

from app.config import Settings, get_settings
from app.services.genai_client import create_genai_client
from app.utils.cost_logger import log_ai_cost
from app.schemas.carousel_comparison import (
    CarouselComparisonScript,
    CarouselDesignSpec,
    CarouselScriptEditResult,
    CarouselTopicPitch,
    ComparisonSlideItem,
)
from app.schemas.content_plan import (
    ContentAnalysisAndPlan,
    ContentPlan,
    ContentUnderstanding,
    FreshStoryVisualPrompt,
    SlidePlan,
    StoryEditDecision,
    StoryEditorialSpec,
)
from app.schemas.design_system import ColorPalette, DesignSystem
from app.schemas.news import (
    CaptionRewriteOutput,
    NewsRankingBundle,
    RankedNewsItemOutput,
)
from app.schemas.quality import QualityReview, SlideReview
from app.schemas.visual_plan import (
    DesignAndVisualPlanBundle,
    LeanSlideOutput,
    LeanUnifiedPlanBundle,
    ReferenceMetadata,
    SlideVisualPlan,
    UnifiedPlanBundle,
)
from app.utils.errors import (
    AIAPIError,
    ConfigurationAppError,
    ErrorCategory,
    classify_genai_error,
)
from app.utils.logging import get_logger

logger = get_logger(__name__)
T = TypeVar("T", bound=BaseModel)


class GeminiService:
    """Service wrapping Google Gen AI SDK for structured planning and multimodal review."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()
        self._client: genai.Client | None = None

    def _get_client(self) -> genai.Client:
        if self._client is None:
            self._client = create_genai_client(self.settings)
        return self._client

    async def generate_structured(
        self,
        *,
        prompt: str,
        response_schema: Type[T],
        model: str | None = None,
        image_paths: list[Path] | None = None,
        image_bytes_list: list[bytes] | None = None,
        temperature: float = 0.3,
        thinking_budget: int | None = None,
    ) -> T:
        """Call Gemini asynchronously and return a validated Pydantic model instance."""
        target_model = (model or self.settings.text_model).strip()
        if not target_model:
            raise ConfigurationAppError(
                "No Gemini text model configured.",
                user_message="TEXT_MODEL is empty in backend configuration.",
                category=ErrorCategory.INVALID_MODEL,
            )

        if self.settings.dev_mock_mode:
            return self._mock_structured_response(
                prompt=prompt,
                response_schema=response_schema,
                image_paths=image_paths,
            )

        client = self._get_client()
        contents: list[Any] = []
        opened_images: list[Image.Image] = []
        try:
            if image_bytes_list:
                for raw in image_bytes_list:
                    img = Image.open(io.BytesIO(raw))
                    img.load()
                    opened_images.append(img)
                    contents.append(img)
            elif image_paths:
                for path in image_paths:
                    img = Image.open(path)
                    img.load()
                    opened_images.append(img)
                    contents.append(img)
            contents.append(prompt)

            thinking_cfg = (
                types.ThinkingConfig(thinking_budget=thinking_budget)
                if thinking_budget is not None and thinking_budget >= 0
                else None
            )
            config = types.GenerateContentConfig(
                response_mime_type="application/json",
                response_schema=response_schema,
                temperature=temperature,
                thinking_config=thinking_cfg,
            )

            max_retries = self.settings.max_api_retries
            last_error: AIAPIError | None = None

            for attempt in range(max_retries + 1):
                try:
                    response = await client.aio.models.generate_content(
                        model=target_model,
                        contents=contents,
                        config=config,
                    )
                    log_ai_cost(
                        response,
                        model=target_model,
                        call_type="text",
                        label=response_schema.__name__,
                    )
                    parsed = getattr(response, "parsed", None)
                    if isinstance(parsed, response_schema):
                        return parsed

                    raw_text = getattr(response, "text", None)
                    if raw_text:
                        data = json.loads(raw_text)
                        return response_schema.model_validate(data)

                    # Check for safety blocks in candidates
                    candidates = getattr(response, "candidates", None) or []
                    if candidates:
                        finish_reason = str(getattr(candidates[0], "finish_reason", ""))
                        if "SAFETY" in finish_reason.upper() or "BLOCK" in finish_reason.upper():
                            raise AIAPIError(
                                f"Blocked by Gemini safety filter: {finish_reason}",
                                user_message="Request blocked by AI safety filters.",
                                category=ErrorCategory.SAFETY_REJECTION,
                                retryable=False,
                                status_code=422,
                            )

                    raise AIAPIError(
                        "Empty or unparseable structured response from Gemini.",
                        user_message="AI returned an invalid structured response.",
                        category=ErrorCategory.INVALID_RESPONSE,
                        retryable=True,
                    )
                except Exception as exc:
                    if (
                        config.thinking_config is not None
                        and "thinking" in str(exc).lower()
                    ):
                        logger.info(
                            "Model %s rejected thinking_config; retrying without it.",
                            target_model,
                        )
                        config = types.GenerateContentConfig(
                            response_mime_type="application/json",
                            response_schema=response_schema,
                            temperature=temperature,
                        )
                        continue
                    classified = classify_genai_error(exc, model_name=target_model)
                    last_error = classified
                    logger.warning(
                        "Gemini structured call failed (model=%s, attempt=%d/%d, category=%s): %s",
                        target_model,
                        attempt + 1,
                        max_retries + 1,
                        classified.category.value,
                        classified.message,
                    )
                    if not classified.retryable or attempt >= max_retries:
                        raise classified from exc
                    await asyncio.sleep(1.5 * (2**attempt))

            assert last_error is not None
            raise last_error
        finally:
            for img in opened_images:
                img.close()

    def _mock_structured_response(
        self,
        *,
        prompt: str,
        response_schema: Type[T],
        image_paths: list[Path] | None = None,
    ) -> T:
        """Deterministic mock outputs used ONLY when DEV_MOCK_MODE=true."""
        import re

        if response_schema is LeanUnifiedPlanBundle:
            count_match = re.search(r"Create a cohesive plan for\s+(\d+)", prompt)
            count = int(count_match.group(1)) if count_match else 3
            ref_ids = re.findall(r"reference_id='([^']+)'", prompt)
            ref_names = re.findall(r"filename='([^']+)'", prompt)
            refs = [
                ReferenceMetadata(
                    reference_id=rid,
                    filename=ref_names[idx] if idx < len(ref_names) else f"ref_{idx + 1}.png",
                    inferred_role="style",
                    description="Mock reference visual style and palette guide.",
                    preservation_instructions="Preserve key visual motif and palette harmony.",
                    apply_to_slides=list(range(1, count + 1)),
                )
                for idx, rid in enumerate(ref_ids)
            ]
            slides = [
                LeanSlideOutput(
                    slide_number=i,
                    headline=f"Studio Concept {i}",
                    supporting_text="Concise visual storytelling aligned with your prompt.",
                    cta=None,
                    render_text_in_image=False,
                    image_prompt=f"Editorial studio artwork for slide {i}, clean atmospheric lighting.",
                    negative_prompt="watermark, blurry, distorted",
                    use_reference_ids=ref_ids if i == 1 else [],
                )
                for i in range(1, count + 1)
            ]
            story_editorial = None
            if "story_editorial" in prompt:
                arch_m = re.search(r"`layout_archetype='([^']+)'`", prompt)
                font_m = re.search(r"`font_pair='([^']+)'`", prompt)
                bg_m = re.search(r"`bg_color='([^']+)'`", prompt)
                txt_m = re.search(r"`text_color='([^']+)'`", prompt)
                body_m = re.search(r"`body_color='([^']+)'`", prompt)
                acc_m = re.search(r"`accent_color='([^']+)'`", prompt)
                story_editorial = StoryEditorialSpec(
                    template_style=None,
                    layout_archetype=arch_m.group(1) if arch_m else "top_fade_editorial",  # type: ignore[arg-type]
                    font_pair=font_m.group(1) if font_m else "modern_sans",  # type: ignore[arg-type]
                    bg_color=bg_m.group(1) if bg_m else "#050E26",
                    text_color=txt_m.group(1) if txt_m else "#FFFFFF",
                    body_color=body_m.group(1) if body_m else "#FFFFFF",
                    accent_color=acc_m.group(1) if acc_m else "#00E5FF",
                    headline="Mock Verified AI Tech Update",
                    headline_highlights=["Verified AI"],
                    callout_pill=None,
                    body_paragraphs=[
                        "Grounded summary extracted strictly from verified news source excerpts."
                    ],
                    body_highlights=["verified news"],
                    top_visual_prompt="Editorial real-world developer workstation photograph, no text, no watermark.",
                )

            return LeanUnifiedPlanBundle(
                mode="creative",
                title="Mock Editorial Series",
                language="English",
                tone="Editorial and modern",
                design_theme="Warm Editorial Studio (DEV MOCK)",
                design_description="Clean studio minimalism with warm neutrals and amber accents.",
                visual_art_style="Minimalist studio photography",
                lighting_style="Soft diffused directional studio lighting",
                instagram_caption="Mock editorial insight crafted for Instagram.",
                hashtags=["#AI", "#TechNews", "#Innovation"],
                story_editorial=story_editorial,
                references=refs,
                slides=slides,
            )  # type: ignore[return-value]

        if response_schema is UnifiedPlanBundle:
            content_bundle = self._mock_structured_response(
                prompt=prompt,
                response_schema=ContentAnalysisAndPlan,
                image_paths=image_paths,
            )
            count_match = re.search(r"Exact Required Slide Count:\s*(\d+)", prompt)
            count = int(count_match.group(1)) if count_match else content_bundle.content_plan.total_slides
            design_prompt = prompt.replace(
                f"Exact Required Slide Count: {count}",
                f"ALL {count} slides",
            )
            design_bundle = self._mock_structured_response(
                prompt=design_prompt,
                response_schema=DesignAndVisualPlanBundle,
                image_paths=image_paths,
            )
            return UnifiedPlanBundle(
                understanding=content_bundle.understanding,
                content_plan=content_bundle.content_plan,
                design_system=design_bundle.design_system,
                references=design_bundle.references,
                visual_plans=design_bundle.visual_plans,
            )  # type: ignore[return-value]

        if response_schema is ContentAnalysisAndPlan:
            count_match = re.search(r"Exact Required Slide Count:\s*(\d+)", prompt)
            count = int(count_match.group(1)) if count_match else 3
            type_match = re.search(r"Target Format:\s*(carousel|story)", prompt)
            ctype = type_match.group(1) if type_match else "carousel"
            roles = ["Hook", "Insight", "Framework", "Example", "Solution", "CTA"]
            slides = []
            for i in range(1, count + 1):
                role = "Hook" if i == 1 else ("CTA" if i == count else roles[i % len(roles)])
                slides.append(
                    SlidePlan(
                        slide_number=i,
                        slide_role=role,
                        headline=(
                            "Design Clarity Drives Conversion"
                            if i == 1
                            else (f"Key Principle #{i - 1}" if i < count else "Save & Build Yours")
                        ),
                        supporting_text=(
                            "Structured visual hierarchy helps audiences absorb your core idea in seconds."
                            if i < count
                            else "Apply this system across your next campaign for instant consistency."
                        ),
                        key_message=f"Core takeaway for slide {i}",
                        cta="Swipe Next" if i == 1 else ("Follow for More" if i == count else None),
                        content_notes="DEV_MOCK_MODE output",
                        visual_direction=f"Minimal editorial studio scene illustrating point {i}.",
                    )
                )
            return ContentAnalysisAndPlan(
                understanding=ContentUnderstanding(
                    mode="creative",
                    topic="Instagram Creative Studio Mock Topic",
                    content_intent="educate",
                    target_audience="Creators and founders",
                    language="English",
                    tone="Editorial and modern",
                    content_category="design",
                    main_message="Consistent creative systems elevate brand storytelling.",
                    desired_outcome="Save and share the carousel",
                    cta="Follow for more",
                    has_explicit_slides=False,
                ),
                content_plan=ContentPlan(
                    title="Mock Editorial Series",
                    content_type=ctype,  # type: ignore[arg-type]
                    language="English",
                    topic="Creative Direction",
                    audience="Creators and founders",
                    tone="Editorial and modern",
                    objective="Educate and engage",
                    total_slides=count,
                    content_summary="Mock structured carousel/story plan generated in DEV_MOCK_MODE.",
                    brand_name="@studio.preview",
                    slides=slides,
                ),
            )  # type: ignore[return-value]

        if response_schema is DesignAndVisualPlanBundle:
            count_match = re.search(r"ALL\s+(\d+)\s+slides", prompt)
            count = int(count_match.group(1)) if count_match else 3
            ratio_match = re.search(r"aspect ratio\s+(4:5|9:16)", prompt)
            aspect = ratio_match.group(1) if ratio_match else "4:5"
            layouts = ["hero", "split", "centered_visual", "editorial", "comparison", "cta"]
            safe_areas = ["bottom", "top", "bottom", "top", "top", "center"]
            ref_ids = re.findall(r"reference_id='([^']+)'", prompt)
            ref_names = re.findall(r"filename='([^']+)'", prompt)
            refs = [
                ReferenceMetadata(
                    reference_id=rid,
                    filename=ref_names[idx] if idx < len(ref_names) else f"ref_{idx + 1}.png",
                    inferred_role="style",
                    description="Mock reference visual style and palette guide.",
                    preservation_instructions="Preserve key visual motif and palette harmony.",
                    apply_to_slides=list(range(1, count + 1)),
                )
                for idx, rid in enumerate(ref_ids)
            ]
            plans = [
                SlideVisualPlan(
                    slide_number=i,
                    visual_concept=f"Editorial visual concept {i}",
                    subject=f"Minimalist architectural sculptural form #{i}",
                    environment="Clean studio backdrop with soft atmospheric depth",
                    composition=f"Balanced {layouts[(i - 1) % len(layouts)]} framing",
                    camera_view="Medium editorial shot",
                    lighting="Soft diffused studio key light with subtle warm rim",
                    background="Warm slate gradient with uncluttered negative space",
                    color_palette="Deep charcoal, warm ivory, burnt amber accent",
                    typography_direction="Bold sans headline with clean supporting copy",
                    text_safe_area=safe_areas[(i - 1) % len(safe_areas)],  # type: ignore[arg-type]
                    image_prompt=(
                        f"Editorial studio artwork for slide {i}, minimalist architectural sculpture, "
                        "clean negative space, soft diffused lighting, no text, no letters, no words."
                    ),
                    negative_prompt="text, letters, watermark, clutter, low quality",
                    layout_type=layouts[(i - 1) % len(layouts)],  # type: ignore[arg-type]
                    aspect_ratio=aspect,
                    reference_instructions="Follow overall style harmony." if refs else "",
                    use_reference_ids=ref_ids if i == 1 else [],
                )
                for i in range(1, count + 1)
            ]
            return DesignAndVisualPlanBundle(
                design_system=DesignSystem(
                    design_theme="Warm Editorial Studio (DEV MOCK)",
                    design_description="Clean studio minimalism with warm neutrals and amber accents.",
                    color_palette=ColorPalette(
                        primary="#18181B",
                        secondary="#27272A",
                        accent="#D97706",
                        background="#111113",
                        surface="#1C1C21",
                        text_primary="#FAFAFA",
                        text_secondary="#D4D4D8",
                    ),
                    background_style="Deep matte charcoal studio surface",
                    typography_style="Bold modern geometric sans-serif",
                    visual_art_style="Minimalist studio still-life photography",
                    lighting_style="Soft diffused directional studio lighting",
                    composition_rules="Reserve clear negative space for programmatic typography",
                    spacing_rules="Generous outer margins and clean visual hierarchy",
                    branding_rules="Subtle top-right slide counter and bottom brand signature",
                    visual_consistency_rules="Consistent color grading and lighting across slides",
                    text_rendering_rules="High-contrast ivory text over dark gradient scrim",
                    negative_visual_rules="No baked-in AI text, no watermarks, no stock clichés",
                ),
                references=refs,
                visual_plans=plans,
            )  # type: ignore[return-value]

        if response_schema is QualityReview:
            nums_match = re.search(r"slide order:\s*\[([^\]]+)\]", prompt)
            nums = (
                [int(x.strip()) for x in nums_match.group(1).split(",") if x.strip().isdigit()]
                if nums_match
                else [1]
            )
            return QualityReview(
                overall_status="pass",
                overall_score=8.8,
                summary="Mock quality review passed (DEV_MOCK_MODE).",
                issues=[],
                slides=[
                    SlideReview(
                        slide_number=n,
                        status="pass",
                        score=8.8,
                        issues=[],
                        severity="low",
                        correction_action="none",
                    )
                    for n in nums
                ],
            )  # type: ignore[return-value]

        if response_schema is NewsRankingBundle:
            blocks = re.findall(
                r"- candidate_id:\s*(\S+)\s+category_hint:\s*(\S+)\s+source_name:\s*(.+?)\s+published_at:\s*\S+\s+source_url:\s*(\S+)\s+title:\s*(.+?)\s+excerpt:\s*(.+?)(?=\n\n- candidate_id:|\n\nOutput Format:|\Z)",
                prompt,
                flags=re.DOTALL,
            )
            ranked = []
            for cid, cat, src, url, title, excerpt in blocks[:5]:
                clean_title = " ".join(title.split())
                clean_excerpt = " ".join(excerpt.split())
                facts = [clean_title]
                if clean_excerpt and clean_excerpt != "(No summary provided)":
                    facts.append(clean_excerpt[:200])
                valid_cat = cat if cat in ("ai", "it", "tech", "data") else "tech"
                ranked.append(
                    RankedNewsItemOutput(
                        candidate_id=cid.strip(),
                        source_url=url.strip(),
                        category=valid_cat,  # type: ignore[arg-type]
                        verified_facts=facts,
                        why_relevant=f"Verified {valid_cat.upper()} update from {src.strip()}.",
                    )
                )
            return NewsRankingBundle(selected_items=ranked)  # type: ignore[return-value]

        if response_schema is CaptionRewriteOutput:
            no_tags = "empty" in prompt.lower() or "no hashtags" in prompt.lower()
            topic_m = re.search(r"- Topic:\s*(.+)", prompt)
            topic_txt = topic_m.group(1).strip() if topic_m else "Verified Tech Insights"
            return CaptionRewriteOutput(
                instagram_caption=(
                    f"🚀 Level up your prep on {topic_txt}!\n\n"
                    "💡 Save these practical shifts before your next interview or office review."
                ),
                hashtags=[] if no_tags else ["#DataAnalytics", "#MISExecutive", "#FreshersJobs"],
            )  # type: ignore[return-value]

        if response_schema is StoryEditDecision:
            req_match = re.search(
                r'User\'s Edit Request:\s*"""\s*(.*?)\s*"""', prompt, flags=re.DOTALL
            )
            user_edit_only = (req_match.group(1) if req_match else prompt).lower()
            wants_visual = any(
                w in user_edit_only
                for w in (
                    "photo",
                    "picture",
                    "visual",
                    "image",
                    "soldier",
                    "server",
                    "background scene",
                    "change",
                    "replace",
                )
            )
            wants_fresh = wants_visual and any(
                w in user_edit_only for w in ("new", "change", "replace", "achi nahi", "news")
            )
            title_m = re.search(r"Verified News Headline:\s*(.+)", prompt)
            news_topic = title_m.group(1).strip() if title_m else "modern enterprise AI technology"
            return StoryEditDecision(
                edit_visual=wants_visual,
                edit_layout_or_text=True,
                visual_correction_prompt=(
                    f"Clean editorial real-world photography directly depicting {news_topic}, sharp lighting, no text, no logos."
                    if wants_visual
                    else ""
                ),
                regenerate_fresh_visual=wants_fresh,
                updated_spec=StoryEditorialSpec(
                    layout_archetype="top_fade_editorial",
                    font_pair="condensed_tech",
                    bg_color="#050E26",
                    text_color="#FFFFFF",
                    body_color="#FFFFFF",
                    accent_color="#00E5FF",
                    hero_height_pct=48,
                    headline_size_px=96,
                    body_size_px=48,
                    content_gap_px=20,
                    logo_gap_px=36,
                    logo_bottom_margin_px=105,
                    headline="Updated Verified Tech Headline",
                    headline_highlights=["Verified Tech"],
                    callout_pill=None,
                    body_paragraphs=[
                        "Updated larger typography and tightened vertical spacing applied cleanly."
                    ],
                    body_highlights=["larger typography"],
                    top_visual_prompt=(
                        f"Clean editorial real-world scene depicting {news_topic}, no text."
                        if wants_visual
                        else "Clean realistic tech workplace photo, no text."
                    ),
                ),
                change_summary="Adjusted spacing, font pairing, and larger text sizes.",
            )  # type: ignore[return-value]

        if response_schema is FreshStoryVisualPrompt:
            title_m = re.search(r"Verified News Headline:\s*(.+)", prompt)
            news_topic = title_m.group(1).strip() if title_m else "modern AI technology release"
            return FreshStoryVisualPrompt(
                visual_prompt=(
                    f"Authentic editorial photograph and clean close-up studio scene illustrating {news_topic}, "
                    "dramatic lighting, rich depth of field, zero embedded text, zero logos."
                ),
                negative_prompt="text, watermarks, logos, wireframe cubes, generic neon lines, cement, construction site",
                scene_angle=f"Editorial focus on {news_topic[:36]}",
            )  # type: ignore[return-value]

        if response_schema is CarouselTopicPitch:
            dom_m = re.search(r"Domain Pillar:\s*\*\*([^*]+)\*\*", prompt)
            domain = dom_m.group(1).strip() if dom_m else "Data Analytics"
            focus_m = re.search(r"User Requested Topic Focus[^:]*:\s*(.+)", prompt)
            base_candidates = [
                f"{domain} Interview Mistakes That Cost Freshers Offers",
                f"{domain} Metrics vs Business Impact Comparison",
                f"{domain} Daily Workflow Mistakes Beginners Make",
                f"Real {domain} Concepts Beginners Confuse",
            ]
            chosen = (
                focus_m.group(1).strip()
                if focus_m
                else next((c for c in base_candidates if c not in prompt), base_candidates[-1])
            )
            return CarouselTopicPitch(
                domain=domain,
                target_audience_segment="Beginners, freshers & job seekers",
                topic_title=chosen,
                target_angle=f"Practical {domain} mindset shift helping freshers stand out in interviews.",
                sub_concepts=[
                    "Scroll Hook Misconception",
                    "Tool vs Business Value",
                    "Edge Case Handling",
                    "Metric Interpretation Trap",
                    "Automated vs Manual Workflow",
                    "Accuracy & Validation Habit",
                    "Scale & Comparison Rule",
                    "Outlier & Exception Mindset",
                    "Senior Interview Phrasing",
                ],
            )  # type: ignore[return-value]

        if response_schema is CarouselComparisonScript:
            dom_m = re.search(r"- Domain:\s*(.+)", prompt)
            topic_m = re.search(r"- Topic Title:\s*(.+)", prompt)
            domain = dom_m.group(1).strip() if dom_m else "Data Analytics"
            topic = topic_m.group(1).strip() if topic_m else "Mock Comparison Topic"
            slides = [
                ComparisonSlideItem(
                    slide_number=i,
                    concept_title=f"Concept {i}" if i < 10 else "Follow CTA",
                    wrong_text=(
                        "If you're not following us, you're probably never going to see us again."
                        if i == 10
                        else f"Guessing {domain} step {i} blindly"
                    ),
                    right_text=(
                        "If you are, then Congratulations! You're growing every day..."
                        if i == 10
                        else f"Solving {domain} step {i} with clear business logic"
                    ),
                )
                for i in range(1, 11)
            ]
            want_tags = "return an **empty list `[]`**" not in prompt
            return CarouselComparisonScript(
                domain=domain,
                topic_title=topic,
                target_audience_segment="Beginners, freshers & job seekers",
                hook_summary=f"Practical {domain} shifts every beginner and job seeker needs.",
                design_spec=CarouselDesignSpec(),
                slides=slides,
                instagram_caption=(
                    f"📊 Save this {domain} checklist before your next interview!\n\n"
                    "💡 Small phrasing & mindset upgrades make a massive difference on Day 1."
                ),
                hashtags=(
                    ["#DataAnalytics", "#BusinessAnalytics", "#MISExecutive", "#FreshersJobs"]
                    if want_tags
                    else []
                ),
            )  # type: ignore[return-value]

        if response_schema is CarouselScriptEditResult:
            json_m = re.search(r"Current Script & Design Spec \(JSON\):\s*(\{.*?\})\s*\n\n(?:SCOPE:|User's Edit Instructions:)", prompt, flags=re.DOTALL)
            req_m = re.search(r'User\'s Edit Instructions:\s*"""\s*(.*?)\s*"""', prompt, flags=re.DOTALL)
            edit_note = (req_m.group(1).strip() if req_m else "Refined")
            low_edit = edit_note.lower()
            base_script = (
                CarouselComparisonScript.model_validate_json(json_m.group(1))
                if json_m
                else self._mock_structured_response(prompt="", response_schema=CarouselComparisonScript)
            )
            design = base_script.design_spec
            is_global = False
            if "serif" in low_edit:
                design = design.model_copy(update={"font_pair": "editorial_serif"})
                is_global = True
            elif "round" in low_edit:
                design = design.model_copy(update={"font_pair": "rounded_clean"})
                is_global = True
            elif "tech" in low_edit or "condensed" in low_edit:
                design = design.model_copy(update={"font_pair": "condensed_tech"})
                is_global = True
            if any(k in low_edit for k in ("icon", "cross", "right", "bold", "circle", "badge")):
                is_global = True
                if "circle" in low_edit or "badge" in low_edit:
                    design = design.model_copy(update={"icon_style": "badge_circle"})
                elif "thin" in low_edit or "minimal" in low_edit:
                    design = design.model_copy(update={"icon_style": "minimal_thin", "icon_stroke_width": 12})
                else:
                    design = design.model_copy(update={"icon_style": "bold_heavy", "icon_stroke_width": 26})
            if any(k in low_edit for k in ("iotaacademy", "footer", "handle", "bada", "bigger", "size")):
                is_global = True
                if "iotaacademy" in low_edit or "footer" in low_edit or "handle" in low_edit:
                    design = design.model_copy(update={"footer_size_px": 42})
                else:
                    design = design.model_copy(update={"font_size_px": 62})
            if "green" in low_edit:
                is_global = True
                design = design.model_copy(update={"right_color": "#149E1A"})
            if "all slides" in low_edit or "sab" in low_edit:
                is_global = True

            updated_slides = [
                s.model_copy(update={"right_text": f"{s.right_text} ({edit_note[:32]})"})
                if (s.slide_number == 2 and not is_global)
                else s
                for s in base_script.slides
            ]
            return CarouselScriptEditResult(
                updated_script=base_script.model_copy(
                    update={"slides": updated_slides, "design_spec": design}
                ),
                edited_slide_numbers=list(range(1, 11)) if is_global else [2],
                apply_to_all_slides=is_global,
                change_summary=f"Applied requested edit: {edit_note[:45]}",
            )  # type: ignore[return-value]

        raise ConfigurationAppError(f"Unsupported mock schema: {response_schema.__name__}")
