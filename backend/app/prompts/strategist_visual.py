"""Art-direction prompt finalizer & dedicated Creative Vision QC for Autonomous AI Image Generation."""

from typing import Optional

from app.schemas.strategist import (
    AutonomousPostPlan,
    AutonomousSlidePlan,
    ResolvedReferenceRole,
)


def build_reference_labels(
    reference_roles: list[ResolvedReferenceRole],
    *,
    has_style_anchor: bool = False,
    is_carousel: bool = False,
) -> list[str]:
    """Build exact per-image text labels to interleave right before each attached reference image."""
    labels: list[str] = []
    idx = 1
    for role in reference_roles:
        if role == "person":
            pose_note = (
                " Vary the subject's pose, gesture, expression, and framing naturally to fit this slide's message."
                if is_carousel
                else " Place them naturally into the composition with cohesive lighting."
            )
            labels.append(
                f"REFERENCE IMAGE {idx} [PERSON / SUBJECT]: Preserve this exact subject's facial identity, proportions, and recognizable appearance.{pose_note} Do NOT copy the old photo's background."
            )
        elif role == "template":
            labels.append(
                f"REFERENCE IMAGE {idx} [TEMPLATE / DESIGN]: Faithfully preserve this template's exact typography style, color theme, background mood, spacing, and layout geometry. Completely replace old topic text and imagery with the new content below. IGNORE and DO NOT COPY any social media UI chrome (pagination dots, swipe arrows, progress bars, page counters, old corner logos, or watermarks)."
            )
        else:
            labels.append(
                f"REFERENCE IMAGE {idx} [STYLE / MOOD]: Adapt this image's color palette, lighting mood, texture, and artistic atmosphere without copying old text, logos, watermarks, or literal UI chrome."
            )
        idx += 1

    if has_style_anchor:
        labels.append(
            f"REFERENCE IMAGE {idx} [SERIES CONTINUITY ANCHOR — SLIDE 1]: Match the color theme, typography cohesion, and visual polish of Slide 1 ONLY. Do NOT duplicate Slide 1's exact pose, cover composition, or any UI dots/arrows."
        )
    return labels


