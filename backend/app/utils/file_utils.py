"""Safe filesystem path handling, filename sanitization, and upload validation."""

import re
import uuid
from pathlib import Path

from app.utils.errors import ValidationAppError

ALLOWED_IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp"}
ALLOWED_IMAGE_MIME_TYPES = {
    "image/png",
    "image/jpeg",
    "image/jpg",
    "image/webp",
}

_SAFE_CHAR_RE = re.compile(r"[^a-zA-Z0-9._-]+")


def sanitize_filename(filename: str, fallback_prefix: str = "file") -> str:
    """Sanitize a user-supplied filename to prevent path traversal or invalid names."""
    base = Path(filename or "").name.strip()
    cleaned = _SAFE_CHAR_RE.sub("_", base).strip("._")
    if not cleaned:
        cleaned = f"{fallback_prefix}_{uuid.uuid4().hex[:8]}"
    return cleaned[:120]


def validate_image_extension(filename: str, content_type: str | None = None) -> str:
    """Validate uploaded image extension and optional MIME type, returning normalized extension."""
    ext = Path(filename or "").suffix.lower()
    if ext not in ALLOWED_IMAGE_EXTENSIONS:
        raise ValidationAppError(
            f"Unsupported image extension '{ext}'. Allowed: PNG, JPG, JPEG, WebP."
        )
    if content_type and content_type.lower() not in ALLOWED_IMAGE_MIME_TYPES:
        raise ValidationAppError(
            f"Unsupported content type '{content_type}'. Allowed: PNG, JPG, JPEG, WebP."
        )
    return ext


def ensure_within_directory(base_dir: Path, target_path: Path) -> Path:
    """Resolve target_path and verify it resides inside base_dir."""
    resolved_base = base_dir.resolve()
    resolved_target = target_path.resolve()
    if resolved_target != resolved_base and resolved_base not in resolved_target.parents:
        raise ValidationAppError("Invalid file path outside allowed storage directory.")
    return resolved_target


def generate_prefixed_id(prefix: str) -> str:
    """Create a short, URL-safe unique identifier."""
    return f"{prefix}_{uuid.uuid4().hex[:12]}"
