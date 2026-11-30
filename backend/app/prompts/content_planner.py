"""Prompt builder for content understanding and slide-by-slide planning."""


def build_content_planner_prompt(
    *,
    original_input: str,
    content_type: str,
    requested_image_count: int,
) -> str:
    """Build structured prompt for Call 1: Content Understanding + Content Plan."""
    format_guidance = (
        "Instagram Portrait Carousel (4:5, multi-slide narrative with Hook -> body -> CTA/Takeaway)"
        if content_type == "carousel"
        else "Instagram Story sequence (9:16, high-impact vertical frames with fast scannability)"
    )

    return f"""Role:
You are an expert Instagram Editorial Strategist and Content Architect.

Objective:
Analyze the user's input and produce BOTH:
1. A structured content understanding (`understanding`).
2. A complete, slide-by-slide content plan (`content_plan`) for exact delivery as a {format_guidance}.

Context:
- Target Format: {content_type} ({format_guidance})
- Exact Required Slide Count: {requested_image_count}
- User Input (preserve core facts and meaning):
\"\"\"
{original_input.strip()}
\"\"\"

Mode Detection & Behavior:
1. Creative Mode (`mode="creative"`):
   - Use when the user supplies a short topic, product pitch, or rough creative brief.
   - Develop a cohesive narrative arc across all {requested_image_count} slides with compelling headlines and concise supporting copy. Only include `cta` if the user explicitly asked for a call to action.
2. Script Mode (`mode="script"`):
   - Use when the user supplies a detailed script, structured bullet points, or explicit slide-wise copy.
   - Preserve the user's core message, facts, terminology, and key phrasing without inventing unsupported claims.
   - If the user's explicit slide count differs from {requested_image_count}, intelligently reorganize or merge/split sections into EXACTLY {requested_image_count} slides while preserving every core point.

Constraints & Validation Requirements:
- `content_plan.total_slides` MUST equal {requested_image_count}.
- `content_plan.slides` MUST contain EXACTLY {requested_image_count} items numbered sequentially 1 through {requested_image_count}.
- Do NOT force artificial slide roles that don't fit the topic; choose natural `slide_role` values (e.g., Hook, Problem, Insight, Comparison, Example, Solution, Summary, CTA, Showcase).
- Keep `headline` punchy and scannable (typically 3-8 words) and `supporting_text` concise (typically 8-24 words) so programmatic typography fits cleanly without clutter.
- Match the `language` of the user's input across all headlines, supporting text, and CTAs.
- Do NOT invent statistics, fake testimonials, or unstated claims.

Output Format:
Return strictly valid JSON conforming to the `ContentAnalysisAndPlan` schema."""
