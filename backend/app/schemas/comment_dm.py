"""Pydantic schemas for per-post Instagram Comment-to-DM automation."""

from datetime import datetime
from typing import Literal, Optional

from pydantic import BaseModel, Field, field_validator, model_validator

from app.schemas.auto_dm import BUTTON_TEMPLATE_MAX_CHARS, MAX_BUTTONS_PER_MESSAGE, AutoDmButton

CommentTriggerMode = Literal["any_comment", "keywords"]
CommentMatchType = Literal["contains", "exact"]

DEFAULT_COMMENT_DM_MESSAGE = (
    "Hi <Username>! Thanks for commenting on our post 🙌\n\n"
    "Here is the resource you requested. Click below to access it:"
)


class CommentDmRuleConfig(BaseModel):
    id: Optional[str] = None
    instagram_account_id: str
    media_id: str
    media_caption_preview: Optional[str] = None
    media_thumbnail_url: Optional[str] = None
    media_permalink: Optional[str] = None
    media_published_at: Optional[datetime] = None
    is_enabled: bool = False
    trigger_mode: CommentTriggerMode = "keywords"
    match_type: CommentMatchType = "contains"
    keywords: list[str] = Field(default_factory=list)
    include_replies: bool = False
    dm_message: str = DEFAULT_COMMENT_DM_MESSAGE
    resources: list[AutoDmButton] = Field(default_factory=list)
    public_reply_enabled: bool = False
    public_reply_messages: list[str] = Field(default_factory=list)
    dms_sent_count: int = 0
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None


class UpsertCommentDmRuleRequest(BaseModel):
    is_enabled: bool = True
    trigger_mode: CommentTriggerMode = "keywords"
    match_type: CommentMatchType = "contains"
    keywords: list[str] = Field(default_factory=list, max_length=25)
    include_replies: bool = False
    dm_message: str = Field(..., min_length=1, max_length=1000)
    resources: list[AutoDmButton] = Field(
        default_factory=list, max_length=MAX_BUTTONS_PER_MESSAGE
    )
    public_reply_enabled: bool = False
    public_reply_messages: list[str] = Field(default_factory=list, max_length=5)
    media_caption_preview: Optional[str] = Field(default=None, max_length=300)
    media_thumbnail_url: Optional[str] = None
    media_permalink: Optional[str] = None
    media_published_at: Optional[datetime] = None

    @field_validator("dm_message")
    @classmethod
    def _clean_msg(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("DM message cannot be blank.")
        return cleaned

    @field_validator("keywords")
    @classmethod
    def _clean_keywords(cls, value: list[str]) -> list[str]:
        seen: set[str] = set()
        out: list[str] = []
        for raw in value:
            kw = raw.strip()
            low = kw.lower()
            if kw and low not in seen:
                seen.add(low)
                out.append(kw[:80])
        return out

    @field_validator("public_reply_messages")
    @classmethod
    def _clean_public_replies(cls, value: list[str]) -> list[str]:
        out: list[str] = []
        for raw in value:
            cleaned = raw.strip()
            if cleaned:
                out.append(cleaned[:300])
        return out

    @model_validator(mode="after")
    def _validate_rule(self) -> "UpsertCommentDmRuleRequest":
        if self.trigger_mode == "keywords" and not self.keywords:
            raise ValueError(
                "Add at least one keyword when trigger mode is 'Specific Keywords'."
            )
        if self.public_reply_enabled and not self.public_reply_messages:
            raise ValueError(
                "Add at least one public comment reply message when public reply is enabled."
            )
        if self.resources and len(self.dm_message) > BUTTON_TEMPLATE_MAX_CHARS:
            raise ValueError(
                f"DM message with resource buttons must be {BUTTON_TEMPLATE_MAX_CHARS} characters or fewer."
            )
        return self


class ToggleCommentDmRuleRequest(BaseModel):
    is_enabled: bool


class InstagramPostItem(BaseModel):
    media_id: str
    caption: str = ""
    media_type: str = "IMAGE"
    media_product_type: Optional[str] = None
    thumbnail_url: Optional[str] = None
    permalink: Optional[str] = None
    published_at: Optional[datetime] = None
    comments_count: Optional[int] = None
    likes_count: Optional[int] = None
    rule: Optional[CommentDmRuleConfig] = None


class InstagramPostsPageResponse(BaseModel):
    items: list[InstagramPostItem]
    rules: list[CommentDmRuleConfig] = Field(default_factory=list)
    next_cursor: Optional[str] = None


class CommentDmDeliveryItem(BaseModel):
    id: str
    media_id: str
    media_caption_preview: Optional[str] = None
    comment_id: str
    commenter_igsid: str
    commenter_username: Optional[str] = None
    comment_text: Optional[str] = None
    matched_keyword: Optional[str] = None
    resources_sent: list[AutoDmButton] = Field(default_factory=list)
    status: str
    meta_message_id: Optional[str] = None
    public_reply_status: str = "none"
    public_reply_id: Optional[str] = None
    public_reply_error: Optional[str] = None
    error_code: Optional[str] = None
    error_message: Optional[str] = None
    received_at: datetime
    sent_at: Optional[datetime] = None


class CommentDmSummaryCounts(BaseModel):
    active_rules: int = 0
    total_deliveries: int = 0
    dms_sent: int = 0
    failed_or_uncertain: int = 0


class CommentDmActivityResponse(BaseModel):
    summary: CommentDmSummaryCounts
    total_items: int = 0
    items: list[CommentDmDeliveryItem]


class NormalizedCommentEvent(BaseModel):
    instagram_account_id: str
    media_id: str
    comment_id: str
    commenter_igsid: str
    commenter_username: Optional[str] = None
    comment_text: str = ""
    parent_comment_id: Optional[str] = None
    comment_timestamp: datetime
