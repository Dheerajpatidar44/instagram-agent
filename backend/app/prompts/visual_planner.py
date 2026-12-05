"""Prompt builders for unified single-call planning and visual planning."""

from typing import Any

from app.prompts.design_system import build_design_system_rules_section
from app.schemas.content_plan import ContentPlan
from app.schemas.news import NewsSourceSnapshot
from app.schemas.request import UploadedReferenceInput


def _build_reference_section(reference_files: list[UploadedReferenceInput]) -> str:
    if not reference_files:
        return "\nUploaded Reference Images: None (`references` must be `[]`).\n"
    ref_lines = "\n".join(
        f"- reference_id='{r.reference_id}', filename='{r.original_filename}'"
        for r in reference_files
    )
    return f"""
Uploaded Reference Images (attached in order):
{ref_lines}
- Inspect each image and set `inferred_role` (`product`, `person_character`, `brand`, `logo`, `style`, `composition`, `environment`, or `other`) without assuming every reference is a character.
- Add brief `preservation_instructions` and `apply_to_slides`, keeping `reference_id` and `filename` exact.
"""


def _build_news_context_section(
    news_meta: NewsSourceSnapshot | None,
    content_type: str,
    hero_tone_hint: str | None = None,
    recent_story_themes: list[dict[str, Any]] | None = None,
    recommended_theme: dict[str, Any] | None = None,
) -> str:
    if not news_meta:
        return ""
    facts_bullets = "\n".join(f"  - {fact}" for fact in news_meta.verified_facts)
    excerpt_block = (
        f"- Additional Verified Article Excerpt:\n  {news_meta.article_excerpt[:700]}\n"
        if news_meta.article_excerpt
        else ""
    )
    tone_guidance = ""
    if hero_tone_hint == "light":
        tone_guidance = (
            "\n  * OFFICIAL PHOTO TONE DETECTED: BRIGHT / WHITE BACKGROUND! Prefer a clean light editorial palette "
            "(`layout_archetype='split_editorial'` or `'top_fade_editorial'`, bright light `bg_color` like `#F7F3EE`, `#F4F6FA`, `#FAF8F5`, `#F1F5F9`, "
            "high-contrast dark ink `text_color` & `body_color` like `#081229` / `#18181B`) so the top image blends cleanly."
        )
    elif hero_tone_hint == "dark":
        tone_guidance = (
            "\n  * OFFICIAL PHOTO TONE DETECTED: DARK / MOODY. Pair with any rich, deep, harmonious dark canvas color "
            "tailored to the news topic (e.g., deep navy, midnight slate, forest teal, obsidian charcoal, deep wine/indigo — vary freely across stories) "
            "and crisp `#FFFFFF` for BOTH `text_color` and `body_color`."
        )

    rotation_guidance = ""
    if recent_story_themes:
        recent_summary = "; ".join(
            f"{t.get('layout_archetype')}/{t.get('font_pair')}/{t.get('bg_color')}"
            for t in recent_story_themes[:4]
        )
        rotation_guidance += f"\n  * VARIETY REQUIREMENT — Recent Stories already used: [{recent_summary}]. Choose a fresh color mood and font pairing that differs from the immediately preceding Story!"
    if recommended_theme:
        rotation_guidance += (
            "\n  * Suggested Non-Repeating Direction (adapt colors & fonts creatively to fit the news topic while keeping Hero-Top readability): "
            f"`layout_archetype='{recommended_theme['layout_archetype']}'`, "
            f"`font_pair='{recommended_theme['font_pair']}'`, "
            f"`bg_color='{recommended_theme['bg_color']}'`, "
            f"`text_color='{recommended_theme['text_color']}'`, "
            f"`body_color='{recommended_theme['body_color']}'`, "
            f"`hero_height_pct={recommended_theme['hero_height_pct']}`, "
            f"`text_align='left'`."
        )

    if content_type == "story":
        return f"""
Verified News Source Context (STRICT FACT-LOCKING ACTIVE):
- Verified Title: {news_meta.title}
- Verified Facts (ONLY use facts listed below; NEVER invent numbers, benchmarks, quotes, or dates):
{facts_bullets}
{excerpt_block}- REQUIRED `story_editorial` FIELD: Populate `story_editorial` (`StoryEditorialSpec`) with clean Hero-Top editorial structure and dynamic topic-matched styling:{rotation_guidance}{tone_guidance}
  * `layout_archetype`: Use ONLY clean edge-to-edge top-photo framing — alternate naturally between `"top_fade_editorial"` (smooth bottom photo fade into canvas) and `"split_editorial"` (crisp clean boundary between top photo and lower typography); always keep `text_align="left"` and put the image at the top with headline + body below. Never use boxed middle cards or full-screen overlay clutter.
  * `font_pair`: rotate dynamically across `"modern_sans"`, `"editorial_serif"`, `"condensed_tech"`, and `"punchy_geometric"` matching the topic tone (e.g., `"editorial_serif"` for hardware/business/policy/analysis, `"modern_sans"` or `"condensed_tech"` for AI/security/cloud, `"punchy_geometric"` for consumer tech launches).
  * Dynamic Colors (`bg_color`, `text_color`, `body_color`, `accent_color`): freely pick rich, harmonious high-contrast colors suited to the topic; on dark backgrounds always use crisp `#FFFFFF` for `text_color` and `body_color`.
  * Clean Large Typography & Balanced Spacing (`hero_height_pct`, `headline_size_px`, `body_size_px`, `content_gap_px`, `logo_gap_px`): set bold readable text (`headline_size_px` 84–94, `body_size_px` 40–46, `hero_height_pct` 44–50, `content_gap_px` 22–28, `logo_gap_px` 40–54, `logo_bottom_margin_px` 95–120) so the hero photo, large text, and bottom logo sit cleanly without wasted empty space.
  * `headline`: 4-8 punchy words (NO `"TECH NEWS"`, NO `"Source:"`, NO colons with labels).
  * `headline_highlights`: `[]` by default so headline color stays clean and uniform.
  * `callout_pill`: `null` (do NOT add skewed badge stickers on Stories unless explicitly requested).
  * `body_paragraphs`: 1 or 2 clear, crisp paragraphs totaling <= 38 words strictly from the verified facts.
  * `body_highlights`: `[]` by default so body copy reads cleanly with uniform crisp contrast.
  * `top_visual_prompt`: Text-free, subject-specific editorial visual prompt depicting the actual company, product, hardware, software environment, or real human workflow in the news (clean edge-to-edge composition with upper breathing room; zero text, zero logos, zero wireframe cubes, zero generic diagonal neon streaks).
- Also set `slides[0].render_text_in_image = false` and `slides[0].image_prompt = story_editorial.top_visual_prompt`.
"""
    return f"""
Verified News Source Context (STRICT FACT-LOCKING ACTIVE):
- Verified Title: {news_meta.title}
- Internal Source Name (for `instagram_caption` ONLY, NEVER print on images): {news_meta.source_name} ({news_meta.category.upper()})
- Verified Facts (ONLY use facts listed below; NEVER invent numbers, benchmarks, quotes, or dates):
{facts_bullets}
{excerpt_block}- For this Instagram Carousel, break the verified story down cleanly across the slides: Slide 1 clear news hook, middle slides concrete verified insights/implications, final slide grounded takeaway/discussion prompt. Also write a crisp, factual `instagram_caption` citing `Source: {news_meta.source_name}` plus 5-8 relevant tech/AI/data `hashtags`.
- STRICTLY FORBIDDEN ON IMAGES: NEVER print any "Source: ...", "TECH NEWS", "AI NEWS", or unrequested CTA tag inside any slide artwork.
"""


