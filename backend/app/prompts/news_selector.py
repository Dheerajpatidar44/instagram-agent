"""Prompt builder for verified AI, IT, Technology, and Data news ranking and fact extraction."""

from app.schemas.news import RawNewsCandidate


def build_news_selector_prompt(
    *,
    candidates: list[RawNewsCandidate],
    top_n: int = 5,
    focus_hint: str | None = None,
) -> str:
    """Build strict fact-locked prompt to rank verified candidates and extract grounded bullets."""
    candidate_blocks: list[str] = []
    for c in candidates:
        summary_text = (c.summary or "").strip()[:500] or "(No summary provided)"
        candidate_blocks.append(
            f"- candidate_id: {c.candidate_id}\n"
            f"  category_hint: {c.category}\n"
            f"  source_name: {c.source_name}\n"
            f"  published_at: {c.published_at.isoformat()}\n"
            f"  source_url: {c.source_url}\n"
            f"  title: {c.title}\n"
            f"  excerpt: {summary_text}"
        )

    candidates_section = "\n\n".join(candidate_blocks)
    clean_focus = (focus_hint or "").strip()
    if clean_focus:
        role_line = (
            f"You are a strict, accuracy-first News Editor selecting daily stories specifically focused on: '{clean_focus}'."
        )
        objective_line = (
            f"From the VERIFIED candidate articles listed below, select the top {top_n} most impactful, genuine news stories "
            f"that are directly relevant to '{clean_focus}'. Prioritize direct '{clean_focus}' matches over unrelated general tech stories."
        )
        focus_section = f"\nUser Requested Topic Focus: {clean_focus}\n"
    else:
        role_line = (
            "You are a strict, accuracy-first Tech & AI News Editor selecting daily stories for an Instagram tech audience."
        )
        objective_line = (
            f"From the VERIFIED candidate articles listed below, select the top {top_n} most impactful, genuine news stories "
            "covering AI, IT/Cybersecurity/Cloud, Technology, and Data Analytics/Engineering."
        )
        focus_section = ""

    return f"""Role:
{role_line}

Objective:
{objective_line}
{focus_section}
Strict Anti-Fake-News & Fact-Locking Rules:
1. NEVER invent, alter, or guess any URL, title, company name, benchmark, percentage, dollar figure, date, or quote.
2. Copy `candidate_id` and `source_url` VERBATIM from the candidate entry you choose.
3. Each `verified_facts` bullet point MUST be grounded strictly in that candidate's `title` and `excerpt` below. If exact numbers are not in the excerpt, do NOT make numbers up.
4. Skip low-value opinion pieces, promo listicles, or clickbait if concrete launches, engineering releases, major research, security advisories, or data platform news are available.
5. Deduplicate events: if two candidates report the exact same news event, select ONLY the single highest-credibility / clearest primary source.
6. Aim for healthy variety across `ai`, `it`, `tech`, and `data` when strong verified stories exist in multiple categories.

Verified News Candidates:
{candidates_section}

Output Format:
Return strictly valid JSON conforming to the `NewsRankingBundle` schema with up to {top_n} distinct `selected_items` ordered from most important (#1) to #{top_n}."""
