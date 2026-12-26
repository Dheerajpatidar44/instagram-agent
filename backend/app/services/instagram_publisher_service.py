"""Meta Instagram Graph API v22.0 auto-publisher for Stories and Carousels."""

import asyncio
from datetime import datetime, timezone
from typing import Any
from urllib.parse import urlparse

import httpx

from app.config import (
    Settings,
    get_settings,
    is_instagram_login_token,
    normalize_instagram_access_token,
)
from app.database.repository import GenerationRepository
from app.database.session import get_session_factory
from app.schemas.news import PublishInstagramResponse
from app.utils.errors import (
    AppError,
    ConfigurationAppError,
    ConflictAppError,
    ErrorCategory,
    NotFoundAppError,
    ValidationAppError,
)
from app.utils.logging import get_logger

logger = get_logger(__name__)


def resolve_graph_base_url(api_version: str, access_token: str = "") -> str:
    """Resolve Meta Graph API base URL for Instagram Login (IGAA) vs Facebook Login (EAA)."""
    ver = (api_version or "v22.0").strip().lstrip("/")
    if is_instagram_login_token(access_token):
        return f"https://graph.instagram.com/{ver}"
    return f"https://graph.facebook.com/{ver}"


async def graph_get_json_with_headers(
    client: httpx.AsyncClient,
    api_version: str,
    path: str,
    params: dict[str, Any],
) -> tuple[dict[str, Any], dict[str, str]]:
    """Execute a GET request against Meta Graph API and return (payload, lowercased_headers)."""
    token = str(params.get("access_token") or "")
    url = f"{resolve_graph_base_url(api_version, token)}/{path.lstrip('/')}"
    resp = await client.get(url, params=params)
    headers = {str(k).lower(): str(v) for k, v in resp.headers.items()}
    try:
        payload = resp.json()
    except Exception:
        payload = {"raw_text": resp.text}

    if resp.status_code >= 400 or "error" in payload:
        err_info = payload.get("error") if isinstance(payload, dict) else None
        err_code = err_info.get("code") if isinstance(err_info, dict) else None
        detail = (
            err_info.get("message")
            if isinstance(err_info, dict)
            else str(payload)
        )
        is_rate_limit = resp.status_code == 429 or err_code in (4, 17, 32, 613)
        raise AppError(
            f"Meta Graph API error ({resp.status_code}): {detail}",
            user_message=f"Instagram API request failed: {detail}",
            category=ErrorCategory.RATE_LIMIT if is_rate_limit else ErrorCategory.NETWORK_ERROR,
            status_code=429 if is_rate_limit else 502,
            retryable=is_rate_limit,
        )
    return payload, headers


async def graph_get_json(
    client: httpx.AsyncClient,
    api_version: str,
    path: str,
    params: dict[str, Any],
) -> dict[str, Any]:
    """Execute a GET request against the resolved Meta Graph API endpoint."""
    payload, _ = await graph_get_json_with_headers(client, api_version, path, params)
    return payload


