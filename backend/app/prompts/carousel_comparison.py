"""Zero-hardcoding prompts for Tier 1 & Tier 2 beginner/job-seeker comparison Carousels."""

from app.schemas.carousel_comparison import (
    CarouselComparisonScript,
    CarouselTopicPitch,
)

CAROUSEL_ROLE_PILLARS: tuple[dict[str, str], ...] = (
    {
        "domain": "Data Analytics",
        "focus": "SQL queries, Joins vs CTEs, Window functions, Power BI/Tableau KPI storytelling, data cleaning, real interview traps.",
    },
    {
        "domain": "Business Analytics",
        "focus": "Translating raw numbers into revenue/churn/conversion decisions, root-cause thinking, stakeholder communication, ROI framing.",
    },
    {
        "domain": "MIS Executive",
        "focus": "Automated MIS reporting vs manual copy-paste, XLOOKUP/INDEX-MATCH, Pivot tables, Power Query, SLA accuracy, daily/monthly trackers.",
    },
    {
        "domain": "Data Science",
        "focus": "Intuitive statistics (Dispersion, IQR vs SD, N vs N-1, Bias-Variance), Data Leakage, evaluation metrics, feature engineering for freshers.",
    },
    {
        "domain": "Tech Roles & Interviews",
        "focus": "Resume project framing, fresher HR/technical interview phrasing, GitHub demos, debugging habits, bridging Tier 2 college gaps for Tier 1/remote jobs.",
    },
)


def build_carousel_topic_pitch_prompt(
    *,
    target_domain: str,
    domain_focus: str,
    avoid_topics: list[str] | None = None,
    topic_hint: str | None = None,
) -> str:
    """Stage 1 prompt: invent a fresh, non-repeating 9-point comparison topic."""
    avoid_block = (
        "\nRecently Published Topics (STRICTLY DO NOT REPEAT OR PARAPHRASE THESE):\n"
        + "\n".join(f"- {t}" for t in avoid_topics[:25])
        if avoid_topics
        else "\nNo prior topics logged yet."
    )
    hint_block = (
        f"\nUser Requested Topic Focus (prioritize this angle cleanly): {topic_hint.strip()}\n"
        if topic_hint and topic_hint.strip()
        else ""
    )
    return f"""Role:
You are a Senior Career Mentor & Curriculum Strategist creating high-save educational Instagram Carousels.

Target Audience (CRITICAL):
- **Beginners, freshers, career switchers, and active job seekers in Tier 1 & Tier 2 cities** (India / global hiring reality).
- They want practical, zero-fluff guidance that helps them crack interviews, avoid embarrassing rookie mistakes, and perform like pros on Day 1 at work.

Assigned Role Track for This Carousel:
- Domain Pillar: **{target_domain}**
- Track Focus: {domain_focus}
{hint_block}{avoid_block}

Task:
Propose ONE fresh, cohesive educational comparison topic (`CarouselTopicPitch`) made up of **exactly 9 progressive sub-concepts** (Slides 1 to 9; Slide 10 is reserved separately for our follow CTA):
1. Sub-concept 1 must be a scroll-stopping **Hook comparison** (a common rookie misconception vs smart practitioner mindset).
2. Sub-concepts 2 through 8 must build step-by-step from basic traps to subtle real-world distinctions (specific tools, metrics, formulas like `N` vs `N-1`, `IQR` vs `SD`, `XLOOKUP`, `LEFT JOIN` traps, `CV%`, `₹` / time metrics, or crisp interview phrasing).
3. Sub-concept 9 must be a **high-impact senior / job-ready takeaway**.
4. Never use vague generic advice like "work hard" or "learn everything". Every point must teach one sharp distinction a beginner in a Tier 1 or Tier 2 city can immediately apply in an interview or office task.

Return strictly valid JSON matching `CarouselTopicPitch`."""


