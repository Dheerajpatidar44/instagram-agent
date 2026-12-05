"""Prompt helpers for targeted single-slide correction and user-requested regeneration."""

from app.schemas.content_plan import SlidePlan, StoryEditorialSpec
from app.schemas.design_system import DesignSystem
from app.schemas.visual_plan import SlideVisualPlan


def _format_news_grounding_block(
    *,
    news_title: str | None = None,
    verified_facts: list[str] | None = None,
    article_excerpt: str | None = None,
) -> str:
    """Build compact verified news grounding block for edit and fresh-visual prompts."""
    lines: list[str] = []
    if news_title and news_title.strip():
        lines.append(f"Verified News Headline: {news_title.strip()}")
    if verified_facts:
        facts = "\n".join(f"- {f}" for f in verified_facts if f and f.strip())
        if facts:
            lines.append(f"Verified Facts:\n{facts}")
    if article_excerpt and article_excerpt.strip():
        lines.append(f"Article Excerpt:\n{article_excerpt.strip()[:600]}")
    return "\n".join(lines)


def build_corrected_image_prompt(
    *,
    visual_plan: SlideVisualPlan,
    slide_plan: SlidePlan,
    design_system: DesignSystem,
    correction_instructions: str,
) -> str:
    """Create a refined image generation prompt incorporating targeted user or QC feedback."""
    text_guidance = (
        f"Integrate only the planned copy ('{slide_plan.headline}'"
        + (f" / '{slide_plan.supporting_text}'" if slide_plan.supporting_text else "")
        + ") naturally into the full-frame design unless the instruction below changes or removes text."
        if visual_plan.render_text_in_image
        else "Keep the image purely visual with no text unless explicitly requested below."
    )
    return (
        f"{visual_plan.image_prompt}\n\n"
        f"Style context: {design_system.design_theme} ({design_system.visual_art_style}, "
        f"{design_system.lighting_style}).\n"
        f"Refinement requested: {correction_instructions.strip()}\n"
        f"{text_guidance}"
    )


def build_edit_image_prompt(
    *,
    correction_instructions: str,
    design_system: DesignSystem,
    news_title: str | None = None,
    verified_facts: list[str] | None = None,
) -> str:
    """Prompt for image-to-image targeted editing using the current slide as base image."""
    news_block = _format_news_grounding_block(
        news_title=news_title,
        verified_facts=verified_facts,
    )
    grounding_section = f"\nNews Context (keep visual authentic to this story):\n{news_block}\n" if news_block else ""
    return (
        "The first attached image is the current slide artwork. Keep what works well in composition "
        "and subject while applying ONLY the requested editorial update below:"
        f"\n{correction_instructions.strip()}\n"
        f"{grounding_section}\n"
        f"Keep the aesthetic cohesive with {design_system.design_theme} "
        f"({design_system.visual_art_style}). Produce clean imagery with no extra text or logos unless asked."
    )


def build_fresh_story_visual_prompt(
    *,
    spec: StoryEditorialSpec,
    news_title: str | None = None,
    verified_facts: list[str] | None = None,
    article_excerpt: str | None = None,
) -> str:
    """Ask Gemini text model to craft a distinct, news-grounded text-free Story hero visual brief."""
    news_block = _format_news_grounding_block(
        news_title=news_title or spec.headline,
        verified_facts=verified_facts or spec.body_paragraphs,
        article_excerpt=article_excerpt,
    )
    return f"""Role:
You are a Senior Editorial Photo & Visual Director for an Instagram tech news publication.

Goal:
Create a brand-new, striking, purely visual hero image prompt (`FreshStoryVisualPrompt`) specifically illustrating the verified news story below.

{news_block}

Active Story Design Context:
- Story Headline: {spec.headline}
- Layout Archetype: {spec.layout_archetype}
- Canvas Background Hex: {spec.bg_color}
- Previous Visual Prompt (DO NOT repeat this same scene — pick a fresh angle, environment, or tangible subject): {spec.top_visual_prompt}

Strict Visual Prompt Rules:
1. Ground 100% in the real technology, product, company domain, hardware, software workflow, data infrastructure, security concept, or human scene described in the news above.
2. Specify rich lighting, lens/camera framing, environment, and atmosphere matching Canvas Background `{spec.bg_color}` (moody/rich lighting on dark backgrounds; bright editorial daylight/studio light on light backgrounds).
3. NEVER use generic filler metaphors (no floating wireframe cubes, no glowing diagonal neon lines, no random construction/cement scenes unless the news is literally about buildings).
4. NEVER include any text, letters, numbers, UI captions, badges, watermarks, or brand logos inside the image.

Output strictly valid JSON matching `FreshStoryVisualPrompt`."""


