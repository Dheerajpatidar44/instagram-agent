"""Thread-safe Playwright browser helpers compatible with Windows Uvicorn reload loops."""

import asyncio
import io
import os
from urllib.parse import urlparse

from PIL import Image

from app.utils.logging import get_logger

logger = get_logger(__name__)

_BROWSER_CANDIDATES = (
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
)


def find_browser_executable() -> str | None:
    """Locate an installed Chromium-based browser binary on Windows/Linux."""
    for path_str in _BROWSER_CANDIDATES:
        if os.path.isfile(path_str):
            return path_str
    return None


def _sync_render_html(
    html_doc: str,
    *,
    target_width: int,
    target_height: int,
    dpi_scale: int = 2,
) -> bytes:
    from playwright.sync_api import sync_playwright

    executable = find_browser_executable()
    scale = max(1, min(3, dpi_scale))
    with sync_playwright() as p:
        launch_kwargs: dict = {
            "headless": True,
            "args": ["--no-sandbox", "--disable-gpu"],
        }
        if executable:
            launch_kwargs["executable_path"] = executable
        browser = p.chromium.launch(**launch_kwargs)
        try:
            page = browser.new_page(
                viewport={"width": target_width, "height": target_height},
                device_scale_factor=scale,
            )
            page.set_content(html_doc, wait_until="load")
            raw_png = page.screenshot(type="png")
        finally:
            browser.close()

    if scale == 1:
        return raw_png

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


async def render_html_to_png_bytes(
    html_doc: str,
    *,
    target_width: int,
    target_height: int,
    dpi_scale: int = 2,
) -> bytes:
    """Render HTML to supersampled PNG in a worker thread (safe under SelectorEventLoop)."""
    return await asyncio.to_thread(
        _sync_render_html,
        html_doc,
        target_width=target_width,
        target_height=target_height,
        dpi_scale=dpi_scale,
    )


def _sync_resolve_url(url: str, *, blocked_host: str = "news.google.com") -> str:
    from playwright.sync_api import sync_playwright

    executable = find_browser_executable()
    with sync_playwright() as p:
        launch_kwargs: dict = {
            "headless": True,
            "args": ["--no-sandbox", "--disable-gpu"],
        }
        if executable:
            launch_kwargs["executable_path"] = executable
        browser = p.chromium.launch(**launch_kwargs)
        try:
            page = browser.new_page()
            page.goto(url, wait_until="domcontentloaded", timeout=10000)
            if blocked_host in (page.url or ""):
                page.wait_for_url(
                    lambda u: blocked_host not in u,
                    wait_until="domcontentloaded",
                    timeout=8000,
                )
            resolved = (page.url or "").strip()
            if resolved.startswith(("http://", "https://")) and blocked_host not in resolved:
                return resolved
        finally:
            browser.close()
    return url


async def resolve_redirect_url(url: str, *, source_host: str = "news.google.com") -> str:
    """Resolve JS-based redirect URLs in a worker thread via Chromium."""
    if urlparse(url).netloc.lower() != source_host:
        return url
    try:
        return await asyncio.to_thread(_sync_resolve_url, url, blocked_host=source_host)
    except Exception as exc:
        logger.debug("Browser URL resolution fallback triggered: %s", exc)
        return url
