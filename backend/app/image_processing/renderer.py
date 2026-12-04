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
    def stamp_brand_logo(
        base_image: Image.Image,
        *,
        logo_path: Path,
        width_ratio: float = 0.50,
        bottom_margin_px: int = 130,
    ) -> Image.Image:
        """Composite the exact brand logo centered inside the bottom Story safe zone."""
        base_rgba = base_image.convert("RGBA")
        base_w, base_h = base_rgba.size
        with Image.open(logo_path) as raw_logo:
            raw_logo.load()
            logo_rgba = raw_logo.convert("RGBA")
            target_logo_w = max(60, min(base_w - 40, int(round(base_w * width_ratio))))
            target_logo_h = max(
                20, int(round(logo_rgba.height * (target_logo_w / max(1, logo_rgba.width))))
            )
            resized_logo = logo_rgba.resize(
                (target_logo_w, target_logo_h), Image.Resampling.LANCZOS
            )

        scaled_margin = max(16, int(round(bottom_margin_px * (base_h / 1920.0))))
        x = max(0, (base_w - target_logo_w) // 2)
        y = max(16, base_h - target_logo_h - scaled_margin)
        base_rgba.alpha_composite(resized_logo, dest=(x, y))
        return base_rgba.convert("RGB")

    @staticmethod
    def finalize_dimensions_bytes(
        *,
        raw_bytes: bytes,
        slide_number: int,
        target_width: int,
        target_height: int,
        logo_path: Path | None = None,
        logo_width_ratio: float = 0.50,
        logo_bottom_margin_px: int = 130,
    ) -> bytes:
        """Fit native AI-generated image bytes cleanly to exact Instagram dimensions in memory."""
        try:
            with Image.open(io.BytesIO(raw_bytes)) as artwork:
                artwork.load()
                fitted = fit_cover(artwork, target_width, target_height).convert("RGB")
                if logo_path is not None and logo_path.is_file():
                    fitted = ImageRenderer.stamp_brand_logo(
                        fitted,
                        logo_path=logo_path,
                        width_ratio=logo_width_ratio,
                        bottom_margin_px=logo_bottom_margin_px,
                    )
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
