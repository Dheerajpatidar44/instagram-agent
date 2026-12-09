"""Compositor service orchestrating Pillow layout rendering."""

from pathlib import Path

from app.config import Settings, get_settings
from app.image_processing.layouts import CompositionResult
from app.image_processing.renderer import ImageRenderer
from app.schemas.content_plan import ContentPlan, SlidePlan
from app.schemas.design_system import DesignSystem
from app.schemas.visual_plan import SlideVisualPlan, TextSafeArea
from app.services.storage_service import StorageService
from app.utils.logging import get_logger

logger = get_logger(__name__)


class CompositorService:
    """Finalizes generated images to exact dimensions (with optional programmatic layout helper)."""

    def __init__(
        self,
        storage: StorageService | None = None,
        settings: Settings | None = None,
    ) -> None:
        self.settings = settings or get_settings()
        self.storage = storage or StorageService(self.settings)

    def finalize_slide_bytes(
        self,
        *,
        raw_bytes: bytes,
        slide_number: int,
        target_width: int,
        target_height: int,
        content_type: str | None = None,
        logo_bottom_margin_px: int | None = None,
    ) -> bytes:
        """Resize/fit native AI artwork bytes and stamp brand logo on Stories only."""
        logo_path: Path | None = None
        if content_type == "story" and self.settings.story_brand_logo_enabled:
            logo_path = self.settings.resolve_story_brand_logo_path()
            if logo_path is None:
                logger.warning(
                    "Story brand logo enabled but file not found: %s",
                    self.settings.story_brand_logo_path,
                )

        effective_margin = (
            logo_bottom_margin_px
            if logo_bottom_margin_px is not None
            else self.settings.story_brand_logo_bottom_margin_px
        )
        return ImageRenderer.finalize_dimensions_bytes(
            raw_bytes=raw_bytes,
            slide_number=slide_number,
            target_width=target_width,
            target_height=target_height,
            logo_path=logo_path,
            logo_width_ratio=self.settings.story_brand_logo_width_ratio,
            logo_bottom_margin_px=effective_margin,
        )

    def finalize_slide_image(
        self,
        *,
        generation_id: str,
        generated_image_path: Path,
        slide_number: int,
        target_width: int,
        target_height: int,
    ) -> tuple[Path, CompositionResult]:
        """Resize/fit native AI artwork to exact Instagram output dimensions without adding text overlays."""
        output_path = self.storage.final_image_path(generation_id, slide_number)
        result = ImageRenderer.finalize_dimensions(
            generated_image_path=generated_image_path,
            output_path=output_path,
            slide_number=slide_number,
            target_width=target_width,
            target_height=target_height,
        )
        return output_path, result

    def compose_slide(
        self,
        *,
        generation_id: str,
        generated_image_path: Path,
        slide_plan: SlidePlan,
        visual_plan: SlideVisualPlan,
        content_plan: ContentPlan,
        design_system: DesignSystem,
        target_width: int,
        target_height: int,
        font_scale: float = 1.0,
        force_safe_area: TextSafeArea | None = None,
    ) -> tuple[Path, CompositionResult]:
        output_path = self.storage.final_image_path(
            generation_id, slide_plan.slide_number
        )
        result = ImageRenderer.compose_slide(
            generated_image_path=generated_image_path,
            output_path=output_path,
            slide=slide_plan,
            total_slides=content_plan.total_slides,
            design_system=design_system,
            layout_type=visual_plan.layout_type,
            text_safe_area=visual_plan.text_safe_area,
            target_width=target_width,
            target_height=target_height,
            brand_name=content_plan.brand_name,
            font_scale=font_scale,
            force_safe_area=force_safe_area,
        )
        return output_path, result
