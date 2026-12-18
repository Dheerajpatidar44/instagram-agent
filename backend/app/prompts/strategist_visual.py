"""Art-direction prompt finalizer & dedicated Creative Vision QC for Autonomous AI Image Generation."""

from typing import Optional

from app.schemas.strategist import (
    AutonomousPostPlan,
    AutonomousSlidePlan,
    ResolvedReferenceRole,
)


def build_autonomous_slide_image_prompt(
    plan: AutonomousPostPlan,
    slide: AutonomousSlidePlan,
    *,
    reference_mode: Optional[ResolvedReferenceRole] = None,
    reference_roles: Optional[list[ResolvedReferenceRole]] = None,
    has_reference_image: bool = False,
    has_style_anchor: bool = False,
) -> tuple[str, list[str]]:
    """Build a visual-first 4:5 Gemini image prompt and expected verbatim text list."""
    total = len(plan.slides)
    expected_texts = [t.strip() for t in slide.on_image_copy if t and t.strip()]

    copy_block = (
        "\n".join(f'  - "{t}"' for t in expected_texts)
        if expected_texts
        else "  - (Purely visual frame — no overlay text needed)"
    )

    ref_instructions: list[str] = []
    roles = list(reference_roles or [])
    if has_reference_image and roles:
        for idx, role in enumerate(roles, start=1):
            if role == "person":
                ref_instructions.append(
                    f"- Attached Reference Image {idx} (PERSON / SUBJECT): Preserve this exact person's face, facial identity, hair, skin tone, and natural proportions. Place them naturally into the 4:5 scene — do NOT copy the old photo's background."
                )
            elif role == "template":
                ref_instructions.append(
                    f"- Attached Reference Image {idx} (TEMPLATE / LAYOUT): Strictly replicate this template's exact layout geometry, framing, card/grid structure, typography hierarchy, and color blocking. Completely replace the template's old topic, old text, and old imagery with our new topic and exact on-image text below."
                )
            else:
                ref_instructions.append(
                    f"- Attached Reference Image {idx} (STYLE / MOOD): Adapt this image's color palette, lighting mood, texture, and artistic atmosphere into the composition without copying third-party text or watermarks."
                )
    elif has_reference_image:
        if reference_mode == "person":
            ref_instructions.append(
                "- PERSON / SUBJECT REFERENCE (ATTACHED): Preserve the exact person's face, facial identity, hair, skin tone, and natural proportions from the original reference photo. Place them naturally into this brand-new 4:5 studio/editorial scene with matching lighting — do NOT copy the old background."
            )
        elif reference_mode == "template":
            ref_instructions.append(
                "- TEMPLATE / FORMAT REFERENCE (ATTACHED): Strictly replicate the attached template's exact layout geometry, framing, card/grid structure, typography hierarchy, and visual aesthetic across ALL slides. Completely replace the template's old topic, old text, and old imagery with our new topic and exact on-image text below."
            )
        else:
            ref_instructions.append(
                "- STYLE / MOOD REFERENCE (ATTACHED): Adapt the attached reference image's color palette, lighting mood, texture, and artistic atmosphere into a fresh 4:5 composition for this topic. Do NOT copy any third-party text, logos, watermarks, or literal layout."
            )

    if has_style_anchor:
        anchor_idx = (len(roles) + 1) if (has_reference_image and roles) else None
        anchor_label = (
            f"Attached Reference Image {anchor_idx} (SLIDE 1 CONTINUITY ANCHOR)"
            if anchor_idx
            else "CAROUSEL CONTINUITY ANCHOR (SLIDE 1 ATTACHED)"
        )
        ref_instructions.append(
            f"- {anchor_label}: Maintain cohesive color palette, typography feel, lighting, and visual series continuity with Slide 1."
        )

    ref_block = ("\n" + "\n".join(ref_instructions)) if ref_instructions else ""

    slide_meta = (
        f"Slide {slide.slide_number} of {total} (Purpose: {slide.purpose})"
        if total > 1
        else f"Single Feed Post (Purpose: {slide.purpose})"
    )

    prompt = f"""Create a studio-grade, visually rich Instagram graphic/photograph (4:5 vertical portrait, 1080x1350) for {slide_meta}.

VISUAL-FIRST COMPOSITION PRIORITY:
- Make the visual centerpiece (photography, 3D/editorial illustration, realistic scene, lighting, depth) occupy 65–75% of the canvas.
- NEVER produce a plain flat solid-color box filled with text. Keep typography crisp in a clean, intentional negative-space zone.

OVERALL COHESIVE AESTHETIC:
{plan.overall_aesthetic}

SCENE & ART DIRECTION:
{slide.image_generation_prompt}{ref_block}

EXACT ON-IMAGE TEXT TO RENDER CRISP & SPELLING-EXACT (DO NOT ADD EXTRA PARAGRAPHS OR ALTER WORDS):
{copy_block}

STRICT QUALITY RULES:
- Use the full 4:5 canvas cleanly with balanced margins and generous breathing room.
- Do NOT render any raw hex codes (like #FFFFFF), fake brand logos, watermarks, or garbled characters.
- High contrast and instant mobile readability."""

    return prompt, expected_texts


