"""Centralized exception types and AI error classification."""

from enum import Enum
from typing import Optional


class ErrorCategory(str, Enum):
    VALIDATION = "validation"
    NOT_FOUND = "not_found"
    CONFLICT = "conflict"
    MISSING_API_KEY = "missing_api_key"
    INVALID_API_KEY = "invalid_api_key"
    INVALID_MODEL = "invalid_model"
    UNSUPPORTED_PARAMETER = "unsupported_parameter"
    RATE_LIMIT = "rate_limit"
    QUOTA_EXHAUSTED = "quota_exhausted"
    SAFETY_REJECTION = "safety_rejection"
    NETWORK_ERROR = "network_error"
    TIMEOUT = "timeout"
    INVALID_RESPONSE = "invalid_response"
    IMAGE_PROCESSING = "image_processing"
    STORAGE_ERROR = "storage_error"
    DATABASE_ERROR = "database_error"
    UNKNOWN = "unknown"


class AppError(Exception):
    """Base application error carrying safe user-facing messages."""

    def __init__(
        self,
        message: str,
        *,
        user_message: Optional[str] = None,
        category: ErrorCategory = ErrorCategory.UNKNOWN,
        status_code: int = 500,
        retryable: bool = False,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.user_message = user_message or message
        self.category = category
        self.status_code = status_code
        self.retryable = retryable


class ValidationAppError(AppError):
    def __init__(self, message: str, user_message: Optional[str] = None) -> None:
        super().__init__(
            message,
            user_message=user_message or message,
            category=ErrorCategory.VALIDATION,
            status_code=400,
            retryable=False,
        )


class NotFoundAppError(AppError):
    def __init__(self, message: str, user_message: Optional[str] = None) -> None:
        super().__init__(
            message,
            user_message=user_message or message,
            category=ErrorCategory.NOT_FOUND,
            status_code=404,
            retryable=False,
        )


class ConflictAppError(AppError):
    def __init__(self, message: str, user_message: Optional[str] = None) -> None:
        super().__init__(
            message,
            user_message=user_message or message,
            category=ErrorCategory.CONFLICT,
            status_code=409,
            retryable=False,
        )


class ConfigurationAppError(AppError):
    def __init__(
        self,
        message: str,
        user_message: Optional[str] = None,
        category: ErrorCategory = ErrorCategory.MISSING_API_KEY,
    ) -> None:
        super().__init__(
            message,
            user_message=user_message or message,
            category=category,
            status_code=500,
            retryable=False,
        )


class AIAPIError(AppError):
    def __init__(
        self,
        message: str,
        *,
        user_message: str,
        category: ErrorCategory,
        retryable: bool,
        status_code: int = 502,
    ) -> None:
        super().__init__(
            message,
            user_message=user_message,
            category=category,
            status_code=status_code,
            retryable=retryable,
        )


class ImageProcessingError(AppError):
    def __init__(self, message: str, user_message: Optional[str] = None) -> None:
        super().__init__(
            message,
            user_message=user_message or "Image processing failed.",
            category=ErrorCategory.IMAGE_PROCESSING,
            status_code=500,
            retryable=False,
        )


def classify_genai_error(exc: Exception, model_name: Optional[str] = None) -> AIAPIError:
    """Classify Google Gen AI SDK exceptions into retryable vs non-retryable errors."""
    if isinstance(exc, AIAPIError):
        return exc

    raw_msg = str(exc)
    lower = raw_msg.lower()
    status_code = getattr(exc, "code", None) or getattr(exc, "status_code", None)

    # Check API key / service permission issues
    if "service_disabled" in lower or "has not been used in project" in lower:
        return AIAPIError(
            raw_msg,
            user_message=(
                "The target Google AI API is disabled for this project or the wrong "
                "endpoint mode is active (Gemini Developer API vs Vertex AI). "
                "Verify GOOGLE_GENAI_USE_ENTERPRISE / GOOGLE_CLOUD_PROJECT or enable the API."
            ),
            category=ErrorCategory.INVALID_API_KEY,
            retryable=False,
            status_code=403,
        )

    if (
        status_code in (401, 403)
        or "api key not valid" in lower
        or "invalid api key" in lower
        or "permission denied" in lower
        or "unauthenticated" in lower
    ):
        return AIAPIError(
            raw_msg,
            user_message=(
                "Google AI API key is invalid or lacks permission. "
                "Verify GOOGLE_API_KEY in the backend configuration."
            ),
            category=ErrorCategory.INVALID_API_KEY,
            retryable=False,
            status_code=401,
        )

    # Check model availability / unsupported model ID
    if (
        status_code == 404
        or ("model" in lower and ("not found" in lower or "not supported" in lower or "does not exist" in lower))
    ):
        model_label = f" '{model_name}'" if model_name else ""
        return AIAPIError(
            raw_msg,
            user_message=(
                f"Configured model{model_label} is not found or not supported by the API. "
                "Update the model ID in backend .env configuration."
            ),
            category=ErrorCategory.INVALID_MODEL,
            retryable=False,
            status_code=400,
        )

    # Check safety rejections
    if (
        "safety" in lower
        or "blocked" in lower
        or "prohibited" in lower
        or "recitation" in lower
        or "policy" in lower
    ):
        return AIAPIError(
            raw_msg,
            user_message=(
                "The image or content request was rejected by AI safety filters. "
                "Please adjust the wording or reference image and try again."
            ),
            category=ErrorCategory.SAFETY_REJECTION,
            retryable=False,
            status_code=422,
        )

    # Check quota exhaustion vs transient rate limit
    if "quota" in lower or "billing" in lower or "exceeded your current quota" in lower:
        return AIAPIError(
            raw_msg,
            user_message=(
                "Google AI API quota has been exhausted. "
                "Check your Google AI billing/quota limits before retrying."
            ),
            category=ErrorCategory.QUOTA_EXHAUSTED,
            retryable=False,
            status_code=429,
        )

    if status_code == 429 or "rate limit" in lower or "resource exhausted" in lower or "too many requests" in lower:
        return AIAPIError(
            raw_msg,
            user_message="AI service rate limit reached. Retrying shortly or please try again in a moment.",
            category=ErrorCategory.RATE_LIMIT,
            retryable=True,
            status_code=429,
        )

    # Invalid / unsupported request parameters
    if status_code == 400 or "invalid argument" in lower or "unsupported" in lower:
        return AIAPIError(
            raw_msg,
            user_message=(
                "The AI model rejected the request parameters. "
                "Check model capability settings or reference format."
            ),
            category=ErrorCategory.UNSUPPORTED_PARAMETER,
            retryable=False,
            status_code=400,
        )

    # Timeout errors
    if isinstance(exc, TimeoutError) or "timeout" in lower or "timed out" in lower or status_code == 504:
        return AIAPIError(
            raw_msg,
            user_message="The AI service timed out while processing the request.",
            category=ErrorCategory.TIMEOUT,
            retryable=True,
            status_code=504,
        )

    # Transient server / network errors
    if (
        status_code in (500, 502, 503)
        or isinstance(exc, ConnectionError)
        or "connection" in lower
        or "temporarily unavailable" in lower
        or "internal error" in lower
        or "service unavailable" in lower
    ):
        return AIAPIError(
            raw_msg,
            user_message="Temporary AI service or network error occurred.",
            category=ErrorCategory.NETWORK_ERROR,
            retryable=True,
            status_code=503,
        )

    return AIAPIError(
        raw_msg,
        user_message="An unexpected error occurred while communicating with the AI service.",
        category=ErrorCategory.UNKNOWN,
        retryable=False,
        status_code=502,
    )
