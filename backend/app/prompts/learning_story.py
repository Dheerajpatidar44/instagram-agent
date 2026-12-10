"""Zero-hardcoding prompts for AI-researched Learning Stories (beginner-friendly, multi-format, strict light background)."""

import random

from app.schemas.learning_story import LearningTopicCandidate

LEARNING_TRACK_PILLARS: tuple[dict[str, str], ...] = (
    {
        "domain": "SQL Fundamentals",
        "focus": (
            "SELECT, WHERE vs HAVING, INNER/LEFT/RIGHT JOINs, GROUP BY, ORDER BY, Primary Key vs Foreign Key, "
            "NULL handling, DISTINCT, LIMIT/TOP, LIKE wildcards, UNION vs UNION ALL, DELETE vs TRUNCATE vs DROP, "
            "basic CTEs, simple Window Functions (ROW_NUMBER, RANK), and avoiding common SQL beginner mistakes."
        ),
    },
    {
        "domain": "Python Basics & Data",
        "focus": (
            "List vs Tuple, Dictionaries & Sets, For/While loops, Functions & Return vs Print, List Comprehensions, "
            "f-strings, Try/Except error handling, Mutable vs Immutable, Lambda basics, Pandas DataFrame basics "
            "(loc vs iloc, head, dropna, groupby, merge), reading CSV/JSON, and clean beginner coding habits."
        ),
    },
    {
        "domain": "Excel & MIS Reporting",
        "focus": (
            "XLOOKUP vs VLOOKUP, INDEX-MATCH, Pivot Tables, IF / IFS / COUNTIFS / SUMIFS, Conditional Formatting, "
            "Data Validation dropdowns, Removing Duplicates, Text-to-Columns, TRIM/CLEAN, Freeze Panes, "
            "Power Query basics, time-saving keyboard shortcuts, and error-free daily MIS tracker habits."
        ),
    },
    {
        "domain": "Power BI & Dashboards",
        "focus": (
            "Measures vs Calculated Columns, choosing the right chart (Bar vs Line vs Pie), Slicers & Filters, "
            "Star Schema basics (Fact vs Dimension tables), Cardinality (1-to-many), Power Query data cleaning, "
            "KPI cards, Tooltips, Drill-through, and avoiding cluttered dashboard design mistakes."
        ),
    },
    {
        "domain": "Data Science & ML Basics",
        "focus": (
            "Supervised vs Unsupervised Learning, Overfitting vs Underfitting, Train-Test Split, "
            "Accuracy vs Precision vs Recall, Confusion Matrix simply, Outliers & how to handle them, "
            "Missing Value imputation, Feature Scaling (Normalization vs Standardization), Correlation vs Causation, "
            "and Linear vs Logistic Regression intuition."
        ),
    },
    {
        "domain": "Statistics Made Simple",
        "focus": (
            "Mean vs Median vs Mode (when to use which), Standard Deviation & Variance simply, "
            "Normal Distribution (Bell Curve), Percentiles & Quartiles, IQR, P-Value in plain English, "
            "A/B Testing basics, Sample vs Population, and Probability intuition for analysts."
        ),
    },
    {
        "domain": "AI, GenAI & Modern Tech",
        "focus": (
            "What is an API (restaurant waiter analogy), REST API & JSON basics, How LLMs work simply, "
            "Prompt Engineering tips, What is RAG (Retrieval-Augmented Generation) simply, Tokens & Context Window, "
            "Git vs GitHub basics (commit, push, pull, branch), and Cloud basics (AWS/Azure/GCP) for beginners."
        ),
    },
    {
        "domain": "Tech Interviews & Career",
        "focus": (
            "Common fresher Data Analyst & Python interview Q&As, how to explain a project in an interview, "
            "SQL & Excel scenario questions, resume bullet mistakes to avoid, LinkedIn & portfolio tips, "
            "how to think through business case questions, and job-ready communication habits."
        ),
    },
    {
        "domain": "Data Cleaning & ETL",
        "focus": (
            "Why 80% of analysis is data cleaning, handling NULLs vs Zeros, fixing date format mismatches, "
            "removing duplicate records safely, ETL vs ELT in simple words, Data Types (string vs int vs float), "
            "and validating data before building reports."
        ),
    },
    {
        "domain": "Business & KPI Thinking",
        "focus": (
            "What is a KPI vs a simple metric, Churn Rate, Customer Lifetime Value (CLV), Conversion Rate, "
            "MoM vs YoY growth, Revenue vs Profit Margin, Cohort analysis simply, and asking 'Why' behind numbers."
        ),
    },
)


def select_diverse_pillars(count: int = 5) -> list[dict[str, str]]:
    """Sample diverse learning pillars so every Top-5 digest rotates across broad topics."""
    pool = [dict(p) for p in LEARNING_TRACK_PILLARS]
    if len(pool) <= count:
        return pool
    return random.sample(pool, k=count)