def build_story_smart_edit_prompt(
    *,
    current_spec: StoryEditorialSpec,
    user_instruction: str,
    verified_facts: list[str] | None = None,
    news_title: str | None = None,
    article_excerpt: str | None = None,
) -> str:
    """Build prompt interpreting ANY user edit (spacing, font size, font family, colors, text, or visual)."""
    grounding_block = _format_news_grounding_block(
        news_title=news_title,
        verified_facts=verified_facts,
        article_excerpt=article_excerpt,
    )
    facts_section = f"\nNews Context (ONLY state grounded facts & align visuals to this story):\n{grounding_block}\n" if grounding_block else ""
    return f"""Role:
You are a Senior Instagram Story Art Director processing a user's edit request.

Current Story Design Spec (JSON):
{current_spec.model_dump_json(indent=2)}
{facts_section}
User's Edit Request:
\"\"\"
{user_instruction.strip()}
\"\"\"

Instructions:
Return strictly valid JSON conforming to `StoryEditDecision`:
1. Carefully interpret EVERY change the user asked for and apply it cleanly to `updated_spec`:
   - **Always set `updated_spec.template_style = null`** so layout/theme changes are applied directly without legacy preset overrides.
   - **Spacing requests** (e.g., "space kam karo", "reduce gap", "tighten spacing", "logo upar/niche"): reduce/adjust `logo_gap_px` (e.g., 20-34), `content_gap_px` (e.g., 14-22), `logo_bottom_margin_px` (e.g., 75-130), and/or `hero_height_pct` (e.g., 38-52) cleanly.
   - **Text size requests** (e.g., "text bada karo", "headline/body size increase/decrease"): increase `headline_size_px` (e.g., 94-112) and/or `body_size_px` (e.g., 46-54), and proportionally set `hero_height_pct` (e.g., 38-44) so big text has plenty of vertical space without getting shrunk.
   - **Layout / badge requests** (e.g., "layout sahi kro", "clean top photo layout", "badge/pill hatao", "center/left text"): switch `layout_archetype` cleanly (`top_fade_editorial` or `split_editorial` for classic Hero-Top framing unless user specifically asks for `inset_framed_card`/`centered_showcase`/`full_bleed_overlay`), set `text_align` (`left` or `center`), and set `callout_pill = null` whenever user wants a cleaner layout or asks to remove badges.
   - **Font / color / theme requests**: adjust `font_pair` (`modern_sans`, `condensed_tech`, `editorial_serif`, `punchy_geometric`) and `bg_color`, `text_color`, `body_color`, `accent_color` while keeping high legibility contrast (`#FFFFFF` on dark, dark ink on light).
   - **Copy requests**: edit `headline`, `headline_highlights`, `callout_pill`, `body_paragraphs`, `body_highlights` faithfully (NEVER add "Source:" or "TECH NEWS" tags).
2. Set `edit_visual = true` whenever the user asks to change, replace, regenerate, improve, or fix the photo/image/artwork (even broad requests like "image change kro", "new news image lagao", "photo achi nahi hai", "make visual match the news"). Keep `edit_visual = false` ONLY for pure spacing, font, color, or copy tweaks where the existing photo should remain untouched.
3. When `edit_visual = true`:
   - Set `regenerate_fresh_visual = true` whenever they want a better/different/new/news-matching image (and `false` only if tweaking the existing image's crop/brightness/detail).
   - Write a rich, literal, text-free `visual_correction_prompt` tailored directly to the news story above (real-world scene/product/technology matching `bg_color` lighting, zero text, zero logos, zero generic cubes or construction/cement imagery) AND mirror it in `updated_spec.top_visual_prompt`."""
