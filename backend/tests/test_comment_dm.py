"""Comprehensive tests for per-post Instagram Comment-to-DM Automation."""

import hashlib
import hmac
import json
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, MagicMock

import httpx
import pytest
from httpx import ASGITransport

from app.config import get_settings
from app.database.models import CommentDmDeliveryRecord
from app.database.session import get_session_factory, reset_engine
from app.main import create_app
from app.schemas.auto_dm import AutoDmButton, UpdateAutoDmSettingsRequest
from app.schemas.comment_dm import NormalizedCommentEvent, UpsertCommentDmRuleRequest
from app.services.auto_dm_service import AutoDmService
from app.services.comment_dm_service import CommentDmService, match_comment_trigger
from app.services.instagram_messaging_service import AmbiguousSendTimeoutError
from app.utils.errors import AppError, ErrorCategory


def _sign_body(raw: bytes, secret: str) -> str:
    digest = hmac.new(secret.encode("utf-8"), raw, hashlib.sha256).hexdigest()
    return f"sha256={digest}"


def test_keyword_matching_rules():
    # Any comment
    assert match_comment_trigger(
        comment_text="Nice post!", trigger_mode="any_comment", match_type="contains", keywords=[]
    ) == (True, "any_comment")
    assert match_comment_trigger(
        comment_text="   ", trigger_mode="any_comment", match_type="contains", keywords=[]
    ) == (False, None)

    # Contains (word-boundary safe + punctuation/emoji + case-insensitive)
    assert match_comment_trigger(
        comment_text="Please send NOTES 🙏",
        trigger_mode="keywords",
        match_type="contains",
        keywords=["notes", "sql"],
    ) == (True, "notes")
    # Must NOT match substring inside another word
    assert match_comment_trigger(
        comment_text="This denotes a problem",
        trigger_mode="keywords",
        match_type="contains",
        keywords=["notes"],
    ) == (False, None)

    # Exact match with surrounding punctuation/emojis
    assert match_comment_trigger(
        comment_text="  NOTES!!  ",
        trigger_mode="keywords",
        match_type="exact",
        keywords=["notes"],
    ) == (True, "notes")
    assert match_comment_trigger(
        comment_text="Send me notes please",
        trigger_mode="keywords",
        match_type="exact",
        keywords=["notes"],
    ) == (False, None)