class InstagramPublisherService:
    """Publishes approved Stories and Carousels to Instagram via Meta Graph API."""

    def __init__(
        self,
        settings: Settings | None = None,
        *,
        http_client: httpx.AsyncClient | None = None,
        poll_interval_seconds: float = 2.0,
    ) -> None:
        self.settings = settings or get_settings()
        self._external_client = http_client
        self._poll_interval_seconds = poll_interval_seconds

    @staticmethod
    def to_instagram_jpeg_url(raw_url: str) -> str:
        """Validate public HTTPS URL and convert Cloudinary assets to JPEG on the fly.

        Meta Graph API requires JPEG for Carousel items and prefers JPEG for Stories.
        """
        url = (raw_url or "").strip()
        if not url.startswith("https://"):
            raise ValidationAppError(
                f"Instagram publishing requires a public HTTPS image URL (got '{url[:40]}')."
            )
        parsed = urlparse(url)
        if not parsed.netloc:
            raise ValidationAppError("Invalid image URL for Instagram publishing.")

        marker = "/image/upload/"
        if marker in url and "/image/upload/f_jpg" not in url:
            url = url.replace(marker, "/image/upload/f_jpg,q_95/", 1)
        return url

    def _base_graph_url(self, access_token: str = "") -> str:
        return resolve_graph_base_url(
            self.settings.instagram_graph_api_version, access_token
        )

    async def _post_form(
        self, client: httpx.AsyncClient, path: str, data: dict[str, Any]
    ) -> dict[str, Any]:
        token = str(data.get("access_token") or "")
        url = f"{self._base_graph_url(token)}/{path.lstrip('/')}"
        resp = await client.post(url, data=data)
        try:
            payload = resp.json()
        except Exception:
            payload = {"raw_text": resp.text}

        if resp.status_code >= 400 or "error" in payload:
            err_info = payload.get("error") if isinstance(payload, dict) else None
            detail = (
                err_info.get("message")
                if isinstance(err_info, dict)
                else str(payload)
            )
            raise AppError(
                f"Meta Graph API error ({resp.status_code}): {detail}",
                user_message=f"Instagram API rejected request: {detail}",
                category=ErrorCategory.NETWORK_ERROR,
                status_code=502,
            )
        return payload

    async def _get_json(
        self, client: httpx.AsyncClient, path: str, params: dict[str, Any]
    ) -> dict[str, Any]:
        return await graph_get_json(
            client, self.settings.instagram_graph_api_version, path, params
        )

    async def _wait_for_container_ready(
        self,
        client: httpx.AsyncClient,
        container_id: str,
        access_token: str,
    ) -> None:
        deadline = asyncio.get_running_loop().time() + float(
            self.settings.instagram_container_poll_timeout_seconds
        )
        while True:
            status_data = await self._get_json(
                client,
                container_id,
                {"fields": "status_code,status", "access_token": access_token},
            )
            code = str(status_data.get("status_code") or "").upper()
            if code in ("FINISHED", "PUBLISHED"):
                return
            if code in ("ERROR", "EXPIRED"):
                detail = status_data.get("status") or code
                raise AppError(
                    f"Instagram container {container_id} failed with {detail}.",
                    user_message=f"Instagram media container processing failed ({detail}).",
                    category=ErrorCategory.INVALID_RESPONSE,
                    status_code=502,
                )
            if asyncio.get_running_loop().time() >= deadline:
                raise AppError(
                    f"Timed out waiting for Instagram container {container_id}.",
                    user_message="Timed out waiting for Instagram to process the image.",
                    category=ErrorCategory.TIMEOUT,
                    status_code=504,
                )
            await asyncio.sleep(self._poll_interval_seconds)

    async def _resolve_ig_user_id(
        self,
        *,
        client: httpx.AsyncClient,
        configured_id: str,
        access_token: str,
    ) -> str:
        """Resolve the IG User ID for Instagram Login (IGAA...) tokens via /me."""
        if not is_instagram_login_token(access_token):
            return configured_id
        try:
            me_data = await self._get_json(
                client,
                "me",
                {"fields": "user_id,username", "access_token": access_token},
            )
            resolved = ""
            if isinstance(me_data, dict):
                resolved = str(me_data.get("user_id") or me_data.get("id") or "").strip()
                if not resolved and isinstance(me_data.get("data"), list) and me_data["data"]:
                    first = me_data["data"][0]
                    if isinstance(first, dict):
                        resolved = str(first.get("user_id") or first.get("id") or "").strip()
            if resolved:
                return resolved
        except AppError as exc:
            msg_lower = str(exc).lower()
            if "oauth" in msg_lower or "access token" in msg_lower or "expired" in msg_lower:
                raise
            logger.debug("Optional IG /me user_id lookup skipped: %s", exc)
        return configured_id or "me"

    async def _publish_with_client(
        self,
        *,
        client: httpx.AsyncClient,
        ig_user_id: str,
        access_token: str,
        content_type: str,
        jpeg_urls: list[str],
        caption: str,
    ) -> tuple[str, str]:
        target_user_id = await self._resolve_ig_user_id(
            client=client,
            configured_id=ig_user_id,
            access_token=access_token,
        )
        if content_type == "story":
            container = await self._post_form(
                client,
                f"{target_user_id}/media",
                {
                    "image_url": jpeg_urls[0],
                    "media_type": "STORIES",
                    "access_token": access_token,
                },
            )
            container_id = str(container["id"])
            await self._wait_for_container_ready(client, container_id, access_token)
            published = await self._post_form(
                client,
                f"{target_user_id}/media_publish",
                {"creation_id": container_id, "access_token": access_token},
            )
            return container_id, str(published["id"])

        # Single Feed Image publishing (1 image post — Meta forbids 1-item CAROUSEL)
        if len(jpeg_urls) == 1:
            single_data: dict[str, Any] = {
                "image_url": jpeg_urls[0],
                "access_token": access_token,
            }
            if caption.strip():
                single_data["caption"] = caption.strip()[:2200]
            container = await self._post_form(
                client,
                f"{target_user_id}/media",
                single_data,
            )
            container_id = str(container["id"])
            logger.debug("Created IG single image post container: %s", container_id)
            await self._wait_for_container_ready(client, container_id, access_token)
            published = await self._post_form(
                client,
                f"{target_user_id}/media_publish",
                {"creation_id": container_id, "access_token": access_token},
            )
            return container_id, str(published["id"])

        # Carousel publishing: child containers -> parent CAROUSEL -> media_publish
        child_ids: list[str] = []
        for idx, url in enumerate(jpeg_urls, start=1):
            child = await self._post_form(
                client,
                f"{target_user_id}/media",
                {
                    "image_url": url,
                    "is_carousel_item": "true",
                    "access_token": access_token,
                },
            )
            cid = str(child["id"])
            logger.debug("Created IG carousel child %d/%d: %s", idx, len(jpeg_urls), cid)
            child_ids.append(cid)

        for cid in child_ids:
            await self._wait_for_container_ready(client, cid, access_token)

        parent_data: dict[str, Any] = {
            "media_type": "CAROUSEL",
            "children": ",".join(child_ids),
            "access_token": access_token,
        }
        if caption.strip():
            parent_data["caption"] = caption.strip()[:2200]

        parent = await self._post_form(client, f"{target_user_id}/media", parent_data)
        parent_id = str(parent["id"])
        await self._wait_for_container_ready(client, parent_id, access_token)

        published = await self._post_form(
            client,
            f"{target_user_id}/media_publish",
            {"creation_id": parent_id, "access_token": access_token},
        )
        return parent_id, str(published["id"])

    async def publish_generation(
        self, generation_id: str
    ) -> PublishInstagramResponse:
        """Validate, claim idempotently, publish Story/Carousel to Instagram, and persist result."""
        factory = get_session_factory()
        async with factory() as session:
            repo = GenerationRepository(session)
            record = await repo.get_generation(generation_id)
            if not record:
                raise NotFoundAppError(f"Generation '{generation_id}' was not found.")

            if record.status not in ("completed", "partially_completed"):
                raise ConflictAppError(
                    "Generation images must finish completing before publishing to Instagram."
                )

            completed_slides = [
                img
                for img in sorted(record.images, key=lambda x: x.slide_number)
                if img.status == "completed" and img.final_image_path
            ]
            if not completed_slides:
                raise ValidationAppError("No completed images found to publish.")
            if record.content_type == "carousel" and not (1 <= len(completed_slides) <= 10):
                raise ValidationAppError(
                    f"Instagram feed posts & carousels require between 1 and 10 completed images (found {len(completed_slides)})."
                )

            is_mock_publish = (
                self.settings.dev_mock_mode
                and not self.settings.has_instagram_config
                and self._external_client is None
            )

            if not is_mock_publish:
                if not self.settings.instagram_enabled:
                    raise ConfigurationAppError(
                        "Instagram publishing is disabled (INSTAGRAM_ENABLED=false)."
                    )
                if not self.settings.has_instagram_config:
                    raise ConfigurationAppError(
                        "Instagram credentials missing. Set INSTAGRAM_IG_USER_ID and INSTAGRAM_ACCESS_TOKEN in backend/.env."
                    )

            jpeg_urls: list[str] = []
            if not is_mock_publish:
                for slide in completed_slides:
                    jpeg_urls.append(
                        self.to_instagram_jpeg_url(slide.final_image_path or "")
                    )

            claimed = await repo.claim_generation_for_ig_publish(generation_id)
            if not claimed:
                refreshed = await repo.get_generation(generation_id)
                cur_status = refreshed.ig_publish_status if refreshed else "unknown"
                if cur_status == "published":
                    raise ConflictAppError(
                        f"Generation '{generation_id}' was already published to Instagram."
                    )
                raise ConflictAppError(
                    f"Generation '{generation_id}' is already publishing (status={cur_status})."
                )

            content_type = record.content_type
            caption = (record.ig_caption or "").strip()
            news_item_id = record.news_item_id

        try:
            if (
                self.settings.dev_mock_mode
                and not self.settings.has_instagram_config
                and self._external_client is None
            ):
                container_id = f"mock_container_{generation_id}"
                media_id = f"mock_ig_media_{generation_id}"
                msg = (
                    f"[DEV_MOCK_MODE] Simulated Instagram {content_type} publish "
                    f"(no live Meta API call was sent)."
                )
            else:
                ig_user_id = self.settings.instagram_ig_user_id.strip()
                access_token = normalize_instagram_access_token(
                    self.settings.instagram_access_token
                )
                if self._external_client is not None:
                    container_id, media_id = await self._publish_with_client(
                        client=self._external_client,
                        ig_user_id=ig_user_id,
                        access_token=access_token,
                        content_type=content_type,
                        jpeg_urls=jpeg_urls,
                        caption=caption,
                    )
                else:
                    timeout = httpx.Timeout(30.0)
                    async with httpx.AsyncClient(timeout=timeout) as client:
                        container_id, media_id = await self._publish_with_client(
                            client=client,
                            ig_user_id=ig_user_id,
                            access_token=access_token,
                            content_type=content_type,
                            jpeg_urls=jpeg_urls,
                            caption=caption,
                        )
                msg = f"Published {content_type} successfully to Instagram."

            async with factory() as session:
                repo = GenerationRepository(session)
                await repo.update_generation_automation(
                    generation_id,
                    approval_status="approved",
                    ig_publish_status="published",
                    ig_container_id=container_id,
                    ig_media_id=media_id,
                    clear_ig_error=True,
                    ig_published_at=datetime.now(timezone.utc),
                )
                if news_item_id:
                    await repo.update_news_item_status(news_item_id, "published")

            return PublishInstagramResponse(
                generation_id=generation_id,
                content_type=content_type,
                ig_publish_status="published",
                ig_container_id=container_id,
                ig_media_id=media_id,
                message=msg,
            )
        except Exception as exc:
            err_msg = exc.user_message if isinstance(exc, AppError) else str(exc)
            async with factory() as session:
                repo = GenerationRepository(session)
                await repo.update_generation_automation(
                    generation_id,
                    ig_publish_status="failed",
                    ig_error=err_msg[:1000],
                )
            if isinstance(exc, AppError):
                raise
            raise AppError(
                f"Instagram publishing failed: {exc}",
                user_message="Unexpected error publishing to Instagram.",
                category=ErrorCategory.NETWORK_ERROR,
                status_code=502,
            ) from exc
