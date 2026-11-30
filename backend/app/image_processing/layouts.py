"""Reusable editorial layout templates for Pillow image composition."""

from dataclasses import dataclass, field
from PIL import Image, ImageDraw

from app.image_processing.typography import FittedTextBlock, fit_text_block, load_font
from app.image_processing.utils import (
    create_gradient_scrim,
    ensure_readable_text_color,
    fit_cover,
    parse_hex_color,
    rounded_rectangle_mask,
)
from app.schemas.content_plan import SlidePlan
from app.schemas.design_system import DesignSystem
from app.schemas.visual_plan import LayoutType, TextSafeArea


@dataclass
class TextBoxRecord:
    """Recorded bounding box of rendered text for boundary validation."""

    label: str
    left: int
    top: int
    right: int
    bottom: int


@dataclass
class CompositionContext:
    """Inputs and tunable options for rendering one composed slide."""

    artwork: Image.Image
    slide: SlidePlan
    total_slides: int
    design_system: DesignSystem
    layout_type: LayoutType
    text_safe_area: TextSafeArea
    target_width: int
    target_height: int
    brand_name: str | None = None
    font_scale: float = 1.0
    force_safe_area: TextSafeArea | None = None


@dataclass
class CompositionResult:
    """Output image and metadata returned by layout renderer."""

    image: Image.Image
    text_boxes: list[TextBoxRecord] = field(default_factory=list)


