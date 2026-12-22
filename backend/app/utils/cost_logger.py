"""Lightweight log-only AI API cost calculator using response.usage_metadata."""

from __future__ import annotations

import logging
import threading
from dataclasses import dataclass
from typing import Any

from app.config import get_settings

logger = logging.getLogger(__name__)

_lock = threading.Lock()
_gen_totals: dict[str, dict[str, Any]] = {}


@dataclass(frozen=True)
class AICostBreakdown:
    model: str
    call_type: str
    input_tokens: int
    output_tokens: int
    thinking_tokens: int
    cost_usd: float
    cost_inr: float


def _safe_int(obj: Any, attr: str) -> int:
    val = getattr(obj, attr, None)
    if val is None:
        return 0
    try:
        return max(0, int(val))
    except (TypeError, ValueError):
        return 0


def estimate_cost_from_response(
    response: Any,
    *,
    model: str,
    call_type: str = "text",
) -> AICostBreakdown:
    """Compute estimated USD/INR cost from a Gemini/Vertex generate_content response."""
    settings = get_settings()
    usage = getattr(response, "usage_metadata", None)
    input_tokens = _safe_int(usage, "prompt_token_count")
    output_tokens = _safe_int(usage, "candidates_token_count")
    thinking_tokens = _safe_int(usage, "thoughts_token_count")

    is_image = call_type == "image" or "image" in (model or "").lower()
    if is_image:
        in_usd = (input_tokens / 1_000_000.0) * settings.cost_image_input_per_1m_usd
        if output_tokens > 0:
            out_usd = (
                (output_tokens + thinking_tokens) / 1_000_000.0
            ) * settings.cost_image_output_per_1m_usd
        else:
            out_usd = settings.cost_image_fallback_per_image_usd
    else:
        in_usd = (input_tokens / 1_000_000.0) * settings.cost_text_input_per_1m_usd
        out_usd = (
            (output_tokens + thinking_tokens) / 1_000_000.0
        ) * settings.cost_text_output_per_1m_usd

    cost_usd = in_usd + out_usd
    cost_inr = cost_usd * settings.cost_usd_to_inr
    return AICostBreakdown(
        model=model,
        call_type="image" if is_image else "text",
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        thinking_tokens=thinking_tokens,
        cost_usd=cost_usd,
        cost_inr=cost_inr,
    )


def log_ai_cost(
    response: Any,
    *,
    model: str,
    call_type: str = "text",
    generation_id: str | None = None,
    slide_number: int | None = None,
    label: str | None = None,
) -> None:
    """Log single AI API call cost without ever raising."""
    try:
        bd = estimate_cost_from_response(response, model=model, call_type=call_type)
        parts = ["COST"]
        if generation_id:
            parts.append(f"gen={generation_id}")
        if slide_number is not None:
            parts.append(f"slide={slide_number}")
        if label:
            parts.append(f"label={label}")
        parts.append(f"type={bd.call_type}")
        parts.append(f"model={bd.model}")
        parts.append(
            f"in={bd.input_tokens} out={bd.output_tokens} think={bd.thinking_tokens}"
        )
        parts.append(f"${bd.cost_usd:.5f} (~Rs {bd.cost_inr:.2f})")
        logger.info(" | ".join(parts))

        if generation_id:
            with _lock:
                bucket = _gen_totals.setdefault(
                    generation_id,
                    {
                        "calls": 0,
                        "input_tokens": 0,
                        "output_tokens": 0,
                        "thinking_tokens": 0,
                        "cost_usd": 0.0,
                        "cost_inr": 0.0,
                    },
                )
                bucket["calls"] += 1
                bucket["input_tokens"] += bd.input_tokens
                bucket["output_tokens"] += bd.output_tokens
                bucket["thinking_tokens"] += bd.thinking_tokens
                bucket["cost_usd"] += bd.cost_usd
                bucket["cost_inr"] += bd.cost_inr
    except Exception:
        logger.debug("Skipping AI cost logging due to unexpected error.", exc_info=True)


def log_generation_cost_total(generation_id: str) -> None:
    """Log and clear accumulated in-memory cost summary for a generation."""
    try:
        with _lock:
            bucket = _gen_totals.pop(generation_id, None)
        if not bucket:
            return
        logger.info(
            "COST_TOTAL | gen=%s | calls=%d | in=%d out=%d think=%d | total=$%.5f (~Rs %.2f)",
            generation_id,
            bucket["calls"],
            bucket["input_tokens"],
            bucket["output_tokens"],
            bucket["thinking_tokens"],
            bucket["cost_usd"],
            bucket["cost_inr"],
        )
    except Exception:
        logger.debug("Skipping generation cost summary log.", exc_info=True)
