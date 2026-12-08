"""High-DPI 2-row comparison Carousel renderer matching the fixed-presenter X vs Checkmark format."""

import asyncio
import base64
import html
import io
import os
from typing import Iterable

from PIL import Image, ImageDraw, ImageFont

from app.config import Settings, get_settings
from app.image_processing.playwright_helper import render_html_to_png_bytes
from app.schemas.carousel_comparison import (
    CarouselDesignSpec,
    CarouselFontPair,
    ComparisonSlideItem,
)
from app.utils.errors import ConfigurationAppError, ErrorCategory
from app.utils.logging import get_logger

logger = get_logger(__name__)

_CAROUSEL_FONT_CSS: dict[CarouselFontPair, tuple[str, int]] = {
    "modern_sans": ('"Segoe UI", "Inter", "Plus Jakarta Sans", Arial, sans-serif', 800),
    "rounded_clean": ('"Nunito", "Poppins", "Segoe UI Rounded", "Trebuchet MS", Arial, sans-serif', 800),
    "editorial_serif": ('"Georgia", "Cambria", "Playfair Display", serif', 700),
    "condensed_tech": ('"Bahnschrift", "Oswald", "Segoe UI", sans-serif', 700),
    "geometric_bold": ('"Verdana", "Montserrat", "Segoe UI", sans-serif', 800),
}


def _build_mark_svgs(design: CarouselDesignSpec) -> tuple[str, str]:
    """Generate red X and green Checkmark SVGs driven cleanly by CarouselDesignSpec tokens."""
    w_col = html.escape(design.wrong_color or "#DC1414")
    r_col = html.escape(design.right_color or "#159A1A")
    stroke = max(10, min(34, design.icon_stroke_width))

    if design.icon_style == "badge_circle":
        x_svg = (
            f'<svg class="mark-svg" viewBox="0 0 120 120" xmlns="http://www.w3.org/2000/svg" aria-hidden="true">'
            f'<circle cx="60" cy="60" r="52" fill="{w_col}"/>'
            f'<path d="M38 38 L82 82 M82 38 L38 82" stroke="#FFFFFF" stroke-width="{max(10, min(18, stroke - 2))}" stroke-linecap="round" fill="none"/>'
            f"</svg>"
        )
        ok_svg = (
            f'<svg class="mark-svg" viewBox="0 0 120 120" xmlns="http://www.w3.org/2000/svg" aria-hidden="true">'
            f'<circle cx="60" cy="60" r="52" fill="{r_col}"/>'
            f'<path d="M34 62 L52 80 L86 42" stroke="#FFFFFF" stroke-width="{max(10, min(18, stroke - 2))}" stroke-linecap="round" stroke-linejoin="round" fill="none"/>'
            f"</svg>"
        )
        return x_svg, ok_svg

    if design.icon_style == "minimal_thin":
        thin_w = max(9, min(13, stroke - 5))
        x_svg = (
            f'<svg class="mark-svg" viewBox="0 0 120 120" xmlns="http://www.w3.org/2000/svg" aria-hidden="true">'
            f'<path d="M26 26 L94 94 M94 26 L26 94" stroke="{w_col}" stroke-width="{thin_w}" stroke-linecap="round" fill="none"/>'
            f"</svg>"
        )
        ok_svg = (
            f'<svg class="mark-svg" viewBox="0 0 120 120" xmlns="http://www.w3.org/2000/svg" aria-hidden="true">'
            f'<path d="M20 64 L48 92 L100 28" stroke="{r_col}" stroke-width="{thin_w + 1}" stroke-linecap="round" stroke-linejoin="round" fill="none"/>'
            f"</svg>"
        )
        return x_svg, ok_svg

    if design.icon_style == "bold_heavy":
        heavy = max(24, min(32, stroke + 6))
        x_svg = (
            f'<svg class="mark-svg" viewBox="0 0 120 120" xmlns="http://www.w3.org/2000/svg" aria-hidden="true">'
            f'<path d="M24 24 L96 96 M96 24 L24 96" stroke="{w_col}" stroke-width="{heavy}" stroke-linecap="round" fill="none"/>'
            f"</svg>"
        )
        ok_svg = (
            f'<svg class="mark-svg" viewBox="0 0 120 120" xmlns="http://www.w3.org/2000/svg" aria-hidden="true">'
            f'<path d="M18 62 L46 92 L102 24" stroke="{r_col}" stroke-width="{heavy}" stroke-linecap="round" stroke-linejoin="round" fill="none"/>'
            f"</svg>"
        )
        return x_svg, ok_svg

    # Default: classic_hand bold brush X + chunky rounded checkmark matching reference look
    x_svg = (
        f'<svg class="mark-svg" viewBox="0 0 120 120" xmlns="http://www.w3.org/2000/svg" aria-hidden="true">'
        f'<path d="M22 20 C44 43, 76 75, 100 100" stroke="{w_col}" stroke-width="{stroke}" stroke-linecap="round" fill="none"/>'
        f'<path d="M98 18 C72 47, 47 74, 18 100" stroke="{w_col}" stroke-width="{max(14, stroke - 1)}" stroke-linecap="round" fill="none"/>'
        f'<path d="M28 16 L94 94 M90 16 L24 94" stroke="{w_col}" stroke-width="5" stroke-linecap="round" opacity="0.55" fill="none"/>'
        f"</svg>"
    )
    ok_svg = (
        f'<svg class="mark-svg" viewBox="0 0 120 120" xmlns="http://www.w3.org/2000/svg" aria-hidden="true">'
        f'<path d="M16 62 L46 93 L104 22" stroke="{r_col}" stroke-width="{min(34, stroke + 5)}" stroke-linecap="round" stroke-linejoin="round" fill="none"/>'
        f"</svg>" 
    )
    return x_svg, ok_svg


