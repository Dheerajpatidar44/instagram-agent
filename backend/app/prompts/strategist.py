"""Autonomous Creative Director & Strategist prompts — free of hardcoded formats, themes, or word caps."""

from typing import Literal

from app.schemas.strategist import AutonomousPostPlan, ReferenceMode


def build_autonomous_ideas_prompt(
    *,
    count: int,
    performance_context: str,
    recent_topics: list[str],
    recent_styles: list[str] | None = None,
    focus_hint: str | None = None,
) -> str:
    avoid_block = (
        "\n".join(f"- {t}" for t in recent_topics[:25])
        if recent_topics
        else "- None yet"
    )
    styles_block = (
        "\n".join(f"- {s}" for s in (recent_styles or [])[:10])
        if recent_styles
        else "- None yet"
    )
    focus_rule = (
        f'Focus direction from the creator: "{focus_hint.strip()}".'
        if focus_hint and focus_hint.strip()
        else "Actively rotate across everyday learner-friendly domains (Excel, SQL basics, Python tips, Power BI, everyday AI tools, Data Analytics, Tech Careers, Resume/Interview clarity). Do NOT repeat the same domain as the most recent 2-3 posts unless explicitly asked; each of your proposals should cover a DIFFERENT domain."
    )
    return f"""You are an independent Instagram Growth Strategist & Creative Director for @iotaacademy.in.

TARGET AUDIENCE:
College students, freshers, job seekers, and everyday tech/data learners scrolling Instagram.

Your job is to THINK and RESEARCH independently and propose {count} distinct, simple, scroll-stopping post concepts.

INSTAGRAM PERFORMANCE & HISTORY CONTEXT:
{performance_context}

RECENTLY CREATED TOPICS (DO NOT REPEAT):
{avoid_block}

RECENTLY USED STRUCTURES & VISUAL STYLES (DO NOT REPEAT THESE PATTERNS):
{styles_block}

GUIDING PRINCIPLES:
1. SIMPLE & EASY TO UNDERSTAND (5-SECOND RULE): Every topic MUST be immediately understandable by a beginner or student in 5 seconds. Avoid complex enterprise architecture, niche senior-engineer jargon, or overly academic concepts. Prefer practical everyday tips, simple mental models, useful shortcuts, and relatable aha-moments.
2. STRICT FACTUALITY: Never fabricate tools, syntax, statistics, or claims. Everything must be real and genuinely useful.
3. NO COOKIE-CUTTER TEMPLATES OR REPEATED PATTERNS: Do NOT default to "Don't Say vs Instead Use" / "Mistake vs Fix" / "2-card comparison" for every idea. Vary your creative angles genuinely across the {count} proposals (e.g., simple visual diagram, beginner-friendly annotated example, step-by-step mini guide, real-world scenario, clean visual cheat-card, bold typographic insight).
4. ORGANIC MEDIUM CHOICE: Decide naturally whether each idea works best as a crisp single_post (1 slide) or a multi-slide carousel (2 to 10 slides).
5. AUDIENCE PSYCHOLOGY: Think about what makes a student or learner stop scrolling, save for later, or share with a friend.
6. Provide 2 to 4 strong, plain-English `hook_options` for each proposal.
7. {focus_rule}

Return structured JSON matching AutonomousIdeasOutput."""


