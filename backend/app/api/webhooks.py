"""Public Meta Instagram Messaging webhook endpoints with HMAC-SHA256 verification."""

import hashlib
import hmac
import json
from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, HTTPException, Query, Request, Response

from app.config import get_settings
from app.services.auto_dm_service import AutoDmService
from app.utils.logging import get_logger

logger = get_logger(__name__)

router = APIRouter(prefix="/api/webhooks", tags=["webhooks"])


def _verify_meta_signature(raw_body: bytes, signature_header: str | None, app_secret: str) -> bool:
    """Verify Meta X-Hub-Signature-256 header against raw request bytes."""
    if not app_secret:
        return False
    if not signature_header or not signature_header.startswith("sha256="):
        return False
    provided_sig = signature_header.removeprefix("sha256=").strip()
    expected_sig = hmac.new(
        app_secret.encode("utf-8"),
        raw_body,
        hashlib.sha256,
    ).hexdigest()
    return hmac.compare_digest(provided_sig, expected_sig)


@router.get("/instagram")
async def verify_instagram_webhook(
    hub_mode: str = Query(default="", alias="hub.mode"),
    hub_verify_token: str = Query(default="", alias="hub.verify_token"),
    hub_challenge: str = Query(default="", alias="hub.challenge"),
) -> Response:
    """Meta webhook subscription verification handshake."""
    settings = get_settings()
    expected_token = (settings.instagram_webhook_verify_token or "").strip()
    if (
        hub_mode == "subscribe"
        and expected_token
        and hmac.compare_digest(hub_verify_token, expected_token)
    ):
        return Response(content=hub_challenge, media_type="text/plain", status_code=200)
    raise HTTPException(status_code=403, detail="Webhook verification failed.")


@router.post("/instagram")
async def receive_instagram_webhook(request: Request) -> dict[str, Any]:
    """Receive and verify Instagram Messaging webhook events."""
    settings = get_settings()
    raw_body = await request.body()

    app_secret = (settings.instagram_app_secret or "").strip()
    sig_header = request.headers.get("X-Hub-Signature-256")
    if app_secret:
        if not _verify_meta_signature(raw_body, sig_header, app_secret):
            logger.warning("Rejected Instagram webhook with invalid X-Hub-Signature-256.")
            raise HTTPException(status_code=403, detail="Invalid webhook signature.")
    elif not settings.dev_mock_mode:
        logger.warning("Rejected Instagram webhook: INSTAGRAM_APP_SECRET is not configured.")
        raise HTTPException(status_code=403, detail="Webhook signature verification not configured.")

    try:
        payload = json.loads(raw_body.decode("utf-8"))
    except Exception as exc:
        raise HTTPException(status_code=400, detail="Invalid JSON payload.") from exc

    if payload.get("object") != "instagram":
        return {"status": "ignored", "reason": "non_instagram_object"}

    service = AutoDmService(settings=settings)
    processed_count = 0

    for entry in payload.get("entry") or []:
        raw_entry_id = str(entry.get("id") or "").strip()
        account_id = (settings.instagram_ig_user_id or raw_entry_id or "").strip()
        if not account_id:
            continue
        events: list[dict[str, Any]] = list(entry.get("messaging") or [])
        for change in entry.get("changes") or []:
            if (
                isinstance(change, dict)
                and change.get("field") == "messages"
                and isinstance(change.get("value"), dict)
            ):
                events.append(change["value"])

        for event in events:
            sender_id = str((event.get("sender") or {}).get("id") or "").strip()
            msg = event.get("message")
            if not sender_id or not isinstance(msg, dict):
                continue
            if msg.get("is_echo") or msg.get("is_deleted"):
                continue
            if sender_id == account_id or (raw_entry_id and sender_id == raw_entry_id):
                continue

            mid = str(msg.get("mid") or "").strip()
            if not mid:
                ts_val = event.get("timestamp") or entry.get("time") or ""
                mid = f"synthetic_{account_id}_{sender_id}_{ts_val}"

            raw_ts = event.get("timestamp")
            if isinstance(raw_ts, (int, float)) and raw_ts > 0:
                # Meta messaging timestamps are in milliseconds
                ts_sec = raw_ts / 1000.0 if raw_ts > 1e12 else float(raw_ts)
                inbound_at = datetime.fromtimestamp(ts_sec, tz=timezone.utc)
            else:
                inbound_at = datetime.now(timezone.utc)

            await service.handle_inbound_message(
                instagram_account_id=account_id,
                sender_igsid=sender_id,
                message_id=mid,
                inbound_at=inbound_at,
                message_text=str(msg.get("text") or ""),
            )
            processed_count += 1

    return {"status": "ok", "processed": processed_count}
