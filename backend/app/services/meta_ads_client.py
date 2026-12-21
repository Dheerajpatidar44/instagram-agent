"""Async httpx client strictly targeting Meta Marketing API (graph.facebook.com)."""

import asyncio
import json
from datetime import datetime
from typing import Any, Optional

import httpx

from app.config import (
    Settings,
    get_settings,
    is_instagram_login_token,
    normalize_instagram_access_token,
)
from app.utils.errors import AppError, ConfigurationAppError, ErrorCategory
from app.utils.logging import get_logger

logger = get_logger(__name__)

_RATE_LIMIT_CODES = {4, 17, 32, 613, 80004}


def _parse_iso_dt(raw: str | None) -> Optional[datetime]:
    if not raw or not isinstance(raw, str):
        return None
    try:
        return datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except Exception:
        return None


def _normalize_budget(raw: Any) -> Optional[float]:
    """Meta returns budgets in minor currency units (e.g., paise/cents)."""
    if raw is None or raw == "":
        return None
    try:
        return round(float(raw) / 100.0, 2)
    except (ValueError, TypeError):
        return None


def parse_usage_pct(headers: dict[str, str]) -> float:
    """Extract highest utilization percentage from Meta usage headers."""
    max_pct = 0.0
    for header_name in ("x-ad-account-usage", "x-app-usage"):
        raw = headers.get(header_name)
        if not raw:
            continue
        try:
            obj = json.loads(raw)
            if isinstance(obj, dict):
                for key in ("acc_id_util_pct", "call_count", "total_cputime", "total_time"):
                    val = obj.get(key)
                    if val is not None:
                        max_pct = max(max_pct, float(val))
        except Exception:
            continue

    buc_raw = headers.get("x-business-use-case-usage")
    if buc_raw:
        try:
            buc = json.loads(buc_raw)
            if isinstance(buc, dict):
                for entries in buc.values():
                    if not isinstance(entries, list):
                        continue
                    for entry in entries:
                        if isinstance(entry, dict):
                            for key in ("call_count", "total_cputime", "total_time"):
                                val = entry.get(key)
                                if val is not None:
                                    max_pct = max(max_pct, float(val))
        except Exception:
            pass
    return round(max_pct, 2)


def extract_actions_summary(raw_actions: Any) -> dict[str, int]:
    """Normalize key conversion counts from Meta's actions array without double counting."""
    counts = {
        "link_clicks": 0,
        "landing_page_views": 0,
        "leads": 0,
        "messaging_conversations": 0,
    }
    if not isinstance(raw_actions, list):
        return counts
    by_type: dict[str, int] = {}
    for item in raw_actions:
        if not isinstance(item, dict):
            continue
        a_type = str(item.get("action_type") or "")
        try:
            val = int(float(item.get("value") or 0))
        except (ValueError, TypeError):
            val = 0
        if a_type:
            by_type[a_type] = val

    counts["link_clicks"] = by_type.get("link_click", 0)
    counts["landing_page_views"] = by_type.get("landing_page_view", 0)
    # Prefer unified 'lead' metric first to avoid double-counting grouped/pixel sub-events
    if "lead" in by_type:
        counts["leads"] = by_type["lead"]
    else:
        counts["leads"] = by_type.get("onsite_conversion.lead_grouped", 0) + by_type.get(
            "offsite_conversion.fb_pixel_lead", 0
        )
    counts["messaging_conversations"] = by_type.get(
        "onsite_conversion.messaging_conversation_started_7d", 0
    )
    return counts


