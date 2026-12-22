"""Model-agnostic image generation service with Google AI adapters and bounded concurrency."""

import asyncio
import io
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from google import genai
from google.genai import types
from PIL import Image, ImageDraw

from app.config import Settings, get_settings
from app.services.genai_client import create_genai_client
from app.services.storage_service import StorageService
from app.utils.cost_logger import log_ai_cost
from app.utils.errors import (
    AIAPIError,
    ConfigurationAppError,
    ErrorCategory,
    classify_genai_error,
)
from app.utils.logging import get_logger

logger = get_logger(__name__)


@dataclass(frozen=True)
class ModelCapabilities:
    """Declares what a specific image generation model adapter supports."""

    adapter_name: str
    supports_reference_images: bool
    supported_aspect_ratios: tuple[str, ...]


@dataclass
class ImageGenerationRequestPayload:
    """Normalized request built for the selected image model adapter."""

    generation_id: str
    slide_number: int
    prompt: str
    negative_prompt: str
    aspect_ratio: str
    target_width: int
    target_height: int
    reference_images_bytes: list[bytes] = field(default_factory=list)
    reference_labels: list[str] = field(default_factory=list)
    reference_paths: list[Path] = field(default_factory=list)

    @property
    def has_references(self) -> bool:
        return bool(self.reference_images_bytes or self.reference_paths)


class BaseImageModelAdapter(ABC):
    """Abstract adapter isolating SDK/model-specific image generation details."""

    @property
    @abstractmethod
    def capabilities(self) -> ModelCapabilities:
        ...

    @abstractmethod
    async def generate(self, payload: ImageGenerationRequestPayload, model_id: str) -> bytes:
        ...


class GeminiFlashImageAdapter(BaseImageModelAdapter):
    """Adapter for Gemini native image generation models (e.g., gemini-2.5-flash-image, gemini-3.1-flash-image)."""

    def __init__(self, client: genai.Client) -> None:
        self.client = client

    @property
    def capabilities(self) -> ModelCapabilities:
        return ModelCapabilities(
            adapter_name="gemini_native_image",
            supports_reference_images=True,
            supported_aspect_ratios=("1:1", "3:4", "4:3", "4:5", "5:4", "9:16", "16:9"),
        )

    async def generate(self, payload: ImageGenerationRequestPayload, model_id: str) -> bytes:
        contents: list[Any] = []
        opened_refs: list[Image.Image] = []
        try:
            use_labels = len(payload.reference_labels) == len(
                payload.reference_images_bytes
            ) and bool(payload.reference_labels)
            for idx, raw in enumerate(payload.reference_images_bytes):
                img = Image.open(io.BytesIO(raw))
                img.load()
                opened_refs.append(img)
                if use_labels:
                    contents.append(payload.reference_labels[idx])
                contents.append(img)

            for ref_path in payload.reference_paths:
                img = Image.open(ref_path)
                img.load()
                opened_refs.append(img)
                contents.append(img)

            full_prompt = payload.prompt
            if payload.negative_prompt:
                full_prompt = f"{full_prompt}\nAvoid: {payload.negative_prompt}"
            contents.append(full_prompt)

            image_cfg = types.ImageConfig(aspect_ratio=payload.aspect_ratio)
            config = types.GenerateContentConfig(
                response_modalities=["IMAGE"],
                image_config=image_cfg,
            )

            response = await self.client.aio.models.generate_content(
                model=model_id,
                contents=contents,
                config=config,
            )
            log_ai_cost(
                response,
                model=model_id,
                call_type="image",
                generation_id=payload.generation_id,
                slide_number=payload.slide_number,
            )

            return self._extract_image_bytes(response)
        finally:
            for img in opened_refs:
                img.close()

    @staticmethod
    def _extract_image_bytes(response: Any) -> bytes:
        candidates = getattr(response, "candidates", None) or []
        if not candidates:
            prompt_feedback = getattr(response, "prompt_feedback", None)
            if prompt_feedback:
                raise AIAPIError(
                    f"Image prompt blocked: {prompt_feedback}",
                    user_message="Image generation was blocked by safety filters.",
                    category=ErrorCategory.SAFETY_REJECTION,
                    retryable=False,
                    status_code=422,
                )
            raise AIAPIError(
                "No candidates returned from image generation model.",
                user_message="Image model returned an empty response.",
                category=ErrorCategory.INVALID_RESPONSE,
                retryable=True,
            )

        candidate = candidates[0]
        finish_reason = str(getattr(candidate, "finish_reason", "") or "")
        if "SAFETY" in finish_reason.upper() or "PROHIBITED" in finish_reason.upper():
            raise AIAPIError(
                f"Image generation blocked by safety filter ({finish_reason}).",
                user_message="Image generation was rejected by safety filters.",
                category=ErrorCategory.SAFETY_REJECTION,
                retryable=False,
                status_code=422,
            )

        content = getattr(candidate, "content", None)
        parts = getattr(content, "parts", None) or []
        for part in parts:
            inline_data = getattr(part, "inline_data", None)
            if inline_data and getattr(inline_data, "data", None):
                return bytes(inline_data.data)

        raise AIAPIError(
            "Image generation response did not contain inline image bytes.",
            user_message="Model returned text instead of an image.",
            category=ErrorCategory.INVALID_RESPONSE,
            retryable=True,
        )