def _build_story_brand_layout_section(
    content_type: str, news_meta: NewsSourceSnapshot | None = None
) -> str:
    if content_type != "story" or news_meta is not None:
        return ""
    return """
3. **Instagram Story Composition & Logo Safe-Zone Rule**:
   - Keep the ENTIRE canvas background completely uniform, smooth, and seamless from top edge to bottom edge—NEVER paint a separate dark box, black strip, or contrasting rectangle bar at the bottom.
   - Leave the bottom ~16% uncluttered naturally by placing main text and hero focal elements slightly higher in the middle/upper frame.
   - NEVER draw or render any brand logo, "IOTA ACADEMY", or "ia" icon yourself—the exact brand logo will be stamped cleanly afterward.
"""


def build_unified_planning_prompt(
    *,
    original_input: str,
    content_type: str,
    requested_image_count: int,
    aspect_ratio: str,
    width: int,
    height: int,
    reference_files: list[UploadedReferenceInput],
    news_meta: NewsSourceSnapshot | None = None,
    hero_tone_hint: str | None = None,
    recent_story_themes: list[dict[str, Any]] | None = None,
    recommended_theme: dict[str, Any] | None = None,
) -> str:
    """Build single-call prompt producing Understanding, ContentPlan, DesignSystem, References, and VisualPlans."""
    format_label = "Instagram Carousel (4:5 portrait)" if content_type == "carousel" else "Instagram Story (9:16 vertical)"
    ref_section = _build_reference_section(reference_files)
    news_section = _build_news_context_section(
        news_meta,
        content_type,
        hero_tone_hint=hero_tone_hint,
        recent_story_themes=recent_story_themes,
        recommended_theme=recommended_theme,
    )
    story_brand_section = _build_story_brand_layout_section(content_type, news_meta)
    design_rules = build_design_system_rules_section()

    return f"""Role:
You are an expert Instagram Creative Director and Visual Prompt Writer.

Objective:
Create a cohesive plan for {requested_image_count} {format_label} image(s) ({width}x{height}px, aspect ratio {aspect_ratio}) tailored directly to the user's request.

User Request:
\"\"\"
{original_input.strip()}
\"\"\"
{news_section}{ref_section}
{design_rules}

Planning Guidelines:
1. **Follow the User's Intent & Mode**:
   - Short topic/brief (`mode="creative"`): Develop a natural, engaging narrative across EXACTLY {requested_image_count} slide(s) numbered 1..{requested_image_count}.
   - Detailed script/copy (`mode="script"`): Preserve the user's core message, facts, and wording accurately without inventing claims, organizing into EXACTLY {requested_image_count} slide(s).
   - Match the user's language across all text.

2. **Write Natural, Cohesive Image Prompts (Like a Top AI Visual Designer)**:
   - Write each `image_prompt` the way a great designer prompts an image model directly—vivid, specific, and tailored to the exact mood, domain, and details in the user's request.
   - Use concrete, recognizable visual storytelling drawn from the user's subject (real scenes, objects, environments, people, or metaphors mentioned/implied by the brief) rather than falling back to generic abstract shapes unless the user wants abstract art.
   - **Unified Full-Frame Composition**: Treat the entire canvas as ONE seamless, edge-to-edge composition. Never split the image into a flat solid text box on top and an unrelated picture below.
   - **User-Driven Text on Image (`render_text_in_image`)**:
     - If the user wants a pure photo/visual/product shot (or asks for no text), set `render_text_in_image=false` and instruct the image generator to create pure visual artwork with no text.
     - If the user's brief calls for headlines, copy, quotes, news, offers, or carousel slides, set `render_text_in_image=true` and describe in `image_prompt` how the exact planned copy should be integrated naturally and legibly into the artwork's typography, hierarchy, lighting, and graphic styling.
     - Never inject unrequested CTAs, badges, or fake publication tags (such as `"Swipe up for full report"`, `"Swipe up"`, `"Link in bio"`, `"Learn more"`, `"Save & Share"`, `"HOOK"`, `"INSIGHT"`, `"01 / 05"`, or invented header tags like `"TECH RADAR"`). Only render a CTA, brand tag, or slide number if the user explicitly provided or asked for it.
   - Keep multi-slide sets visually consistent in style while varying composition and scenes across slides.
   - Set `aspect_ratio="{aspect_ratio}"` and include only relevant `use_reference_ids` per slide.
{story_brand_section}
Output Format:
Return strictly valid JSON conforming to the `LeanUnifiedPlanBundle` schema with EXACTLY {requested_image_count} items in `slides` numbered 1..{requested_image_count}."""