def _bytes_to_png_data_uri(img_bytes: bytes) -> str:
    with Image.open(io.BytesIO(img_bytes)) as raw:
        raw.load()
        rgba = raw.convert("RGBA")
        out = io.BytesIO()
        rgba.save(out, format="PNG")
    return "data:image/png;base64," + base64.b64encode(out.getvalue()).decode("ascii")


def build_carousel_comparison_html(
    *,
    slide: ComparisonSlideItem,
    wrong_pose_data_uri: str,
    right_pose_data_uri: str,
    design_spec: CarouselDesignSpec | None = None,
    width: int = 1080,
    height: int = 1350,
) -> str:
    """Build crisp 2-row white comparison layout with fixed presenter cutouts, icons, and non-bold handle."""
    d = design_spec or CarouselDesignSpec()
    font_css, font_weight = _CAROUSEL_FONT_CSS.get(
        d.font_pair, _CAROUSEL_FONT_CSS["modern_sans"]
    )
    x_svg, ok_svg = _build_mark_svgs(d)
    wrong_esc = html.escape(slide.wrong_text.strip())
    right_esc = html.escape(slide.right_text.strip())
    handle_text = (d.footer_handle or "").strip()
    footer_size = max(20, min(54, getattr(d, "footer_size_px", 34)))
    footer_col = html.escape(getattr(d, "footer_color", "#111827") or "#111827")
    footer_html = (
        f'<div class="carousel-footer">{html.escape(handle_text)}</div>'
        if handle_text
        else ""
    )

    footer_reserve = (footer_size + 26) if handle_text else 20
    band_gap = 12
    band_h = (height - 32 - footer_reserve - band_gap) // 2
    base_font_px = max(34, min(84, d.font_size_px))
    icon_px = max(64, min(160, d.icon_size_px))

    auto_fit_js = """<script>
(() => {
  document.querySelectorAll('.copy-box').forEach((box) => {
    const p = box.querySelector('.copy-text');
    if (!p) return;
    let size = parseFloat(getComputedStyle(p).fontSize) || 66;
    const minSize = 42;
    while (size > minSize && (box.scrollHeight > box.clientHeight + 2 || p.scrollWidth > box.clientWidth + 2)) {
      size -= 2;
      p.style.fontSize = size + 'px';
      p.style.lineHeight = size >= 50 ? '1.14' : '1.18';
    }
  });
})();
</script>"""

    return f"""<!DOCTYPE html>
<html>
<head>
<meta charset="utf-8" />
<link rel="preconnect" href="https://fonts.googleapis.com" />
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Nunito:wght@700;800;900&family=Poppins:wght@600;700;800&display=swap" />
<style>
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  html, body {{
    width: {width}px;
    height: {height}px;
    overflow: hidden;
    background: #FFFFFF;
    font-family: {font_css};
    -webkit-font-smoothing: antialiased;
    text-rendering: optimizeLegibility;
  }}
  .canvas {{
    width: {width}px;
    height: {height}px;
    background: #FFFFFF;
    padding: 16px 32px 16px 26px;
    display: flex;
    flex-direction: column;
    justify-content: space-between;
  }}
  .band {{
    width: 100%;
    height: {band_h}px;
    display: flex;
    flex-direction: row;
    align-items: center;
    gap: 24px;
  }}
  .pose-col {{
    width: 48%;
    height: 100%;
    display: flex;
    align-items: flex-end;
    justify-content: center;
    overflow: hidden;
    background: #FFFFFF;
  }}
  .pose-img {{
    max-width: 100%;
    max-height: 100%;
    width: auto;
    height: 100%;
    object-fit: contain;
    object-position: center bottom;
    display: block;
    mix-blend-mode: multiply;
  }}
  .text-col {{
    width: 52%;
    height: 100%;
    display: flex;
    flex-direction: column;
    align-items: center;
    justify-content: center;
    padding: 8px 6px;
    text-align: center;
  }}
  .mark-svg {{
    width: {icon_px}px;
    height: {icon_px}px;
    margin-bottom: 12px;
    flex-shrink: 0;
  }}
  .copy-box {{
    width: 100%;
    max-height: {max(180, band_h - icon_px - 28)}px;
    display: flex;
    align-items: flex-start;
    justify-content: center;
    overflow: hidden;
  }}
  .copy-text {{
    width: 100%;
    font-family: {font_css};
    font-size: {base_font_px}px;
    line-height: 1.14;
    font-weight: {font_weight};
    letter-spacing: -0.4px;
    word-wrap: break-word;
  }}
  .wrong-copy {{ color: {html.escape(d.wrong_color or "#D91414")}; }}
  .right-copy {{ color: {html.escape(d.right_color or "#149E1A")}; }}
  .carousel-footer {{
    width: 100%;
    height: {footer_size + 14}px;
    display: flex;
    align-items: center;
    justify-content: center;
    font-family: "Segoe UI", "Inter", Arial, sans-serif;
    font-size: {footer_size}px;
    font-weight: 400;
    letter-spacing: 0.3px;
    color: {footer_col};
    flex-shrink: 0;
  }}
</style>
</head>
<body>
  <div class="canvas">
    <div class="band">
      <div class="pose-col">
        <img class="pose-img" src="{wrong_pose_data_uri}" alt="Wrong Pose" />
      </div>
      <div class="text-col">
        {x_svg}
        <div class="copy-box"><p class="copy-text wrong-copy">{wrong_esc}</p></div>
      </div>
    </div>
    <div class="band">
      <div class="pose-col">
        <img class="pose-img" src="{right_pose_data_uri}" alt="Right Pose" />
      </div>
      <div class="text-col">
        {ok_svg}
        <div class="copy-box"><p class="copy-text right-copy">{right_esc}</p></div>
      </div>
    </div>
    {footer_html}
  </div>
{auto_fit_js}
</body>
</html>"""