def build_carousel_script_prompt(
    *,
    pitch: CarouselTopicPitch,
    cta_wrong_text: str,
    cta_right_text: str,
    brand_handle: str = "@iotaacademy.in",
    include_hashtags_hint: bool = True,
) -> str:
    """Stage 2 prompt: turn the approved topic pitch into 10 crisp X-vs-Checkmark slides + emoji caption."""
    concepts_list = "\n".join(
        f"  {idx}. {concept}" for idx, concept in enumerate(pitch.sub_concepts[:9], start=1)
    )
    hashtag_rule = (
        f"- `hashtags`: Include **4 to 6 sharp, role-relevant hashtags** (e.g., `#DataAnalytics`, `#MISExecutive`, `#FreshersJobs`)."
        if include_hashtags_hint
        else "- `hashtags`: Return an **empty list `[]`** for this post — keep the caption clean and organic without a hashtag block!"
    )
    return f"""Role:
You are an Expert Instagram Educational Carousel Copywriter crafting concise, high-save `❌ Wrong vs ✅ Right` slides for Tier 1 & Tier 2 city beginners and job seekers.

Topic Details:
- Domain: {pitch.domain}
- Audience Segment: {pitch.target_audience_segment}
- Topic Title: {pitch.topic_title}
- Core Angle: {pitch.target_angle}
- Planned 9 Sub-Concepts (Slides 1..9):
{concepts_list}

Strict Writing & Slide Layout Budget Rules:
1. Produce **EXACTLY 10 items** in `slides` (`slide_number` `1` through `10`).
2. **NO markdown formatting** (`**bold**`, backticks, or bullet symbols) and **NO emojis inside `wrong_text` or `right_text`** — the red `✗` and green `✓` graphics are rendered visually on the image!
3. Keep every slide scannable on mobile:
   - `concept_title`: 2 to 5 crisp words naming the micro-concept.
   - `wrong_text`: **5 to 16 words** — conversational beginner mistake, interview cliché, or rookie misconception.
   - `right_text`: **8 to 24 words** — sharp, confident, practical answer/rule with concrete units, tools, or metrics (`₹`, `N-1`, `IQR`, `SQL`, `Power Query`).
4. **Slide 10 (Fixed CTA — Copy VERBATIM)**:
   - `slide_number = 10`
   - `concept_title = "Follow CTA"`
   - `wrong_text = "{cta_wrong_text}"`
   - `right_text = "{cta_right_text}"`
5. Set `design_spec` strictly to the clean brand defaults (`font_pair="modern_sans"`, `icon_style="classic_hand"`, `icon_stroke_width=18`, `icon_size_px=106`, `font_size_px=56`, `wrong_color="#D91414"`, `right_color="#149E1A"`, `footer_handle="{brand_handle}"`, `footer_size_px=34`, `footer_color="#111827"`) — NEVER invent random text colors!
6. **Instagram Caption Rules (`instagram_caption` + `hashtags`)**:
   - Write an engaging, human, scannable `instagram_caption` with **tasteful emojis** (e.g. 💡, 📊, 🚀, ⚠️, 🎯, 💬) structured cleanly with short line breaks:
     • Relatable 1-line hook speaking directly to Tier 1 & Tier 2 beginners/job seekers.
     • 2-3 punchy takeaway bullets or mentor advice summarizing why `{pitch.topic_title}` wins interviews.
     • Clear Save/Comment prompt (e.g. "Save this before your next interview & comment which slide hit hardest 👇").
   - Do NOT put `@iotaacademy.in` inside `instagram_caption` (backend automatically places `{brand_handle}` on a clean separate line at the end).
   {hashtag_rule}

Return strictly valid JSON matching `CarouselComparisonScript`."""


