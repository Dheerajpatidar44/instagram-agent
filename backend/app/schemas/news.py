"""Pydantic schemas for verified AI/IT/Tech/Data news research and Instagram publishing."""

from datetime import datetime
from typing import Literal, Optional

from pydantic import BaseModel, Field

NewsCategory = Literal["ai", "it", "tech", "data"]


class RawNewsCandidate(BaseModel):
    """Deterministic article fetched from a whitelisted RSS/Atom feed or API."""

    candidate_id: str
    title: str
    source_name: str
    source_domain: str
    source_url: str
    canonical_url: str
    published_at: datetime
    summary: str = ""
    category: NewsCategory = "tech"
    score_hint: int = 0
    image_url: Optional[str] = None


class RankedNewsItemOutput(BaseModel):
    """Structured LLM selection anchored strictly to a fetched RawNewsCandidate."""

    candidate_id: str = Field(
        description="Exact candidate_id from the provided candidate list."
    )
    source_url: str = Field(
        description="Exact source_url matching the selected candidate_id."
    )
    category: NewsCategory
    verified_facts: list[str] = Field(
        default_factory=list,
        description=(
            "2 to 5 strictly verified factual bullet points taken ONLY from the candidate's "
            "title and summary. Never invent metrics, percentages, dates, or quotes."
        ),
    )
    why_relevant: str = Field(
        description="Concise 1-sentence reason why this news matters for AI/IT/Tech/Data followers."
    )


class NewsRankingBundle(BaseModel):
    """Structured output returned by Gemini when ranking verified news candidates."""

    selected_items: list[RankedNewsItemOutput] = Field(default_factory=list)


class CaptionRewriteOutput(BaseModel):
    """Structured rewritten Instagram caption and hashtags."""

    instagram_caption: str
    hashtags: list[str] = Field(default_factory=list)


class NewsSourceSnapshot(BaseModel):
    """Provenance metadata persisted on a GenerationRecord and displayed in reviews/UI."""

    news_item_id: Optional[str] = None
    rank: Optional[int] = None
    category: NewsCategory = "tech"
    title: str
    source_name: str
    source_url: str
    published_at: str
    verified_facts: list[str] = Field(default_factory=list)
    why_relevant: str = ""
    official_image_url: Optional[str] = None
    article_excerpt: str = ""


class NewsItemSummary(BaseModel):
    """API representation of one news item in a digest."""

    news_item_id: str
    digest_id: str
    rank: int
    category: str
    title: str
    source_name: str
    source_domain: str
    source_url: str
    published_at: datetime
    verified_facts: list[str] = Field(default_factory=list)
    why_relevant: str = ""
    official_image_url: Optional[str] = None
    article_excerpt: str = ""
    status: str


class NewsDigestSummary(BaseModel):
    """API representation of a daily news digest."""

    digest_id: str
    digest_date: str
    trigger_source: str
    status: str
    telegram_message_id: Optional[int] = None
    created_at: datetime
    items: list[NewsItemSummary] = Field(default_factory=list)


class DigestListResponse(BaseModel):
    """List of recent daily news digests."""

    items: list[NewsDigestSummary]
    total: int


class TriggerNewsDigestResponse(BaseModel):
    """Response from manually triggering verified daily news collection."""

    digest_id: str
    digest_date: str
    items_count: int
    sent_to_telegram: bool
    items: list[NewsItemSummary] = Field(default_factory=list)


class PublishInstagramResponse(BaseModel):
    """Response after publishing or attempting to publish a generation to Instagram."""

    generation_id: str
    content_type: str
    ig_publish_status: str
    ig_container_id: Optional[str] = None
    ig_media_id: Optional[str] = None
    message: str