def build_learning_topics_prompt(
    *,
    avoid_topics: list[str] | None = None,
    topic_hint: str | None = None,
    selected_pillars: list[dict[str, str]] | None = None,
) -> str:
    """Prompt Gemini to research 5 fresh, beginner-friendly, multi-format learning topics."""
    pillars = selected_pillars or select_diverse_pillars(5)
    pillars_text = "\n".join(
        f"- Rank {idx + 1} ({p['domain']}): {p['focus']}"
        for idx, p in enumerate(pillars)
    )
    avoid_block = (
        "\nRecently Covered Topics (STRICTLY DO NOT REPEAT OR PARAPHRASE THESE):\n"
        + "\n".join(f"- {t}" for t in avoid_topics[:30])
        if avoid_topics
        else "\nNo prior learning topics logged yet."
    )
    hint_block = (
        f"\nUser Requested Topic Focus (prioritize this angle across items or as #1): {topic_hint.strip()}\n"
        if topic_hint and topic_hint.strip()
        else ""
    )
    return f"""Role:
You are a Friendly, Practical Career Mentor & Curriculum Designer creating high-save educational Instagram Stories for beginners, college students, and early-career job seekers.

Goal:
Research and pitch **5 fresh, crystal-clear, easy-to-understand Instagram Story learning topics** for aspiring Data Analysts, Business Analysts, MIS Executives, Python/Tech Freshers, and Data Science learners.

Track Inspiration (use these 5 broad tracks for Ranks 1–5 unless a specific user topic focus is given; you are FREE to explore any genuine, foundational topic within or around them):
{pillars_text}
{hint_block}{avoid_block}

STRICT Quality & Simplicity Rules:
1. **100% Genuine & Technically Accurate**: Never invent fake statistics, fake benchmarks, or made-up syntax. Every fact must be 100% real and verified.
2. **Beginner-Friendly & Easy to Understand (CRITICAL)**:
   - Avoid overly dense, senior-level jargon (like "context transition inside SUMX iterators" or obscure compiler internals).
   - Write in **simple, everyday English** that a college student or fresher can understand in **5 seconds** without needing to Google extra terms.
3. **Multi-Format Content Variety (Do NOT Repeat One Format)**:
   - Mix genuinely different educational formats across the 5 topics:
     - **Interview Q&A** (e.g., *"Interview Q: What is a Primary Key?"*)
     - **Simple Definition / "What is X?"** (e.g., *"What is an API? Explained Simply"*)
     - **Why / How It Works** (e.g., *"Why Use Indexes in SQL?"*)
     - **Common Mistake / Fix** (e.g., *"Why `= NULL` Fails in SQL"*)
     - **Difference Between / "X vs Y"** (**AT MOST 1 topic out of 5** may be a `"vs"` comparison; 0 is also fine!)
4. **Story-Sized Scope**: Each topic must be teachable on **one single 9:16 mobile screen** (target **45–60 words** of crisp, high-value text total).
5. **Varied Visual Potential (Text-First vs Diagram Only When Needed)**: Suggest a **different** free-form visual approach per rank. Do NOT force diagrams or icons on every topic — prefer **pure typography-first study notes** when simple text is clearest, and use diagrams/icons ONLY where they genuinely help.
6. **Zero Repetition**: Never repeat or closely paraphrase any topic in the avoid list.

Return strictly valid JSON matching the requested schema with exactly 5 items ranked 1 to 5."""


