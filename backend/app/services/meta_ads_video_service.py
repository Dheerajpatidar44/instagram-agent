"""Video metric extraction, Hook Rate, Hold Rate, and retention curve parser for Meta Ads."""

from typing import Any


def _extract_action_int(raw: Any, preferred_types: tuple[str, ...] = ("video_view",)) -> int:
    """Extract an integer count from a Meta action array field."""
    if not raw or not isinstance(raw, list):
        return 0
    for item in raw:
        if not isinstance(item, dict):
            continue
        if item.get("action_type") in preferred_types:
            try:
                return int(float(item.get("value") or 0))
            except (ValueError, TypeError):
                return 0
    # Fallback to first entry if action_type differs
    first = raw[0] if isinstance(raw[0], dict) else {}
    try:
        return int(float(first.get("value") or 0))
    except (ValueError, TypeError):
        return 0


def _extract_action_float(raw: Any, preferred_types: tuple[str, ...] = ("video_view",)) -> float:
    if not raw or not isinstance(raw, list):
        return 0.0
    for item in raw:
        if not isinstance(item, dict):
            continue
        if item.get("action_type") in preferred_types:
            try:
                return float(item.get("value") or 0.0)
            except (ValueError, TypeError):
                return 0.0
    first = raw[0] if isinstance(raw[0], dict) else {}
    try:
        return float(first.get("value") or 0.0)
    except (ValueError, TypeError):
        return 0.0


def extract_play_curve(raw: Any) -> list[float]:
    """Parse Meta's 21-bucket video_play_curve_actions into a clean list of percentages."""
    if not raw or not isinstance(raw, list):
        return []
    for item in raw:
        if not isinstance(item, dict):
            continue
        val = item.get("value")
        if isinstance(val, list):
            curve: list[float] = []
            for pt in val:
                try:
                    curve.append(round(float(pt), 2))
                except (ValueError, TypeError):
                    curve.append(0.0)
            return curve
    return []


def compute_video_metrics(raw_insight: dict[str, Any]) -> dict[str, Any] | None:
    """Extract video metrics from one Meta Insights row. Returns None for non-video ads."""
    actions = raw_insight.get("actions") or []
    plays = _extract_action_int(raw_insight.get("video_play_actions"))
    # Primary reliable source for 3s video views is actions[action_type="video_view"]
    v3s = 0
    if isinstance(actions, list):
        for act in actions:
            if isinstance(act, dict) and act.get("action_type") == "video_view":
                try:
                    v3s = int(float(act.get("value") or 0))
                except (ValueError, TypeError):
                    v3s = 0
                break
    if v3s == 0:
        v3s = _extract_action_int(raw_insight.get("video_3_sec_watched_actions"))

    thru = _extract_action_int(raw_insight.get("video_thruplay_watched_actions"))
    p25 = _extract_action_int(raw_insight.get("video_p25_watched_actions"))
    p50 = _extract_action_int(raw_insight.get("video_p50_watched_actions"))
    p75 = _extract_action_int(raw_insight.get("video_p75_watched_actions"))
    p95 = _extract_action_int(raw_insight.get("video_p95_watched_actions"))
    p100 = _extract_action_int(raw_insight.get("video_p100_watched_actions"))
    avg_watch = _extract_action_float(raw_insight.get("video_avg_time_watched_actions"))
    curve = extract_play_curve(raw_insight.get("video_play_curve_actions"))

    has_video_signal = any(
        [plays > 0, v3s > 0, thru > 0, p25 > 0, p50 > 0, p100 > 0, bool(curve)]
    )
    if not has_video_signal:
        return None

    impressions = 0
    try:
        impressions = int(float(raw_insight.get("impressions") or 0))
    except (ValueError, TypeError):
        impressions = 0

    hook_rate_pct = round((v3s / impressions) * 100.0, 2) if impressions > 0 else 0.0
    hold_rate_pct = round((thru / v3s) * 100.0, 2) if v3s > 0 else 0.0
    completion_rate_pct = round((p100 / plays) * 100.0, 2) if plays > 0 else 0.0

    return {
        "ad_id": str(raw_insight.get("ad_id") or "").strip(),
        "date_start": str(raw_insight.get("date_start") or "").strip()[:10],
        "video_plays": plays,
        "video_3s_views": v3s,
        "thruplays": thru,
        "p25": p25,
        "p50": p50,
        "p75": p75,
        "p95": p95,
        "p100": p100,
        "avg_watch_time_sec": round(avg_watch, 2),
        "hook_rate_pct": hook_rate_pct,
        "hold_rate_pct": hold_rate_pct,
        "completion_rate_pct": completion_rate_pct,
        "play_curve": curve,
    }
