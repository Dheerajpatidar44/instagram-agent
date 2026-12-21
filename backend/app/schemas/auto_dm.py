"""Pydantic schemas and initial seed defaults for Instagram Auto DM & Reminder automation."""

from datetime import datetime
from typing import Optional

from pydantic import BaseModel, Field, field_validator, model_validator

MAX_REMINDER_DELAY_MINUTES = 1380  # 23 hours max UI delay (1h safety buffer before Meta 24h limit)
MESSAGING_WINDOW_CUTOFF_MINUTES = 1435  # 23h 55m hard cutoff before Meta 24h window expires
MAX_BUTTONS_PER_MESSAGE = 3
BUTTON_TEMPLATE_MAX_CHARS = 640

DEFAULT_WELCOME_MESSAGE = (
    "👋 Hi <Name> ! Welcome to IOTA Academy\n\n"
    "📞 Share your contact number to get complete course details and guidance from our counsellor.\n"
    "🎯 Book a Free Demo to experience our practical training.\n\n"
    "💬 You can also connect with our team directly on WhatsApp at +91 8962545150\n\n"
    "We look forward to helping you build your career! 😊"
)

DEFAULT_REMINDER_MESSAGE = (
    "👋 Hi <Name> !\n"
    "Are you still interested in exploring career opportunities with IOTA Academy?\n\n"
    "We'd be happy to help you choose the right course and guide you through the next steps.\n\n"
    "📞 Share your contact number and our counsellor will get in touch with you.\n\n"
    "🎯 Book your Free Demo to experience our practical learning approach.\n\n"
    "💬 Or WhatsApp us directly at +918962545150\n\n"
    "Let's take the first step towards your career! 😊"
)

DEFAULT_WELCOME_BUTTONS = [
    {"title": "Chat with us", "url": "https://wa.me/918962545150"},
    {"title": "Book Demo", "url": "https://www.iotaacademy.in/enquire-now"},
    {"title": "View Courses", "url": "https://www.iotaacademy.in/our-courses"},
]

DEFAULT_REMINDER_BUTTONS = [
    {"title": "Chat with us", "url": "https://wa.me/918962545150"},
]


class AutoDmButton(BaseModel):
    """Editable web_url button attached below an Instagram DM."""

    title: str = Field(..., min_length=1, max_length=20)
    url: str = Field(..., min_length=8, max_length=500)

    @field_validator("title")
    @classmethod
    def _clean_title(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Button title cannot be blank.")
        return cleaned

    @field_validator("url")
    @classmethod
    def _clean_url(cls, value: str) -> str:
        cleaned = value.strip()
        if not (cleaned.startswith("https://") or cleaned.startswith("http://")):
            raise ValueError("Button URL must start with https:// or http://")
        return cleaned


class AutoDmSettingsResponse(BaseModel):
    instagram_account_id: str
    is_enabled: bool
    welcome_message: str
    welcome_buttons: list[AutoDmButton] = Field(default_factory=list)
    reminder_enabled: bool
    reminder_delay_minutes: int
    reminder_message: str
    reminder_buttons: list[AutoDmButton] = Field(default_factory=list)
    instagram_configured: bool
    webhook_configured: bool
    updated_at: datetime


class UpdateAutoDmSettingsRequest(BaseModel):
    is_enabled: bool
    welcome_message: str = Field(..., min_length=1, max_length=1000)
    welcome_buttons: list[AutoDmButton] = Field(default_factory=list, max_length=MAX_BUTTONS_PER_MESSAGE)
    reminder_enabled: bool
    reminder_delay_minutes: int = Field(..., ge=5, le=MAX_REMINDER_DELAY_MINUTES)
    reminder_message: str = Field(..., min_length=1, max_length=1000)
    reminder_buttons: list[AutoDmButton] = Field(default_factory=list, max_length=MAX_BUTTONS_PER_MESSAGE)

    @field_validator("welcome_message", "reminder_message")
    @classmethod
    def _strip_and_require_text(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Message text cannot be blank.")
        return cleaned

    @model_validator(mode="after")
    def _validate_button_template_lengths(self) -> "UpdateAutoDmSettingsRequest":
        if self.welcome_buttons and len(self.welcome_message) > BUTTON_TEMPLATE_MAX_CHARS:
            raise ValueError(
                f"Welcome message with buttons must be {BUTTON_TEMPLATE_MAX_CHARS} characters or fewer (Meta Button Template limit)."
            )
        if self.reminder_buttons and len(self.reminder_message) > BUTTON_TEMPLATE_MAX_CHARS:
            raise ValueError(
                f"Reminder message with buttons must be {BUTTON_TEMPLATE_MAX_CHARS} characters or fewer (Meta Button Template limit)."
            )
        return self


class AutoDmActivityItem(BaseModel):
    id: str
    instagram_scoped_user_id: str
    sender_name: Optional[str] = None
    event_type: str
    message_type: Optional[str] = None
    message_id: Optional[str] = None
    status: str
    error_message: Optional[str] = None
    sent_at: Optional[datetime] = None
    created_at: datetime


class AutoDmSummaryCounts(BaseModel):
    total_users: int = 0
    welcomes_sent: int = 0
    reminders_pending: int = 0
    reminders_sent: int = 0


class AutoDmActivityResponse(BaseModel):
    summary: AutoDmSummaryCounts
    total_items: int = 0
    items: list[AutoDmActivityItem]


class DmRoutingResult(BaseModel):
    processed: bool = True
    deduplicated: bool = False
    welcome_sent: bool = False
    reminder_scheduled: bool = False
    reminder_cancelled: bool = False
    allow_downstream_flow: bool = True
