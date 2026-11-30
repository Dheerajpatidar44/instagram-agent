"""Font loading, dynamic text wrapping, and overflow-safe text fitting."""

from dataclasses import dataclass
from pathlib import Path

from PIL import ImageDraw, ImageFont

FONT_CANDIDATES_BOLD = [
    "C:/Windows/Fonts/segoeuib.ttf",
    "C:/Windows/Fonts/bahnschrift.ttf",
    "C:/Windows/Fonts/arialbd.ttf",
    "C:/Windows/Fonts/calibrib.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
    "/System/Library/Fonts/Helvetica.ttc",
]

FONT_CANDIDATES_REGULAR = [
    "C:/Windows/Fonts/segoeui.ttf",
    "C:/Windows/Fonts/arial.ttf",
    "C:/Windows/Fonts/calibri.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
    "/System/Library/Fonts/Helvetica.ttc",
]


@dataclass
class FittedTextBlock:
    """Result of dynamically fitting text inside a bounding box."""

    font: ImageFont.FreeTypeFont | ImageFont.ImageFont
    lines: list[str]
    line_height: int
    total_height: int
    font_size: int


def load_font(size: int, *, bold: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    """Load a crisp TrueType font with sensible cross-platform fallbacks."""
    candidates = FONT_CANDIDATES_BOLD if bold else FONT_CANDIDATES_REGULAR
    for candidate in candidates:
        path = Path(candidate)
        if path.exists():
            try:
                return ImageFont.truetype(str(path), size=size)
            except OSError:
                continue

    # Pillow 10+ supports sized default font
    try:
        return ImageFont.load_default(size=size)
    except TypeError:
        return ImageFont.load_default()


def wrap_text(
    draw: ImageDraw.ImageDraw,
    text: str,
    font: ImageFont.FreeTypeFont | ImageFont.ImageFont,
    max_width: int,
) -> list[str]:
    """Wrap text into lines that strictly fit within max_width pixels."""
    cleaned = " ".join((text or "").strip().split())
    if not cleaned:
        return []

    words = cleaned.split(" ")
    lines: list[str] = []
    current = ""

    for word in words:
        candidate = f"{current} {word}".strip()
        bbox = draw.textbbox((0, 0), candidate, font=font)
        width = bbox[2] - bbox[0]
        if width <= max_width:
            current = candidate
        else:
            if current:
                lines.append(current)
            # If a single word is wider than max_width, break it gracefully
            word_bbox = draw.textbbox((0, 0), word, font=font)
            if (word_bbox[2] - word_bbox[0]) > max_width:
                chunk = ""
                for ch in word:
                    test = chunk + ch
                    tb = draw.textbbox((0, 0), test, font=font)
                    if (tb[2] - tb[0]) <= max_width or not chunk:
                        chunk = test
                    else:
                        lines.append(chunk)
                        chunk = ch
                current = chunk
            else:
                current = word

    if current:
        lines.append(current)
    return lines


def fit_text_block(
    draw: ImageDraw.ImageDraw,
    text: str,
    *,
    max_width: int,
    max_height: int,
    start_size: int,
    min_size: int = 20,
    bold: bool = True,
    line_spacing_ratio: float = 1.22,
) -> FittedTextBlock:
    """Iteratively shrink font size until wrapped text fits inside max_width x max_height."""
    cleaned = " ".join((text or "").strip().split())
    if not cleaned:
        font = load_font(start_size, bold=bold)
        return FittedTextBlock(font=font, lines=[], line_height=0, total_height=0, font_size=start_size)

    for size in range(start_size, min_size - 1, -2):
        font = load_font(size, bold=bold)
        lines = wrap_text(draw, cleaned, font, max_width)
        sample_bbox = draw.textbbox((0, 0), "Ag", font=font)
        glyph_h = max(size, sample_bbox[3] - sample_bbox[1])
        line_height = int(round(glyph_h * line_spacing_ratio))
        total_height = len(lines) * line_height
        if total_height <= max_height:
            return FittedTextBlock(
                font=font,
                lines=lines,
                line_height=line_height,
                total_height=total_height,
                font_size=size,
            )

    # Fallback at min_size with truncation ellipsis if extraordinarily verbose
    font = load_font(min_size, bold=bold)
    lines = wrap_text(draw, cleaned, font, max_width)
    sample_bbox = draw.textbbox((0, 0), "Ag", font=font)
    glyph_h = max(min_size, sample_bbox[3] - sample_bbox[1])
    line_height = int(round(glyph_h * line_spacing_ratio))
    max_lines = max(1, max_height // max(1, line_height))
    if len(lines) > max_lines:
        lines = lines[:max_lines]
        if len(lines[-1]) > 3:
            lines[-1] = lines[-1][:-3].rstrip() + "..."
    total_height = len(lines) * line_height
    return FittedTextBlock(
        font=font,
        lines=lines,
        line_height=line_height,
        total_height=total_height,
        font_size=min_size,
    )
