"""Comprehensive tests for Instagram Auto DM & Reminder Automation."""

import hashlib
import hmac
import json
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, MagicMock

import httpx
import pytest
from httpx import ASGITransport

from app.config import get_settings
from app.database.repository import GenerationRepository
from app.database.session import get_session_factory, reset_engine
from app.main import create_app
from app.schemas.auto_dm import AutoDmButton, UpdateAutoDmSettingsRequest
from app.services.auto_dm_service import AutoDmService
from app.utils.errors import AppError, ErrorCategory


def _sign_body(raw: bytes, secret: str) -> str:
    digest = hmac.new(secret.encode("utf-8"), raw, hashlib.sha256).hexdigest()
    return f"sha256={digest}"


@pytest.mark.asyncio
async def test_first_time_welcome_and_repeat_messages_never_repeat(initialized_db):
    settings = get_settings().model_copy(
        update={"instagram_ig_user_id": "ig_acc_1", "dev_mock_mode": False}
    )
    messaging = MagicMock()
    messaging.get_user_display_name = AsyncMock(return_value="Dheeraj")
    messaging.send_text_message = AsyncMock(return_value="mid_out_1")
    service = AutoDmService(settings=settings, messaging=messaging)

    await service.update_settings_for_account(
        UpdateAutoDmSettingsRequest(
            is_enabled=True,
            welcome_message="Hi <Name> ! Welcome to IOTA Academy!",
            welcome_buttons=[
                AutoDmButton(title="Chat with us", url="https://wa.me/918962545150"),
                AutoDmButton(title="Book Demo", url="https://www.iotaacademy.in/enquire-now"),
                AutoDmButton(title="View Courses", url="https://www.iotaacademy.in/our-courses"),
            ],
            reminder_enabled=True,
            reminder_delay_minutes=1380,
            reminder_message="Hi <Name> ! Just checking in!",
            reminder_buttons=[
                AutoDmButton(title="Chat with us", url="https://wa.me/918962545150"),
            ],
        ),
        account_id="ig_acc_1",
    )

    t0 = datetime.now(timezone.utc) - timedelta(hours=1)
    res1 = await service.handle_inbound_message(
        instagram_account_id="ig_acc_1",
        sender_igsid="user_101",
        message_id="mid_in_1",
        inbound_at=t0,
        message_text="Hi",
    )
    assert res1.welcome_sent is True
    assert res1.reminder_scheduled is True
    assert res1.allow_downstream_flow is False
    assert messaging.send_text_message.await_count == 1
    sent_kwargs = messaging.send_text_message.call_args.kwargs
    assert sent_kwargs["text"] == "Hi Dheeraj ! Welcome to IOTA Academy!"
    assert len(sent_kwargs["buttons"]) == 3

    # Duplicate webhook delivery with same mid -> ignored
    res_dup = await service.handle_inbound_message(
        instagram_account_id="ig_acc_1",
        sender_igsid="user_101",
        message_id="mid_in_1",
        inbound_at=t0,
        message_text="Hi",
    )
    assert res_dup.deduplicated is True
    assert messaging.send_text_message.await_count == 1

    # 5 more messages from same user -> never resend welcome, cancels scheduled reminder
    for idx in range(2, 7):
        res_n = await service.handle_inbound_message(
            instagram_account_id="ig_acc_1",
            sender_igsid="user_101",
            message_id=f"mid_in_{idx}",
            inbound_at=t0 + timedelta(minutes=idx),
            message_text=f"msg {idx}",
        )
        assert res_n.welcome_sent is False
        assert res_n.allow_downstream_flow is True
        if idx == 2:
            assert res_n.reminder_cancelled is True

    assert messaging.send_text_message.await_count == 1

    # Due worker run should NOT send reminder because user replied
    stats = await service.process_due_reminders(now_utc=t0 + timedelta(hours=23, minutes=10))
    assert stats["sent"] == 0
    assert messaging.send_text_message.await_count == 1