def build_autonomous_slide_image_prompt(
    plan: AutonomousPostPlan,
    slide: AutonomousSlidePlan,
    *,
    reference_mode: Optional[ResolvedReferenceRole] = None,
    reference_roles: Optional[list[ResolvedReferenceRole]] = None,
    has_reference_image: bool = False,
    has_style_anchor: bool = False,
) -> tuple[str, list[str]]:
    """Build a universal 4:5 Gemini image prompt (separating Template Mode vs Original Mode) and expected text list."""
    total = len(plan.slides)
    is_carousel = total > 1
    expected_texts = [t.strip() for t in slide.on_image_copy if t and t.strip()]

    copy_block = (
        "\n".join(f'  - "{t}"' for t in expected_texts)
        if expected_texts
        else "  - (Purely visual frame — no overlay text needed)"
    )

    roles = list(reference_roles or [])
    effective_roles = set(roles) if roles else (
        {reference_mode} if (has_reference_image and reference_mode) else set()
    )
    has_template = has_reference_image and "template" in effective_roles
    has_person = has_reference_image and "person" in effective_roles

    ref_instructions: list[str] = []
    if has_reference_image and roles:
        for idx, role in enumerate(roles, start=1):
            if role == "person":
                pose_rule = (
                    " Adapt pose, gesture, expression, and framing naturally so consecutive slides do not repeat the exact same static pose."
                    if is_carousel
                    else " Place them naturally into the 4:5 scene."
                )
                ref_instructions.append(
                    f"- Attached Reference Image {idx} (PERSON / SUBJECT): Preserve exact identity, face/features, and recognizable appearance.{pose_rule} Do NOT copy the old photo's background."
                )
            elif role == "template":
                ref_instructions.append(
                    f"- Attached Reference Image {idx} (TEMPLATE / DESIGN): Strictly preserve this template's typography feel, color theme, background style/gradient, margins, and layout structure. Replace old text/topic with the exact on-image text below, and REMOVE all screenshot UI chrome (pagination dots, swipe arrows, counters, old logos)."
                )
            else:
                ref_instructions.append(
                    f"- Attached Reference Image {idx} (STYLE / MOOD): Adapt this image's color palette, lighting mood, texture, and artistic atmosphere without copying third-party text, logos, or watermarks."
                )
    elif has_reference_image:
        if reference_mode == "person":
            ref_instructions.append(
                "- PERSON / SUBJECT REFERENCE (ATTACHED): Preserve the exact subject's identity and recognizable appearance. Place them naturally with matching lighting — do NOT copy the old background."
            )
        elif reference_mode == "template":
            ref_instructions.append(
                "- TEMPLATE / FORMAT REFERENCE (ATTACHED): Strictly preserve the template's typography hierarchy, color theme, spacing, and layout structure across slides. Replace old topic/text with the exact text below, and REMOVE all screenshot UI chrome (dots, arrows, counters, old logos)."
            )
        else:
            ref_instructions.append(
                "- STYLE / MOOD REFERENCE (ATTACHED): Adapt the reference image's color palette, lighting mood, and atmosphere into a fresh 4:5 composition without copying old text, logos, or watermarks."
            )

    if has_style_anchor:
        anchor_idx = (len(roles) + 1) if (has_reference_image and roles) else None
        anchor_label = (
            f"Attached Reference Image {anchor_idx} (SLIDE 1 CONTINUITY ANCHOR)"
            if anchor_idx
            else "CAROUSEL CONTINUITY ANCHOR (SLIDE 1 ATTACHED)"
        )
        ref_instructions.append(
            f"- {anchor_label}: Maintain cohesive color theme, typography feel, and visual series consistency with Slide 1 ONLY — do NOT clone its exact cover pose or repeat identical framing."
        )

    if has_person and is_carousel:
        ref_instructions.append(
            "- NATURAL POSE VARIATION: Keep the subject's identity 100% consistent while choosing a pose, gesture, and framing that genuinely expresses THIS slide's takeaway (avoid repeating the same static pose across slides)."
        )

    ref_block = ("\n" + "\n".join(ref_instructions)) if ref_instructions else ""

    if has_template:
        composition_priority = """TEMPLATE FIDELITY PRIORITY:
- Preserve the attached TEMPLATE reference's typography hierarchy, font mood, color theme, background style, margins, and layout balance faithfully.
- Do NOT invent extra unrequested cards, decorative gradients, 3D clutter, or extra text labels that break the template's clean design."""
    else:
        composition_priority = """VISUAL-FIRST COMPOSITION PRIORITY:
- Make the visual centerpiece (photography, illustration, realistic scene, lighting, depth) occupy 65–75% of the canvas.
- NEVER produce a plain flat solid-color box filled with text. Keep typography crisp in a clean, intentional negative-space zone."""

    slide_meta = (
        f"Slide {slide.slide_number} of {total} (Purpose: {slide.purpose})"
        if is_carousel
        else f"Single Feed Post (Purpose: {slide.purpose})"
    )

    prompt = f"""Create a studio-grade Instagram graphic/photograph (4:5 vertical portrait, 1080x1350) for {slide_meta}.

{composition_priority}

OVERALL COHESIVE AESTHETIC:
{plan.overall_aesthetic}

SCENE & ART DIRECTION:
{slide.image_generation_prompt}{ref_block}

EXACT ON-IMAGE TEXT TO RENDER CRISP & SPELLING-EXACT (RENDER ONLY THESE LINES — DO NOT ADD EXTRA LABELS, SUBTITLES, BADGES, OR ALTER WORDS):
{copy_block}

STRICT QUALITY & CLEAN-CANVAS RULES:
- Use the full 4:5 canvas cleanly with balanced margins and generous breathing room.
- NEVER render social media UI chrome: NO carousel pagination dots (••••), NO swipe/next arrows (>), NO page counters, NO progress bars, NO footer pills unless listed above.
- Do NOT render any raw hex codes (like #FFFFFF), fake corner logos, watermarks, or garbled characters.
- High contrast and instant mobile readability."""

    return prompt, expected_texts


def build_exact_recreate_prompt(instruction: Optional[str] = None) -> str:
    """Build a direct Same-to-Same single-image recreation prompt without a separate planning step."""
    clean_instr = (instruction or "").strip()
    if clean_instr:
        change_block = f"""REQUESTED MODIFICATION (APPLY ONLY THIS):
{clean_instr}

Keep EVERYTHING ELSE (layout geometry, typography style, font weight/hierarchy, color theme, lighting, spacing, framing, and visual craft) faithful and consistent with the attached reference image."""
    else:
        change_block = """FAITHFUL RECREATION:
Recreate this exact image cleanly at crisp, high studio resolution — preserving the exact layout geometry, typography style, color theme, composition, lighting, and visual mood of the attached reference image."""

    return f"""You are recreating the attached reference image as a crisp, studio-grade 4:5 Instagram visual (1080x1350).

{change_block}

CLEAN-CANVAS RULES:
- Automatically REMOVE any unwanted social media screenshot UI chrome (carousel pagination dots, swipe arrows, account overlays, low-res artifacts, or third-party watermarks) unless explicitly asked to keep them.
- Render all text 100% spelling-exact, razor-sharp, and properly aligned with generous margins.
- Do NOT invent unrequested extra labels, badges, or raw hex color codes."""