class ImagenAdapter(BaseImageModelAdapter):
    """Adapter for standalone Imagen models (e.g., imagen-3.0-generate-002)."""

    def __init__(self, client: genai.Client) -> None:
        self.client = client

    @property
    def capabilities(self) -> ModelCapabilities:
        return ModelCapabilities(
            adapter_name="imagen",
            supports_reference_images=False,
            supported_aspect_ratios=("1:1", "3:4", "4:3", "9:16", "16:9"),
        )

    async def generate(self, payload: ImageGenerationRequestPayload, model_id: str) -> bytes:
        if payload.has_references:
            raise AIAPIError(
                f"Model '{model_id}' does not support direct reference image inputs via generate_images.",
                user_message=(
                    f"The configured image model '{model_id}' does not support direct reference-image "
                    "inputs. Use a Gemini Flash Image model (e.g., gemini-2.5-flash-image) for reference workflows."
                ),
                category=ErrorCategory.UNSUPPORTED_PARAMETER,
                retryable=False,
                status_code=400,
            )

        aspect = (
            payload.aspect_ratio
            if payload.aspect_ratio in self.capabilities.supported_aspect_ratios
            else ("3:4" if payload.aspect_ratio == "4:5" else "9:16")
        )
        config = types.GenerateImagesConfig(
            number_of_images=1,
            aspect_ratio=aspect,
            negative_prompt=payload.negative_prompt or None,
            output_mime_type="image/png",
        )
        response = await self.client.aio.models.generate_images(
            model=model_id,
            prompt=payload.prompt,
            config=config,
        )
        generated = getattr(response, "generated_images", None) or []
        if not generated or not getattr(generated[0], "image", None):
            raise AIAPIError(
                "Imagen response contained no generated images.",
                user_message="Imagen did not return an image.",
                category=ErrorCategory.INVALID_RESPONSE,
                retryable=True,
            )
        image_bytes = getattr(generated[0].image, "image_bytes", None)
        if not image_bytes:
            raise AIAPIError(
                "Imagen image object lacked image_bytes.",
                user_message="Imagen returned an unreadable image payload.",
                category=ErrorCategory.INVALID_RESPONSE,
                retryable=True,
            )
        return bytes(image_bytes)


