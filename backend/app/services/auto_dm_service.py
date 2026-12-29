"""Core business logic for Instagram Auto DM & one-time Reminder automation."""

import json
import re
from datetime import datetime, timedelta, timezone

from app.config import Settings, get_settings
from app.database.models import AutoDmSettingsRecord
from app.database.repository import GenerationRepository
from app.database.session import get_session_factory
from app.schemas.auto_dm import (
    DEFAULT_REMINDER_BUTTONS,
    DEFAULT_REMINDER_MESSAGE,
    DEFAULT_WELCOME_BUTTONS,
    DEFAULT_WELCOME_MESSAGE,
    MESSAGING_WINDOW_CUTOFF_MINUTES,
    AutoDmActivityItem,
    AutoDmActivityResponse,
    AutoDmButton,
    AutoDmSettingsResponse,
    AutoDmSummaryCounts,
    DmRoutingResult,
    UpdateAutoDmSettingsRequest,
)
from app.services.instagram_messaging_service import InstagramMessagingService
from app.utils.errors import AppError
from app.utils.logging import get_logger

logger = get_logger(__name__)

_NAME_PLACEHOLDER_RE = re.compile(r"<\s*name\s*>|\{\{\s*name\s*\}\}", re.IGNORECASE)


def _ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _parse_buttons_json(raw: str | None) -> list[AutoDmButton]:
    if not raw:
        return []
    try:
        items = json.loads(raw)
        if not isinstance(items, list):
            return []
        return [AutoDmButton.model_validate(item) for item in items[:3]]
    except Exception:
        return []


def _render_personalized_text(template: str, sender_name: str) -> str:
    clean_name = (sender_name or "").strip() or "there"
    return _NAME_PLACEHOLDER_RE.sub(clean_name, template)


