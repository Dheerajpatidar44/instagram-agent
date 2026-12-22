"""Loosely coupled IOTA Academy Instagram Algorithm & Audience Forecast service."""

from typing import Any, Literal, Optional

from app.config import Settings, get_settings
from app.schemas.strategist import AlgorithmForecast, CityTier, IotaAudienceSegment
from app.services.instagram_insights_service import InstagramInsightsService
from app.utils.logging import get_logger

logger = get_logger(__name__)

MIN_MATURE_POSTS_FOR_CALIBRATION = 10


class AlgorithmForecastService:
    """Computes Reach/Save/Share/Follow forecasts gated on reliable 7-day IOTA history."""

    def __init__(
        self,
        settings: Settings | None = None,
        insights_service: InstagramInsightsService | None = None,
    ) -> None:
        self.settings = settings or get_settings()
        self.insights_service = insights_service or InstagramInsightsService(self.settings)

    @staticmethod
    def infer_audience_and_tier(
        *, domain: str, topic_text: str
    ) -> tuple[IotaAudienceSegment, CityTier]:
        low = f"{domain} {topic_text}".lower()
        if any(k in low for k in ("interview", "resume", "job", "hiring", "apply", "switch")):
            return "job_seekers", "tier_1_and_2"
        if any(k in low for k in ("fresher", "graduate", "first job", "entry level")):
            return "freshers", "tier_1_and_2"
        if any(k in low for k in ("college", "student", "internship", "campus", "semester")):
            return "college_students", "tier_1_and_2"
        if any(k in low for k in ("excel", "mis", "dashboard", "meeting", "productivity", "manager", "office")):
            return "working_professionals", "tier_1_and_2"
        return "aspiring_analysts_ai_learners", "tier_1_and_2"

    async def forecast_concept(
        self,
        *,
        domain: str,
        topic_title: str,
        medium: Literal["single_post", "carousel"],
        slide_count: int = 1,
        copy_text: str = "",
        growth_summary: dict[str, Any] | None = None,
    ) -> AlgorithmForecast:
        """Return an optional algorithm forecast calibrated from 7-day mature IG history when >= 10 posts exist."""
        segment, city_tier = self.infer_audience_and_tier(
            domain=domain, topic_text=f"{topic_title} {copy_text}"
        )

        growth: dict[str, Any] = growth_summary if growth_summary is not None else {}
        if growth_summary is None:
            try:
                growth = await self.insights_service.get_growth_insights(maturity_hours=168)
            except Exception as exc:
                logger.debug("AlgorithmForecast history lookup skipped: %s", exc)

        mature_count = int(growth.get("mature_scored_count") or 0)
        calibrated = mature_count >= MIN_MATURE_POSTS_FOR_CALIBRATION

        # Baseline signal heuristics (used gently; calibrated by real format/domain benchmarks when available)
        is_carousel = medium == "carousel" or slide_count > 1
        save_score = 7.8 if is_carousel else 7.2
        share_score = 7.4 if segment in ("freshers", "job_seekers", "college_students") else 6.9
        reach_score = 7.5
        follow_score = 7.3

        tip = (
            "Keep Slide 1 hook ultra-clear in plain English for Tier 1 & Tier 2 learners."
            if is_carousel
            else "Pair a strong visual centerpiece with a clear 'Save for revision' takeaway."
        )

        if calibrated:
            fmt_key = "carousel" if is_carousel else "image"
            fmt_stats = (growth.get("format_comparison") or {}).get(fmt_key) or {}
            if fmt_stats.get("count", 0) >= 3:
                avg_save = float(fmt_stats.get("avg_save_rate_pct") or 0.0)
                avg_share = float(fmt_stats.get("avg_share_rate_pct") or 0.0)
                save_score = round(min(9.6, max(5.5, 6.2 + avg_save * 0.45)), 1)
                share_score = round(min(9.6, max(5.5, 6.0 + avg_share * 0.55)), 1)

            dom_list = growth.get("domain_rankings") or []
            dom_match = next(
                (d for d in dom_list if str(d.get("domain", "")).lower() == domain.lower()),
                None,
            )
            if dom_match and int(dom_match.get("post_count") or 0) >= 2:
                reach_score = round(min(9.5, reach_score + 0.6), 1)
                tip = (
                    f"Calibrated on {mature_count} 7-day mature IOTA posts: "
                    f"'{domain}' has median reach {dom_match.get('median_reach', 0)}."
                )

        return AlgorithmForecast(
            calibration_status="calibrated" if calibrated else "insufficient_history",
            mature_posts_used=mature_count,
            audience_segment=segment,
            city_tier=city_tier,
            reach_potential=reach_score,
            save_potential=save_score,
            share_potential=share_score,
            follow_potential=follow_score,
            optimization_tip=tip,
        )
