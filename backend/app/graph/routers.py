"""Conditional routing helpers for the streamlined LangGraph generation workflow."""

from app.config import get_settings
from app.graph.state import GenerationState


def after_validate_router(state: GenerationState) -> str:
    """Abort directly to finalize if input validation fails."""
    if state.get("fatal_error"):
        return "finalize"
    return "plan_generation"


def after_planning_router(state: GenerationState) -> str:
    """Abort directly to finalize if planning encounters a fatal error."""
    if state.get("fatal_error"):
        return "finalize"
    return "generate_images"


def after_validate_images_router(state: GenerationState) -> str:
    """Skip slow AI QC loop by default unless ENABLE_AI_QUALITY_REVIEW=true."""
    settings = get_settings()
    if settings.enable_ai_quality_review and state.get("final_images"):
        return "review_quality"
    return "finalize"


after_generate_images_router = after_validate_images_router


def correction_router(state: GenerationState) -> str:
    """Route to targeted correction if needed and budget allows, otherwise finalize."""
    settings = get_settings()
    attempts = state.get("correction_attempts", 0)
    if attempts >= settings.max_regeneration_attempts:
        return "finalize"

    if not state.get("final_images"):
        return "finalize"

    # Check Python validation failures first
    validation_results = state.get("validation_results") or {}
    has_validation_fail = any(
        not res.get("passed", False) for res in validation_results.values()
    )
    if has_validation_fail:
        return "correct_images"

    # Check AI quality review recommendations
    quality = state.get("quality_results")
    if quality is not None:
        needs_fix = any(
            s.status == "needs_correction" and s.correction_action != "none"
            for s in quality.slides
        )
        if needs_fix:
            return "correct_images"

    return "finalize"