class MetaAdsClient:
    """Async client for Meta Marketing API strictly using graph.facebook.com."""

    def __init__(
        self,
        settings: Settings | None = None,
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        self.settings = settings or get_settings()
        self._external_client = http_client
        self.last_usage_pct: float = 0.0

    def _get_token(self) -> str:
        token = normalize_instagram_access_token(self.settings.meta_ads_access_token)
        if not token or token == "YOUR_META_ADS_ACCESS_TOKEN":
            raise ConfigurationAppError(
                "META_ADS_ACCESS_TOKEN is not configured.",
                user_message="Meta Ads access token is missing. Set META_ADS_ACCESS_TOKEN in backend/.env.",
            )
        if is_instagram_login_token(token):
            raise ConfigurationAppError(
                "Instagram Login (IGAA) token cannot be used for Meta Marketing API.",
                user_message="Meta Ads requires a Business System User token (EAA...) for graph.facebook.com, not an Instagram Login (IGAA...) token.",
            )
        return token

    @property
    def base_url(self) -> str:
        ver = (self.settings.meta_ads_api_version or "v22.0").strip().lstrip("/")
        return f"https://graph.facebook.com/{ver}"

    async def _request_json(
        self,
        path: str,
        params: dict[str, Any],
        *,
        max_retries: int = 2,
    ) -> dict[str, Any]:
        token = self._get_token()
        req_params = {**params, "access_token": token}
        url = f"{self.base_url}/{path.lstrip('/')}"

        async def _do_call(client: httpx.AsyncClient) -> dict[str, Any]:
            for attempt in range(max_retries + 1):
                resp = await client.get(url, params=req_params, timeout=45.0)
                headers = {str(k).lower(): str(v) for k, v in resp.headers.items()}
                usage = parse_usage_pct(headers)
                if usage > 0:
                    self.last_usage_pct = max(self.last_usage_pct, usage)
                try:
                    payload = resp.json()
                except Exception:
                    payload = {"raw_text": resp.text}

                if resp.status_code < 400 and "error" not in payload:
                    if usage >= 85.0:
                        logger.warning("Meta Ads API usage high (%.1f%%); cooling down 5s.", usage)
                        await asyncio.sleep(5.0)
                    return payload

                err_info = payload.get("error") if isinstance(payload, dict) else {}
                err_code = err_info.get("code") if isinstance(err_info, dict) else None
                detail = (
                    err_info.get("message")
                    if isinstance(err_info, dict)
                    else str(payload)
                )
                is_rate_limit = resp.status_code == 429 or err_code in _RATE_LIMIT_CODES
                if is_rate_limit and attempt < max_retries:
                    wait_sec = 2.0 * (2**attempt)
                    logger.warning(
                        "Meta Ads rate limit (code=%s); retrying in %.1fs.",
                        err_code,
                        wait_sec,
                    )
                    await asyncio.sleep(wait_sec)
                    continue
                raise AppError(
                    f"Meta Marketing API error ({resp.status_code}, code={err_code}): {detail}",
                    user_message=f"Meta Ads API request failed: {detail}",
                    category=ErrorCategory.RATE_LIMIT if is_rate_limit else ErrorCategory.NETWORK_ERROR,
                    status_code=429 if is_rate_limit else 502,
                    retryable=is_rate_limit,
                )
            return {}

        if self._external_client is not None:
            return await _do_call(self._external_client)
        async with httpx.AsyncClient() as client:
            return await _do_call(client)

    async def _fetch_all_pages(
        self,
        path: str,
        params: dict[str, Any],
        *,
        max_pages: int = 30,
    ) -> list[dict[str, Any]]:
        all_rows: list[dict[str, Any]] = []
        after: str | None = None
        for _ in range(max_pages):
            page_params = {**params}
            if after:
                page_params["after"] = after
            payload = await self._request_json(path, page_params)
            data = payload.get("data") or []
            if isinstance(data, list):
                all_rows.extend(d for d in data if isinstance(d, dict))
            paging = payload.get("paging") or {}
            cursors = paging.get("cursors") or {}
            next_after = cursors.get("after") if isinstance(cursors, dict) else None
            if not next_after or not paging.get("next"):
                break
            after = str(next_after)
        return all_rows

    async def fetch_ad_account(self, ad_account_id: str) -> dict[str, Any]:
        payload = await self._request_json(
            ad_account_id,
            {"fields": "id,account_id,name,currency,timezone_name,account_status"},
        )
        return {
            "account_id": str(payload.get("id") or ad_account_id),
            "name": str(payload.get("name") or ad_account_id),
            "currency": str(payload.get("currency") or "INR"),
            "timezone_name": str(payload.get("timezone_name") or "Asia/Kolkata"),
            "account_status": int(payload.get("account_status") or 1),
        }

    async def fetch_campaigns(self, ad_account_id: str) -> list[dict[str, Any]]:
        raw_rows = await self._fetch_all_pages(
            f"{ad_account_id}/campaigns",
            {
                "fields": "id,name,objective,status,effective_status,daily_budget,lifetime_budget,start_time,stop_time",
                "limit": 100,
            },
        )
        return [
            {
                "id": str(r.get("id") or ""),
                "name": str(r.get("name") or ""),
                "objective": str(r.get("objective") or ""),
                "status": str(r.get("status") or ""),
                "effective_status": str(r.get("effective_status") or ""),
                "daily_budget": _normalize_budget(r.get("daily_budget")),
                "lifetime_budget": _normalize_budget(r.get("lifetime_budget")),
                "start_time": _parse_iso_dt(r.get("start_time")),
                "stop_time": _parse_iso_dt(r.get("stop_time")),
            }
            for r in raw_rows
            if r.get("id")
        ]

    async def fetch_adsets(self, ad_account_id: str) -> list[dict[str, Any]]:
        raw_rows = await self._fetch_all_pages(
            f"{ad_account_id}/adsets",
            {
                "fields": "id,campaign_id,name,status,effective_status,optimization_goal,bid_strategy,daily_budget,lifetime_budget,attribution_spec,targeting",
                "limit": 100,
            },
        )
        return [
            {
                "id": str(r.get("id") or ""),
                "campaign_id": str(r.get("campaign_id") or ""),
                "name": str(r.get("name") or ""),
                "status": str(r.get("status") or ""),
                "effective_status": str(r.get("effective_status") or ""),
                "optimization_goal": str(r.get("optimization_goal") or ""),
                "bid_strategy": r.get("bid_strategy"),
                "daily_budget": _normalize_budget(r.get("daily_budget")),
                "lifetime_budget": _normalize_budget(r.get("lifetime_budget")),
                "attribution_spec": r.get("attribution_spec") or [],
                "targeting_summary": r.get("targeting") or {},
            }
            for r in raw_rows
            if r.get("id") and r.get("campaign_id")
        ]

    async def fetch_ads(self, ad_account_id: str) -> list[dict[str, Any]]:
        raw_rows = await self._fetch_all_pages(
            f"{ad_account_id}/ads",
            {
                "fields": "id,campaign_id,adset_id,name,status,effective_status,creative{id,name,thumbnail_url,image_url,video_id,call_to_action_type,object_story_spec}",
                "limit": 100,
            },
        )
        result = []
        for r in raw_rows:
            if not (r.get("id") and r.get("campaign_id") and r.get("adset_id")):
                continue
            cr = r.get("creative") or {}
            video_id = cr.get("video_id")
            spec = cr.get("object_story_spec") or {}
            body_text = ""
            if isinstance(spec, dict):
                vdata = spec.get("video_data") or {}
                ldata = spec.get("link_data") or {}
                body_text = str(vdata.get("message") or ldata.get("message") or "")
                if not video_id and vdata.get("video_id"):
                    video_id = vdata.get("video_id")
            creative_format = "video" if video_id else ("image" if cr.get("image_url") else "unknown")
            result.append(
                {
                    "id": str(r.get("id")),
                    "campaign_id": str(r.get("campaign_id")),
                    "adset_id": str(r.get("adset_id")),
                    "name": str(r.get("name") or ""),
                    "status": str(r.get("status") or ""),
                    "effective_status": str(r.get("effective_status") or ""),
                    "creative_id": str(cr.get("id")) if cr.get("id") else None,
                    "video_id": str(video_id) if video_id else None,
                    "creative_format": creative_format,
                    "thumbnail_url": cr.get("thumbnail_url") or cr.get("image_url"),
                    "ad_copy_text": body_text or None,
                    "cta_type": cr.get("call_to_action_type"),
                }
            )
        return result

    async def fetch_daily_insights(
        self,
        ad_account_id: str,
        *,
        level: str,
        since: str,
        until: str,
    ) -> list[dict[str, Any]]:
        id_field = f"{level}_id" if level in ("campaign", "adset", "ad") else "ad_id"
        fields = [
            "campaign_id",
            "adset_id",
            "ad_id",
            "date_start",
            "spend",
            "impressions",
            "reach",
            "frequency",
            "cpm",
            "cpc",
            "ctr",
            "clicks",
            "inline_link_clicks",
            "actions",
        ]
        if level == "ad":
            fields.extend(
                [
                    "video_play_actions",
                    "video_thruplay_watched_actions",
                    "video_p25_watched_actions",
                    "video_p50_watched_actions",
                    "video_p75_watched_actions",
                    "video_p95_watched_actions",
                    "video_p100_watched_actions",
                    "video_avg_time_watched_actions",
                    "video_play_curve_actions",
                ]
            )
        raw_rows = await self._fetch_all_pages(
            f"{ad_account_id}/insights",
            {
                "level": level,
                "time_increment": 1,
                "time_range": json.dumps({"since": since, "until": until}),
                "fields": ",".join(fields),
                "limit": 100,
            },
        )
        normalized: list[dict[str, Any]] = []
        for r in raw_rows:
            entity_id = str(r.get(id_field) or "").strip()
            dt = str(r.get("date_start") or "").strip()[:10]
            if not entity_id or not dt:
                continue
            raw_actions = r.get("actions") or []
            act_summary = extract_actions_summary(raw_actions)
            inline_clicks = int(float(r.get("inline_link_clicks") or 0))
            normalized.append(
                {
                    "entity_level": level,
                    "entity_id": entity_id,
                    "date_start": dt,
                    "spend": float(r.get("spend") or 0.0),
                    "impressions": int(float(r.get("impressions") or 0)),
                    "reach": int(float(r.get("reach") or 0)),
                    "frequency": float(r.get("frequency") or 0.0),
                    "cpm": float(r.get("cpm") or 0.0),
                    "cpc": float(r.get("cpc") or 0.0),
                    "ctr": float(r.get("ctr") or 0.0),
                    "clicks": int(float(r.get("clicks") or 0)),
                    "link_clicks": inline_clicks or act_summary["link_clicks"],
                    "landing_page_views": act_summary["landing_page_views"],
                    "leads": act_summary["leads"],
                    "messaging_conversations": act_summary["messaging_conversations"],
                    "actions": raw_actions,
                    "_raw": r,
                }
            )
        return normalized

    async def fetch_period_insights(
        self,
        ad_account_id: str,
        *,
        level: str,
        since: str,
        until: str,
    ) -> dict[str, dict[str, Any]]:
        """Fetch deduplicated aggregate metrics for a date range (NO time_increment).

        Matches Meta Ads Manager exactly for unique metrics like Reach, Frequency, CTR, and Avg Watch Time.
        """
        id_field = f"{level}_id" if level in ("campaign", "adset", "ad") else "ad_id"
        fields = [
            "campaign_id",
            "adset_id",
            "ad_id",
            "spend",
            "impressions",
            "reach",
            "frequency",
            "cpm",
            "cpc",
            "ctr",
            "clicks",
            "inline_link_clicks",
            "actions",
        ]
        if level == "ad":
            fields.extend(
                [
                    "video_play_actions",
                    "video_thruplay_watched_actions",
                    "video_p25_watched_actions",
                    "video_p50_watched_actions",
                    "video_p75_watched_actions",
                    "video_p95_watched_actions",
                    "video_p100_watched_actions",
                    "video_avg_time_watched_actions",
                    "video_play_curve_actions",
                ]
            )
        raw_rows = await self._fetch_all_pages(
            f"{ad_account_id}/insights",
            {
                "level": level,
                "time_range": json.dumps({"since": since, "until": until}),
                "fields": ",".join(fields),
                "limit": 100,
            },
        )
        by_id: dict[str, dict[str, Any]] = {}
        for r in raw_rows:
            entity_id = str(r.get(id_field) or "").strip()
            if not entity_id:
                continue
            raw_actions = r.get("actions") or []
            act_summary = extract_actions_summary(raw_actions)
            inline_clicks = int(float(r.get("inline_link_clicks") or 0))
            by_id[entity_id] = {
                "entity_level": level,
                "entity_id": entity_id,
                "spend": float(r.get("spend") or 0.0),
                "impressions": int(float(r.get("impressions") or 0)),
                "reach": int(float(r.get("reach") or 0)),
                "frequency": float(r.get("frequency") or 0.0),
                "cpm": float(r.get("cpm") or 0.0),
                "cpc": float(r.get("cpc") or 0.0),
                "ctr": float(r.get("ctr") or 0.0),
                "clicks": int(float(r.get("clicks") or 0)),
                "link_clicks": inline_clicks or act_summary["link_clicks"],
                "landing_page_views": act_summary["landing_page_views"],
                "leads": act_summary["leads"],
                "messaging_conversations": act_summary["messaging_conversations"],
                "actions": raw_actions,
                "_raw": r,
            }
        return by_id