def build_creative_qc_prompt(
    *,
    expected_text_blocks: list[str],
    reference_mode: Optional[ResolvedReferenceRole] = None,
    reference_roles: Optional[list[ResolvedReferenceRole]] = None,
    has_reference_image: bool = False,
    ref_count: int = 0,
    has_style_anchor: bool = False,
) -> str:
    """Build a multi-image Vision QC prompt evaluating text fidelity, visual richness, and reference fidelity."""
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

    effective_roles = set(roles) if roles else ({reference_mode} if (has_reference_image and reference_mode) else set())
    if not has_reference_image and not has_style_anchor:
        ref_rule = "No reference image was provided — set `reference_fidelity_ok=true`."
    else:
        checks: list[str] = []
        if "person" in effective_roles:
            checks.append("preserve the person's exact facial identity/likeness from the PERSON reference without distortion")
        if "template" in effective_roles:
            checks.append("faithfully follow the TEMPLATE reference's layout geometry and visual structure while replacing old text with the new topic")
        if "style" in effective_roles or not effective_roles:
            checks.append("harmonize with the STYLE reference's aesthetic mood without copying unwanted watermarks or old text")
        if has_style_anchor:
            checks.append("maintain cohesive visual series continuity with the Slide 1 anchor")
        ref_rule = "Check `reference_fidelity_ok`: Does Image 1 " + " AND ".join(checks) + "?"

    return f"""You are a strict Visual Quality & Brand Inspector evaluating an AI-generated Instagram graphic.

ATTACHED IMAGES:
{chr(10).join(image_index_lines)}

EXPECTED ON-IMAGE TEXT (MUST MATCH EXACTLY):
{expected_block}

EVALUATION CHECKLIST:
1. `spelling_ok`: Is every rendered word spelled correctly with zero garbled/hallucinated letters?
2. `text_fidelity_ok`: Does the on-image text in Image 1 match the EXPECTED ON-IMAGE TEXT faithfully (no missing key lines, no altered wording, no leftover unrelated text)?
3. `visual_richness_ok`: Does Image 1 look like a genuine, studio-grade visual composition (rich illustration, photography, depth, lighting, graphic craft) rather than a boring plain flat text box?
4. `reference_fidelity_ok`: {ref_rule}
5. Also fail (`passed=false`) if there are visible watermarks, fake corner logos, raw hex color codes (e.g. #FFFFFF), or clipped/unreadable text.
6. Set `passed=true` ONLY if all applicable checks pass and `readability_score >= 7.0`. If `passed=false`, provide clear `issues` and a concrete `fix_instruction` for regeneration.

Return structured JSON matching CreativePostQCResult."""
