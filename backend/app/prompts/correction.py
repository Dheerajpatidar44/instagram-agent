"""Prompt helpers for targeted single-slide correction and user-requested regeneration."""

from app.schemas.content_plan import SlidePlan, StoryEditorialSpec
from app.schemas.design_system import DesignSystem
from app.schemas.visual_plan import SlideVisualPlan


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
) -> str:
    """Prompt for image-to-image targeted editing using the current slide as base image."""
    return (
        "The first attached image is the current slide artwork. Preserve its overall layout, "
        "subject, composition, typography style, and color palette, and apply ONLY the following "
        f"requested fix or improvement:\n{correction_instructions.strip()}\n\n"
        f"Keep the aesthetic consistent with {design_system.design_theme} "
        f"({design_system.visual_art_style}). Do not alter unrelated parts of the image."
    )


def build_story_smart_edit_prompt(
    *,
    current_spec: StoryEditorialSpec,
    user_instruction: str,
    verified_facts: list[str] | None = None,
) -> str:
    """Build prompt interpreting ANY user edit (spacing, font size, font family, colors, text, or visual)."""
    facts_block = (
        "\nVerified Facts (ONLY state grounded facts if editing copy):\n"
        + "\n".join(f"- {f}" for f in verified_facts)
        if verified_facts
        else ""
    )
    return f"""Role:
You are a Senior Instagram Story Art Director processing a user's edit request.

Current Story Design Spec (JSON):
{current_spec.model_dump_json(indent=2)}
{facts_block}

User's Edit Request:
\"\"\"
{user_instruction.strip()}
\"\"\"

Instructions:
Return strictly valid JSON conforming to `StoryEditDecision`:
1. Carefully interpret what the user wants changed, applying ALL requested layout, typography, spacing, color, copy, or visual adjustments to `updated_spec`:
   - Spacing requests (e.g., "space kam karo", "reduce gap", "tighten spacing"): reduce `logo_gap_px` (e.g., 20-34), `content_gap_px` (e.g., 14-20), and/or increase `hero_height_pct` (e.g., 48-56) so text and logo sit closely and cleanly.
   - Larger text requests (e.g., "text bada karo", "make headline/body bigger"): increase `headline_size_px` (up to 116) and/or `body_size_px` (up to 56).
   - Font / layout requests: adjust `font_pair` (`modern_sans`, `condensed_tech`, `editorial_serif`, `punchy_geometric`) or `layout_archetype` (`top_fade_editorial`, `split_editorial`, `inset_framed_card`, `centered_showcase`, `full_bleed_overlay`) and `text_align` (`left` / `center`).
   - Color / theme requests: update `bg_color`, `text_color`, `body_color`, `accent_color` while keeping high legibility contrast.
   - Copy requests: edit `headline`, `headline_highlights`, `callout_pill`, `body_paragraphs`, `body_highlights` faithfully (NEVER add "Source:" or "TECH NEWS" tags).
2. Set `edit_visual = true` ONLY if the user explicitly asked to change, fix, or replace the photo/visual illustration itself (set `edit_visual = false` for spacing, text size, font, color, or copy changes so we keep the photo pristine).
3. If `edit_visual = true`, put clear text-free image instructions in `visual_correction_prompt` and set `regenerate_fresh_visual = true` if they want a brand-new scene rather than tweaking the current image."""
