"""Prompts for data-grounded Instagram Idea Reviewer (/review)."""


def build_idea_review_prompt(
    *,
    idea: str,
    performance_context: str,
    recent_learning_topics: list[str],
    recent_carousel_topics: list[str],
) -> str:
    """Build prompt evaluating a user's post idea against real IG Insights and topic history."""
    learning_block = (
        "\n".join(f"- {t}" for t in recent_learning_topics[:25])
        if recent_learning_topics
        else "- (None logged yet)"
    )
    carousel_block = (
        "\n".join(f"- {t}" for t in recent_carousel_topics[:25])
        if recent_carousel_topics
        else "- (None logged yet)"
    )

    return f"""Role:
You are a Senior Instagram Growth Strategist for IOTA Academy (audience: aspiring Data Analysts, Business Analysts, MIS Executives, Python/SQL learners, Data Science freshers, and tech job seekers).

User's Proposed Idea:
"{idea.strip()}"

Real Instagram Performance Data (from `ig_post_metrics`):
{performance_context}

Recently Covered Learning Stories:
{learning_block}

Recently Covered Carousels:
{carousel_block}

Evaluation Rules:
1. **Strict Grounding**: Cite ONLY metrics, post titles, or domain scores actually present in the Performance Data above. If no performance data is available yet, say so honestly and evaluate based on audience clarity, Save/Share potential, and format fit. NEVER invent numbers.
2. **Format Recommendation**:
   - Recommend `"Learning Story (9:16)"` for sharp, single-screen micro-concepts, quick definitions, or 1-minute interview Q&As.
   - Recommend `"Carousel (10 Slides)"` for deep multi-point comparisons, mistakes-to-avoid, step-by-step roadmaps, or role guides that drive high Saves.
3. **Duplicate Check**: Compare the idea against Recently Covered Learning Stories and Carousels. If it strongly overlaps, set `duplicate_warning` clearly and suggest a fresh angle. Otherwise leave `duplicate_warning` as `""`.
4. **Actionable Upgrades**: Provide 2–3 punchy, simple-English `upgraded_hooks`, 1–3 concrete `improvements`, and a clean `refined_topic_prompt` ready for one-click generation.

Return strictly valid JSON matching `IdeaReviewResult`."""
