"""Prompt builder for factually accurate, short-form Instagram Story Poll content."""

from app.schemas.poll import PollOptionMode


def build_poll_generator_prompt(
    *,
    count: int,
    option_mode: PollOptionMode,
    topic_hint: str | None = None,
    avoid_questions: list[str] | None = None,
) -> str:
    topic_rule = (
        f'Focus all {count} polls on this topic/domain: "{topic_hint.strip()}".'
        if topic_hint and topic_hint.strip()
        else (
            f"Cover a smart mix across Data Analytics, SQL, Python, Power BI, Excel, "
            f"AI/LLM, Machine Learning, and Computer Science fundamentals."
        )
    )

    if option_mode == "two":
        options_rule = "Every poll MUST have exactly 2 options."
    elif option_mode == "three":
        options_rule = "Every poll MUST have exactly 3 options."
    elif option_mode == "four":
        options_rule = "Every poll MUST have exactly 4 options."
    else:
        options_rule = (
            "Vary the number of options naturally across the batch: include a mix of "
            "2-option (e.g. Yes/No or A vs B), 3-option, and 4-option questions."
        )

    avoid_block = ""
    if avoid_questions:
        listed = "\n".join(f"- {q}" for q in avoid_questions[:60])
        avoid_block = (
            "\nDO NOT repeat or closely rephrase any of these previously generated questions:\n"
            f"{listed}\n"
        )

    return f"""You are an expert technical educator creating daily interactive Instagram Story Poll quizzes for tech & data learners.

Generate exactly {count} short, high-engagement poll questions.

STRICT FACTUAL ACCURACY (CRITICAL):
- NEVER generate fake content, fake questions, fake acronyms, fake commands, fake library names, or made-up facts.
- Every question, every option (including wrong distractors), and the `correct_option` MUST be 100% real, verifiable, standard technical or industry knowledge.
- Distractors MUST be real existing terms from the same domain (for example: `DELETE` vs `DROP`, `DAX` vs `M`, `List` vs `Tuple`, `Vertical` vs `Horizontal`), never fabricated or silly words.
- Only ONE option may be unambiguously correct, and `correct_option` MUST match that option string character-for-character.
- Every `explanation` must be a crisp, accurate 1-sentence reason why `correct_option` is right.

INSTAGRAM POLL STICKER FORMAT:
- Keep each `question` ultra-short and punchy (<= 75 characters, ideally 4-9 words), ending with `?`.
- Keep every option concise (<= 26 characters, ideally 1-4 words) so it fits cleanly on an Instagram Story Poll sticker without wrapping awkwardly.
- Match this crisp style:
  * "PRIMARY KEY ALLOWS DUPLICATES?" -> ["Yes", "No"]
  * "POWER QUERY LANGUAGE?" -> ["DAX", "M"]
  * "WHICH PYTHON TYPE IS IMMUTABLE?" -> ["List", "Tuple", "Set"]
  * "SQL COMMAND TO REMOVE A TABLE?" -> ["DELETE", "DROP", "TRUNCATE", "CLEAR"]
- Set `is_posted` to false on every item, and number `index` sequentially from 1 to {count}.

TOPIC & OPTIONS RULES:
- {topic_rule}
- {options_rule}
{avoid_block}
Return valid structured JSON matching the schema."""