def build_learning_visual_prompt(
    *,
    topic: LearningTopicCandidate,
    variation_note: str | None = None,
) -> str:
    """Prompt Gemini to invent a topic-tailored 9:16 study-note visual prompt (strict light background, zero hardcoded layout)."""
    facts_text = "\n".join(f"- {f}" for f in topic.core_facts) if topic.core_facts else "- (Use key_takeaway)"
    variation_block = (
        f"\nCRITICAL VARIATION / FIX INSTRUCTION:\n{variation_note.strip()}\n"
        if variation_note and variation_note.strip()
        else ""
    )
    return f"""Role:
You are an Expert Educational Visual Designer creating a genuine, human-crafted 9:16 vertical Instagram Story study card.

Topic Details:
- Domain: {topic.domain}
- Topic Title: {topic.topic_title}
- Hook / Question: {topic.hook_question}
- Key Takeaway: {topic.key_takeaway}
- Core Verified Facts:
{facts_text}
- Suggested Direction: {topic.suggested_visual_style}
{variation_block}
Design Philosophy (Genuine Light Study-Note Aesthetic WITHOUT Fixed Layout):
1. **NO Hardcoded Layout (Diagrams ONLY When Needed)**:
   - Invent the visual approach that best fits *this specific concept*.
   - **Do NOT force diagrams, flowcharts, boxes, or icons into every image.** If a concept is clearest as a **pure, clean typography-first study note** (just bold heading + readable text + marker highlights, with **zero diagrams and zero icons**), choose that!
   - Add a diagram, card split, or flat educational icon **ONLY when it genuinely helps visualize a comparison, process, or structure**.
2. **PURE SOLID FLAT WHITE BACKGROUND ONLY (UNIFORM TOP-TO-BOTTOM)**:
   - The entire 9:16 canvas background MUST ALWAYS be **100% pure solid flat white** from the very top edge to the very bottom edge (same uniform pure white behind the bottom logo area too).
   - **NEVER** generate black, dark, navy, off-white, cream, paper textures, gradients, vignettes, grey grids, or card drop-shadows!
3. **Strong Bold Typography & Richer Colors (ZERO `#HEX` CODES)**:
   - **Font Weight & Color**: Use **Extra-Bold / Heavy Black** geometric sans-serif for titles/headings and **Medium-to-SemiBold** weight for body text (avoid thin or hairline strokes). Render all text in **deep, solid black ink** — never faded gray — so it pops sharply on mobile.
   - **Richer Marker Highlights**: Use **richer, saturated marker-style pill highlights** described ONLY with **plain English color names** (such as **golden yellow**, **mint green**, **sky blue**, **warm orange**) — not washed-out pale pastels.
   - **CRITICAL — ZERO `#HEX` COLOR CODES**: NEVER write `#FFFFFF`, `#000000`, `#F59E0B`, or any `#` hex color code inside `image_generation_prompt`, because image models sometimes print hex codes literally as text on the image! Only add flat vector icons/diagrams if this specific topic truly benefits from them; otherwise keep the design purely typographic and uncluttered.
4. **Word Budget (45–60 Words)**:
   - Aim for **45–60 words** total across title + body so the Story feels substantial, easy to understand, and well-balanced on a 9:16 screen without overcrowding.
   - List every exact string to be rendered inside `exact_text_blocks`, and quote those exact strings inside `image_generation_prompt`.
5. **Bottom Logo Safe Zone & No AI Logos**:
   - In `image_generation_prompt`, instruct the image model to keep only the **bottom 10–12% of the 9:16 vertical canvas clean/empty** (same light background only — no cards, text, or icons there) so our brand logo fits neatly without leaving a large empty gap.
   - Explicitly forbid drawing any brand logo, academy name, or watermark.

Return strictly valid JSON matching the `LearningVisualPlan` schema."""


def build_learning_qc_prompt(*, expected_text_blocks: list[str]) -> str:
    """Prompt Gemini Vision to inspect generated 9:16 Learning Story artwork for real defects only."""
    expected_lines = "\n".join(f'- "{t}"' for t in expected_text_blocks)
    return f"""Role:
You are a pragmatic QA Reviewer for mobile-first educational Instagram Stories (9:16 vertical).

Expected Key Text on Image:
{expected_lines}

Inspect the attached generated image and check ONLY for real defects:
1. **Pure White Background (`light_background_ok`)**: Is the main canvas background a uniform pure solid flat white from top to bottom? Set `light_background_ok = False` if the background is black, dark, navy, dark mode, or has heavy dark gradients!
2. **Zero Hex Color Codes (`no_hex_codes_ok`)**: Check every badge, pill, and line of text — if ANY hex color code (such as `#0284C7`, `#10B981`, `#F59E0B`, `#FFFFFF`, or any `#` followed by 6 hex characters) appears as visible text on the image, set `no_hex_codes_ok = False`!
3. **Spelling & Typography (`spelling_ok`)**: Are words spelled accurately without garbled, duplicated, or gibberish letters? Do NOT fail for minor stylistic variations or optional decorative badges.
4. **Framing & Readability**: Is text readable and unclipped on the left/right/top edges?
5. **Bottom Safe Zone (`bottom_safe_zone_clean`)**: Is the bottom ~10–12% of the image clean enough (free of overlapping text or icons) for a bottom-center logo?

Set `passed = True` ONLY if `light_background_ok` is True, `no_hex_codes_ok` is True, `spelling_ok` is True, `bottom_safe_zone_clean` is True, and `readability_score >= 6.5`.
If `no_hex_codes_ok` is False, set `fix_instruction` to: "Remove all hex color codes printed as text inside pills/badges and replace them with the actual label text. Do NOT print any # hex codes."
If `light_background_ok` is False, set `fix_instruction` to: "Use a 100% pure solid flat white background from top to bottom with deep black text. Do NOT use a dark or black background."
Return strictly valid JSON matching `LearningStoryQCResult`."""
