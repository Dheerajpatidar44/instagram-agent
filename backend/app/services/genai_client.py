"""Shared Google Gen AI SDK client factory supporting Gemini Developer API and Vertex AI."""

from google import genai
from google.genai import types

from app.config import Settings, get_settings
from app.utils.errors import ConfigurationAppError, ErrorCategory


def create_genai_client(settings: Settings | None = None) -> genai.Client:
    """Instantiate a google-genai Client configured for Gemini Developer API or Vertex AI."""
    cfg = settings or get_settings()
    api_version = (cfg.google_genai_api_version or "v1").strip() or "v1"
    http_options = types.HttpOptions(api_version=api_version)

    if cfg.use_vertex_ai:
        if cfg.has_valid_api_key:
            # Vertex AI Express Mode with API key (routes to aiplatform.googleapis.com)
            return genai.Client(
                enterprise=True,
                api_key=cfg.google_api_key.strip(),
                http_options=http_options,
            )
        project = cfg.google_cloud_project.strip()
        if project:
            location = cfg.google_cloud_location.strip() or "global"
            return genai.Client(
                enterprise=True,
                project=project,
                location=location,
                http_options=http_options,
            )
        raise ConfigurationAppError(
            "Vertex AI / Enterprise mode is enabled without GOOGLE_API_KEY or GOOGLE_CLOUD_PROJECT.",
            user_message=(
                "Vertex AI mode is enabled, but neither GOOGLE_API_KEY nor "
                "GOOGLE_CLOUD_PROJECT (for ADC credentials) is configured in backend/.env."
            ),
            category=ErrorCategory.MISSING_API_KEY,
        )

    if not cfg.has_valid_api_key:
        raise ConfigurationAppError(
            "GOOGLE_API_KEY is missing or set to placeholder.",
            user_message=(
                "Google API key is not configured. Add a valid GOOGLE_API_KEY "
                "to backend/.env (or set DEV_MOCK_MODE=true for offline mock testing)."
            ),
            category=ErrorCategory.MISSING_API_KEY,
        )

    return genai.Client(
        enterprise=False,
        api_key=cfg.google_api_key.strip(),
        http_options=http_options,
    )
