"""Pydantic schemas for the global visual design system shared across slides."""

from pydantic import BaseModel, Field


class ColorPalette(BaseModel):
    """Hex color system shared across all slides in a generation."""

    primary: str = Field(description="Primary brand/dominant hex color, e.g. '#0F172A'.")
    secondary: str = Field(description="Secondary supporting hex color, e.g. '#1E293B'.")
    accent: str = Field(description="High-contrast accent hex color, e.g. '#F97316'.")
    background: str = Field(description="Primary canvas background hex color.")
    surface: str = Field(description="Card/badge/overlay surface hex color.")
    text_primary: str = Field(description="Main headline text hex color with strong contrast.")
    text_secondary: str = Field(description="Supporting body text hex color.")


class DesignSystem(BaseModel):
    """Consistent visual and typographic system applied across the entire generation."""

    design_theme: str = Field(description="Short theme title, e.g. 'Editorial Minimal Tech'.")
    design_description: str = Field(
        description="Concise summary of the aesthetic direction tailored to the topic."
    )
    color_palette: ColorPalette
    background_style: str = Field(
        description="Background texture/surface direction (e.g., matte slate studio gradient)."
    )
    typography_style: str = Field(
        description="Typographic personality (e.g., bold geometric sans headlines, clean body)."
    )
    visual_art_style: str = Field(
        description="Image generation medium & art direction (e.g., editorial 3D product render, film photography)."
    )
    lighting_style: str = Field(
        description="Lighting mood and key direction (e.g., soft diffused studio rim lighting)."
    )
    composition_rules: str = Field(
        description="Framing, focal balance, and negative space rules for text legibility."
    )
    spacing_rules: str = Field(
        description="Margin and breathing-room guidelines across slides."
    )
    branding_rules: str = Field(
        description="How brand name, slide numbers, or reference logos should appear."
    )
    visual_consistency_rules: str = Field(
        description="Elements kept consistent across slides while varying shot composition."
    )
    text_rendering_rules: str = Field(
        description="Contrast, overlay, and readability guidance for programmatic typography."
    )
    negative_visual_rules: str = Field(
        description="Visual pitfalls to avoid (e.g., stock-photo clichés, gibberish AI text, clutter)."
    )