def build_slide_edit_prompt(
    *,
    instruction: Optional[str],
    base_prompt: str,
    expected_texts: list[str],
    has_orig_refs: bool,
) -> str:
    """Build a targeted single-slide edit prompt (when editing an existing rendered slide)."""
    clean_instr = (instruction or "").strip()
    copy_block = (
        "\n".join(f'  - "{t}"' for t in expected_texts)
        if expected_texts
        else "  - (Keep existing text or visual-only frame)"
    )
    ref_hint = (
        "\nUse the attached ORIGINAL REFERENCE image(s) to preserve exact subject identity and/or template theme fidelity."
        if has_orig_refs
        else ""
    )
    return f"""Edit Image 1 (CURRENT SLIDE) strictly according to the user's instruction below while preserving everything else that already looks great.

USER'S EDIT INSTRUCTION:
{clean_instr}

KEEP CONSISTENT:
- Keep the overall composition, typography feel, color theme, lighting, and visual quality consistent with Image 1 unless the instruction explicitly changes them.{ref_hint}

EXPECTED ON-IMAGE TEXT:
{copy_block}

ORIGINAL ART DIRECTION (FOR CONTEXT):
{base_prompt}

CLEAN-CANVAS RULES:
- Zero pagination dots (••••), zero swipe arrows (>), zero page counters, zero watermarks, zero raw hex codes, zero unrequested extra text or labels.
- Keep all rendered text razor-sharp and 100% spelling-exact."""


def build_creative_qc_prompt(
    *,
    expected_text_blocks: list[str],
    reference_mode: Optional[ResolvedReferenceRole] = None,
    reference_roles: Optional[list[ResolvedReferenceRole]] = None,
    has_reference_image: bool = False,
    ref_count: int = 0,
    has_style_anchor: bool = False,
) -> str:
    """Build a multi-image Vision QC prompt evaluating text fidelity, visual craft, UI cleanliness, and reference fidelity."""
    expected_block = (
        "\n".join(f'- "{t}"' for t in expected_text_blocks)
        if expected_text_blocks
        else "- (No overlay text expected)"
    )

    roles = list(reference_roles or [])
    image_index_lines = ["Image 1: GENERATED SLIDE TO EVALUATE."]
    next_idx = 2
    if has_reference_image and roles:
        for role in roles:
            image_index_lines.append(
                f"Image {next_idx}: ORIGINAL USER REFERENCE ({role.upper()} role)."
            )
            next_idx += 1
    elif has_reference_image and ref_count > 0:
        end_idx = next_idx + ref_count - 1
        span = f"Image {next_idx}" if ref_count == 1 else f"Images {next_idx}–{end_idx}"
        image_index_lines.append(
            f"{span}: ORIGINAL USER REFERENCE ({reference_mode or 'style'} mode)."
        )
        next_idx += ref_count
    if has_style_anchor:
        image_index_lines.append(
            f"Image {next_idx}: SLIDE 1 STYLE CONTINUITY ANCHOR."
        )

    effective_roles = set(roles) if roles else (
        {reference_mode} if (has_reference_image and reference_mode) else set()
    )
    if not has_reference_image and not has_style_anchor:
        ref_rule = "No reference image was provided — set `reference_fidelity_ok=true`."
    else:
        checks: list[str] = []
        if "person" in effective_roles:
            checks.append("preserve the subject's recognizable identity/likeness from the PERSON reference without distortion")
        if "template" in effective_roles:
            checks.append("faithfully preserve the TEMPLATE reference's typography feel, color theme, and layout structure while replacing old text with the new content")
        if "style" in effective_roles or not effective_roles:
            checks.append("harmonize with the STYLE reference's aesthetic mood without copying unwanted watermarks or old text")
        if has_style_anchor:
            checks.append("maintain cohesive visual series continuity with the Slide 1 anchor")
        ref_rule = "Check `reference_fidelity_ok`: Does Image 1 " + " AND ".join(checks) + "?"

    return f"""You are a strict Visual Quality & Brand Inspector evaluating an AI-generated Instagram graphic.

ATTACHED IMAGES:
{chr(10).join(image_index_lines)}

EXPECTED ON-IMAGE TEXT (MUST MATCH):
{expected_block}

EVALUATION CHECKLIST:
1. `spelling_ok`: Is every rendered word spelled correctly with zero garbled/hallucinated letters?
2. `text_fidelity_ok`: Does the on-image text in Image 1 match the EXPECTED ON-IMAGE TEXT faithfully (no missing key lines, no altered wording, no leftover unrelated text)?
3. `visual_richness_ok`: Does Image 1 look like a crisp, intentional, studio-grade design matching its direction (or template) rather than a broken/low-effort output?
4. `reference_fidelity_ok`: {ref_rule}
5. `ui_artifacts_clean`: Are there ZERO unwanted social media UI artifacts (NO carousel pagination dots like ••••, NO swipe/next arrows >, NO progress bars, NO watermarks, NO fake corner logos, NO raw hex codes)?
6. `no_extra_text_ok`: Is Image 1 free of invented/unrequested extra text lines, leftover template labels, or random placeholder badges?
7. Set `passed=true` ONLY if all 6 checks above are true and `readability_score >= 7.0`. If `passed=false`, list concise `issues` and give a concrete `fix_instruction` for regeneration.

Return structured JSON matching CreativePostQCResult."""