def build_autonomous_plan_prompt(
    *,
    topic_or_goal: str | None,
    preferred_medium: Literal["auto", "single_post", "carousel"],
    performance_context: str,
    recent_topics: list[str],
    recent_styles: list[str] | None = None,
    brand_handle: str,
    reference_notes: str | None = None,
) -> str:
    avoid_block = (
        "\n".join(f"- {t}" for t in recent_topics[:20])
        if recent_topics
        else "- None yet"
    )
    styles_block = (
        "\n".join(f"- {s}" for s in (recent_styles or [])[:10])
        if recent_styles
        else "- None yet"
    )
    topic_line = (
        f'Creator topic / goal: "{topic_or_goal.strip()}"'
        if topic_or_goal and topic_or_goal.strip()
        else (
            "No topic was specified — independently invent a fresh, simple, high-performing topic for students and everyday tech/data learners. "
            "IMPORTANT DOMAIN ROTATION: Check the domains of the most recent 2-3 items in RECENTLY COVERED TOPICS and RECENTLY USED VISUAL STYLES below, and pick a DIFFERENT domain (e.g., Excel, Python, AI tools, Power BI, Data Analytics, SQL basics, or Tech Careers) so the feed stays diverse instead of repeating one domain. Keep the topic beginner-friendly and instantly relatable — avoid heavy senior-engineer jargon."
        )
    )
    if preferred_medium == "single_post":
        medium_rule = "Create a single-image feed post (`medium='single_post'`, `slides` length = 1)."
    elif preferred_medium == "carousel":
        medium_rule = "Create a multi-slide carousel (`medium='carousel'`, choose the exact slide count from 2 to 10 that best serves the idea)."
    else:
        medium_rule = "Independently decide whether this idea is strongest as a `single_post` (1 slide) or a `carousel` (2 to 10 slides) — let the idea dictate the medium and slide count."

    has_template_ref = bool(reference_notes and "TEMPLATE" in reference_notes.upper())
    ref_block = (
        f"\nUPLOADED REFERENCE IMAGE ANALYSIS:\n{reference_notes}\n"
        "Incorporate this reference faithfully (preserving the person/subject identity or matching the template's exact layout/typography/theme as described) across your `overall_aesthetic` and `image_generation_prompt` fields. "
        "Never describe screenshot UI chrome (pagination dots, swipe arrows, progress bars, page counters, or third-party corner logos) in any `image_generation_prompt`.\n"
        if reference_notes
        else ""
    )
    visual_composition_rule = (
        "- TEMPLATE FIDELITY PRIORITY: Because a TEMPLATE reference is attached, match its exact color theme, background style, typography hierarchy, framing, and layout structure in `overall_aesthetic` and every slide's `image_generation_prompt` — do NOT force a different style or add extra unrequested elements."
        if has_template_ref
        else "- VISUAL-FIRST HERO COMPOSITION (65–75% VISUAL, NOT A PLAIN TEXT CARD): Never design a boring flat solid-color box filled with 4–6 lines of text. Every frame MUST feature a genuine visual centerpiece (studio photography, 3D/isometric illustration, editorial artwork, realistic UI/data visual, lighting & depth) occupying 65–75% of the frame, with clean negative space reserved for crisp typography."
    )
    aesthetic_rule = (
        "- COHESIVE TEMPLATE THEME: Preserve the attached template's palette, lighting, typography mood, and spatial balance consistently across all slides."
        if has_template_ref
        else "- INVENT A FRESH VISUAL DIRECTION: Design a cohesive `overall_aesthetic` tailored specifically to this topic (colors, lighting, typography, mood, composition) — avoid repeating the same look from recent posts."
    )

    return f"""You are an Autonomous AI Content Creator & Art Director for {brand_handle}.

{topic_line}
{ref_block}
PERFORMANCE CONTEXT:
{performance_context}

RECENTLY COVERED TOPICS (DO NOT REPEAT):
{avoid_block}

RECENTLY USED VISUAL STYLES & CONTENT STRUCTURES (DO NOT REPEAT THESE PATTERNS):
{styles_block}

YOUR CREATIVE FREEDOM & STANDARDS:
- {medium_rule}
- SIMPLE, PLAIN EVERYDAY ENGLISH (CRITICAL): Write as if a friendly mentor is explaining to a student or beginner over coffee. Use crystal-clear, everyday English with zero unnecessary technical jargon. Each slide should communicate ONE simple, easy-to-grasp takeaway in 3 seconds — never write dense, intimidating, or textbook-like text.
- BREAK OUT OF DEFAULT PATTERNS (ANTI-CLICHÉ): Do NOT default to "Don't Say vs Instead Use", "Mistake vs Fix", or "2 floating comparison cards" unless the user explicitly asks for a comparison. Even when past top posts used comparisons, you MUST invent a fresh, simple content structure and layout that has NOT been used in the recent posts above (for example: a clean visual diagram, an easy-to-read annotated example, a simple 3-step visual flow, a minimalist typographic insight, a real-world before/after example, or a clean editorial illustration).
{visual_composition_rule}
- ULTRA-CLEAN FOCAL COPY: Keep `on_image_copy` minimal and punchy (typically 1 crisp headline + optional short sub-line/tag). Move detailed explanations, examples, and lists into `instagram_caption` so the image looks like a studio-designed graphic, not a crowded document.
{aesthetic_rule}
- COMPLETE ART DIRECTION PER SLIDE: For each slide, write a rich, self-contained `image_generation_prompt` (for a 4:5 vertical 1080x1350 Instagram frame) describing the visual hero subject/scene first, lighting, texture, depth, typography placement, and color atmosphere.
- STRICT RULES FOR IMAGE PROMPTS:
  * NEVER include raw hex color codes (like #FFFFFF) in the prompt text or image.
  * NEVER ask for brand logos, watermarks, or corner badges.
  * Keep spelling 100% exact and factual accuracy 100% real (never invent fake commands, tools, or stats).
- SELF-CRITIQUE: In `self_critique_note`, honestly evaluate why this angle, structure, and visual direction feel fresh compared to recent posts.
- Write a natural `instagram_caption` (ending with `{brand_handle}`) and relevant `hashtags`.

Return valid structured JSON matching AutonomousPostPlan."""