class MockImageModelAdapter(BaseImageModelAdapter):
    """Development-only adapter that renders clearly labeled synthetic studio artwork."""

    @property
    def capabilities(self) -> ModelCapabilities:
        return ModelCapabilities(
            adapter_name="dev_mock_image",
            supports_reference_images=True,
            supported_aspect_ratios=("4:5", "9:16", "1:1"),
        )

    async def generate(self, payload: ImageGenerationRequestPayload, model_id: str) -> bytes:
        await asyncio.sleep(0.2)
        w, h = payload.target_width, payload.target_height
        img = Image.new("RGB", (w, h), (18, 22, 30))
        draw = ImageDraw.Draw(img)

        accent_shift = (payload.slide_number * 29) % 90
        for y in range(h):
            ratio = y / max(h - 1, 1)
            r = int(16 + ratio * (22 + accent_shift // 3))
            g = int(20 + ratio * 28)
            b = int(32 + (1 - ratio) * 44)
            draw.line([(0, y), (w, y)], fill=(r, g, b))

        cx = int(w * (0.25 + ((payload.slide_number * 17) % 50) / 100.0))
        cy = int(h * 0.42)
        radius = int(min(w, h) * 0.28)
        draw.ellipse(
            [cx - radius, cy - radius, cx + radius, cy + radius],
            outline=(234, 150, 72),
            width=4,
        )
        draw.ellipse(
            [cx - radius // 2, cy - radius // 2, cx + radius // 2, cy + radius // 2],
            fill=(38, 46, 62),
        )

        draw.text((24, h - 32), f"DEV MOCK ARTWORK • SLIDE {payload.slide_number}", fill=(160, 170, 185))

        buf = io.BytesIO()
        img.save(buf, format="PNG")
        return buf.getvalue()


class ImageGenerationService:
    """Orchestrates model adapter selection, reference attachment, concurrency, and retries."""

    def __init__(
        self,
        storage: StorageService | None = None,
        settings: Settings | None = None,
    ) -> None:
        self.settings = settings or get_settings()
        self.storage = storage or StorageService(self.settings)
        self._client: genai.Client | None = None
        self._semaphore = asyncio.Semaphore(self.settings.max_concurrent_image_generations)

    def _get_client(self) -> genai.Client:
        if self._client is None:
            self._client = create_genai_client(self.settings)
        return self._client

    def select_adapter(self, model_id: str | None = None) -> BaseImageModelAdapter:
        """Select the proper model adapter based on configured model ID and dev mode."""
        if self.settings.dev_mock_mode:
            return MockImageModelAdapter()

        target = (model_id or self.settings.image_model).strip().lower()
        if not target:
            raise ConfigurationAppError(
                "IMAGE_MODEL is empty.",
                user_message="IMAGE_MODEL is not configured in backend/.env.",
                category=ErrorCategory.INVALID_MODEL,
            )

        client = self._get_client()
        if target.startswith("imagen"):
            return ImagenAdapter(client)
        if "gemini" in target:
            return GeminiFlashImageAdapter(client)

        raise ConfigurationAppError(
            f"Unsupported image model family '{model_id or self.settings.image_model}'.",
            user_message=(
                f"Configured IMAGE_MODEL '{model_id or self.settings.image_model}' is not supported. "
                "Use a supported Gemini image model (e.g., gemini-2.5-flash-image) or Imagen model."
            ),
            category=ErrorCategory.INVALID_MODEL,
        )

    def build_request(
        self,
        *,
        generation_id: str,
        slide_number: int,
        prompt: str,
        negative_prompt: str,
        aspect_ratio: str,
        target_width: int,
        target_height: int,
        reference_images_bytes: list[bytes] | None = None,
        reference_labels: list[str] | None = None,
        reference_paths: list[Path] | None = None,
    ) -> ImageGenerationRequestPayload:
        """Construct normalized image generation payload."""
        refs_paths = self.attach_references(reference_paths or [])
        return ImageGenerationRequestPayload(
            generation_id=generation_id,
            slide_number=slide_number,
            prompt=prompt,
            negative_prompt=negative_prompt,
            aspect_ratio=aspect_ratio,
            target_width=target_width,
            target_height=target_height,
            reference_images_bytes=list(reference_images_bytes or []),
            reference_labels=list(reference_labels or []),
            reference_paths=refs_paths,
        )

    @staticmethod
    def attach_references(reference_paths: list[Path]) -> list[Path]:
        """Filter existing, readable local reference paths."""
        return [p for p in reference_paths if p.exists() and p.is_file()]

    @staticmethod
    def process_response(raw_bytes: bytes) -> bytes:
        """Validate returned bytes are a readable image and normalize to PNG."""
        try:
            with Image.open(io.BytesIO(raw_bytes)) as img:
                rgb = img.convert("RGB")
                out = io.BytesIO()
                rgb.save(out, format="PNG")
                return out.getvalue()
        except Exception as exc:
            raise AIAPIError(
                f"Failed to parse generated image bytes: {exc}",
                user_message="Generated image payload could not be parsed.",
                category=ErrorCategory.INVALID_RESPONSE,
                retryable=True,
            ) from exc

    @staticmethod
    def handle_errors(exc: Exception, model_id: str) -> AIAPIError:
        """Classify exceptions cleanly without exposing raw stack traces."""
        if isinstance(exc, ConfigurationAppError):
            return AIAPIError(
                exc.message,
                user_message=exc.user_message,
                category=exc.category,
                retryable=False,
                status_code=exc.status_code,
            )
        return classify_genai_error(exc, model_name=model_id)

    async def generate(
        self,
        payload: ImageGenerationRequestPayload,
        *,
        model_id: str | None = None,
    ) -> bytes:
        """Generate a single slide image in memory using bounded concurrency and smart retries."""
        target_model = (model_id or self.settings.image_model).strip()
        adapter = self.select_adapter(target_model)

        if payload.has_references and not adapter.capabilities.supports_reference_images:
            raise AIAPIError(
                f"Model '{target_model}' does not support direct reference images.",
                user_message=(
                    f"Selected image model '{target_model}' does not support direct reference-image "
                    "inputs. Switch IMAGE_MODEL to a Gemini image model or remove reference images."
                ),
                category=ErrorCategory.UNSUPPORTED_PARAMETER,
                retryable=False,
                status_code=400,
            )

        max_retries = self.settings.max_api_retries
        async with self._semaphore:
            for attempt in range(max_retries + 1):
                try:
                    raw_bytes = await adapter.generate(payload, target_model)
                    return self.process_response(raw_bytes)
                except Exception as exc:
                    classified = self.handle_errors(exc, target_model)
                    logger.warning(
                        "Image generation failed (gen=%s, slide=%d, attempt=%d/%d, category=%s): %s",
                        payload.generation_id,
                        payload.slide_number,
                        attempt + 1,
                        max_retries + 1,
                        classified.category.value,
                        classified.message,
                    )
                    if not classified.retryable or attempt >= max_retries:
                        raise classified from exc
                    await asyncio.sleep(2.0 * (2**attempt))

        raise AIAPIError(
            "Image generation exhausted retries.",
            user_message="Image generation failed after retries.",
            category=ErrorCategory.UNKNOWN,
            retryable=False,
        )
