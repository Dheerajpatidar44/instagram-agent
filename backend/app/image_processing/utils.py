"""Color, contrast, resizing, and gradient overlay helpers for Pillow composition."""

import re
from PIL import Image, ImageDraw

_HEX_RE = re.compile(r"^#?([0-9a-fA-F]{6})$")


def parse_hex_color(value: str, fallback: tuple[int, int, int] = (24, 24, 27)) -> tuple[int, int, int]:
    """Parse '#RRGGBB' into an (R, G, B) tuple with safe fallback."""
    match = _HEX_RE.match((value or "").strip())
    if not match:
        return fallback
    hex_digits = match.group(1)
    return (
        int(hex_digits[0:2], 16),
        int(hex_digits[2:4], 16),
        int(hex_digits[4:6], 16),
    )


def relative_luminance(rgb: tuple[int, int, int]) -> float:
    """Compute WCAG relative luminance for an RGB color."""
    def _chan(c: int) -> float:
        s = c / 255.0
        return s / 12.92 if s <= 0.03928 else ((s + 0.055) / 1.055) ** 2.4

    r, g, b = rgb
    return 0.2126 * _chan(r) + 0.7152 * _chan(g) + 0.0722 * _chan(b)


def contrast_ratio(fg: tuple[int, int, int], bg: tuple[int, int, int]) -> float:
    """Compute WCAG contrast ratio between two RGB colors."""
    l1 = relative_luminance(fg)
    l2 = relative_luminance(bg)
    lighter, darker = max(l1, l2), min(l1, l2)
    return (lighter + 0.05) / (darker + 0.05)


def ensure_readable_text_color(
    preferred_fg: tuple[int, int, int],
    backdrop: tuple[int, int, int],
    min_ratio: float = 4.5,
) -> tuple[int, int, int]:
    """Return preferred_fg if contrast is sufficient, otherwise pick crisp light or dark ink."""
    if contrast_ratio(preferred_fg, backdrop) >= min_ratio:
        return preferred_fg
    white = (250, 250, 252)
    dark = (18, 20, 24)
    return white if contrast_ratio(white, backdrop) >= contrast_ratio(dark, backdrop) else dark


def fit_cover(image: Image.Image, target_w: int, target_h: int) -> Image.Image:
    """Resize and center-crop an image to fill (target_w, target_h) without aspect distortion."""
    src = image.convert("RGBA")
    src_w, src_h = src.size
    if src_w == 0 or src_h == 0:
        return Image.new("RGBA", (target_w, target_h), (20, 22, 28, 255))

    scale = max(target_w / src_w, target_h / src_h)
    new_w = max(target_w, int(round(src_w * scale)))
    new_h = max(target_h, int(round(src_h * scale)))
    resized = src.resize((new_w, new_h), Image.Resampling.LANCZOS)

    left = (new_w - target_w) // 2
    top = (new_h - target_h) // 2
    return resized.crop((left, top, left + target_w, top + target_h))


def create_gradient_scrim(
    width: int,
    height: int,
    *,
    direction: str = "bottom",
    color: tuple[int, int, int] = (12, 14, 18),
    max_alpha: int = 225,
) -> Image.Image:
    """Create an RGBA directional gradient overlay for text legibility."""
    scrim = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    draw = ImageDraw.Draw(scrim)
    r, g, b = color

    if direction == "bottom":
        start_y = int(height * 0.35)
        span = max(1, height - start_y)
        for y in range(start_y, height):
            t = ((y - start_y) / span) ** 1.25
            alpha = int(max_alpha * t)
            draw.line([(0, y), (width, y)], fill=(r, g, b, alpha))
    elif direction == "top":
        end_y = int(height * 0.62)
        span = max(1, end_y)
        for y in range(0, end_y):
            t = (1.0 - (y / span)) ** 1.25
            alpha = int(max_alpha * t)
            draw.line([(0, y), (width, y)], fill=(r, g, b, alpha))
    elif direction == "full":
        overlay = Image.new("RGBA", (width, height), (r, g, b, int(max_alpha * 0.68)))
        return overlay
    else:
        # top_and_bottom
        top_end = int(height * 0.38)
        bot_start = int(height * 0.56)
        for y in range(0, top_end):
            t = (1.0 - (y / max(1, top_end))) ** 1.2
            draw.line([(0, y), (width, y)], fill=(r, g, b, int(max_alpha * 0.85 * t)))
        for y in range(bot_start, height):
            t = ((y - bot_start) / max(1, height - bot_start)) ** 1.2
            draw.line([(0, y), (width, y)], fill=(r, g, b, int(max_alpha * t)))

    return scrim


def rounded_rectangle_mask(width: int, height: int, radius: int) -> Image.Image:
    """Create an antialiased-style rounded mask."""
    mask = Image.new("L", (width, height), 0)
    draw = ImageDraw.Draw(mask)
    draw.rounded_rectangle([0, 0, width - 1, height - 1], radius=radius, fill=255)
    return mask
