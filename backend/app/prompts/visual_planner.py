"""Prompt builders for unified single-call planning and visual planning."""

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
    news_meta: NewsSourceSnapshot | None, content_type: str
) -> str:
    if not news_meta:
        return ""
    facts_bullets = "\n".join(f"  - {fact}" for fact in news_meta.verified_facts)
    if content_type == "story":
        return f"""
Verified News Source Context (STRICT FACT-LOCKING ACTIVE):
- Verified Title: {news_meta.title}
- Verified Facts (ONLY use facts listed below; NEVER invent numbers, benchmarks, quotes, or dates):
{facts_bullets}
- For this Instagram Story, integrate a clean, high-impact editorial news headline and concise summary directly inside the artwork (`render_text_in_image=true`). Keep ALL rendered text crisp and under 50 words total.
- STRICTLY FORBIDDEN ON IMAGE: NEVER print any source attribution, publication name, or header tag on the image (NO "Source: ...", NO "TECH NEWS", NO "AI NEWS", NO "NEWS UPDATE", NO "Swipe up", NO "Full report").
"""
    return f"""
Verified News Source Context (STRICT FACT-LOCKING ACTIVE):
- Verified Title: {news_meta.title}
- Internal Source Name (for `instagram_caption` ONLY, NEVER print on images): {news_meta.source_name} ({news_meta.category.upper()})
- Verified Facts (ONLY use facts listed below; NEVER invent numbers, benchmarks, quotes, or dates):
{facts_bullets}
- For this Instagram Carousel, break the verified story down cleanly across the slides: Slide 1 clear news hook, middle slides concrete verified insights/implications, final slide grounded takeaway/discussion prompt. Also write a crisp, factual `instagram_caption` citing `Source: {news_meta.source_name}` plus 5-8 relevant tech/AI/data `hashtags`.
- STRICTLY FORBIDDEN ON IMAGES: NEVER print any "Source: ...", "TECH NEWS", "AI NEWS", or unrequested CTA tag inside any slide artwork.
"""


def _build_story_brand_layout_section(content_type: str) -> str:
    if content_type != "story":
        return ""
    return """
3. **Instagram Story Bottom Logo Safe-Zone Rule**:
   - A brand logo banner will be stamped programmatically centered near the bottom of every Story image (bottom ~16% of the 9:16 frame).
   - Keep the bottom ~16% of the canvas clean, uncluttered, dark or uniform negative space with NO text, NO source credit, and NO critical artwork details there.
   - NEVER draw or render any brand logo, "IOTA ACADEMY", or "ia" icon yourself—leave that bottom space clean.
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
) -> str:
    """Build single-call prompt producing Understanding, ContentPlan, DesignSystem, References, and VisualPlans."""
    format_label = "Instagram Carousel (4:5 portrait)" if content_type == "carousel" else "Instagram Story (9:16 vertical)"
    ref_section = _build_reference_section(reference_files)
    news_section = _build_news_context_section(news_meta, content_type)
    story_brand_section = _build_story_brand_layout_section(content_type)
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