def build_carousel_script_edit_prompt(
    *,
    current_script: CarouselComparisonScript,
    user_instruction: str,
    cta_wrong_text: str,
    cta_right_text: str,
    target_slide_number: int | None = None,
) -> str:
    """Interpret user's Telegram feedback on slide text, global styling, icons, fonts, or all slides."""
    scope_note = (
        "SCOPE: User selected **ALL SLIDES (Global Style & Content Update)** — apply design/font/icon/text updates cleanly across all relevant slides!"
        if target_slide_number in (None, 0)
        else f"SCOPE: User clicked **Slide {target_slide_number}** (NOTE: if the instruction asks to change font style, icon thickness/style, or visual styling, set `apply_to_all_slides = true` and update `design_spec` so ALL slides stay visually consistent; if only Slide {target_slide_number} wording changed, keep other slides untouched)."
    )
    return f"""Role:
You are an Expert Instagram Educational Carousel Art Director & Editor.

Current Script & Design Spec (JSON):
{current_script.model_dump_json(indent=2)}

{scope_note}

User's Edit Instructions:
\"\"\"
{user_instruction.strip()}
\"\"\"

Editing Rules (Handle BOTH Copy AND Visual Style Instructions):
1. **Design & Typography Updates (`updated_script.design_spec`)**:
   - Font style changes (e.g., "font style change kro", "serif font", "rounded font", "tech font", "clean/modern font"): change `design_spec.font_pair` across `"modern_sans"`, `"rounded_clean"`, `"editorial_serif"`, `"condensed_tech"`, `"geometric_bold"`. Also adjust `design_spec.font_size_px` (`34–66`) if user asks for bigger/smaller text.
   - Cross (`❌`) & Right (`✅`) Icon changes (e.g., "icons bold kro", "cross aur right change kro", "circle badge icons lagao", "thin minimal icons", "icons bade kro"):
     * Adjust `design_spec.icon_style` across `"classic_hand"`, `"bold_heavy"`, `"minimal_thin"`, `"badge_circle"`.
     * Adjust `design_spec.icon_stroke_width` (`10–34`, e.g., `26–30` for bold/thick, `11–13` for thin) and `design_spec.icon_size_px` (`64–136`, e.g., `110–124` for bigger icons).
     * Adjust `design_spec.wrong_color` / `design_spec.right_color` hex if user requests custom shade.
   - Footer handle (`design_spec.footer_handle`, `design_spec.footer_size_px` `20–54`, `design_spec.footer_color`):
     * If user asks to make `@iotaacademy.in` bigger or smaller (e.g., `"@iotaacademy.in bada kro"`, `"footer text size increase"`), increase/adjust `design_spec.footer_size_px` (e.g. `36–46px`). Keep `footer_handle="{current_script.design_spec.footer_handle}"` unless asked to change/hide it.
   - Comparison colors (`wrong_color`, `right_color`): ALWAYS keep `wrong_color` red (`"#D91414"`) and `right_color` crisp vivid green (`"#149E1A"`) unless the user explicitly asks for another color. If user asks to fix right-side text to green, set `right_color="#149E1A"`.
   - Whenever ANY field in `design_spec` changes (`font_pair`, `font_size_px`, `icon_style`, `icon_stroke_width`, `icon_size_px`, `footer_size_px`, `right_color`, `wrong_color`) OR multiple slides are fixed at once, set `apply_to_all_slides = true`!
2. **Copy / Spelling / Multi-Slide Fixes**:
   - Fix any typo, phrasing, grammar, Hinglish/English adjustment, or domain example faithfully across the requested slide(s) or all slides (`1..9`).
   - Keep `wrong_text` (`5–16 words`) and `right_text` (`8–24 words`) crisp plain text without markdown `**` or emojis inside the comparison text.
   - Keep `slides` strictly 1..10 and keep Slide 10's exact CTA unchanged (`wrong_text="{cta_wrong_text}"`, `right_text="{cta_right_text}"`).
3. Populate `edited_slide_numbers` (`1..10`) accurately + a concise 1-line `change_summary`.

Return strictly valid JSON matching `CarouselScriptEditResult`."""


def build_carousel_caption_rewrite_prompt(
    *,
    script: CarouselComparisonScript,
    current_caption: str,
    user_instruction: str,
    brand_handle: str = "@iotaacademy.in",
) -> str:
    """Generate or rewrite an engaging, emoji-rich Carousel caption anchored strictly to the Carousel's actual slides."""
    slides_summary = "\n".join(
        f"- Slide {s.slide_number} ({s.concept_title}): ❌ {s.wrong_text} | ✅ {s.right_text}"
        for s in script.slides[:9]
    )
    return f"""Role:
You are an Expert Instagram Social Media Strategist for `{brand_handle}` (helping beginners & job seekers in Tier 1 & Tier 2 cities land Data Analytics, Business Analytics, MIS Executive, Data Science & Tech roles).

Carousel Topic & Actual Slides:
- Domain: {script.domain}
- Topic: {script.topic_title}
- Target Audience: {script.target_audience_segment}
- Slides Breakdown:
{slides_summary}

Current Caption:
\"\"\"
{current_caption.strip()}
\"\"\"

User Instruction:
\"\"\"
{user_instruction.strip()}
\"\"\"

Strict Caption Rules:
1. Ground the caption directly in `{script.topic_title}` and the slide insights above (mention 1–2 concrete tips from the slides cleanly!).
2. Use **natural, engaging emojis** (e.g., 💡, 📊, 🚀, ✅, ⚠️, 👇) and crisp line breaks so it reads great on Instagram mobile.
3. Speak encouragingly to beginners/freshers in Tier 1 & Tier 2 cities with a clear Save/Share/Comment CTA.
4. Do NOT include `{brand_handle}` inside `instagram_caption` — backend appends `{brand_handle}` automatically on a clean separate line at the very end.
5. `hashtags`: Return `[]` (no hashtags) unless the user specifically asks for hashtags OR 4–6 clean role hashtags naturally boost this topic. Do NOT force hashtags unnecessarily on every caption.

Return strictly valid JSON matching `CaptionRewriteOutput`."""
