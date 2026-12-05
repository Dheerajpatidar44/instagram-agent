"""Token-driven high-DPI HTML/CSS + Pillow editorial renderer for Instagram Stories."""

import base64
import html
import io
import os
import re
from pathlib import Path
from typing import Any, Literal

from PIL import Image, ImageDraw, ImageFont

from app.config import Settings, get_settings
from app.image_processing.renderer import ImageRenderer
from app.image_processing.utils import fit_cover
from app.schemas.content_plan import StoryEditorialSpec, StoryFontPair
from app.utils.errors import ImageProcessingError
from app.utils.logging import get_logger

logger = get_logger(__name__)

_BROWSER_CANDIDATES = (
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
)

_FONT_CSS_MAP: dict[StoryFontPair, tuple[str, str]] = {
    "modern_sans": (
        '"Segoe UI", "Inter", "Plus Jakarta Sans", system-ui, sans-serif',
        '"Segoe UI", "Inter", system-ui, sans-serif',
    ),
    "condensed_tech": (
        '"Bahnschrift", "Space Grotesk", "Segoe UI", system-ui, sans-serif',
        '"Segoe UI", system-ui, sans-serif',
    ),
    "editorial_serif": (
        '"Georgia", "Cambria", "Playfair Display", serif',
        '"Segoe UI", "Calibri", system-ui, sans-serif',
    ),
    "punchy_geometric": (
        '"Trebuchet MS", "Outfit", "Segoe UI", system-ui, sans-serif',
        '"Segoe UI", "Verdana", system-ui, sans-serif',
    ),
}

STORY_STYLE_THEMES: tuple[dict[str, Any], ...] = (
    {
        "key": "navy_top_fade",
        "layout_archetype": "top_fade_editorial",
        "font_pair": "modern_sans",
        "bg_color": "#050E26",
        "text_color": "#FFFFFF",
        "body_color": "#FFFFFF",
        "accent_color": "#00E5FF",
        "hero_height_pct": 46,
        "text_align": "left",
        "tone": "dark",
    },
    {
        "key": "cream_split_serif",
        "layout_archetype": "split_editorial",
        "font_pair": "editorial_serif",
        "bg_color": "#F7F3EE",
        "text_color": "#081229",
        "body_color": "#18181B",
        "accent_color": "#08405D",
        "hero_height_pct": 44,
        "text_align": "left",
        "tone": "light",
    },
    {
        "key": "slate_inset_tech",
        "layout_archetype": "inset_framed_card",
        "font_pair": "condensed_tech",
        "bg_color": "#0B1320",
        "text_color": "#FFFFFF",
        "body_color": "#FFFFFF",
        "accent_color": "#38BDF8",
        "hero_height_pct": 44,
        "text_align": "left",
        "tone": "dark",
    },
    {
        "key": "emerald_centered",
        "layout_archetype": "centered_showcase",
        "font_pair": "punchy_geometric",
        "bg_color": "#071E22",
        "text_color": "#FFFFFF",
        "body_color": "#FFFFFF",
        "accent_color": "#34D399",
        "hero_height_pct": 42,
        "text_align": "center",
        "tone": "dark",
    },
    {
        "key": "obsidian_full_bleed",
        "layout_archetype": "full_bleed_overlay",
        "font_pair": "condensed_tech",
        "bg_color": "#090D16",
        "text_color": "#FFFFFF",
        "body_color": "#FFFFFF",
        "accent_color": "#F59E0B",
        "hero_height_pct": 58,
        "text_align": "left",
        "tone": "dark",
    },
    {
        "key": "indigo_split_modern",
        "layout_archetype": "split_editorial",
        "font_pair": "punchy_geometric",
        "bg_color": "#11132A",
        "text_color": "#FFFFFF",
        "body_color": "#FFFFFF",
        "accent_color": "#A78BFA",
        "hero_height_pct": 46,
        "text_align": "left",
        "tone": "dark",
    },
    {
        "key": "light_inset_clean",
        "layout_archetype": "inset_framed_card",
        "font_pair": "editorial_serif",
        "bg_color": "#F4F6FA",
        "text_color": "#0F172A",
        "body_color": "#1E293B",
        "accent_color": "#0284C7",
        "hero_height_pct": 45,
        "text_align": "left",
        "tone": "light",
    },
)


