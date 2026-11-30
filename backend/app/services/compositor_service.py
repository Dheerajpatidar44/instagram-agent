"""Compositor service orchestrating Pillow layout rendering."""

from pathlib import Path

from app.config import Settings, get_settings
from app.image_processing.layouts import CompositionResult
from app.image_processing.renderer import ImageRenderer
from app.schemas.content_plan import ContentPlan, SlidePlan
from app.schemas.design_system import DesignSystem
from app.schemas.visual_plan import SlideVisualPlan, TextSafeArea
from app.services.storage_service import StorageService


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
    ) -> bytes:
        """Resize/fit native AI artwork bytes to exact Instagram dimensions in memory."""
        return ImageRenderer.finalize_dimensions_bytes(
            raw_bytes=raw_bytes,
            slide_number=slide_number,
            target_width=target_width,
            target_height=target_height,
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