@pytest.mark.asyncio
async def test_per_post_isolation_dedup_and_welcome_dm_skip(initialized_db):
    settings = get_settings().model_copy(
        update={"instagram_ig_user_id": "ig_acc_cdm1", "dev_mock_mode": False}
    )
    messaging = MagicMock()
    messaging.get_user_display_name = AsyncMock(return_value="Rahul")
    messaging.send_private_reply = AsyncMock(return_value="mid_pr_1")
    messaging.reply_to_comment = AsyncMock(return_value="cr_pub_1")
    messaging.send_text_message = AsyncMock(return_value="mid_dm_1")

    cdm = CommentDmService(settings=settings, messaging=messaging)
    adm = AutoDmService(settings=settings, messaging=messaging)

    # Enable general Auto DM
    await adm.update_settings_for_account(
        UpdateAutoDmSettingsRequest(
            is_enabled=True,
            welcome_message="Welcome!",
            welcome_buttons=[],
            reminder_enabled=False,
            reminder_delay_minutes=60,
            reminder_message="Reminder!",
            reminder_buttons=[],
        ),
        account_id="ig_acc_cdm1",
    )

    # Enable Post A, disable Post B, leave Post C unconfigured
    await cdm.upsert_rule(
        "media_A",
        UpsertCommentDmRuleRequest(
            is_enabled=True,
            trigger_mode="keywords",
            match_type="contains",
            keywords=["NOTES"],
            dm_message="Hi <Username>! Here are your notes.",
            resources=[
                AutoDmButton(
                    title="Download PDF",
                    url="https://drive.google.com/file/d/abc/view",
                )
            ],
            public_reply_enabled=True,
            public_reply_messages=["Hey <Username>, check your DM!"],
        ),
    )
    await cdm.upsert_rule(
        "media_B",
        UpsertCommentDmRuleRequest(
            is_enabled=False,
            trigger_mode="any_comment",
            dm_message="Disabled post",
            resources=[],
        ),
    )

    now = datetime.now(timezone.utc)
    # Post B (disabled) & Post C (unconfigured) -> ignored
    assert (
        await cdm.ingest_comment_event(
            NormalizedCommentEvent(
                instagram_account_id="ig_acc_cdm1",
                media_id="media_B",
                comment_id="c_b1",
                commenter_igsid="u_1",
                commenter_username="rahul",
                comment_text="NOTES",
                comment_timestamp=now,
            )
        )
        == "ignored_unconfigured_or_disabled"
    )
    assert (
        await cdm.ingest_comment_event(
            NormalizedCommentEvent(
                instagram_account_id="ig_acc_cdm1",
                media_id="media_C",
                comment_id="c_c1",
                commenter_igsid="u_1",
                commenter_username="rahul",
                comment_text="NOTES",
                comment_timestamp=now,
            )
        )
        == "ignored_unconfigured_or_disabled"
    )

    # Nested reply & self comment on Post A -> ignored
    assert (
        await cdm.ingest_comment_event(
            NormalizedCommentEvent(
                instagram_account_id="ig_acc_cdm1",
                media_id="media_A",
                comment_id="c_rep1",
                commenter_igsid="u_1",
                commenter_username="rahul",
                comment_text="NOTES",
                parent_comment_id="c_root",
                comment_timestamp=now,
            )
        )
        == "ignored_reply"
    )
    assert (
        await cdm.ingest_comment_event(
            NormalizedCommentEvent(
                instagram_account_id="ig_acc_cdm1",
                media_id="media_A",
                comment_id="c_self",
                commenter_igsid="ig_acc_cdm1",
                comment_text="NOTES",
                comment_timestamp=now,
            )
        )
        == "ignored_self"
    )

    # Eligible comment on Post A -> queued, duplicate rejected
    assert (
        await cdm.ingest_comment_event(
            NormalizedCommentEvent(
                instagram_account_id="ig_acc_cdm1",
                media_id="media_A",
                comment_id="c_a1",
                commenter_igsid="u_rahul",
                commenter_username="rahul",
                comment_text="Send NOTES please!",
                comment_timestamp=now,
            )
        )
        == "queued"
    )
    assert (
        await cdm.ingest_comment_event(
            NormalizedCommentEvent(
                instagram_account_id="ig_acc_cdm1",
                media_id="media_A",
                comment_id="c_a1",
                commenter_igsid="u_rahul",
                commenter_username="rahul",
                comment_text="Send NOTES please!",
                comment_timestamp=now,
            )
        )
        == "deduplicated"
    )

    stats = await cdm.process_due_deliveries(now_utc=now)
    assert stats["sent"] == 1
    assert messaging.send_private_reply.await_count == 1
    assert messaging.send_private_reply.call_args.kwargs["comment_id"] == "c_a1"
    assert "Hi rahul!" in messaging.send_private_reply.call_args.kwargs["text"]
    assert messaging.reply_to_comment.await_count == 1
    assert messaging.reply_to_comment.call_args.kwargs["comment_id"] == "c_a1"
    assert messaging.reply_to_comment.call_args.kwargs["message"] == "Hey rahul, check your DM!"

    # When u_rahul later replies in DM ("Thanks!"), general Welcome DM MUST be skipped!
    dm_res = await adm.handle_inbound_message(
        instagram_account_id="ig_acc_cdm1",
        sender_igsid="u_rahul",
        message_id="mid_thanks_1",
        inbound_at=now + timedelta(minutes=2),
        message_text="Thanks!",
    )
    assert dm_res.welcome_sent is False
    assert messaging.send_text_message.await_count == 0


