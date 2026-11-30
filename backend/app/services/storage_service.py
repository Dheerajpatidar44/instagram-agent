"""Cloudinary media storage service with in-memory test/mock store and ZIP streaming."""

import asyncio
import io
import zipfile
from pathlib import Path
from urllib.parse import urlparse

import cloudinary
import cloudinary.api
import cloudinary.uploader
import httpx

from app.config import Settings, get_settings
from app.utils.errors import (
    AppError,
    ConfigurationAppError,
    ErrorCategory,
    NotFoundAppError,
    ValidationAppError,
)
from app.utils.file_utils import ensure_within_directory, sanitize_filename
from app.utils.logging import get_logger

logger = get_logger(__name__)

# Process-local memory store used strictly in DEV_MOCK_MODE / unit tests when Cloudinary is unset.
_MEMORY_STORE: dict[str, bytes] = {}


def clear_memory_store() -> None:
    """Clear in-memory media store (primarily for isolated tests)."""
    _MEMORY_STORE.clear()


class StorageService:
    """Manages Cloudinary image uploads, secure media retrieval, and in-memory ZIP packaging."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()

    def _resolve_cloudinary_credentials(self) -> tuple[str, str, str]:
        raw_url = (self.settings.cloudinary_url or "").strip()
        if raw_url.startswith("cloudinary://"):
            parsed = urlparse(raw_url)
            cloud_name = parsed.hostname or ""
            api_key = parsed.username or ""
            api_secret = parsed.password or ""
            if cloud_name and api_key and api_secret:
                return cloud_name, api_key, api_secret

        cloud_name = (self.settings.cloudinary_cloud_name or "").strip()
        api_key = (self.settings.cloudinary_api_key or "").strip()
        api_secret = (self.settings.cloudinary_api_secret or "").strip()
        if (
            cloud_name
            and api_key
            and api_secret
            and cloud_name != "YOUR_CLOUD_NAME"
            and api_key != "YOUR_CLOUDINARY_API_KEY"
            and api_secret != "YOUR_CLOUDINARY_API_SECRET"
        ):
            return cloud_name, api_key, api_secret

        raise ConfigurationAppError(
            "Cloudinary credentials are missing or incomplete.",
            user_message=(
                "Cloudinary is not configured. Add CLOUDINARY_CLOUD_NAME, CLOUDINARY_API_KEY, "
                "and CLOUDINARY_API_SECRET (or CLOUDINARY_URL) to backend/.env."
            ),
            category=ErrorCategory.STORAGE_ERROR,
        )

    def ensure_ready(self) -> None:
        """Verify media storage is ready before starting a generation job."""
        if self.settings.dev_mock_mode and not self.settings.has_cloudinary_config:
            return
        self._resolve_cloudinary_credentials()

    async def upload_image_bytes(
        self,
        *,
        generation_id: str,
        public_name: str,
        image_bytes: bytes,
        subfolder: str = "",
    ) -> str:
        """Upload PNG/image bytes to Cloudinary and return its secure HTTPS URL."""
        safe_gen = sanitize_filename(generation_id, fallback_prefix="gen")
        safe_name = sanitize_filename(public_name, fallback_prefix="image")
        stem = Path(safe_name).stem or safe_name

        if self.settings.dev_mock_mode and not self.settings.has_cloudinary_config:
            mem_key = f"memory://{safe_gen}/{subfolder + '/' if subfolder else ''}{stem}.png"
            _MEMORY_STORE[mem_key] = image_bytes
            return mem_key

        cloud_name, api_key, api_secret = self._resolve_cloudinary_credentials()
        base_folder = sanitize_filename(
            self.settings.cloudinary_folder or "instagram_agent",
            fallback_prefix="instagram_agent",
        )
        folder = f"{base_folder}/{safe_gen}"
        if subfolder:
            folder = f"{folder}/{sanitize_filename(subfolder, fallback_prefix='assets')}"

        def _do_upload() -> dict:
            cloudinary.config(
                cloud_name=cloud_name,
                api_key=api_key,
                api_secret=api_secret,
                secure=True,
            )
            return cloudinary.uploader.upload(
                io.BytesIO(image_bytes),
                folder=folder,
                public_id=stem,
                overwrite=True,
                invalidate=True,
                resource_type="image",
                format="png",
            )

        try:
            result = await asyncio.to_thread(_do_upload)
            secure_url = result.get("secure_url") or result.get("url")
            if not secure_url:
                raise AppError(
                    "Cloudinary upload succeeded without returning a URL.",
                    user_message="Image upload to Cloudinary did not return a valid URL.",
                    category=ErrorCategory.STORAGE_ERROR,
                    status_code=502,
                )
            return str(secure_url)
        except AppError:
            raise
        except Exception as exc:
            logger.error("Cloudinary upload failed (%s/%s): %s", folder, stem, exc)
            raise AppError(
                f"Cloudinary upload failed: {exc}",
                user_message="Failed to store image in Cloudinary. Check your Cloudinary credentials.",
                category=ErrorCategory.STORAGE_ERROR,
                status_code=502,
            ) from exc

    async def upload_reference_bytes(
        self, generation_id: str, index: int, image_bytes: bytes
    ) -> str:
        return await self.upload_image_bytes(
            generation_id=generation_id,
            public_name=f"reference_{index:02d}",
            image_bytes=image_bytes,
            subfolder="references",
        )

    async def upload_slide_bytes(
        self, generation_id: str, slide_number: int, png_bytes: bytes
    ) -> str:
        return await self.upload_image_bytes(
            generation_id=generation_id,
            public_name=f"slide_{slide_number:02d}",
            image_bytes=png_bytes,
        )

    async def fetch_image_bytes(self, uri: str) -> bytes:
        """Retrieve image bytes from Cloudinary HTTPS URL, memory store, or legacy safe path."""
        if not uri:
            raise NotFoundAppError("Image is not available yet.")

        if uri.startswith("memory://"):
            data = _MEMORY_STORE.get(uri)
            if data is None:
                raise NotFoundAppError("Mock image data no longer exists in memory.")
            return data

        if uri.startswith("https://") or uri.startswith("http://"):
            parsed = urlparse(uri)
            host = (parsed.hostname or "").lower()
            if not (host == "res.cloudinary.com" or host.endswith(".cloudinary.com")):
                raise ValidationAppError("Refusing to fetch image from untrusted host.")
            try:
                async with httpx.AsyncClient(timeout=30.0, follow_redirects=True) as client:
                    resp = await client.get(uri)
                    resp.raise_for_status()
                    return resp.content
            except Exception as exc:
                logger.error("Failed to fetch image from Cloudinary URL: %s", exc)
                raise AppError(
                    f"Failed to download image from Cloudinary: {exc}",
                    user_message="Could not retrieve stored image from Cloudinary.",
                    category=ErrorCategory.STORAGE_ERROR,
                    status_code=502,
                ) from exc

        # Legacy local path fallback (strictly bounded within configured storage_path)
        base_dir = self.settings.storage_path
        safe_path = ensure_within_directory(base_dir, Path(uri))
        if not safe_path.exists() or not safe_path.is_file():
            raise NotFoundAppError("Image file does not exist.")
        return safe_path.read_bytes()

    async def create_zip_bytes(self, image_entries: list[tuple[int, str]]) -> bytes:
        """Fetch completed slide images and build a ZIP archive strictly in memory."""
        if not image_entries:
            raise ValidationAppError("No completed images available to package as ZIP.")

        sorted_entries = sorted(image_entries, key=lambda x: x[0])
        fetched = await asyncio.gather(
            *(self.fetch_image_bytes(uri) for _, uri in sorted_entries)
        )

        buf = io.BytesIO()
        with zipfile.ZipFile(buf, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
            for (slide_num, _), data in zip(sorted_entries, fetched):
                zf.writestr(f"slide_{slide_num:02d}.png", data)
        return buf.getvalue()

    async def delete_generation_assets(self, generation_id: str) -> None:
        """Delete stored assets for a generation from Cloudinary or memory store (best-effort)."""
        safe_gen = sanitize_filename(generation_id, fallback_prefix="gen")
        prefix_mem = f"memory://{safe_gen}/"
        for key in [k for k in _MEMORY_STORE if k.startswith(prefix_mem)]:
            _MEMORY_STORE.pop(key, None)

        if self.settings.dev_mock_mode and not self.settings.has_cloudinary_config:
            return
        if not self.settings.has_cloudinary_config:
            return

        cloud_name, api_key, api_secret = self._resolve_cloudinary_credentials()
        base_folder = sanitize_filename(
            self.settings.cloudinary_folder or "instagram_agent",
            fallback_prefix="instagram_agent",
        )
        folder_prefix = f"{base_folder}/{safe_gen}"

        def _do_delete() -> None:
            cloudinary.config(
                cloud_name=cloud_name,
                api_key=api_key,
                api_secret=api_secret,
                secure=True,
            )
            cloudinary.api.delete_resources_by_prefix(f"{folder_prefix}/")
            try:
                cloudinary.api.delete_folder(folder_prefix)
            except Exception:
                pass

        try:
            await asyncio.to_thread(_do_delete)
        except Exception as exc:
            logger.warning("Best-effort Cloudinary cleanup failed for %s: %s", safe_gen, exc)