@pytest.mark.asyncio
async def test_reminder_sent_when_eligible_and_expired_after_24h_cutoff(initialized_db):
    settings = get_settings().model_copy(
        update={"instagram_ig_user_id": "ig_acc_2", "dev_mock_mode": False}
    )
    messaging = MagicMock()
    messaging.get_user_display_name = AsyncMock(return_value="Tester")
    messaging.send_text_message = AsyncMock(side_effect=["mid_w1", "mid_w2", "mid_r1"])
    service = AutoDmService(settings=settings, messaging=messaging)

    await service.update_settings_for_account(
        UpdateAutoDmSettingsRequest(
            is_enabled=True,
            welcome_message="Welcome!",
            reminder_enabled=True,
            reminder_delay_minutes=60,
            reminder_message="Reminder!",
        ),
        account_id="ig_acc_2",
    )

    now = datetime.now(timezone.utc)
    # User A: messaged 2 hours ago -> eligible (< 23h 55m)
    await service.handle_inbound_message(
        instagram_account_id="ig_acc_2",
        sender_igsid="user_eligible",
        message_id="mid_elig_1",
        inbound_at=now - timedelta(hours=2),
    )
    # User B: messaged 23h 58m ago -> expired (> 23h 55m cutoff)
    await service.handle_inbound_message(
        instagram_account_id="ig_acc_2",
        sender_igsid="user_expired",
        message_id="mid_exp_1",
        inbound_at=now - timedelta(hours=23, minutes=58),
    )

    stats = await service.process_due_reminders(now_utc=now)
    assert stats["sent"] == 1
    assert stats["expired"] == 1
    assert messaging.send_text_message.await_count == 3

    # Running worker again must not resend
    stats_again = await service.process_due_reminders(now_utc=now + timedelta(minutes=5))
    assert stats_again["sent"] == 0


@pytest.mark.asyncio
async def test_disabled_auto_dm_and_disabled_reminder_modes(initialized_db):
    settings = get_settings().model_copy(
        update={"instagram_ig_user_id": "ig_acc_3", "dev_mock_mode": False}
    )
    messaging = MagicMock()
    messaging.get_user_display_name = AsyncMock(return_value="Tester")
    messaging.send_text_message = AsyncMock(return_value="mid_ok")
    service = AutoDmService(settings=settings, messaging=messaging)

    # Disabled Auto DM -> no welcome sent
    await service.update_settings_for_account(
        UpdateAutoDmSettingsRequest(
            is_enabled=False,
            welcome_message="Welcome!",
            reminder_enabled=True,
            reminder_delay_minutes=60,
            reminder_message="Reminder!",
        ),
        account_id="ig_acc_3",
    )
    res_off = await service.handle_inbound_message(
        instagram_account_id="ig_acc_3",
        sender_igsid="user_off",
        message_id="mid_off_1",
    )
    assert res_off.welcome_sent is False
    assert messaging.send_text_message.await_count == 0

    # Auto DM enabled, Reminder disabled -> welcome sent, no reminder scheduled
    await service.update_settings_for_account(
        UpdateAutoDmSettingsRequest(
            is_enabled=True,
            welcome_message="Welcome!",
            reminder_enabled=False,
            reminder_delay_minutes=60,
            reminder_message="Reminder!",
        ),
        account_id="ig_acc_3",
    )
    res_no_rem = await service.handle_inbound_message(
        instagram_account_id="ig_acc_3",
        sender_igsid="user_norem",
        message_id="mid_norem_1",
    )
    assert res_no_rem.welcome_sent is True
    assert res_no_rem.reminder_scheduled is False