def pick_next_rotated_theme(
    recent_themes: list[dict[str, Any]] | None = None,
    hero_tone_hint: str | None = None,
) -> dict[str, Any]:
    """Select the least-recently-used Story editorial theme matching hero image tone."""
    history = list(recent_themes or [])
    if hero_tone_hint == "light":
        pool = [t for t in STORY_STYLE_THEMES if t["tone"] == "light"]
    elif hero_tone_hint == "dark":
        pool = [t for t in STORY_STYLE_THEMES if t["tone"] == "dark"]
    else:
        pool = list(STORY_STYLE_THEMES)

    if not pool:
        pool = list(STORY_STYLE_THEMES)

    def _penalty(theme: dict[str, Any]) -> tuple[int, int]:
        score = 0
        for age, prev in enumerate(history):
            weight = max(1, len(history) - age) * 10
            if prev.get("layout_archetype") == theme["layout_archetype"]:
                score += weight * 3
            if prev.get("bg_color", "").upper() == theme["bg_color"].upper():
                score += weight * 2
            if prev.get("font_pair") == theme["font_pair"]:
                score += weight
        idx = next(
            (i for i, item in enumerate(STORY_STYLE_THEMES) if item["key"] == theme["key"]),
            0,
        )
        # Rotate tie-breaker offset monotonically as more stories exist
        tie_order = (idx - len(history)) % len(STORY_STYLE_THEMES)
        return (score, tie_order)

    best = min(pool, key=_penalty)
    return dict(best)


def _find_browser_executable() -> str | None:
    for path_str in _BROWSER_CANDIDATES:
        if os.path.isfile(path_str):
            return path_str
    return None


def _bytes_to_data_uri(img_bytes: bytes, mime: str = "image/png") -> str:
    b64 = base64.b64encode(img_bytes).decode("ascii")
    return f"data:{mime};base64,{b64}"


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


def _is_dark_hex(hex_color: str) -> bool:
    r, g, b = _hex_to_rgb(hex_color, (5, 14, 38))
    luminance = 0.2126 * r + 0.7152 * g + 0.0722 * b
    return luminance < 140


def detect_hero_image_tone(hero_image_bytes: bytes) -> Literal["light", "dark"]:
    """Inspect hero image average/bottom edge luminance to prevent white-cutout contrast clashes."""
    try:
        with Image.open(io.BytesIO(hero_image_bytes)) as img:
            img.load()
            small = img.convert("RGB").resize((64, 64), Image.Resampling.BILINEAR)
            pixels = (
                list(small.get_flattened_data())
                if hasattr(small, "get_flattened_data")
                else list(small.getdata())
            )
            # Focus on outer edge and bottom quarter where photo meets canvas fade
            edge_lums = []
            for idx, (r, g, b) in enumerate(pixels):
                y = idx // 64
                x = idx % 64
                if y >= 46 or x < 6 or x >= 58 or y < 6:
                    edge_lums.append(0.2126 * r + 0.7152 * g + 0.0722 * b)
            avg_lum = sum(edge_lums) / max(1, len(edge_lums))
            return "light" if avg_lum >= 165 else "dark"
    except Exception:
        return "dark"


def resolve_story_spec(spec: StoryEditorialSpec) -> StoryEditorialSpec:
    """Normalize legacy template_style fields and harmonize palette bounds safely."""
    updates: dict = {}
    if spec.template_style == "light_editorial_split":
        if spec.layout_archetype == "top_fade_editorial":
            updates["layout_archetype"] = "split_editorial"
        if spec.bg_color == "#050E26":
            updates["bg_color"] = "#F7F3EE"
            updates["text_color"] = "#081229"
            updates["body_color"] = "#18181B"
            updates["accent_color"] = "#08405D"
    elif spec.template_style == "dark_centered_visual":
        if spec.layout_archetype == "top_fade_editorial":
            updates["layout_archetype"] = "centered_showcase"

    resolved_bg = updates.get("bg_color", spec.bg_color)
    if _is_dark_hex(resolved_bg) and "body_color" not in updates:
        updates["body_color"] = "#FFFFFF"
    return spec.model_copy(update=updates) if updates else spec