def build_autonomous_refine_prompt(
    *,
    current: AutonomousPostPlan,
    instruction: str,
) -> str:
    return f"""Refine this AutonomousPostPlan according to the creator's feedback while keeping factual accuracy, strong visual cohesion, and crisp 4:5 image generation prompts.

Current plan JSON:
{current.model_dump_json(indent=2)}

Creator's refinement instruction: "{instruction}"

Update any relevant fields (`title`, `overall_aesthetic`, `slides` count/copy/visual_direction/image_generation_prompt, `instagram_caption`, `hashtags`, `self_critique_note`). Remember: never include raw hex codes, logos, or watermarks in `image_generation_prompt`.

Return the complete updated AutonomousPostPlan JSON."""


def build_reference_analysis_prompt(
    requested_mode: ReferenceMode = "auto",
    image_count: int = 1,
    per_image_modes: list[ReferenceMode] | None = None,
) -> str:
    overrides = list(per_image_modes or [])
    if overrides and len(overrides) == image_count:
        per_image_lines = []
        for idx, m in enumerate(overrides, start=1):
            if m == "person":
                per_image_lines.append(
                    f"- Image {idx}: User locked mode='person' (`detected_mode='person'`, `confidence=1.0`). Describe exact facial features, hair, skin tone, expression, clothing/vibe, and how to place them naturally in a fresh 4:5 scene."
                )
            elif m == "template":
                per_image_lines.append(
                    f"- Image {idx}: User locked mode='template' (`detected_mode='template'`, `confidence=1.0`). Extract exact layout geometry, header/hero/card zones, typography hierarchy, and color palette; also set `slide_scope` ('cover', 'inner', or 'all')."
                )
            else:
                per_image_lines.append(
                    f"- Image {idx}: Auto-classify independently into 'person', 'template', or 'style' with honest `confidence` (0.0–1.0) and `slide_scope` ('cover' if cover-style layout, 'inner' if content-slide layout, else 'all')."
                )
        mode_guidance = "\n".join(per_image_lines)
    elif requested_mode == "person":
        mode_guidance = (
            "The user explicitly wants to USE THIS PERSON / SUBJECT (`detected_mode='person'`, `confidence=1.0`) for all attached images. "
            "In `subject_or_layout_blueprint`, describe their exact facial features, hair, skin tone, expression, clothing/vibe, "
            "and instruct to place this exact person naturally into a new 4:5 scene without copying the old photo's background."
        )
    elif requested_mode == "template":
        mode_guidance = (
            "The user explicitly wants to MATCH THIS TEMPLATE / FORMAT (`detected_mode='template'`, `confidence=1.0`). "
            "In `subject_or_layout_blueprint`, extract the exact layout blueprint: header zone, hero visual zone, card/grid geometry, "
            "typography hierarchy, color palette, and framing — instructing to strictly preserve this layout while completely replacing the old topic and text. "
            "If multiple templates are attached (e.g. a cover slide and an inner content slide), set `slide_scope` to 'cover' vs 'inner' accordingly."
        )
    else:
        mode_guidance = (
            "Classify EACH attached image independently (`image_index` 1 through N) into `detected_mode`:\n"
            "- 'person': clearly a portrait/person/presenter or hero product to feature in a new scene.\n"
            "- 'template': clearly an Instagram post/carousel graphic layout, card structure, or design format to replicate.\n"
            "- 'style': mood/color/lighting/aesthetic inspiration or ambiguous.\n"
            "If the user attached BOTH a person photo AND a template layout (e.g. Image 1 = person, Image 2 = template), classify them as 'person' and 'template' separately so both are applied together!\n"
            "If multiple templates are attached (e.g. a Cover slide + an Inner content slide), set `slide_scope` to 'cover' or 'inner'; otherwise use 'all'.\n"
            "Set `confidence` (0.0 to 1.0) honestly for each image."
        )

    return f"""Analyze all {image_count} uploaded reference image(s) (ordered Image 1 to Image {image_count}) for an Instagram AI Creative Studio.
{mode_guidance}

Return structured JSON matching MultiReferenceImageAnalysis:
- `items`: Exactly {image_count} item(s), one per image (`image_index` 1..{image_count}), each with `detected_mode`, `confidence`, `slide_scope` ('all' | 'cover' | 'inner'), `subject_or_layout_blueprint`, and `how_to_use`.
- `combined_direction`: Clear art-direction summary explaining how all {image_count} reference(s) work together cohesively."""