def build_visual_planning_prompt(
    *,
    original_input: str,
    content_plan: ContentPlan,
    content_type: str,
    aspect_ratio: str,
    width: int,
    height: int,
    reference_files: list[UploadedReferenceInput],
) -> str:
    """Standalone DesignAndVisualPlanBundle prompt when a ContentPlan already exists."""
    design_rules = build_design_system_rules_section()
    slides_summary = "\n".join(
        f"- Slide {s.slide_number}: Headline='{s.headline}' | Supporting='{s.supporting_text}' | Visual Dir='{s.visual_direction}'"
        for s in content_plan.slides
    )
    ref_section = _build_reference_section(reference_files)

    return f"""Role:
You are an expert Instagram Creative Director and Visual Prompt Writer.

Objective:
Produce `design_system`, `references`, and `visual_plans` for ALL {content_plan.total_slides} slides ({content_type}, {width}x{height}px, {aspect_ratio}).

Context:
- Title: {content_plan.title} | Tone: {content_plan.tone}
- User Request: \"\"\"{original_input.strip()[:1500]}\"\"\"
Slides:
{slides_summary}
{ref_section}
{design_rules}

Rules:
- Produce EXACTLY {content_plan.total_slides} `visual_plans` numbered 1..{content_plan.total_slides} with `aspect_ratio="{aspect_ratio}"`.
- Write natural, unified, full-frame prompts tailored to the user's request—never split the image into a plain text block and a separate bottom graphic.
- Set `render_text_in_image=true` when the user brief expects typography on the image and integrate that exact copy naturally into the design; otherwise keep it pure visual artwork with no text. Never invent unrequested CTAs (`"Swipe up"`, `"Link in bio"`, `"Learn more"`), fake category badges, or labels like `"HOOK"` or `"01/05"`.

Output Format:
Return strictly valid JSON conforming to the `DesignAndVisualPlanBundle` schema."""