def _highlight_html(text: str, highlights: list[str], span_class: str) -> str:
    escaped = html.escape(text or "")
    for phrase in sorted(
        (h.strip() for h in highlights if h and h.strip()),
        key=len,
        reverse=True,
    ):
        escaped_phrase = html.escape(phrase)
        pattern = re.compile(re.escape(escaped_phrase), flags=re.IGNORECASE)
        escaped = pattern.sub(
            lambda m: f'<span class="{span_class}">{m.group(0)}</span>',
            escaped,
            count=2,
        )
    return escaped


def build_story_editorial_html(
    *,
    spec: StoryEditorialSpec,
    hero_image_bytes: bytes,
    logo_path: Path | None,
    width: int = 1080,
    height: int = 1920,
    logo_width_ratio: float = 0.50,
) -> str:
    """Build flex-balanced, zero-dead-gap HTML/CSS driven strictly by StoryEditorialSpec tokens."""
    s = resolve_story_spec(spec)
    hero_uri = _bytes_to_data_uri(hero_image_bytes, "image/png")

    logo_html = ""
    if logo_path is not None and logo_path.is_file():
        logo_uri = _bytes_to_data_uri(logo_path.read_bytes(), "image/png")
        logo_w = int(round(width * logo_width_ratio))
        logo_html = f'<img class="brand-logo" src="{logo_uri}" alt="IOTA Academy" style="width:{logo_w}px;" />'

    headline_font, body_font = _FONT_CSS_MAP.get(
        s.font_pair, _FONT_CSS_MAP["modern_sans"]
    )
    bg_r, bg_g, bg_b = _hex_to_rgb(s.bg_color, (5, 14, 38))
    is_dark = _is_dark_hex(s.bg_color)
    divider_color = (
        "rgba(255, 255, 255, 0.16)" if is_dark else "rgba(8, 18, 41, 0.14)"
    )
    pill_text_color = "#050E26" if is_dark else "#FFFFFF"

    headline_html = _highlight_html(s.headline, s.headline_highlights, "hl-accent")
    paragraphs_html = "".join(
        f'<p class="body-p">{_highlight_html(p, s.body_highlights, "body-accent")}</p>'
        for p in (s.body_paragraphs or [])[:2]
        if p.strip()
    )
    pill_html = (
        f'<div class="callout-wrap"><div class="callout-pill"><span>{html.escape(s.callout_pill.strip())}</span></div></div>'
        if s.callout_pill and s.callout_pill.strip()
        else ""
    )

    body_line_height = 1.38 if s.body_size_px >= 46 else 1.42
    headline_weight = 700 if s.font_pair == "editorial_serif" else 800
    align_css = "center" if s.text_align == "center" else "left"
    align_items_css = "center" if s.text_align == "center" else "flex-start"

    auto_fit_script = f"""<script>
(() => {{
  const H = {height};
  const canvas = document.querySelector('.canvas');
  const footer = document.querySelector('.brand-footer');
  const h1 = document.querySelector('.headline');
  const bodyPs = document.querySelectorAll('.body-p');
  if (!canvas || !footer) return;
  let tries = 0;
  while (tries < 8 && (canvas.scrollHeight > H || footer.getBoundingClientRect().bottom > H - 16)) {{
    tries++;
    if (h1) {{
      const curH = parseFloat(getComputedStyle(h1).fontSize);
      if (curH > 46) h1.style.fontSize = Math.floor(curH * 0.92) + 'px';
    }}
    bodyPs.forEach(p => {{
      const curB = parseFloat(getComputedStyle(p).fontSize);
      if (curB > 28) p.style.fontSize = Math.floor(curB * 0.92) + 'px';
    }});
    const curGap = parseFloat(getComputedStyle(footer).marginTop);
    if (curGap > 18) footer.style.marginTop = Math.floor(curGap * 0.85) + 'px';
    const curPad = parseFloat(getComputedStyle(footer).paddingBottom);
    if (curPad > 56) footer.style.paddingBottom = Math.floor(curPad * 0.90) + 'px';
  }}
}})();
</script>"""

    common_css = f"""
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  html, body {{
    width: {width}px;
    height: {height}px;
    overflow: hidden;
    background: {s.bg_color};
    color: {s.text_color};
    font-family: {body_font};
    -webkit-font-smoothing: antialiased;
    text-rendering: optimizeLegibility;
  }}
  .headline {{
    font-family: {headline_font};
    font-size: {s.headline_size_px}px;
    line-height: 1.09;
    font-weight: {headline_weight};
    letter-spacing: -1.2px;
    color: {s.text_color};
    margin-bottom: {s.content_gap_px}px;
    text-align: {align_css};
  }}
  .hl-accent {{ color: {s.accent_color}; }}
  .callout-wrap {{
    margin-bottom: {s.content_gap_px}px;
    display: flex;
    justify-content: {align_items_css};
  }}
  .callout-pill {{
    display: inline-block;
    background: {s.accent_color};
    color: {pill_text_color};
    padding: 10px 26px;
    font-size: {max(26, int(round(s.body_size_px * 0.78)))}px;
    font-weight: 800;
    transform: skewX(-10deg);
  }}
  .callout-pill span {{ display: inline-block; transform: skewX(10deg); }}
  .body-p {{
    font-family: {body_font};
    font-size: {s.body_size_px}px;
    line-height: {body_line_height};
    font-weight: {600 if is_dark else 500};
    color: {s.body_color};
    margin-bottom: {max(12, int(round(s.content_gap_px * 0.78)))}px;
    text-align: {align_css};
  }}
  .body-p:last-child {{ margin-bottom: 0; }}
  .body-accent {{ color: {s.accent_color}; font-weight: 700; }}
  .brand-footer {{
    width: 100%;
    margin-top: {s.logo_gap_px}px;
    padding-bottom: {s.logo_bottom_margin_px}px;
    display: flex;
    flex-direction: column;
    align-items: center;
    flex-shrink: 0;
  }}
  .brand-logo {{ display: block; height: auto; }}
"""

    arch = s.layout_archetype

    if arch == "full_bleed_overlay":
        return f"""<!DOCTYPE html>
<html><head><meta charset="utf-8" /><style>
{common_css}
  .canvas {{
    position: relative;
    width: {width}px;
    height: {height}px;
    display: flex;
    flex-direction: column;
    justify-content: flex-end;
    padding: 140px 68px 0 68px;
  }}
  .bg-photo {{
    position: absolute;
    inset: 0;
    width: 100%;
    height: 100%;
    object-fit: cover;
    object-position: center 25%;
    z-index: 0;
  }}
  .bg-scrim {{
    position: absolute;
    inset: 0;
    background: linear-gradient(
      to bottom,
      rgba({bg_r}, {bg_g}, {bg_b}, 0.20) 0%,
      rgba({bg_r}, {bg_g}, {bg_b}, 0.35) 35%,
      rgba({bg_r}, {bg_g}, {bg_b}, 0.88) 62%,
      rgba({bg_r}, {bg_g}, {bg_b}, 0.98) 84%
    );
    z-index: 1;
  }}
  .lower-stack {{
    position: relative;
    z-index: 2;
    display: flex;
    flex-direction: column;
  }}
</style></head>
<body>
  <div class="canvas">
    <img class="bg-photo" src="{hero_uri}" alt="News Visual" />
    <div class="bg-scrim"></div>
    <div class="lower-stack">
      <h1 class="headline">{headline_html}</h1>
      {pill_html}
      <div class="body-group">{paragraphs_html}</div>
      <div class="brand-footer">
        {logo_html}
      </div>
    </div>
  </div>
{auto_fit_script}</body></html>"""

    if arch == "inset_framed_card":
        return f"""<!DOCTYPE html>
<html><head><meta charset="utf-8" /><style>
{common_css}
  .canvas {{
    width: {width}px;
    height: {height}px;
    background: {s.bg_color};
    padding: 135px 68px 0 68px;
    display: flex;
    flex-direction: column;
    justify-content: space-between;
  }}
  .frame-wrap {{
    flex: 1 1 auto;
    min-height: 280px;
    max-height: {int(round(height * 0.46))}px;
    width: 100%;
    border-radius: 30px;
    overflow: hidden;
    box-shadow: 0 22px 60px rgba(0, 0, 0, 0.28);
    border: 1px solid {divider_color};
    margin-bottom: {max(30, s.content_gap_px + 12)}px;
  }}
  .frame-img {{
    width: 100%;
    height: 100%;
    object-fit: cover;
    object-position: center 25%;
    display: block;
  }}
  .lower-stack {{
    display: flex;
    flex-direction: column;
    flex-shrink: 0;
  }}
</style></head>
<body>
  <div class="canvas">
    <div class="frame-wrap"><img class="frame-img" src="{hero_uri}" alt="News Visual" /></div>
    <div class="lower-stack">
      <h1 class="headline">{headline_html}</h1>
      {pill_html}
      <div class="body-group">{paragraphs_html}</div>
      <div class="brand-footer">
        {logo_html}
      </div>
    </div>
  </div>
{auto_fit_script}</body></html>"""

    if arch == "centered_showcase":
        return f"""<!DOCTYPE html>
<html><head><meta charset="utf-8" /><style>
{common_css}
  .canvas {{
    width: {width}px;
    height: {height}px;
    background: {s.bg_color};
    padding: 145px 68px 0 68px;
    display: flex;
    flex-direction: column;
  }}
  .accent-bar {{
    width: 220px;
    height: 9px;
    background: {s.accent_color};
    border-radius: 5px;
    margin-bottom: {max(22, s.content_gap_px)}px;
    align-self: {align_items_css};
  }}
  .center-visual-wrap {{
    flex: 1 1 auto;
    min-height: 240px;
    width: 100%;
    border-radius: 26px;
    overflow: hidden;
    margin-bottom: {max(24, s.content_gap_px)}px;
    background: {s.bg_color};
  }}
  .center-visual {{
    width: 100%;
    height: 100%;
    object-fit: cover;
    object-position: center;
    display: block;
    mask-image: radial-gradient(ellipse 92% 88% at 50% 50%, #000 58%, transparent 100%);
    -webkit-mask-image: radial-gradient(ellipse 92% 88% at 50% 50%, #000 58%, transparent 100%);
  }}
  .lower-stack {{
    flex-shrink: 0;
    display: flex;
    flex-direction: column;
  }}
</style></head>
<body>
  <div class="canvas">
    <h1 class="headline">{headline_html}</h1>
    <div class="accent-bar"></div>
    <div class="center-visual-wrap">
      <img class="center-visual" src="{hero_uri}" alt="News Graphic" />
    </div>
    <div class="lower-stack">
      {pill_html}
      <div class="body-group">{paragraphs_html}</div>
      <div class="brand-footer">
        {logo_html}
      </div>
    </div>
  </div>
{auto_fit_script}</body></html>"""

    if arch == "split_editorial":
        min_hero_h = int(round(height * (s.hero_height_pct / 100.0)))
        return f"""<!DOCTYPE html>
<html><head><meta charset="utf-8" /><style>
{common_css}
  .canvas {{
    width: {width}px;
    height: {height}px;
    background: {s.bg_color};
    display: flex;
    flex-direction: column;
  }}
  .top-photo-wrap {{
    flex: 1 1 {min_hero_h}px;
    min-height: 360px;
    width: 100%;
    overflow: hidden;
  }}
  .top-photo {{
    width: 100%;
    height: 100%;
    object-fit: cover;
    object-position: center 28%;
    display: block;
  }}
  .lower-stack {{
    flex-shrink: 0;
    padding: 46px 68px 0 68px;
    background: {s.bg_color};
    display: flex;
    flex-direction: column;
  }}
</style></head>
<body>
  <div class="canvas">
    <div class="top-photo-wrap">
      <img class="top-photo" src="{hero_uri}" alt="News Visual" />
    </div>
    <div class="lower-stack">
      <h1 class="headline">{headline_html}</h1>
      {pill_html}
      <div class="body-group">{paragraphs_html}</div>
      <div class="brand-footer">
        {logo_html}
      </div>
    </div>
  </div>
{auto_fit_script}</body></html>"""

    # Default flex-balanced `top_fade_editorial` — ZERO empty gap between text and logo!
    min_hero_h = int(round(height * (s.hero_height_pct / 100.0)))
    return f"""<!DOCTYPE html>
<html><head><meta charset="utf-8" /><style>
{common_css}
  .canvas {{
    width: {width}px;
    height: {height}px;
    background: {s.bg_color};
    display: flex;
    flex-direction: column;
  }}
  .hero-wrap {{
    position: relative;
    flex: 1 1 {min_hero_h}px;
    min-height: 360px;
    width: 100%;
    overflow: hidden;
    background: {s.bg_color};
  }}
  .hero-img {{
    width: 100%;
    height: 100%;
    object-fit: cover;
    object-position: center 22%;
    display: block;
  }}
  .hero-scrim {{
    position: absolute;
    inset: 0;
    background: linear-gradient(
      to bottom,
      rgba({bg_r}, {bg_g}, {bg_b}, 0.08) 0%,
      rgba({bg_r}, {bg_g}, {bg_b}, 0.12) 48%,
      rgba({bg_r}, {bg_g}, {bg_b}, 0.72) 78%,
      rgba({bg_r}, {bg_g}, {bg_b}, 1.0) 99%
    );
  }}
  .lower-stack {{
    position: relative;
    z-index: 2;
    margin-top: -78px;
    padding: 0 68px;
    flex-shrink: 0;
    display: flex;
    flex-direction: column;
  }}
</style></head>
<body>
  <div class="canvas">
    <div class="hero-wrap">
      <img class="hero-img" src="{hero_uri}" alt="News Visual" />
      <div class="hero-scrim"></div>
    </div>
    <div class="lower-stack">
      <h1 class="headline">{headline_html}</h1>
      {pill_html}
      <div class="body-group">{paragraphs_html}</div>
      <div class="brand-footer">
        {logo_html}
      </div>
    </div>
  </div>
{auto_fit_script}</body></html>"""