def _draw_pill_badge(
    draw: ImageDraw.ImageDraw,
    *,
    x: int,
    y: int,
    text: str,
    bg_color: tuple[int, int, int, int],
    fg_color: tuple[int, int, int],
    font_size: int = 24,
    pad_x: int = 22,
    pad_y: int = 10,
) -> TextBoxRecord:
    font = load_font(font_size, bold=True)
    tb = draw.textbbox((0, 0), text, font=font)
    tw = tb[2] - tb[0]
    th = tb[3] - tb[1]
    w = tw + pad_x * 2
    h = th + pad_y * 2
    draw.rounded_rectangle([x, y, x + w, y + h], radius=h // 2, fill=bg_color)
    draw.text((x + pad_x, y + pad_y - tb[1]), text, font=font, fill=fg_color)
    return TextBoxRecord(label="badge", left=x, top=y, right=x + w, bottom=y + h)


def _draw_lines(
    draw: ImageDraw.ImageDraw,
    *,
    x: int,
    y: int,
    block: FittedTextBlock,
    color: tuple[int, int, int],
    center_width: int | None = None,
    label: str = "text",
) -> tuple[int, list[TextBoxRecord]]:
    boxes: list[TextBoxRecord] = []
    cur_y = y
    for line in block.lines:
        tb = draw.textbbox((0, 0), line, font=block.font)
        lw = tb[2] - tb[0]
        lh = tb[3] - tb[1]
        draw_x = x + (center_width - lw) // 2 if center_width is not None else x
        draw.text((draw_x, cur_y), line, font=block.font, fill=color)
        boxes.append(
            TextBoxRecord(
                label=label,
                left=draw_x,
                top=cur_y,
                right=draw_x + lw,
                bottom=cur_y + max(lh, block.font_size),
            )
        )
        cur_y += block.line_height
    return cur_y, boxes


def _draw_chrome_header(
    draw: ImageDraw.ImageDraw,
    ctx: CompositionContext,
    *,
    margin: int,
    accent: tuple[int, int, int],
    surface: tuple[int, int, int],
    text_color: tuple[int, int, int],
) -> list[TextBoxRecord]:
    """No-op header: avoids injecting unrequested HOOK badges or 01/05 counters."""
    return []


def _render_hero_or_editorial(
    ctx: CompositionContext, *, is_editorial: bool
) -> CompositionResult:
    w, h = ctx.target_width, ctx.target_height
    margin = int(w * 0.068)
    content_w = w - margin * 2
    pal = ctx.design_system.color_palette

    bg = parse_hex_color(pal.background, (16, 18, 24))
    surface = parse_hex_color(pal.surface, (28, 30, 38))
    accent = parse_hex_color(pal.accent, (245, 158, 11))
    pref_h = parse_hex_color(pal.text_primary, (250, 250, 252))
    pref_b = parse_hex_color(pal.text_secondary, (212, 212, 216))

    safe_area = ctx.force_safe_area or ctx.text_safe_area
    place_top = safe_area == "top"

    canvas = fit_cover(ctx.artwork, w, h)
    scrim = create_gradient_scrim(
        w, h, direction="top" if place_top else "bottom", color=bg, max_alpha=235
    )
    canvas = Image.alpha_composite(canvas, scrim)
    draw = ImageDraw.Draw(canvas)
    boxes: list[TextBoxRecord] = []

    head_color = ensure_readable_text_color(pref_h, bg)
    body_color = ensure_readable_text_color(pref_b, bg, min_ratio=4.0)

    head_start = int((66 if is_editorial else 74) * ctx.font_scale)
    body_start = int(34 * ctx.font_scale)

    head_block = fit_text_block(
        draw,
        ctx.slide.headline,
        max_width=content_w,
        max_height=int(h * 0.24),
        start_size=head_start,
        min_size=34,
        bold=True,
    )
    body_block = fit_text_block(
        draw,
        ctx.slide.supporting_text,
        max_width=content_w,
        max_height=int(h * 0.16),
        start_size=body_start,
        min_size=22,
        bold=False,
    )

    cta_h = 56 if ctx.slide.cta else 0
    brand_h = 36 if ctx.brand_name else 0
    gap = 18
    total_block_h = (
        head_block.total_height
        + (gap + body_block.total_height if body_block.lines else 0)
        + (gap + 10 + cta_h if cta_h else 0)
        + (gap + brand_h if brand_h else 0)
    )

    if place_top:
        boxes.extend(
            _draw_chrome_header(
                draw, ctx, margin=margin, accent=accent, surface=surface, text_color=head_color
            )
        )
        cur_y = margin + 74
    else:
        boxes.extend(
            _draw_chrome_header(
                draw, ctx, margin=margin, accent=accent, surface=surface, text_color=head_color
            )
        )
        cur_y = h - margin - total_block_h

    if is_editorial:
        draw.rectangle([margin, cur_y - 16, margin + 64, cur_y - 10], fill=(*accent, 255))

    cur_y, h_boxes = _draw_lines(
        draw, x=margin, y=cur_y, block=head_block, color=head_color, label="headline"
    )
    boxes.extend(h_boxes)

    if body_block.lines:
        cur_y += gap
        cur_y, b_boxes = _draw_lines(
            draw, x=margin, y=cur_y, block=body_block, color=body_color, label="body"
        )
        boxes.extend(b_boxes)

    if ctx.slide.cta:
        cur_y += gap + 8
        cta_fg = ensure_readable_text_color((255, 255, 255), accent, min_ratio=3.5)
        boxes.append(
            _draw_pill_badge(
                draw,
                x=margin,
                y=cur_y,
                text=ctx.slide.cta,
                bg_color=(*accent, 255),
                fg_color=cta_fg,
                font_size=26,
                pad_x=28,
                pad_y=12,
            )
        )
        cur_y += cta_h

    if ctx.brand_name:
        brand_font = load_font(22, bold=True)
        brand_y = h - margin - 26 if not place_top else cur_y + 16
        tb = draw.textbbox((0, 0), ctx.brand_name, font=brand_font)
        draw.text((margin, brand_y), ctx.brand_name, font=brand_font, fill=body_color)
        boxes.append(
            TextBoxRecord(
                label="brand",
                left=margin,
                top=brand_y,
                right=margin + (tb[2] - tb[0]),
                bottom=brand_y + (tb[3] - tb[1]),
            )
        )

    return CompositionResult(image=canvas.convert("RGB"), text_boxes=boxes)


def _render_split(ctx: CompositionContext) -> CompositionResult:
    w, h = ctx.target_width, ctx.target_height
    margin = int(w * 0.068)
    content_w = w - margin * 2
    pal = ctx.design_system.color_palette

    bg = parse_hex_color(pal.background, (18, 20, 26))
    surface = parse_hex_color(pal.surface, (30, 34, 44))
    accent = parse_hex_color(pal.accent, (245, 158, 11))
    pref_h = parse_hex_color(pal.text_primary, (250, 250, 252))
    pref_b = parse_hex_color(pal.text_secondary, (212, 212, 216))

    safe_area = ctx.force_safe_area or ctx.text_safe_area
    text_on_top = safe_area == "top"

    canvas = Image.new("RGBA", (w, h), (*bg, 255))
    split_y = int(h * (0.44 if text_on_top else 0.54))

    if text_on_top:
        art_h = h - split_y - margin
        art_crop = fit_cover(ctx.artwork, content_w, art_h)
        mask = rounded_rectangle_mask(content_w, art_h, radius=28)
        canvas.paste(art_crop, (margin, split_y), mask)
    else:
        art_h = split_y - margin - 20
        art_crop = fit_cover(ctx.artwork, content_w, art_h)
        mask = rounded_rectangle_mask(content_w, art_h, radius=28)
        canvas.paste(art_crop, (margin, margin), mask)

    draw = ImageDraw.Draw(canvas)
    boxes = _draw_chrome_header(
        draw, ctx, margin=margin, accent=accent, surface=surface, text_color=pref_h
    )

    head_color = ensure_readable_text_color(pref_h, bg)
    body_color = ensure_readable_text_color(pref_b, bg, min_ratio=4.0)

    text_area_top = margin + 78 if text_on_top else split_y + 20
    text_area_h = (split_y - text_area_top - 24) if text_on_top else (h - text_area_top - margin)

    head_block = fit_text_block(
        draw,
        ctx.slide.headline,
        max_width=content_w,
        max_height=int(text_area_h * 0.55),
        start_size=int(62 * ctx.font_scale),
        min_size=30,
        bold=True,
    )
    body_block = fit_text_block(
        draw,
        ctx.slide.supporting_text,
        max_width=content_w,
        max_height=int(text_area_h * 0.4),
        start_size=int(32 * ctx.font_scale),
        min_size=20,
        bold=False,
    )

    cur_y = text_area_top
    draw.rectangle([margin, cur_y, margin + 56, cur_y + 6], fill=(*accent, 255))
    cur_y += 22

    cur_y, h_boxes = _draw_lines(
        draw, x=margin, y=cur_y, block=head_block, color=head_color, label="headline"
    )
    boxes.extend(h_boxes)

    if body_block.lines:
        cur_y += 16
        cur_y, b_boxes = _draw_lines(
            draw, x=margin, y=cur_y, block=body_block, color=body_color, label="body"
        )
        boxes.extend(b_boxes)

    if ctx.slide.cta and cur_y + 64 < h - margin:
        cur_y += 18
        cta_fg = ensure_readable_text_color((255, 255, 255), accent, min_ratio=3.5)
        boxes.append(
            _draw_pill_badge(
                draw,
                x=margin,
                y=cur_y,
                text=ctx.slide.cta,
                bg_color=(*accent, 255),
                fg_color=cta_fg,
                font_size=24,
            )
        )

    return CompositionResult(image=canvas.convert("RGB"), text_boxes=boxes)


def _render_centered_or_comparison(ctx: CompositionContext) -> CompositionResult:
    w, h = ctx.target_width, ctx.target_height
    margin = int(w * 0.068)
    content_w = w - margin * 2
    pal = ctx.design_system.color_palette

    bg = parse_hex_color(pal.background, (16, 18, 24))
    surface = parse_hex_color(pal.surface, (28, 32, 42))
    accent = parse_hex_color(pal.accent, (245, 158, 11))
    pref_h = parse_hex_color(pal.text_primary, (250, 250, 252))
    pref_b = parse_hex_color(pal.text_secondary, (212, 212, 216))

    canvas = Image.new("RGBA", (w, h), (*bg, 255))
    draw = ImageDraw.Draw(canvas)
    boxes = _draw_chrome_header(
        draw, ctx, margin=margin, accent=accent, surface=surface, text_color=pref_h
    )

    head_color = ensure_readable_text_color(pref_h, bg)
    body_color = ensure_readable_text_color(pref_b, surface, min_ratio=4.0)

    head_block = fit_text_block(
        draw,
        ctx.slide.headline,
        max_width=content_w,
        max_height=int(h * 0.18),
        start_size=int(58 * ctx.font_scale),
        min_size=30,
        bold=True,
    )

    cur_y = margin + 78
    cur_y, h_boxes = _draw_lines(
        draw,
        x=margin,
        y=cur_y,
        block=head_block,
        color=head_color,
        center_width=content_w,
        label="headline",
    )
    boxes.extend(h_boxes)

    card_top = cur_y + 24
    body_area_h = int(h * 0.21)
    art_h = max(240, h - card_top - body_area_h - margin - 24)

    art_crop = fit_cover(ctx.artwork, content_w, art_h)
    mask = rounded_rectangle_mask(content_w, art_h, radius=28)
    canvas.paste(art_crop, (margin, card_top), mask)
    draw = ImageDraw.Draw(canvas)

    panel_top = card_top + art_h + 22
    panel_bottom = h - margin
    draw.rounded_rectangle(
        [margin, panel_top, w - margin, panel_bottom],
        radius=24,
        fill=(*surface, 245),
    )

    pad = 28
    body_block = fit_text_block(
        draw,
        ctx.slide.supporting_text,
        max_width=content_w - pad * 2,
        max_height=(panel_bottom - panel_top) - pad * 2,
        start_size=int(31 * ctx.font_scale),
        min_size=20,
        bold=False,
    )
    text_y = panel_top + max(pad, ((panel_bottom - panel_top) - body_block.total_height) // 2)
    _, b_boxes = _draw_lines(
        draw,
        x=margin + pad,
        y=text_y,
        block=body_block,
        color=body_color,
        center_width=content_w - pad * 2,
        label="body",
    )
    boxes.extend(b_boxes)

    return CompositionResult(image=canvas.convert("RGB"), text_boxes=boxes)


def _render_cta(ctx: CompositionContext) -> CompositionResult:
    w, h = ctx.target_width, ctx.target_height
    margin = int(w * 0.08)
    content_w = w - margin * 2
    pal = ctx.design_system.color_palette

    bg = parse_hex_color(pal.background, (16, 18, 24))
    surface = parse_hex_color(pal.surface, (28, 32, 42))
    accent = parse_hex_color(pal.accent, (245, 158, 11))
    pref_h = parse_hex_color(pal.text_primary, (250, 250, 252))
    pref_b = parse_hex_color(pal.text_secondary, (212, 212, 216))

    canvas = fit_cover(ctx.artwork, w, h)
    scrim = create_gradient_scrim(w, h, direction="full", color=bg, max_alpha=225)
    canvas = Image.alpha_composite(canvas, scrim)
    draw = ImageDraw.Draw(canvas)

    boxes = _draw_chrome_header(
        draw, ctx, margin=margin, accent=accent, surface=surface, text_color=pref_h
    )

    card_h = int(h * 0.56)
    card_top = (h - card_h) // 2
    draw.rounded_rectangle(
        [margin, card_top, w - margin, card_top + card_h],
        radius=32,
        fill=(*surface, 232),
        outline=(*accent, 180),
        width=2,
    )

    inner_pad = 44
    inner_w = content_w - inner_pad * 2
    head_color = ensure_readable_text_color(pref_h, surface)
    body_color = ensure_readable_text_color(pref_b, surface, min_ratio=4.0)

    head_block = fit_text_block(
        draw,
        ctx.slide.headline,
        max_width=inner_w,
        max_height=int(card_h * 0.42),
        start_size=int(64 * ctx.font_scale),
        min_size=32,
        bold=True,
    )
    body_block = fit_text_block(
        draw,
        ctx.slide.supporting_text,
        max_width=inner_w,
        max_height=int(card_h * 0.28),
        start_size=int(32 * ctx.font_scale),
        min_size=20,
        bold=False,
    )

    cta_label = (ctx.slide.cta or "").strip()
    total_h = head_block.total_height + (20 + body_block.total_height if body_block.lines else 0) + (96 if cta_label else 0)
    cur_y = card_top + max(inner_pad, (card_h - total_h) // 2)

    cur_y, h_boxes = _draw_lines(
        draw,
        x=margin + inner_pad,
        y=cur_y,
        block=head_block,
        color=head_color,
        center_width=inner_w,
        label="headline",
    )
    boxes.extend(h_boxes)

    if body_block.lines:
        cur_y += 20
        cur_y, b_boxes = _draw_lines(
            draw,
            x=margin + inner_pad,
            y=cur_y,
            block=body_block,
            color=body_color,
            center_width=inner_w,
            label="body",
        )
        boxes.extend(b_boxes)

    if cta_label:
        cur_y += 32
        cta_font = load_font(28, bold=True)
        tb = draw.textbbox((0, 0), cta_label, font=cta_font)
        pill_w = (tb[2] - tb[0]) + 64
        pill_x = margin + (content_w - pill_w) // 2
        cta_fg = ensure_readable_text_color((255, 255, 255), accent, min_ratio=3.5)
        boxes.append(
            _draw_pill_badge(
                draw,
                x=pill_x,
                y=cur_y,
                text=cta_label,
                bg_color=(*accent, 255),
                fg_color=cta_fg,
                font_size=28,
                pad_x=32,
                pad_y=14,
            )
        )

    return CompositionResult(image=canvas.convert("RGB"), text_boxes=boxes)


def render_layout(ctx: CompositionContext) -> CompositionResult:
    """Dispatch composition to the selected editorial layout template."""
    if ctx.layout_type == "hero":
        return _render_hero_or_editorial(ctx, is_editorial=False)
    if ctx.layout_type == "editorial":
        return _render_hero_or_editorial(ctx, is_editorial=True)
    if ctx.layout_type == "split":
        return _render_split(ctx)
    if ctx.layout_type in ("centered_visual", "comparison"):
        return _render_centered_or_comparison(ctx)
    if ctx.layout_type == "cta":
        return _render_cta(ctx)
    return _render_hero_or_editorial(ctx, is_editorial=False)