@pytest.mark.asyncio
async def test_meta_api_error_logged_without_crashing_worker(initialized_db):
    settings = get_settings().model_copy(
        update={"instagram_ig_user_id": "ig_acc_4", "dev_mock_mode": False}
    )
    messaging = MagicMock()
    messaging.get_user_display_name = AsyncMock(return_value="Tester")
    messaging.send_text_message = AsyncMock(
        side_effect=[
            "mid_w",
            AppError(
                "Timeout",
                user_message="Instagram DM request timed out.",
                category=ErrorCategory.NETWORK_ERROR,
                status_code=504,
            ),
        ]
    )
    service = AutoDmService(settings=settings, messaging=messaging)
    await service.update_settings_for_account(
        UpdateAutoDmSettingsRequest(
            is_enabled=True,
            welcome_message="Welcome!",
            reminder_enabled=True,
            reminder_delay_minutes=10,
            reminder_message="Reminder!",
        ),
        account_id="ig_acc_4",
    )
    t0 = datetime.now(timezone.utc) - timedelta(minutes=20)
    await service.handle_inbound_message(
        instagram_account_id="ig_acc_4",
        sender_igsid="user_err",
        message_id="mid_err_1",
        inbound_at=t0,
    )
    stats = await service.process_due_reminders(now_utc=datetime.now(timezone.utc))
    assert stats["failed"] == 1

    activity = await service.get_activity(account_id="ig_acc_4", limit=10)
    assert any(item.event_type == "reminder_failed" for item in activity.items)


@pytest.mark.asyncio
async def test_atomic_worker_claim_prevents_double_processing(initialized_db):
    settings = get_settings().model_copy(
        update={"instagram_ig_user_id": "ig_acc_5", "dev_mock_mode": True}
    )
    service = AutoDmService(settings=settings)
    await service.update_settings_for_account(
        UpdateAutoDmSettingsRequest(
            is_enabled=True,
            welcome_message="Welcome!",
            reminder_enabled=True,
            reminder_delay_minutes=10,
            reminder_message="Reminder!",
        ),
        account_id="ig_acc_5",
    )
    t0 = datetime.now(timezone.utc) - timedelta(minutes=30)
    await service.handle_inbound_message(
        instagram_account_id="ig_acc_5",
        sender_igsid="user_race",
        message_id="mid_race_1",
        inbound_at=t0,
    )

    factory = get_session_factory()
    async with factory() as s1, factory() as s2:
        r1 = GenerationRepository(s1)
        r2 = GenerationRepository(s2)
        c1 = await r1.claim_due_auto_dm_reminders(now_utc=datetime.now(timezone.utc))
        c2 = await r2.claim_due_auto_dm_reminders(now_utc=datetime.now(timezone.utc))
        assert len(c1) + len(c2) == 1


@pytest.mark.asyncio
async def test_webhook_verification_and_signature_enforcement(initialized_db, monkeypatch):
    monkeypatch.setenv("INSTAGRAM_WEBHOOK_VERIFY_TOKEN", "iota_verify_123")
    monkeypatch.setenv("INSTAGRAM_APP_SECRET", "super_secret_abc")
    monkeypatch.setenv("INSTAGRAM_IG_USER_ID", "ig_acc_web")
    monkeypatch.setenv("DEV_MOCK_MODE", "true")
    get_settings.cache_clear()
    reset_engine()

    app = create_app()
    transport = ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        # GET verify success & failure
        ok_resp = await client.get(
            "/api/webhooks/instagram",
            params={
                "hub.mode": "subscribe",
                "hub.verify_token": "iota_verify_123",
                "hub.challenge": "998877",
            },
        )
        assert ok_resp.status_code == 200
        assert ok_resp.text == "998877"

        bad_resp = await client.get(
            "/api/webhooks/instagram",
            params={
                "hub.mode": "subscribe",
                "hub.verify_token": "wrong",
                "hub.challenge": "998877",
            },
        )
        assert bad_resp.status_code == 403

        # POST invalid signature -> 403
        body = json.dumps(
            {
                "object": "instagram",
                "entry": [
                    {
                        "id": "ig_acc_web",
                        "messaging": [
                            {
                                "sender": {"id": "igsid_999"},
                                "recipient": {"id": "ig_acc_web"},
                                "timestamp": 1766000000000,
                                "message": {"mid": "mid_web_1", "text": "Hi"},
                            }
                        ],
                    }
                ],
            }
        ).encode("utf-8")

        bad_post = await client.post(
            "/api/webhooks/instagram",
            content=body,
            headers={"X-Hub-Signature-256": "sha256=deadbeef"},
        )
        assert bad_post.status_code == 403

        good_post = await client.post(
            "/api/webhooks/instagram",
            content=body,
            headers={"X-Hub-Signature-256": _sign_body(body, "super_secret_abc")},
        )
        assert good_post.status_code == 200
        assert good_post.json()["processed"] == 1


