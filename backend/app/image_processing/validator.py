"""Python image integrity, dimension, and text-boundary validation service."""

from dataclasses import dataclass, field
import io
from pathlib import Path

from PIL import Image, ImageStat, UnidentifiedImageError

from app.image_processing.layouts import TextBoxRecord

SUPPORTED_PIL_FORMATS = {"PNG", "JPEG", "WEBP"}


@dataclass
class ImageValidationResult:
    """Validation outcome for a single final composed image."""

    slide_number: int
    passed: bool
    errors: list[str] = field(default_factory=list)
    width: int = 0
    height: int = 0
    file_size_bytes: int = 0


class ImageValidator:
    """Validates output images before AI quality review and user download."""

    @staticmethod
    def validate_image_bytes(
        *,
        slide_number: int,
        image_bytes: bytes,
        expected_width: int,
        expected_height: int,
        text_boxes: list[TextBoxRecord] | None = None,
        min_bytes: int = 4096,
    ) -> ImageValidationResult:
        errors: list[str] = []
        file_size = len(image_bytes or b"")
        if file_size < min_bytes:
            errors.append(
                f"Output image file size ({file_size} bytes) is unexpectedly small."
            )

        width, height = 0, 0
        try:
            with Image.open(io.BytesIO(image_bytes)) as img:
                img.verify()
            with Image.open(io.BytesIO(image_bytes)) as img:
                img.load()
                if img.format not in SUPPORTED_PIL_FORMATS:
                    errors.append(f"Unsupported image format: {img.format}")
                width, height = img.size
                if width != expected_width or height != expected_height:
                    errors.append(
                        f"Dimensions {width}x{height} do not match expected {expected_width}x{expected_height}."
                    )
                stat = ImageStat.Stat(img.convert("RGB"))
                if all(sd < 0.5 for sd in stat.stddev):
                    errors.append("Image appears completely blank or uniform.")
        except (UnidentifiedImageError, OSError, ValueError) as exc:
            errors.append(f"Image is corrupted or unreadable: {exc}")

        if text_boxes and width > 0 and height > 0:
            for box in text_boxes:
                if (
                    box.left < 0
                    or box.top < 0
                    or box.right > width
                    or box.bottom > height
                ):
                    errors.append(
                        f"Text element '{box.label}' exceeds canvas bounds "
                        f"({box.left},{box.top},{box.right},{box.bottom}) for {width}x{height}."
                    )

        return ImageValidationResult(
            slide_number=slide_number,
            passed=len(errors) == 0,
            errors=errors,
            width=width,
            height=height,
            file_size_bytes=file_size,
        )

    @staticmethod
    def validate_image(
        *,
        slide_number: int,
        image_path: Path,
        expected_width: int,
        expected_height: int,
        text_boxes: list[TextBoxRecord] | None = None,
        min_bytes: int = 4096,
    ) -> ImageValidationResult:
        errors: list[str] = []

        if not image_path.exists() or not image_path.is_file():
            return ImageValidationResult(
                slide_number=slide_number,
                passed=False,
                errors=["Output image file does not exist."],
            )

        file_size = image_path.stat().st_size
        if file_size < min_bytes:
            errors.append(
                f"Output image file size ({file_size} bytes) is unexpectedly small."
            )

        width, height = 0, 0
        try:
            with Image.open(image_path) as img:
                img.verify()
            with Image.open(image_path) as img:
                img.load()
                if img.format not in SUPPORTED_PIL_FORMATS:
                    errors.append(f"Unsupported image format: {img.format}")
                width, height = img.size
                if width != expected_width or height != expected_height:
                    errors.append(
                        f"Dimensions {width}x{height} do not match expected {expected_width}x{expected_height}."
                    )
                # Ensure image is not completely blank / single uniform color
                stat = ImageStat.Stat(img.convert("RGB"))
                if all(sd < 0.5 for sd in stat.stddev):
                    errors.append("Image appears completely blank or uniform.")
        except (UnidentifiedImageError, OSError, ValueError) as exc:
            errors.append(f"Image is corrupted or unreadable: {exc}")

        if text_boxes and width > 0 and height > 0:
            for box in text_boxes:
                if (
                    box.left < 0
                    or box.top < 0
                    or box.right > width
                    or box.bottom > height
                ):
                    errors.append(
                        f"Text element '{box.label}' exceeds canvas bounds "
                        f"({box.left},{box.top},{box.right},{box.bottom}) for {width}x{height}."
                    )

        return ImageValidationResult(
            slide_number=slide_number,
            passed=len(errors) == 0,
            errors=errors,
            width=width,
            height=height,
            file_size_bytes=file_size,
        )
