"""Prompt helpers for targeted single-slide correction and user-requested regeneration."""

from app.schemas.content_plan import SlidePlan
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
