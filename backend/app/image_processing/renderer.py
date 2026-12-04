"""High-level Pillow composition renderer."""

import io
from pathlib import Path

from PIL import Image

from app.image_processing.layouts import (
    CompositionContext,
    CompositionResult,
    render_layout,
)
from app.image_processing.utils import fit_cover
from app.schemas.content_plan import SlidePlan
from app.schemas.design_system import DesignSystem
from app.schemas.visual_plan import LayoutType, TextSafeArea
from app.utils.errors import ImageProcessingError


class ImageRenderer:
    """Renders final Instagram slide images (native dimension-fit or optional typography overlay)."""

    @staticmethod
    def finalize_dimensions_bytes(
        *,
        raw_bytes: bytes,
        slide_number: int,
        target_width: int,
        target_height: int,
    ) -> bytes:
        """Fit native AI-generated image bytes cleanly to exact Instagram dimensions in memory."""
        try:
            with Image.open(io.BytesIO(raw_bytes)) as artwork:
                artwork.load()
                fitted = fit_cover(artwork, target_width, target_height).convert("RGB")
                out = io.BytesIO()
                fitted.save(out, format="PNG", compress_level=3)
                return out.getvalue()
        except Exception as exc:
            raise ImageProcessingError(
                f"Failed to finalize dimensions for slide {slide_number}: {exc}",
                user_message=f"Could not finalize slide {slide_number}.",
            ) from exc

    @staticmethod
    def finalize_dimensions(
        *,
        generated_image_path: Path,
        output_path: Path,
        slide_number: int,
        target_width: int,
        target_height: int,
    ) -> CompositionResult:
        """Fit native AI-generated image cleanly to exact Instagram dimensions without overlays."""
        try:
            with Image.open(generated_image_path) as artwork:
                artwork.load()
                fitted = fit_cover(artwork, target_width, target_height).convert("RGB")
                output_path.parent.mkdir(parents=True, exist_ok=True)
                fitted.save(output_path, format="PNG", optimize=True)
                return CompositionResult(image=fitted, text_boxes=[])
        except Exception as exc:
            raise ImageProcessingError(
                f"Failed to finalize dimensions for slide {slide_number}: {exc}",
                user_message=f"Could not finalize slide {slide_number}.",
            ) from exc

    @staticmethod
    def compose_slide(
        *,
        generated_image_path: Path,
        output_path: Path,
        slide: SlidePlan,
        total_slides: int,
        design_system: DesignSystem,
        layout_type: LayoutType,
        text_safe_area: TextSafeArea,
        target_width: int,
        target_height: int,
        brand_name: str | None = None,
        font_scale: float = 1.0,
        force_safe_area: TextSafeArea | None = None,
    ) -> CompositionResult:
        try:
            with Image.open(generated_image_path) as artwork:
                artwork.load()
                ctx = CompositionContext(
                    artwork=artwork,
                    slide=slide,
                    total_slides=total_slides,
                    design_system=design_system,
                    layout_type=layout_type,
                    text_safe_area=text_safe_area,
                    target_width=target_width,
                    target_height=target_height,
                    brand_name=brand_name,
                    font_scale=font_scale,
                    force_safe_area=force_safe_area,
                )
                result = render_layout(ctx)
                output_path.parent.mkdir(parents=True, exist_ok=True)
                result.image.save(output_path, format="PNG", optimize=True)
                return result
        except Exception as exc:
            raise ImageProcessingError(
                f"Failed to compose slide {slide.slide_number}: {exc}",
                user_message=f"Could not compose final slide {slide.slide_number}.",
            ) from exc
