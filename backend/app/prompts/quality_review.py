"""Prompt builder for batch multimodal AI quality review of composed slides."""

from app.schemas.content_plan import ContentPlan
from app.schemas.design_system import DesignSystem


def build_quality_review_prompt(
    *,
    content_plan: ContentPlan,
    design_system: DesignSystem,
    slide_numbers: list[int],
) -> str:
    """Build multimodal review prompt evaluating all composed slides in a batch."""
    slide_list = "\n".join(
        f"- Slide {s.slide_number}: Headline='{s.headline}' | Supporting='{s.supporting_text}' | Role='{s.slide_role}'"
        for s in content_plan.slides
        if s.slide_number in slide_numbers
    )

    return f"""Role:
You are an Instagram Creative QA Director reviewing final composed slides before publication.

Objective:
Inspect the attached composed final images (provided in slide order: {slide_numbers}) and provide an advisory quality assessment for both the overall set and each individual slide.

Context:
- Design Theme: {design_system.design_theme}
- Palette: primary={design_system.color_palette.primary}, accent={design_system.color_palette.accent}, background={design_system.color_palette.background}
- Expected Slides:
{slide_list}

Evaluation Criteria:
1. Visual quality: Check for obvious generation artifacts, distorted faces/objects, awkward crops, or jarring lighting.
2. Text readability & placement: Verify programmatically rendered text is legible, properly contrasted against the background/overlay, not clipped, and not obscuring the main visual subject.
3. Consistency & variety: Check color harmony, branding consistency, storytelling flow, and ensure layouts don't feel broken or repetitively cluttered.

Correction Action Selection (be precise and conservative):
- Use `status="pass"` and `correction_action="none"` when a slide is publication-ready or has only minor stylistic preferences.
- Use `status="warning"` when minor visual imperfections exist that do not warrant regeneration.
- Use `status="needs_correction"` ONLY for clear defects:
  - `recompose_text_position`: artwork is good, but text sits over a busy/important focal element or needs shifting.
  - `recompose_text_fit`: artwork is good, but text looks cramped, too large, or near overflow.
  - `regenerate_image`: severe AI visual artifact, distorted subject, or irrelevant/broken generated background.
  - `adjust_composition`: mild artwork/layout mismatch requiring re-composition or prompt tweak.

Output Format:
Return strictly valid JSON conforming to the `QualityReview` schema with `slides` covering each reviewed slide number: {slide_numbers}."""