class CarouselComparisonRenderer:
    """Renders consistent 1080x1350 X-vs-Checkmark educational Carousel slides."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()

    def load_presenter_images(self) -> tuple[bytes, bytes]:
        """Resolve and load the required wrong_pose and right_pose presenter images."""
        wrong_path = self.settings.resolve_carousel_wrong_person_path()
        right_path = self.settings.resolve_carousel_right_person_path()
        missing: list[str] = []
        if wrong_path is None:
            missing.append(self.settings.carousel_wrong_person_path)
        if right_path is None:
            missing.append(self.settings.carousel_right_person_path)
        if missing:
            raise ConfigurationAppError(
                f"Carousel presenter images missing: {', '.join(missing)}",
                user_message=(
                    "Carousel presenter photos not found. Please place your two cutouts at:\n"
                    f"• {self.settings.carousel_wrong_person_path}\n"
                    f"• {self.settings.carousel_right_person_path}"
                ),
                category=ErrorCategory.VALIDATION,
            )
        assert wrong_path is not None and right_path is not None
        return wrong_path.read_bytes(), right_path.read_bytes()

    async def render_slide(
        self,
        *,
        slide: ComparisonSlideItem,
        wrong_pose_bytes: bytes,
        right_pose_bytes: bytes,
        design_spec: CarouselDesignSpec | None = None,
        target_width: int = 1080,
        target_height: int = 1350,
    ) -> bytes:
        """Render one 4:5 comparison slide via 2x HiDPI Playwright Chromium or Pillow fallback."""
        spec = design_spec or CarouselDesignSpec(
            footer_handle=self.settings.carousel_brand_handle
        )
        if not (spec.footer_handle or "").strip() and (self.settings.carousel_brand_handle or "").strip():
            spec = spec.model_copy(update={"footer_handle": self.settings.carousel_brand_handle.strip()})

        wrong_uri = _bytes_to_png_data_uri(wrong_pose_bytes)
        right_uri = _bytes_to_png_data_uri(right_pose_bytes)
        engine = (self.settings.story_renderer_engine or "auto").strip().lower()

        if engine in ("auto", "playwright"):
            html_doc = build_carousel_comparison_html(
                slide=slide,
                wrong_pose_data_uri=wrong_uri,
                right_pose_data_uri=right_uri,
                design_spec=spec,
                width=target_width,
                height=target_height,
            )
            try:
                return await render_html_to_png_bytes(
                    html_doc,
                    target_width=target_width,
                    target_height=target_height,
                    dpi_scale=self.settings.story_renderer_dpi_scale,
                )
            except Exception as exc:
                if engine == "playwright":
                    raise
                logger.warning("Playwright Carousel render fallback to Pillow: %s", exc)

        return await asyncio.to_thread(
            self._render_with_pillow,
            slide=slide,
            wrong_pose_bytes=wrong_pose_bytes,
            right_pose_bytes=right_pose_bytes,
            design_spec=spec,
            target_width=target_width,
            target_height=target_height,
        )

    async def render_slides_batch(
        self,
        *,
        slides: Iterable[ComparisonSlideItem],
        wrong_pose_bytes: bytes,
        right_pose_bytes: bytes,
        design_spec: CarouselDesignSpec | None = None,
        target_width: int = 1080,
        target_height: int = 1350,
        max_concurrency: int = 3,
    ) -> dict[int, bytes]:
        """Render multiple comparison slides cleanly with bounded concurrency."""
        sem = asyncio.Semaphore(max(1, max_concurrency))
        results: dict[int, bytes] = {}

        async def _render_one(item: ComparisonSlideItem) -> None:
            async with sem:
                results[item.slide_number] = await self.render_slide(
                    slide=item,
                    wrong_pose_bytes=wrong_pose_bytes,
                    right_pose_bytes=right_pose_bytes,
                    design_spec=design_spec,
                    target_width=target_width,
                    target_height=target_height,
                )

        await asyncio.gather(*(_render_one(s) for s in slides))
        return results

    @staticmethod
    def _load_font(
        size: int, *, font_pair: CarouselFontPair = "modern_sans", bold: bool = True
    ) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
        if not bold:
            for path in (
                r"C:\Windows\Fonts\segoeui.ttf",
                r"C:\Windows\Fonts\arial.ttf",
                "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
            ):
                if os.path.isfile(path):
                    return ImageFont.truetype(path, size=size)
            return ImageFont.load_default()

        pair_map: dict[CarouselFontPair, list[str]] = {
            "modern_sans": [r"C:\Windows\Fonts\segoeuib.ttf", r"C:\Windows\Fonts\arialbd.ttf"],
            "rounded_clean": [r"C:\Windows\Fonts\trebucbd.ttf", r"C:\Windows\Fonts\segoeuib.ttf"],
            "editorial_serif": [r"C:\Windows\Fonts\georgiab.ttf", r"C:\Windows\Fonts\cambriab.ttf"],
            "condensed_tech": [r"C:\Windows\Fonts\bahnschrift.ttf", r"C:\Windows\Fonts\segoeuib.ttf"],
            "geometric_bold": [r"C:\Windows\Fonts\verdanab.ttf", r"C:\Windows\Fonts\segoeuib.ttf"],
        }
        candidates = [
            *pair_map.get(font_pair, pair_map["modern_sans"]),
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        ]
        for path in candidates:
            if os.path.isfile(path):
                return ImageFont.truetype(path, size=size)
        return ImageFont.load_default()

    @staticmethod
    def _wrap_centered(
        draw: ImageDraw.ImageDraw, text: str, font: ImageFont.ImageFont, max_w: int
    ) -> list[str]:
        lines: list[str] = []
        current = ""
        for word in text.split():
            trial = f"{current} {word}".strip()
            bbox = draw.textbbox((0, 0), trial, font=font)
            if (bbox[2] - bbox[0]) <= max_w or not current:
                current = trial
            else:
                lines.append(current)
                current = word
        if current:
            lines.append(current)
        return lines

    @staticmethod
    def _hex_to_rgb(hex_color: str, fallback: tuple[int, int, int]) -> tuple[int, int, int]:
        cleaned = (hex_color or "").strip().lstrip("#")
        if len(cleaned) == 3:
            cleaned = "".join(c * 2 for c in cleaned)
        if len(cleaned) != 6:
            return fallback
        try:
            return (int(cleaned[0:2], 16), int(cleaned[2:4], 16), int(cleaned[4:6], 16))
        except ValueError:
            return fallback

    def _render_with_pillow(
        self,
        *,
        slide: ComparisonSlideItem,
        wrong_pose_bytes: bytes,
        right_pose_bytes: bytes,
        design_spec: CarouselDesignSpec | None = None,
        target_width: int = 1080,
        target_height: int = 1350,
    ) -> bytes:
        d = design_spec or CarouselDesignSpec()
        wrong_rgb = self._hex_to_rgb(d.wrong_color, (220, 20, 20))
        right_rgb = self._hex_to_rgb(d.right_color, (21, 154, 26))
        canvas = Image.new("RGB", (target_width, target_height), (255, 255, 255))
        draw = ImageDraw.Draw(canvas)

        handle_text = (d.footer_handle or "").strip()
        footer_reserve = (max(20, getattr(d, "footer_size_px", 34)) + 26) if handle_text else 20
        pad_x = 26
        band_h = (target_height - 32 - footer_reserve - 12) // 2
        pose_col_w = int(target_width * 0.45)
        text_col_x = pad_x + pose_col_w + 24
        text_col_w = target_width - text_col_x - 36
        stroke_px = max(8, min(22, int(round(d.icon_stroke_width * 0.72))))

        rows = (
            (20, wrong_pose_bytes, slide.wrong_text, wrong_rgb, False),
            (20 + band_h, right_pose_bytes, slide.right_text, right_rgb, True),
        )
        for top_y, pose_raw, copy_text, color_rgb, is_check in rows:
            with Image.open(io.BytesIO(pose_raw)) as raw_pose:
                raw_pose.load()
                pose_rgba = raw_pose.convert("RGBA")
                scale = min(pose_col_w / max(1, pose_rgba.width), band_h / max(1, pose_rgba.height))
                nw = max(1, int(round(pose_rgba.width * scale)))
                nh = max(1, int(round(pose_rgba.height * scale)))
                resized = pose_rgba.resize((nw, nh), Image.Resampling.LANCZOS)
                px = pad_x + (pose_col_w - nw) // 2
                py = top_y + band_h - nh
                canvas.paste(resized.convert("RGB"), (px, py), resized.split()[3])

            font_size = max(34, min(60, d.font_size_px))
            lines: list[str] = []
            font = self._load_font(font_size, font_pair=d.font_pair, bold=True)
            while font_size >= 24:
                font = self._load_font(font_size, font_pair=d.font_pair, bold=True)
                lines = self._wrap_centered(draw, copy_text, font, text_col_w)
                if len(lines) * int(font_size * 1.2) <= band_h - 140:
                    break
                font_size -= 4

            step = int(font_size * 1.2)
            total_text_h = len(lines) * step
            block_h = 84 + total_text_h
            start_y = top_y + max(14, (band_h - block_h) // 2)
            cx = text_col_x + text_col_w // 2

            if d.icon_style == "badge_circle":
                draw.ellipse([cx - 38, start_y - 2, cx + 38, start_y + 74], fill=color_rgb)
                mark_col = (255, 255, 255)
                sw = max(6, stroke_px - 3)
                if is_check:
                    draw.line([(cx - 18, start_y + 38), (cx - 4, start_y + 52)], fill=mark_col, width=sw)
                    draw.line([(cx - 4, start_y + 52), (cx + 22, start_y + 22)], fill=mark_col, width=sw)
                else:
                    draw.line([(cx - 16, start_y + 20), (cx + 16, start_y + 52)], fill=mark_col, width=sw)
                    draw.line([(cx + 16, start_y + 20), (cx - 16, start_y + 52)], fill=mark_col, width=sw)
            elif is_check:
                draw.line([(cx - 32, start_y + 34), (cx - 10, start_y + 58)], fill=color_rgb, width=stroke_px)
                draw.line([(cx - 10, start_y + 58), (cx + 34, start_y + 6)], fill=color_rgb, width=stroke_px)
            else:
                draw.line([(cx - 26, start_y + 8), (cx + 26, start_y + 60)], fill=color_rgb, width=stroke_px)
                draw.line([(cx + 26, start_y + 8), (cx - 26, start_y + 60)], fill=color_rgb, width=stroke_px)

            cur_y = start_y + 84
            for line in lines:
                bbox = draw.textbbox((0, 0), line, font=font)
                lw = bbox[2] - bbox[0]
                draw.text((text_col_x + (text_col_w - lw) // 2, cur_y), line, fill=color_rgb, font=font)
                cur_y += step

        if handle_text:
            footer_px = max(20, min(54, getattr(d, "footer_size_px", 34)))
            footer_rgb = self._hex_to_rgb(getattr(d, "footer_color", "#111827"), (17, 24, 39))
            reg_font = self._load_font(footer_px, bold=False)
            bbox = draw.textbbox((0, 0), handle_text, font=reg_font)
            hw = bbox[2] - bbox[0]
            hh = bbox[3] - bbox[1]
            draw.text(
                ((target_width - hw) // 2, target_height - hh - 20),
                handle_text,
                fill=footer_rgb,
                font=reg_font,
            )

        out = io.BytesIO()
        canvas.save(out, format="PNG", compress_level=3)
        return out.getvalue()
