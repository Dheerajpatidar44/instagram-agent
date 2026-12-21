"""Service for generating, persisting, and tracking short-form Instagram Story Polls."""

import html
import json
from datetime import datetime
from typing import Optional

from app.config import Settings, get_settings
from app.database.models import PollBatchRecord
from app.database.repository import GenerationRepository
from app.database.session import get_session_factory
from app.prompts.poll_generator import build_poll_generator_prompt
from app.schemas.poll import (
    PollBatchOutput,
    PollBatchSummary,
    PollItem,
    PollOptionMode,
)
from app.services.gemini_service import GeminiService
from app.services.news_research_service import IST_TZ
from app.utils.errors import NotFoundAppError, ValidationAppError
from app.utils.file_utils import generate_prefixed_id


class PollService:
    """Generates non-repeating, factually accurate 2-4 option Instagram Story Polls."""

    def __init__(
        self,
        settings: Settings | None = None,
        gemini: GeminiService | None = None,
    ) -> None:
        self.settings = settings or get_settings()
        self.gemini = gemini or GeminiService(self.settings)

    @staticmethod
    def _record_to_summary(record: PollBatchRecord) -> PollBatchSummary:
        raw_polls = json.loads(record.polls_json or "[]")
        polls = [PollItem.model_validate(item) for item in raw_polls]
        mode: PollOptionMode = (
            record.option_mode  # type: ignore[assignment]
            if record.option_mode in ("auto_mix", "two", "three", "four")
            else "auto_mix"
        )
        return PollBatchSummary(
            batch_id=record.id,
            batch_date=record.batch_date,
            topic_hint=record.topic_hint,
            option_mode=mode,
            polls=polls,
            created_at=record.created_at,
        )

    @staticmethod
    def _mock_polls(count: int, option_mode: PollOptionMode) -> list[PollItem]:
        samples = [
            PollItem(
                index=1,
                domain="SQL",
                question="PRIMARY KEY ALLOWS DUPLICATES?",
                options=["Yes", "No"],
                correct_option="No",
                explanation="A PRIMARY KEY enforces uniqueness and cannot contain duplicate or NULL values.",
            ),
            PollItem(
                index=2,
                domain="Power BI",
                question="POWER QUERY LANGUAGE?",
                options=["DAX", "M"],
                correct_option="M",
                explanation="Power Query uses the M formula language for ETL, while DAX is used for model measures.",
            ),
            PollItem(
                index=3,
                domain="Python",
                question="WHICH PYTHON TYPE IS IMMUTABLE?",
                options=["List", "Tuple", "Dictionary"],
                correct_option="Tuple",
                explanation="Tuples cannot be modified after creation, unlike lists and dictionaries.",
            ),
            PollItem(
                index=4,
                domain="SQL",
                question="SQL COMMAND TO REMOVE A TABLE?",
                options=["DELETE", "DROP", "UPDATE", "SELECT"],
                correct_option="DROP",
                explanation="DROP TABLE permanently deletes both the table structure and its data.",
            ),
            PollItem(
                index=5,
                domain="AI / LLM",
                question="WHAT DOES LLM STAND FOR?",
                options=["Large Language Model", "Linear Learning Model"],
                correct_option="Large Language Model",
                explanation="LLM stands for Large Language Model, trained on massive text corpora.",
            ),
        ]
        result: list[PollItem] = []
        for idx in range(count):
            base = samples[idx % len(samples)]
            opts = list(base.options)
            if option_mode == "two" and len(opts) > 2:
                others = [o for o in opts if o != base.correct_option]
                opts = [base.correct_option, others[0]]
            result.append(base.model_copy(update={"index": idx + 1, "options": opts}))
        return result

    async def get_latest_batch(self) -> Optional[PollBatchSummary]:
        factory = get_session_factory()
        async with factory() as session:
            repo = GenerationRepository(session)
            record = await repo.get_latest_poll_batch()
            return self._record_to_summary(record) if record else None

    async def generate_poll_batch(
        self,
        *,
        topic_hint: str | None = None,
        count: int = 5,
        option_mode: PollOptionMode = "auto_mix",
    ) -> PollBatchSummary:
        clean_hint = (topic_hint or "").strip() or None
        factory = get_session_factory()
        async with factory() as session:
            repo = GenerationRepository(session)
            avoid_questions = await repo.get_recent_poll_questions(limit=100)

        if self.settings.dev_mock_mode:
            polls = self._mock_polls(count, option_mode)
        else:
            prompt = build_poll_generator_prompt(
                count=count,
                option_mode=option_mode,
                topic_hint=clean_hint,
                avoid_questions=avoid_questions,
            )
            output = await self.gemini.generate_structured(
                prompt=prompt,
                response_schema=PollBatchOutput,
                model=self.settings.text_model,
                temperature=0.35,
                thinking_budget=0,
            )
            polls = []
            for idx, item in enumerate(output.polls[:count], start=1):
                clean_opts = [o.strip() for o in item.options if o.strip()][:4]
                if len(clean_opts) < 2:
                    continue
                correct = (
                    item.correct_option.strip()
                    if item.correct_option.strip() in clean_opts
                    else clean_opts[0]
                )
                polls.append(
                    PollItem(
                        index=idx,
                        domain=item.domain.strip(),
                        question=item.question.strip(),
                        options=clean_opts,
                        correct_option=correct,
                        explanation=item.explanation.strip(),
                        is_posted=False,
                    )
                )

        if not polls:
            raise ValidationAppError("Could not generate valid poll items. Please try again.")

        batch_id = generate_prefixed_id("poll")
        batch_date = datetime.now(IST_TZ).strftime("%Y-%m-%d")

        async with factory() as session:
            repo = GenerationRepository(session)
            record = await repo.create_poll_batch(
                batch_id=batch_id,
                batch_date=batch_date,
                topic_hint=clean_hint,
                option_mode=option_mode,
                polls=[p.model_dump(mode="json") for p in polls],
            )
            return self._record_to_summary(record)

    async def toggle_poll_posted(
        self,
        *,
        batch_id: str,
        poll_index: int,
        is_posted: bool,
    ) -> PollBatchSummary:
        factory = get_session_factory()
        async with factory() as session:
            repo = GenerationRepository(session)
            record = await repo.get_poll_batch(batch_id)
            if not record:
                raise NotFoundAppError(f"Poll batch '{batch_id}' not found.")

            raw_polls = json.loads(record.polls_json or "[]")
            found = False
            for item in raw_polls:
                if int(item.get("index", 0)) == int(poll_index):
                    item["is_posted"] = is_posted
                    found = True
                    break
            if not found:
                raise NotFoundAppError(
                    f"Poll #{poll_index} not found in batch '{batch_id}'."
                )

            updated = await repo.update_poll_batch_json(batch_id, raw_polls)
            assert updated is not None
            return self._record_to_summary(updated)

    async def send_batch_to_telegram(self, batch_id: str) -> int:
        from app.services.telegram_bot_service import get_telegram_bot_service

        if not (self.settings.telegram_enabled and self.settings.has_telegram_config):
            raise ValidationAppError("Telegram is not configured or enabled.")

        factory = get_session_factory()
        async with factory() as session:
            repo = GenerationRepository(session)
            record = await repo.get_poll_batch(batch_id)
            if not record:
                raise NotFoundAppError(f"Poll batch '{batch_id}' not found.")
            summary = self._record_to_summary(record)

        lines = [f"<b>Daily Instagram Story Polls ({html.escape(summary.batch_date)})</b>\n"]
        for p in summary.polls:
            opts_text = "\n".join(f"  • <code>{html.escape(o)}</code>" for o in p.options)
            lines.append(
                f"<b>{p.index}. [{html.escape(p.domain)}]</b> <code>{html.escape(p.question)}</code>\n"
                f"{opts_text}\n"
                f"<i>Answer: {html.escape(p.correct_option)}</i>\n"
            )

        bot = get_telegram_bot_service(self.settings)
        resp = await bot.send_message(
            self.settings.primary_telegram_chat_id,
            "\n".join(lines),
        )
        return int((resp.get("result") or {}).get("message_id") or 0)
