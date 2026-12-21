"""Pydantic schemas for Instagram Story Poll content generation."""

from datetime import datetime
from typing import Literal, Optional

from pydantic import BaseModel, Field

PollOptionMode = Literal["auto_mix", "two", "three", "four"]


class PollItem(BaseModel):
    index: int = Field(..., ge=1, le=20)
    domain: str = Field(..., min_length=1, max_length=40)
    question: str = Field(..., min_length=5, max_length=100)
    options: list[str] = Field(..., min_length=2, max_length=4)
    correct_option: str = Field(..., min_length=1, max_length=40)
    explanation: str = Field(..., min_length=3, max_length=200)
    is_posted: bool = False


class PollBatchOutput(BaseModel):
    polls: list[PollItem] = Field(..., min_length=1, max_length=15)


class GeneratePollsRequest(BaseModel):
    topic_hint: Optional[str] = Field(default=None, max_length=240)
    count: int = Field(default=5, ge=1, le=10)
    option_mode: PollOptionMode = Field(default="auto_mix")


class TogglePollPostedRequest(BaseModel):
    is_posted: bool


class PollBatchSummary(BaseModel):
    batch_id: str
    batch_date: str
    topic_hint: Optional[str] = None
    option_mode: PollOptionMode
    polls: list[PollItem]
    created_at: datetime