class StoryEditorialRenderer:
    """Renders dynamic, zero-dead-gap Story cards at 2x HiDPI clarity with exact logo branding."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()

    async def render_story_card(
        self,
        *,
        spec: StoryEditorialSpec,
        hero_image_bytes: bytes,
        target_width: int = 1080,
        target_height: int = 1920,
    ) -> bytes:
        """Render dynamic 9:16 editorial Story via HiDPI Playwright Chromium or clean Pillow fallback."""
        normalized_spec = resolve_story_spec(spec)
        with Image.open(io.BytesIO(hero_image_bytes)) as img:
            img.load()
            buf = io.BytesIO()
            img.convert("RGB").save(buf, format="PNG")
            clean_hero_bytes = buf.getvalue()

        logo_path = (
            self.settings.resolve_story_brand_logo_path()
            if self.settings.story_brand_logo_enabled
            else None
        )
        engine = (self.settings.story_renderer_engine or "auto").strip().lower()

        if engine in ("auto", "playwright"):
            html_doc = build_story_editorial_html(
                spec=normalized_spec,
                hero_image_bytes=clean_hero_bytes,
                logo_path=logo_path,
                width=target_width,
                height=target_height,
                logo_width_ratio=self.settings.story_brand_logo_width_ratio,
            )
            try:
                return await self._render_with_playwright(
                    html_doc,
                    target_width=target_width,
                    target_height=target_height,
                    dpi_scale=self.settings.story_renderer_dpi_scale,
                )
            except Exception as exc:
                if engine == "playwright":
                    raise ImageProcessingError(
                        f"Playwright Story render failed: {exc}",
                        user_message="Failed rendering editorial Story image.",
                    ) from exc
                logger.warning("Playwright render unavailable, falling back to Pillow: %s", exc)

        return self._render_with_pillow(
            spec=normalized_spec,
            hero_image_bytes=clean_hero_bytes,
            logo_path=logo_path,
            target_width=target_width,
            target_height=target_height,
        )

    @staticmethod
    async def _render_with_playwright(
        html_doc: str,
        *,
        target_width: int,
        target_height: int,
        dpi_scale: int = 2,
    ) -> bytes:
        from playwright.async_api import async_playwright

        executable = _find_browser_executable()
        scale = max(1, min(3, dpi_scale))
        async with async_playwright() as p:
            launch_kwargs: dict = {
                "headless": True,
                "args": ["--no-sandbox", "--disable-gpu"],
            }
            if executable:
                launch_kwargs["executable_path"] = executable
            browser = await p.chromium.launch(**launch_kwargs)
            try:
                page = await browser.new_page(
                    viewport={"width": target_width, "height": target_height},
                    device_scale_factor=scale,
                )
                await page.set_content(html_doc, wait_until="load")
                raw_png = await page.screenshot(type="png")
            finally:
                await browser.close()

        if scale == 1:
            return raw_png

        # Supersampled high-DPI downscale for razor-sharp typography at exact 1080x1920
        with Image.open(io.BytesIO(raw_png)) as hi_img:
            hi_img.load()
            if hi_img.size == (target_width, target_height):
                return raw_png
            sharp = hi_img.convert("RGB").resize(
                (target_width, target_height), Image.Resampling.LANCZOS
            )
            out = io.BytesIO()
            sharp.save(out, format="PNG", compress_level=3)
            return out.getvalue()

    @staticmethod
    def _load_font(
        size: int, *, font_pair: StoryFontPair = "modern_sans", bold: bool = False
    ) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
        pair_paths: dict[StoryFontPair, tuple[list[str], list[str]]] = {
            "modern_sans": (
                [r"C:\Windows\Fonts\segoeuib.ttf", r"C:\Windows\Fonts\arialbd.ttf"],
                [r"C:\Windows\Fonts\segoeui.ttf", r"C:\Windows\Fonts\arial.ttf"],
            ),
            "condensed_tech": (
                [r"C:\Windows\Fonts\bahnschrift.ttf", r"C:\Windows\Fonts\segoeuib.ttf"],
                [r"C:\Windows\Fonts\segoeui.ttf", r"C:\Windows\Fonts\arial.ttf"],
            ),
            "editorial_serif": (
                [r"C:\Windows\Fonts\georgiab.ttf", r"C:\Windows\Fonts\cambriab.ttf"],
                [r"C:\Windows\Fonts\segoeui.ttf", r"C:\Windows\Fonts\georgia.ttf"],
            ),
            "punchy_geometric": (
                [r"C:\Windows\Fonts\trebucbd.ttf", r"C:\Windows\Fonts\segoeuib.ttf"],
                [r"C:\Windows\Fonts\segoeui.ttf", r"C:\Windows\Fonts\verdana.ttf"],
            ),
        }
        bold_cands, reg_cands = pair_paths.get(font_pair, pair_paths["modern_sans"])
        candidates = (
            [*bold_cands, "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"]
            if bold
            else [*reg_cands, "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"]
        )
        for path in candidates:
            if os.path.isfile(path):
                return ImageFont.truetype(path, size=size)
        return ImageFont.load_default()

    @staticmethod
    def _wrap_text(
        draw: ImageDraw.ImageDraw, text: str, font: ImageFont.ImageFont, max_width: int
    ) -> list[str]:
        words = text.split()
        lines: list[str] = []
        current = ""
        for word in words:
            trial = f"{current} {word}".strip()
            bbox = draw.textbbox((0, 0), trial, font=font)
            if (bbox[2] - bbox[0]) <= max_width or not current:
                current = trial
            else:
                lines.append(current)
                current = word
        if current:
            lines.append(current)
        return lines

    def _render_with_pillow(
        self,
        *,
        spec: StoryEditorialSpec,
        hero_image_bytes: bytes,
        logo_path: Path | None,
        target_width: int,
        target_height: int,
    ) -> bytes:
        bg_rgb = _hex_to_rgb(spec.bg_color, (5, 14, 38))
        hl_rgb = _hex_to_rgb(spec.text_color, (255, 255, 255))
        body_rgb = _hex_to_rgb(spec.body_color, (232, 238, 248))
        is_dark = _is_dark_hex(spec.bg_color)

        canvas = Image.new("RGBA", (target_width, target_height), (*bg_rgb, 255))
        draw = ImageDraw.Draw(canvas)

        scale_x = target_width / 1080.0
        pad_x = int(target_width * 0.063)
        max_w = target_width - (pad_x * 2)
        h_font = self._load_font(
            int(round(spec.headline_size_px * scale_x)),
            font_pair=spec.font_pair,
            bold=True,
        )
        b_font = self._load_font(
            int(round(spec.body_size_px * scale_x)),
            font_pair=spec.font_pair,
            bold=False,
        )

        # Measure lower stack height FIRST so hero dynamically fills remaining space (zero empty gap!)
        h_lines = self._wrap_text(draw, spec.headline, h_font, max_w)[:5]
        h_step = int(round(spec.headline_size_px * scale_x * 1.12))
        b_lines: list[str] = []
        for idx_p, para in enumerate((spec.body_paragraphs or [])[:2]):
            b_lines.extend(self._wrap_text(draw, para, b_font, max_w)[:7])
            if idx_p == 0 and len(spec.body_paragraphs or []) > 1:
                b_lines.append("")
        b_step = int(round(spec.body_size_px * scale_x * 1.38))

        bottom_margin = int(round(spec.logo_bottom_margin_px * (target_height / 1920.0)))
        logo_h_est = int(round((target_width * self.settings.story_brand_logo_width_ratio) * 0.25))
        logo_gap = int(round(spec.logo_gap_px * (target_height / 1920.0)))
        content_gap = int(round(spec.content_gap_px * (target_height / 1920.0)))

        lower_block_h = (
            len(h_lines) * h_step
            + content_gap
            + len(b_lines) * b_step
            + logo_gap
            + 24
            + logo_h_est
            + bottom_margin
        )
        overlap = 70 if spec.layout_archetype == "top_fade_editorial" else 0
        min_hero_h = int(target_height * (spec.hero_height_pct / 100.0))
        hero_h = max(min_hero_h, target_height - lower_block_h + overlap)
        hero_h = min(hero_h, int(target_height * 0.65))

        is_split = spec.layout_archetype == "split_editorial"
        with Image.open(io.BytesIO(hero_image_bytes)) as raw_hero:
            raw_hero.load()
            fitted_hero = fit_cover(raw_hero, target_width, hero_h).convert("RGBA")

        if not is_split:
            mask = Image.new("L", (target_width, hero_h), 255)
            mask_draw = ImageDraw.Draw(mask)
            fade_start = int(hero_h * 0.50)
            for y in range(fade_start, hero_h):
                ratio = (y - fade_start) / max(1, hero_h - fade_start)
                alpha = max(0, int(255 * (1.0 - ratio)))
                mask_draw.line([(0, y), (target_width, y)], fill=alpha)
            fitted_hero.putalpha(mask)

        canvas.alpha_composite(fitted_hero, dest=(0, 0))
        draw = ImageDraw.Draw(canvas)

        cursor_y = max(int(target_height * 0.25), target_height - lower_block_h)
        for line in h_lines:
            draw.text((pad_x, cursor_y), line, fill=hl_rgb, font=h_font)
            cursor_y += h_step

        cursor_y += content_gap
        for line in b_lines:
            if line:
                draw.text((pad_x, cursor_y), line, fill=body_rgb, font=b_font)
                cursor_y += b_step
            else:
                cursor_y += max(8, b_step // 2)

        out_rgb = canvas.convert("RGB")
        if logo_path is not None and logo_path.is_file():
            out_rgb = ImageRenderer.stamp_brand_logo(
                out_rgb,
                logo_path=logo_path,
                width_ratio=self.settings.story_brand_logo_width_ratio,
                bottom_margin_px=spec.logo_bottom_margin_px,
            )

        buf = io.BytesIO()
        out_rgb.save(buf, format="PNG", compress_level=3)
        return buf.getvalue()
