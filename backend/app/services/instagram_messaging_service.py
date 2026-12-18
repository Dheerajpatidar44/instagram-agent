"""Meta Instagram Messaging API client for DMs and Comment Private Replies."""

from typing import Any

import httpx

from app.config import (
    Settings,
    get_settings,
    is_instagram_login_token,
    normalize_instagram_access_token,
)
from app.schemas.auto_dm import BUTTON_TEMPLATE_MAX_CHARS, AutoDmButton
from app.services.instagram_publisher_service import resolve_graph_base_url
from app.utils.errors import AppError, ConfigurationAppError, ErrorCategory
from app.utils.file_utils import generate_prefixed_id
from app.utils.logging import get_logger

logger = get_logger(__name__)


class AmbiguousSendTimeoutError(AppError):
    """Raised when Meta HTTP POST times out and delivery state is uncertain."""


class InstagramMessagingService:
    """Sends outbound Instagram DMs and Comment Private Replies via Meta Graph API."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()

    async def get_user_display_name(self, recipient_igsid: str) -> str:
        """Fetch sender's Instagram name (or username) for <Name> personalization."""
        if self.settings.dev_mock_mode:
            return "Learner"

        token = normalize_instagram_access_token(self.settings.instagram_access_token)
        if not token or not recipient_igsid:
            return "there"

        base_url = resolve_graph_base_url(
            self.settings.instagram_graph_api_version, token
        )
        url = f"{base_url}/{recipient_igsid}"
        try:
            async with httpx.AsyncClient(timeout=5.0) as client:
                resp = await client.get(
                    url,
                    params={"fields": "name,username", "access_token": token},
                )
            if resp.status_code == 200:
                data = resp.json()
                name = str(data.get("name") or "").strip()
                if name:
                    return name
                username = str(data.get("username") or "").strip()
                if username:
                    return username
        except Exception as exc:
            logger.debug("Could not fetch profile name for %s: %s", recipient_igsid, exc)
        return "there"

    @staticmethod
    def _build_message_object(
        text: str, buttons: list[AutoDmButton] | None = None
    ) -> dict[str, Any]:
        clean_buttons = list(buttons or [])[:3]
        if clean_buttons:
            return {
                "attachment": {
                    "type": "template",
                    "payload": {
                        "template_type": "button",
                        "text": text[:BUTTON_TEMPLATE_MAX_CHARS],
                        "buttons": [
                            {"type": "web_url", "url": btn.url, "title": btn.title}
                            for btn in clean_buttons
                        ],
                    },
                }
            }
        return {"text": text}

    async def _post_message(
        self,
        *,
        ig_user_id: str,
        recipient: dict[str, str],
        message_obj: dict[str, Any],
    ) -> str:
        token = normalize_instagram_access_token(self.settings.instagram_access_token)
        account_id = (ig_user_id or self.settings.instagram_ig_user_id or "").strip()
        if not account_id or not token:
            raise ConfigurationAppError(
                "Instagram Messaging credentials are missing.",
                user_message="Instagram account ID or access token is not configured.",
            )

        base_url = resolve_graph_base_url(
            self.settings.instagram_graph_api_version, token
        )
        target_node = "me" if is_instagram_login_token(token) else account_id
        url = f"{base_url}/{target_node}/messages"
        payload = {"recipient": recipient, "message": message_obj}

        try:
            async with httpx.AsyncClient(timeout=15.0) as client:
                resp = await client.post(
                    url,
                    json=payload,
                    headers={"Authorization": f"Bearer {token}"},
                )
        except httpx.TimeoutException as exc:
            raise AmbiguousSendTimeoutError(
                f"Instagram Messaging API timed out: {exc}",
                user_message="Instagram DM request timed out.",
                category=ErrorCategory.NETWORK_ERROR,
                status_code=504,
                retryable=True,
            ) from exc
        except httpx.HTTPError as exc:
            raise AppError(
                f"Instagram Messaging API network error: {exc}",
                user_message="Network error while sending Instagram DM.",
                category=ErrorCategory.NETWORK_ERROR,
                status_code=502,
                retryable=True,
            ) from exc

        try:
            data = resp.json()
        except Exception:
            data = {"raw_text": resp.text}

        if resp.status_code >= 400 or (isinstance(data, dict) and "error" in data):
            err_info = data.get("error") if isinstance(data, dict) else None
            err_code = err_info.get("code") if isinstance(err_info, dict) else None
            err_subcode = (
                err_info.get("error_subcode") if isinstance(err_info, dict) else None
            )
            detail = (
                err_info.get("message")
                if isinstance(err_info, dict)
                else str(data)
            )
            is_rate_limit = resp.status_code == 429 or err_code in (4, 17, 32, 613)
            retryable = is_rate_limit or (resp.status_code >= 500)
            err = AppError(
                f"Meta Messaging API error ({resp.status_code}, code={err_code}, subcode={err_subcode}): {detail}",
                user_message=f"Instagram DM failed: {detail}",
                category=(
                    ErrorCategory.RATE_LIMIT
                    if is_rate_limit
                    else ErrorCategory.NETWORK_ERROR
                ),
                status_code=429 if is_rate_limit else 502,
                retryable=retryable,
            )
            setattr(err, "meta_error_code", str(err_code) if err_code is not None else "")
            setattr(
                err,
                "meta_error_subcode",
                str(err_subcode) if err_subcode is not None else "",
            )
            raise err

        message_id = (
            str(data.get("message_id") or data.get("id") or "")
            if isinstance(data, dict)
            else ""
        )
        return message_id or generate_prefixed_id("mid")

    async def send_text_message(
        self,
        *,
        ig_user_id: str,
        recipient_igsid: str,
        text: str,
        buttons: list[AutoDmButton] | None = None,
    ) -> str:
        """Send a DM to an IGSID (with optional up to 3 web_url buttons)."""
        if self.settings.dev_mock_mode:
            mock_mid = generate_prefixed_id("mock_mid")
            logger.info(
                "[DEV_MOCK] Sent Instagram DM to %s (buttons=%d, mid=%s)",
                recipient_igsid,
                len(buttons or []),
                mock_mid,
            )
            return mock_mid

        return await self._post_message(
            ig_user_id=ig_user_id,
            recipient={"id": recipient_igsid},
            message_obj=self._build_message_object(text, buttons),
        )

    async def send_private_reply(
        self,
        *,
        ig_user_id: str,
        comment_id: str,
        text: str,
        buttons: list[AutoDmButton] | None = None,
    ) -> str:
        """Send a one-time Instagram Private Reply targeting recipient.comment_id."""
        if self.settings.dev_mock_mode:
            mock_mid = generate_prefixed_id("mock_pr_mid")
            logger.info(
                "[DEV_MOCK] Sent Private Reply to comment %s (buttons=%d, mid=%s)",
                comment_id,
                len(buttons or []),
                mock_mid,
            )
            return mock_mid

        return await self._post_message(
            ig_user_id=ig_user_id,
            recipient={"comment_id": comment_id},
            message_obj=self._build_message_object(text, buttons),
        )

    async def reply_to_comment(
        self,
        *,
        comment_id: str,
        message: str,
    ) -> str:
        """Post a public reply under a user's comment (e.g. 'Check your DM!')."""
        if self.settings.dev_mock_mode:
            mock_id = generate_prefixed_id("mock_cr")
            logger.info("[DEV_MOCK] Replied publicly to comment %s (id=%s)", comment_id, mock_id)
            return mock_id

        token = normalize_instagram_access_token(self.settings.instagram_access_token)
        if not token or not comment_id:
            raise ConfigurationAppError(
                "Instagram credentials missing for comment reply.",
                user_message="Instagram access token is not configured.",
            )

        base_url = resolve_graph_base_url(
            self.settings.instagram_graph_api_version, token
        )
        url = f"{base_url}/{comment_id}/replies"
        try:
            async with httpx.AsyncClient(timeout=12.0) as client:
                resp = await client.post(
                    url,
                    data={"message": message, "access_token": token},
                )
        except httpx.HTTPError as exc:
            raise AppError(
                f"Instagram comment reply network error: {exc}",
                user_message=f"Comment reply failed: {exc}",
                category=ErrorCategory.NETWORK_ERROR,
                status_code=502,
            ) from exc

        try:
            data = resp.json()
        except Exception:
            data = {"raw_text": resp.text}

        if resp.status_code >= 400 or (isinstance(data, dict) and "error" in data):
            err_info = data.get("error") if isinstance(data, dict) else None
            detail = (
                err_info.get("message") if isinstance(err_info, dict) else str(data)
            )
            raise AppError(
                f"Meta comment reply error ({resp.status_code}): {detail}",
                user_message=f"Comment reply failed: {detail}",
                category=ErrorCategory.NETWORK_ERROR,
                status_code=502,
            )

        return str((data or {}).get("id") or generate_prefixed_id("cr"))