@pytest.mark.asyncio
async def test_30_day_log_cleanup_preserves_user_state_and_prevents_repeat_welcome(
    initialized_db,
):
    from sqlalchemy import update
    from app.database.models import AutoDmActivityLogRecord, AutoDmWebhookEventRecord

    settings = get_settings().model_copy(
        update={"instagram_ig_user_id": "ig_acc_ret", "dev_mock_mode": False}
    )
    messaging = MagicMock()
    messaging.get_user_display_name = AsyncMock(return_value="Ananya")
    messaging.send_text_message = AsyncMock(return_value="mid_ret_1")
    service = AutoDmService(settings=settings, messaging=messaging)

    await service.update_settings_for_account(
        UpdateAutoDmSettingsRequest(
            is_enabled=True,
            welcome_message="Hi <Name>!",
            welcome_buttons=[],
            reminder_enabled=False,
            reminder_delay_minutes=60,
            reminder_message="Reminder!",
            reminder_buttons=[],
        ),
        account_id="ig_acc_ret",
    )

    await service.handle_inbound_message(
        instagram_account_id="ig_acc_ret",
        sender_igsid="user_old",
        message_id="mid_old_1",
    )
    assert messaging.send_text_message.await_count == 1

    # Age audit logs & webhook events by 40 days
    old_ts = datetime.now(timezone.utc) - timedelta(days=40)
    factory = get_session_factory()
    async with factory() as session:
        await session.execute(
            update(AutoDmActivityLogRecord).values(created_at=old_ts)
        )
        await session.execute(
            update(AutoDmWebhookEventRecord).values(received_at=old_ts)
        )
        await session.commit()

    purged_logs, purged_hooks = await service.purge_old_logs(retention_days=30)
    assert purged_logs >= 2
    assert purged_hooks == 1

    # Returning user after cleanup MUST NOT receive a second welcome DM
    res_again = await service.handle_inbound_message(
        instagram_account_id="ig_acc_ret",
        sender_igsid="user_old",
        message_id="mid_new_after_cleanup",
    )
    assert res_again.welcome_sent is False
    assert messaging.send_text_message.await_count == 1


@pytest.mark.asyncio
async def test_paginated_and_filtered_activity_logs(initialized_db):
    settings = get_settings().model_copy(
        update={"instagram_ig_user_id": "ig_acc_page", "dev_mock_mode": False}
    )
    messaging = MagicMock()
    messaging.get_user_display_name = AsyncMock(return_value="Vikram")
    messaging.send_text_message = AsyncMock(return_value="mid_pg_1")
    service = AutoDmService(settings=settings, messaging=messaging)

    await service.update_settings_for_account(
        UpdateAutoDmSettingsRequest(
            is_enabled=True,
            welcome_message="Hi <Name>!",
            welcome_buttons=[],
            reminder_enabled=True,
            reminder_delay_minutes=60,
            reminder_message="Reminder!",
            reminder_buttons=[],
        ),
        account_id="ig_acc_page",
    )

    await service.handle_inbound_message(
        instagram_account_id="ig_acc_page",
        sender_igsid="user_pg_1",
        message_id="mid_pg_in_1",
    )

    all_res = await service.get_activity(account_id="ig_acc_page", limit=2, offset=0)
    assert all_res.total_items >= 3
    assert len(all_res.items) == 2

    sent_res = await service.get_activity(
        account_id="ig_acc_page", limit=10, offset=0, status_filter="sent"
    )
    assert sent_res.total_items == 1
    assert sent_res.items[0].status == "sent"
    assert sent_res.items[0].sender_name == "Vikram"