class AutoDmService:
    """Orchestrates one-time welcome DMs, reminder scheduling, and reply cancellation."""

    def __init__(
        self,
        settings: Settings | None = None,
        *,
        messaging: InstagramMessagingService | None = None,
    ) -> None:
        self.settings = settings or get_settings()
        self.messaging = messaging or InstagramMessagingService(self.settings)

    def _resolve_account_id(self, account_id: str | None = None) -> str:
        resolved = (account_id or self.settings.instagram_ig_user_id or "default_ig").strip()
        return resolved or "default_ig"

    def _to_settings_response(self, rec: AutoDmSettingsRecord) -> AutoDmSettingsResponse:
        return AutoDmSettingsResponse(
            instagram_account_id=rec.instagram_account_id,
            is_enabled=rec.is_enabled,
            welcome_message=rec.welcome_message,
            welcome_buttons=_parse_buttons_json(rec.welcome_buttons_json),
            reminder_enabled=rec.reminder_enabled,
            reminder_delay_minutes=rec.reminder_delay_minutes,
            reminder_message=rec.reminder_message,
            reminder_buttons=_parse_buttons_json(rec.reminder_buttons_json),
            instagram_configured=self.settings.has_instagram_config,
            webhook_configured=bool(
                (self.settings.instagram_webhook_verify_token or "").strip()
                and (self.settings.instagram_app_secret or "").strip()
            ),
            updated_at=rec.updated_at,
        )

    async def get_settings_for_account(
        self, account_id: str | None = None
    ) -> AutoDmSettingsResponse:
        ig_account_id = self._resolve_account_id(account_id)
        factory = get_session_factory()
        async with factory() as session:
            repo = GenerationRepository(session)
            rec = await repo.get_or_create_auto_dm_settings(
                instagram_account_id=ig_account_id,
                default_welcome_message=DEFAULT_WELCOME_MESSAGE,
                default_reminder_message=DEFAULT_REMINDER_MESSAGE,
                default_welcome_buttons_json=json.dumps(DEFAULT_WELCOME_BUTTONS),
                default_reminder_buttons_json=json.dumps(DEFAULT_REMINDER_BUTTONS),
            )
            return self._to_settings_response(rec)

    async def update_settings_for_account(
        self,
        payload: UpdateAutoDmSettingsRequest,
        *,
        account_id: str | None = None,
    ) -> AutoDmSettingsResponse:
        ig_account_id = self._resolve_account_id(account_id)
        factory = get_session_factory()
        async with factory() as session:
            repo = GenerationRepository(session)
            rec = await repo.update_auto_dm_settings(
                instagram_account_id=ig_account_id,
                is_enabled=payload.is_enabled,
                welcome_message=payload.welcome_message,
                welcome_buttons_json=json.dumps(
                    [b.model_dump() for b in payload.welcome_buttons]
                ),
                reminder_enabled=payload.reminder_enabled,
                reminder_delay_minutes=payload.reminder_delay_minutes,
                reminder_message=payload.reminder_message,
                reminder_buttons_json=json.dumps(
                    [b.model_dump() for b in payload.reminder_buttons]
                ),
            )
            return self._to_settings_response(rec)

    async def get_activity(
        self,
        *,
        account_id: str | None = None,
        limit: int = 20,
        offset: int = 0,
        status_filter: str | None = None,
    ) -> AutoDmActivityResponse:
        ig_account_id = self._resolve_account_id(account_id)
        factory = get_session_factory()
        async with factory() as session:
            repo = GenerationRepository(session)
            counts = await repo.get_auto_dm_summary_counts(
                instagram_account_id=ig_account_id
            )
            logs, total_items = await repo.list_auto_dm_activity_logs(
                instagram_account_id=ig_account_id,
                limit=limit,
                offset=offset,
                status_filter=status_filter,
            )
            return AutoDmActivityResponse(
                summary=AutoDmSummaryCounts(**counts),
                total_items=total_items,
                items=[
                    AutoDmActivityItem(
                        id=row.id,
                        instagram_scoped_user_id=row.instagram_scoped_user_id,
                        sender_name=row.sender_name,
                        event_type=row.event_type,
                        message_type=row.message_type,
                        message_id=row.message_id,
                        status=row.status,
                        error_message=row.error_message,
                        sent_at=row.sent_at,
                        created_at=row.created_at,
                    )
                    for row in logs
                ],
            )

    async def purge_old_logs(
        self, *, retention_days: int = 30, now_utc: datetime | None = None
    ) -> tuple[int, int]:
        factory = get_session_factory()
        async with factory() as session:
            repo = GenerationRepository(session)
            return await repo.purge_old_auto_dm_logs(
                retention_days=retention_days, now_utc=now_utc
            )

    async def handle_inbound_message(
        self,
        *,
        instagram_account_id: str,
        sender_igsid: str,
        message_id: str,
        inbound_at: datetime | None = None,
        message_text: str = "",
    ) -> DmRoutingResult:
        """Process one inbound Instagram DM atomically with deduplication and reply cancellation."""
        event_ts = _ensure_utc(inbound_at or datetime.now(timezone.utc))
        account_id = self._resolve_account_id(instagram_account_id)
        factory = get_session_factory()

        should_send_welcome = False
        welcome_text = DEFAULT_WELCOME_MESSAGE
        welcome_buttons: list[AutoDmButton] = []
        reminder_enabled = True
        reminder_delay_minutes = 1380
        user_state_id = ""
        cached_sender_name: str | None = None
        result = DmRoutingResult()

        # Phase A: Deduplicate + lock user state + claim welcome slot if first-time user
        async with factory() as session:
            repo = GenerationRepository(session)
            is_new_event = await repo.record_webhook_event_if_new(
                instagram_account_id=account_id,
                message_id=message_id,
                instagram_scoped_user_id=sender_igsid,
            )
            if not is_new_event:
                return DmRoutingResult(
                    processed=False,
                    deduplicated=True,
                    allow_downstream_flow=False,
                )

            cfg = await repo.get_or_create_auto_dm_settings(
                instagram_account_id=account_id,
                default_welcome_message=DEFAULT_WELCOME_MESSAGE,
                default_reminder_message=DEFAULT_REMINDER_MESSAGE,
                default_welcome_buttons_json=json.dumps(DEFAULT_WELCOME_BUTTONS),
                default_reminder_buttons_json=json.dumps(DEFAULT_REMINDER_BUTTONS),
            )
            state = await repo.get_or_create_user_state_locked(
                instagram_account_id=account_id,
                instagram_scoped_user_id=sender_igsid,
                inbound_at=event_ts,
            )
            user_state_id = state.id
            cached_sender_name = state.sender_name

            if _ensure_utc(state.last_inbound_message_at) < event_ts:
                state.last_inbound_message_at = event_ts

            is_first_time = (
                state.welcome_message_sent_at is None
                and state.welcome_message_status in ("pending", "failed")
            )

            if is_first_time:
                already_comment_dm = await repo.has_sent_comment_dm_for_user(
                    instagram_account_id=account_id, commenter_igsid=sender_igsid
                )
                if already_comment_dm:
                    state.welcome_message_status = "skipped_comment_dm"
                    state.reminder_status = "none"
                    await repo.create_auto_dm_activity_log(
                        user_state_id=state.id,
                        instagram_account_id=account_id,
                        instagram_scoped_user_id=sender_igsid,
                        sender_name=cached_sender_name,
                        event_type="inbound_dm",
                        message_type="inbound",
                        message_id=message_id,
                        status="skipped",
                        error_message="Skipped general Welcome DM (user already received Comment-to-DM resource).",
                    )
                    await session.commit()
                    return DmRoutingResult(allow_downstream_flow=True)

                if not cfg.is_enabled:
                    state.welcome_message_status = "disabled_skipped"
                    state.reminder_status = "none"
                    await repo.create_auto_dm_activity_log(
                        user_state_id=state.id,
                        instagram_account_id=account_id,
                        instagram_scoped_user_id=sender_igsid,
                        event_type="inbound_dm",
                        message_type="inbound",
                        message_id=message_id,
                        status="skipped",
                        error_message="Auto DM is currently disabled.",
                    )
                    await session.commit()
                    return DmRoutingResult(allow_downstream_flow=True)

                state.welcome_message_status = "sending"
                should_send_welcome = True
                welcome_text = cfg.welcome_message
                welcome_buttons = _parse_buttons_json(cfg.welcome_buttons_json)
                reminder_enabled = cfg.reminder_enabled
                reminder_delay_minutes = cfg.reminder_delay_minutes
                await repo.create_auto_dm_activity_log(
                    user_state_id=state.id,
                    instagram_account_id=account_id,
                    instagram_scoped_user_id=sender_igsid,
                    sender_name=cached_sender_name,
                    event_type="inbound_dm",
                    message_type="inbound",
                    message_id=message_id,
                    status="received",
                )
                await session.commit()
            else:
                cancelled = False
                if state.reminder_status == "scheduled":
                    state.reminder_status = "cancelled"
                    state.onboarding_completed_at = datetime.now(timezone.utc)
                    cancelled = True
                    await repo.create_auto_dm_activity_log(
                        user_state_id=state.id,
                        instagram_account_id=account_id,
                        instagram_scoped_user_id=sender_igsid,
                        sender_name=cached_sender_name,
                        event_type="reminder_cancelled",
                        message_type="reminder",
                        status="cancelled",
                        error_message="User replied before reminder became due.",
                    )
                else:
                    await repo.create_auto_dm_activity_log(
                        user_state_id=state.id,
                        instagram_account_id=account_id,
                        instagram_scoped_user_id=sender_igsid,
                        sender_name=cached_sender_name,
                        event_type="inbound_dm",
                        message_type="inbound",
                        message_id=message_id,
                        status="received",
                    )
                await session.commit()
                return DmRoutingResult(
                    reminder_cancelled=cancelled,
                    allow_downstream_flow=True,
                )

        if not should_send_welcome:
            return result

        # Phase B: Resolve sender name & send welcome DM outside DB lock
        sender_name = cached_sender_name or await self.messaging.get_user_display_name(
            sender_igsid
        )
        persisted_name = (
            sender_name if sender_name and sender_name != "there" else cached_sender_name
        )
        final_welcome_text = _render_personalized_text(welcome_text, sender_name)

        sent_mid: str | None = None
        send_error: str | None = None
        try:
            sent_mid = await self.messaging.send_text_message(
                ig_user_id=account_id,
                recipient_igsid=sender_igsid,
                text=final_welcome_text,
                buttons=welcome_buttons,
            )
        except Exception as exc:
            send_error = exc.user_message if isinstance(exc, AppError) else str(exc)
            logger.warning("Welcome DM send failed for %s: %s", sender_igsid, send_error)

        now_utc = datetime.now(timezone.utc)
        async with factory() as session:
            repo = GenerationRepository(session)
            state = await repo.get_or_create_user_state_locked(
                instagram_account_id=account_id,
                instagram_scoped_user_id=sender_igsid,
                inbound_at=event_ts,
            )
            if persisted_name:
                state.sender_name = persisted_name
            if send_error is None:
                state.welcome_message_status = "sent"
                state.welcome_message_sent_at = now_utc
                await repo.create_auto_dm_activity_log(
                    user_state_id=user_state_id or state.id,
                    instagram_account_id=account_id,
                    instagram_scoped_user_id=sender_igsid,
                    sender_name=persisted_name,
                    event_type="welcome_sent",
                    message_type="welcome",
                    message_id=sent_mid,
                    status="sent",
                    sent_at=now_utc,
                )
                if reminder_enabled:
                    if _ensure_utc(state.last_inbound_message_at) <= event_ts:
                        state.reminder_status = "scheduled"
                        state.reminder_scheduled_at = event_ts + timedelta(
                            minutes=reminder_delay_minutes
                        )
                        await repo.create_auto_dm_activity_log(
                            user_state_id=state.id,
                            instagram_account_id=account_id,
                            instagram_scoped_user_id=sender_igsid,
                            event_type="reminder_scheduled",
                            message_type="reminder",
                            status="scheduled",
                        )
                        result.reminder_scheduled = True
                    else:
                        state.reminder_status = "cancelled"
                        state.onboarding_completed_at = now_utc
                        result.reminder_cancelled = True
                else:
                    state.reminder_status = "disabled"
                result.welcome_sent = True
                result.allow_downstream_flow = False
            else:
                state.welcome_message_status = "failed"
                state.reminder_status = "none"
                await repo.create_auto_dm_activity_log(
                    user_state_id=user_state_id or state.id,
                    instagram_account_id=account_id,
                    instagram_scoped_user_id=sender_igsid,
                    event_type="welcome_failed",
                    message_type="welcome",
                    status="failed",
                    error_message=send_error,
                )
                result.allow_downstream_flow = True

            await session.commit()
        if result.reminder_scheduled or result.reminder_cancelled:
            try:
                from app.workers.dm_reminder_worker import get_dm_reminder_worker

                get_dm_reminder_worker(self.settings).wake()
            except Exception as exc:
                logger.warning("Failed to wake DM reminder worker: %s", exc)
        return result

    async def process_due_reminders(
        self, *, now_utc: datetime | None = None
    ) -> dict[str, int]:
        """Claim and send eligible reminders while strictly enforcing Meta's 24h window."""
        current_utc = _ensure_utc(now_utc or datetime.now(timezone.utc))
        factory = get_session_factory()
        stats = {"sent": 0, "cancelled": 0, "expired": 0, "skipped": 0, "failed": 0}

        async with factory() as session:
            repo = GenerationRepository(session)
            claimed_rows = await repo.claim_due_auto_dm_reminders(now_utc=current_utc)

        for row in claimed_rows:
            account_id = row.instagram_account_id
            igsid = row.instagram_scoped_user_id
            skip_status: str | None = None
            skip_event: str | None = None
            skip_reason: str | None = None
            reminder_text = DEFAULT_REMINDER_MESSAGE
            reminder_buttons: list[AutoDmButton] = []

            async with factory() as session:
                repo = GenerationRepository(session)
                cfg = await repo.get_or_create_auto_dm_settings(
                    instagram_account_id=account_id,
                    default_welcome_message=DEFAULT_WELCOME_MESSAGE,
                    default_reminder_message=DEFAULT_REMINDER_MESSAGE,
                    default_welcome_buttons_json=json.dumps(DEFAULT_WELCOME_BUTTONS),
                    default_reminder_buttons_json=json.dumps(DEFAULT_REMINDER_BUTTONS),
                )
                fresh = await repo.get_or_create_user_state_locked(
                    instagram_account_id=account_id,
                    instagram_scoped_user_id=igsid,
                    inbound_at=_ensure_utc(row.last_inbound_message_at),
                )

                welcome_at = (
                    _ensure_utc(fresh.welcome_message_sent_at)
                    if fresh.welcome_message_sent_at
                    else _ensure_utc(fresh.created_at)
                )
                last_inbound = _ensure_utc(fresh.last_inbound_message_at)
                elapsed = current_utc - last_inbound

                if not cfg.is_enabled or not cfg.reminder_enabled:
                    skip_status = "skipped"
                    skip_event = "reminder_skipped"
                    skip_reason = "Auto DM or Reminder setting was disabled before due time."
                elif last_inbound > welcome_at:
                    skip_status = "cancelled"
                    skip_event = "reminder_cancelled"
                    skip_reason = "User replied after welcome message."
                elif elapsed > timedelta(minutes=MESSAGING_WINDOW_CUTOFF_MINUTES):
                    skip_status = "expired"
                    skip_event = "reminder_expired"
                    skip_reason = (
                        "Outside Meta 24-hour standard messaging window "
                        "(safety cutoff 23h 55m exceeded)."
                    )
                else:
                    reminder_text = cfg.reminder_message
                    reminder_buttons = _parse_buttons_json(cfg.reminder_buttons_json)

                if skip_status:
                    fresh.reminder_status = skip_status
                    if skip_status == "cancelled":
                        fresh.onboarding_completed_at = current_utc
                    await repo.create_auto_dm_activity_log(
                        user_state_id=fresh.id,
                        instagram_account_id=account_id,
                        instagram_scoped_user_id=igsid,
                        event_type=skip_event or "reminder_skipped",
                        message_type="reminder",
                        status=skip_status,
                        error_message=skip_reason,
                    )
                    await session.commit()
                    stats[skip_status] = stats.get(skip_status, 0) + 1
                    continue

            sender_name = row.sender_name or "there"
            if sender_name == "there" and _NAME_PLACEHOLDER_RE.search(reminder_text):
                sender_name = await self.messaging.get_user_display_name(igsid)
            final_reminder_text = _render_personalized_text(reminder_text, sender_name)

            sent_mid: str | None = None
            send_error: str | None = None
            try:
                sent_mid = await self.messaging.send_text_message(
                    ig_user_id=account_id,
                    recipient_igsid=igsid,
                    text=final_reminder_text,
                    buttons=reminder_buttons,
                )
            except Exception as exc:
                send_error = exc.user_message if isinstance(exc, AppError) else str(exc)
                logger.warning("Reminder DM send failed for %s: %s", igsid, send_error)

            done_utc = datetime.now(timezone.utc)
            async with factory() as session:
                repo = GenerationRepository(session)
                fresh = await repo.get_or_create_user_state_locked(
                    instagram_account_id=account_id,
                    instagram_scoped_user_id=igsid,
                    inbound_at=_ensure_utc(row.last_inbound_message_at),
                )
                if send_error is None:
                    fresh.reminder_status = "sent"
                    fresh.reminder_sent_at = done_utc
                    fresh.onboarding_completed_at = done_utc
                    await repo.create_auto_dm_activity_log(
                        user_state_id=fresh.id,
                        instagram_account_id=account_id,
                        instagram_scoped_user_id=igsid,
                        sender_name=fresh.sender_name,
                        event_type="reminder_sent",
                        message_type="reminder",
                        message_id=sent_mid,
                        status="sent",
                        sent_at=done_utc,
                    )
                    stats["sent"] += 1
                else:
                    is_window_err = "window" in send_error.lower() or "code=10" in send_error.lower()
                    fresh.reminder_status = "expired" if is_window_err else "failed"
                    await repo.create_auto_dm_activity_log(
                        user_state_id=fresh.id,
                        instagram_account_id=account_id,
                        instagram_scoped_user_id=igsid,
                        event_type="reminder_expired" if is_window_err else "reminder_failed",
                        message_type="reminder",
                        status=fresh.reminder_status,
                        error_message=send_error,
                    )
                    stats["expired" if is_window_err else "failed"] += 1
                await session.commit()

        return stats