@pytest.mark.asyncio
async def test_timeout_uncertain_expired_and_non_follower_fallback(initialized_db):
    settings = get_settings().model_copy(
        update={"instagram_ig_user_id": "ig_acc_cdm2", "dev_mock_mode": False}
    )
    err_non_follower = AppError(
        "Non follower template error",
        user_message="Template blocked",
        category=ErrorCategory.NETWORK_ERROR,
        status_code=502,
        retryable=False,
    )
    setattr(err_non_follower, "meta_error_subcode", "1545133")

    messaging = MagicMock()
    messaging.send_private_reply = AsyncMock(
        side_effect=[
            AmbiguousSendTimeoutError("Timed out"),
            err_non_follower,
            "mid_fallback_ok",
        ]
    )
    cdm = CommentDmService(settings=settings, messaging=messaging)

    await cdm.upsert_rule(
        "media_X",
        UpsertCommentDmRuleRequest(
            is_enabled=True,
            trigger_mode="any_comment",
            dm_message="Here is your link!",
            resources=[
                AutoDmButton(title="PDF", url="https://drive.google.com/file/d/xyz/view")
            ],
        ),
    )

    now = datetime.now(timezone.utc)
    # 1. Timeout -> uncertain (NOT retried)
    await cdm.ingest_comment_event(
        NormalizedCommentEvent(
            instagram_account_id="ig_acc_cdm2",
            media_id="media_X",
            comment_id="c_timeout",
            commenter_igsid="u_t",
            comment_text="hi",
            comment_timestamp=now,
        )
    )
    # 2. Non-follower subcode 1545133 -> plain-text fallback succeeds
    await cdm.ingest_comment_event(
        NormalizedCommentEvent(
            instagram_account_id="ig_acc_cdm2",
            media_id="media_X",
            comment_id="c_nf",
            commenter_igsid="u_nf",
            comment_text="hi",
            comment_timestamp=now,
        )
    )
    # 3. >7 days old -> expired without calling Meta
    await cdm.ingest_comment_event(
        NormalizedCommentEvent(
            instagram_account_id="ig_acc_cdm2",
            media_id="media_X",
            comment_id="c_old",
            commenter_igsid="u_old",
            comment_text="hi",
            comment_timestamp=now - timedelta(days=8),
        )
    )

    stats = await cdm.process_due_deliveries(now_utc=now)
    assert stats["uncertain"] == 1
    assert stats["sent"] == 1
    assert stats["expired"] == 1

    # 30-day cleanup removes old deliveries, keeps rules
    factory = get_session_factory()
    async with factory() as session:
        from sqlalchemy import update

        await session.execute(
            update(CommentDmDeliveryRecord).values(
                received_at=now - timedelta(days=40)
            )
        )
        await session.commit()

    purged = await cdm.purge_old_deliveries(retention_days=30, now_utc=now)
    assert purged == 3
    assert await cdm.get_rule("media_X") is not None


@pytest.mark.asyncio
async def test_comment_webhook_routes_to_outbox(initialized_db, monkeypatch):
    monkeypatch.setenv("INSTAGRAM_WEBHOOK_VERIFY_TOKEN", "iota_verify_123")
    monkeypatch.setenv("INSTAGRAM_APP_SECRET", "super_secret_abc")
    monkeypatch.setenv("INSTAGRAM_IG_USER_ID", "ig_acc_cdm_web")
    monkeypatch.setenv("DEV_MOCK_MODE", "true")
    get_settings.cache_clear()
    reset_engine()

    cdm = CommentDmService(settings=get_settings())
    await cdm.upsert_rule(
        "media_web_1",
        UpsertCommentDmRuleRequest(
            is_enabled=True,
            trigger_mode="keywords",
            keywords=["NOTES"],
            dm_message="Hi <Username>!",
            resources=[],
        ),
    )

    app = create_app()
    async with httpx.AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        body = json.dumps(
            {
                "object": "instagram",
                "entry": [
                    {
                        "id": "ig_acc_cdm_web",
                        "time": 1766000000,
                        "changes": [
                            {
                                "field": "comments",
                                "value": {
                                    "id": "c_web_1",
                                    "text": "Send NOTES",
                                    "from": {"id": "u_web_1", "username": "neha"},
                                    "media": {"id": "media_web_1"},
                                },
                            }
                        ],
                    }
                ],
            }
        ).encode("utf-8")

        resp = await client.post(
            "/api/webhooks/instagram",
            content=body,
            headers={"X-Hub-Signature-256": _sign_body(body, "super_secret_abc")},
        )
        assert resp.status_code == 200
        assert resp.json()["processed"] == 1

    act = await cdm.get_activity(limit=10, offset=0)
    assert act.total_items == 1
    assert act.items[0].comment_id == "c_web_1"
    assert act.items[0].matched_keyword == "NOTES"
