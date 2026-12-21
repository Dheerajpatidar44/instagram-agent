"""Protected admin REST API endpoints for the Meta Ads Analyzer module."""

from datetime import datetime, timedelta, timezone
from typing import Any, Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.auth import require_admin_auth
from app.config import get_settings, normalize_instagram_access_token
from app.database.meta_ads_repository import MetaAdsRepository
from app.database.session import get_db_session
from app.schemas.meta_ads import (
    MetaAccountSummary,
    MetaActiveDashboardResponse,
    MetaSyncRunRow,
    MetaSyncStatusResponse,
    TriggerMetaAdsSyncRequest,
    UpdateMetaAccountTargetsRequest,
)
from app.services.meta_ads_advisor_service import generate_active_ad_suggestions
from app.services.meta_ads_client import MetaAdsClient
from app.utils.errors import NotFoundAppError
from app.workers.meta_ads_sync_worker import get_meta_ads_sync_worker

# Short-lived in-memory TTL cache for exact aggregate period insights (deduplicated reach/frequency)
_PERIOD_CACHE: dict[tuple[str, str, str], tuple[float, dict[str, dict[str, Any]], dict[str, dict[str, Any]]]] = {}
_PERIOD_CACHE_TTL_SEC = 300.0

router = APIRouter(
    prefix="/api/dashboard/meta-ads",
    tags=["meta-ads"],
    dependencies=[Depends(require_admin_auth)],
)

_IST = timezone(timedelta(hours=5, minutes=30))


def _default_date_range(since: str | None, until: str | None) -> tuple[str, str]:
    today = datetime.now(_IST).date()
    end_str = (until or today.isoformat()).strip()[:10]
    start_str = (since or (today - timedelta(days=29)).isoformat()).strip()[:10]
    return start_str, end_str


def _mask_token(raw: str) -> Optional[str]:
    clean = normalize_instagram_access_token(raw)
    if not clean:
        return None
    if len(clean) <= 8:
        return "****"
    return f"{clean[:4]}...{clean[-4:]}"


def _serialize_account(acct: Any) -> MetaAccountSummary:
    return MetaAccountSummary(
        id=acct.id,
        name=acct.name,
        currency=acct.currency,
        timezone_name=acct.timezone_name,
        account_status=acct.account_status,
        is_active=acct.is_active,
        target_cpl=float(acct.target_cpl or 0.0),
        min_sample_spend=float(acct.min_sample_spend or 500.0),
        automation_level=int(acct.automation_level or 1),
        sync_status=acct.sync_status,
        backfill_completed=bool(acct.backfill_completed),
        last_api_usage_pct=float(acct.last_api_usage_pct or 0.0),
        last_synced_at=acct.last_synced_at.isoformat() if acct.last_synced_at else None,
        last_error=acct.last_error,
    )


@router.get("/status", response_model=MetaSyncStatusResponse)
async def get_meta_ads_status(
    session: AsyncSession = Depends(get_db_session),
) -> MetaSyncStatusResponse:
    """Return Meta Ads configuration state and connected account summaries (token masked)."""
    settings = get_settings()
    repo = MetaAdsRepository(session)
    accounts = await repo.list_accounts()
    return MetaSyncStatusResponse(
        enabled=settings.meta_ads_enabled,
        configured=settings.has_meta_ads_config,
        api_version=settings.meta_ads_api_version,
        automation_level=settings.meta_ads_automation_level,
        token_preview=_mask_token(settings.meta_ads_access_token),
        accounts=[_serialize_account(a) for a in accounts],
    )


@router.post("/sync")
async def trigger_meta_ads_sync(
    body: Optional[TriggerMetaAdsSyncRequest] = None,
) -> dict[str, Any]:
    """Trigger a non-blocking background Meta Ads synchronization pass."""
    settings = get_settings()
    if not settings.has_meta_ads_config:
        return {
            "started": False,
            "message": "Meta Ads is not configured yet. Set META_ADS_ACCESS_TOKEN (EAA...) and META_ADS_AD_ACCOUNT_IDS in backend/.env.",
        }
    req = body or TriggerMetaAdsSyncRequest()
    started = get_meta_ads_sync_worker(settings).trigger_now(
        account_id=req.account_id,
        sync_type=req.sync_type,
    )
    return {
        "started": started,
        "message": (
            f"Background Meta Ads {req.sync_type} sync started."
            if started
            else "A Meta Ads sync is already running."
        ),
    }


@router.get("/active-dashboard", response_model=MetaActiveDashboardResponse)
async def get_active_meta_ads_dashboard(
    account_id: Optional[str] = Query(default=None),
    since: Optional[str] = Query(default=None),
    until: Optional[str] = Query(default=None),
    session: AsyncSession = Depends(get_db_session),
) -> MetaActiveDashboardResponse:
    """Single clean payload returning ONLY ACTIVE campaigns, ACTIVE video ads, exact aggregate reach, and AI suggestions."""
    import time

    settings = get_settings()
    start_str, end_str = _default_date_range(since, until)
    repo = MetaAdsRepository(session)
    accounts = await repo.list_accounts()
    selected_acct = (
        next((a for a in accounts if a.id == account_id), None)
        if account_id
        else (accounts[0] if accounts else None)
    )
    eff_acct_id = selected_acct.id if selected_acct else account_id

    cmp_override: dict[str, dict[str, Any]] | None = None
    ad_override: dict[str, dict[str, Any]] | None = None
    data_source = "db_cached"

    # Fetch exact deduplicated aggregate reach/frequency from Meta Insights API (5-min TTL cache)
    if settings.has_meta_ads_config and eff_acct_id:
        cache_key = (eff_acct_id, start_str, end_str)
        cached = _PERIOD_CACHE.get(cache_key)
        now_ts = time.monotonic()
        if cached and (now_ts - cached[0]) < _PERIOD_CACHE_TTL_SEC:
            cmp_override, ad_override = cached[1], cached[2]
            data_source = "meta_live_aggregate"
        else:
            try:
                client = MetaAdsClient(settings)
                cmp_override = await client.fetch_period_insights(
                    eff_acct_id, level="campaign", since=start_str, until=end_str
                )
                ad_override = await client.fetch_period_insights(
                    eff_acct_id, level="ad", since=start_str, until=end_str
                )
                _PERIOD_CACHE[cache_key] = (now_ts, cmp_override, ad_override)
                data_source = "meta_live_aggregate"
            except Exception:
                cmp_override = None
                ad_override = None
                data_source = "db_cached"

    _, active_campaigns = await repo.list_campaigns_with_metrics(
        account_id=eff_acct_id,
        since=start_str,
        until=end_str,
        active_only=True,
        period_override=cmp_override,
        limit=100,
    )
    _, active_ads = await repo.list_ads_with_metrics(
        account_id=eff_acct_id,
        campaign_id=None,
        adset_id=None,
        since=start_str,
        until=end_str,
        active_campaigns_only=True,
        period_override=ad_override,
        limit=200,
    )
    _, active_videos = await repo.list_video_analytics(
        account_id=eff_acct_id,
        since=start_str,
        until=end_str,
        active_campaigns_only=True,
        sort_by="hook_rate_pct",
        period_ad_override=ad_override,
        limit=100,
    )

    total_spend = round(sum(float(c.get("spend") or 0.0) for c in active_campaigns), 2)
    total_impressions = sum(int(c.get("impressions") or 0) for c in active_campaigns)
    total_reach = sum(int(c.get("reach") or 0) for c in active_campaigns)
    total_leads = sum(int(c.get("leads") or 0) for c in active_campaigns)
    avg_cpl = round(total_spend / total_leads, 2) if total_leads > 0 else None

    currency = selected_acct.currency if selected_acct else "INR"
    target_cpl = float(selected_acct.target_cpl or 0.0) if selected_acct else float(settings.meta_ads_target_cpl or 0.0)
    min_sample_spend = float(selected_acct.min_sample_spend or 500.0) if selected_acct else float(settings.meta_ads_min_sample_spend or 500.0)

    suggestions = generate_active_ad_suggestions(
        active_campaigns=active_campaigns,
        active_ads=active_ads,
        active_videos=active_videos,
        currency=currency,
        target_cpl=target_cpl,
        min_sample_spend=min_sample_spend,
    )

    return MetaActiveDashboardResponse(
        account_id=eff_acct_id,
        account_name=selected_acct.name if selected_acct else "",
        currency=currency,
        since=start_str,
        until=end_str,
        configured=settings.has_meta_ads_config,
        target_cpl=target_cpl,
        min_sample_spend=min_sample_spend,
        total_spend=total_spend,
        total_impressions=total_impressions,
        total_reach=total_reach,
        total_leads=total_leads,
        avg_cpl=avg_cpl,
        sync_status=selected_acct.sync_status if selected_acct else "idle",
        last_synced_at=(
            selected_acct.last_synced_at.isoformat()
            if (selected_acct and selected_acct.last_synced_at)
            else None
        ),
        data_source=data_source,  # type: ignore[arg-type]
        active_campaigns=active_campaigns,
        active_ads=active_ads,
        active_videos=active_videos,
        suggestions=suggestions,
    )


@router.get("/overview")
async def get_meta_ads_overview(
    account_id: Optional[str] = Query(default=None),
    since: Optional[str] = Query(default=None),
    until: Optional[str] = Query(default=None),
    session: AsyncSession = Depends(get_db_session),
) -> dict[str, Any]:
    """Return DB-first KPI totals, daily trend series, winner ad, and attention ads."""
    start_str, end_str = _default_date_range(since, until)
    repo = MetaAdsRepository(session)
    return await repo.get_overview_data(
        account_id=account_id, since=start_str, until=end_str
    )


@router.get("/campaigns")
async def list_meta_campaigns(
    account_id: Optional[str] = Query(default=None),
    since: Optional[str] = Query(default=None),
    until: Optional[str] = Query(default=None),
    status: Optional[str] = Query(default=None),
    search: Optional[str] = Query(default=None),
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    session: AsyncSession = Depends(get_db_session),
) -> dict[str, Any]:
    """List campaigns with aggregated metrics for the selected date range."""
    start_str, end_str = _default_date_range(since, until)
    repo = MetaAdsRepository(session)
    total, items = await repo.list_campaigns_with_metrics(
        account_id=account_id,
        since=start_str,
        until=end_str,
        status=status,
        search=search,
        limit=limit,
        offset=offset,
    )
    return {"total": total, "items": items}


@router.get("/adsets")
async def list_meta_adsets(
    account_id: Optional[str] = Query(default=None),
    campaign_id: Optional[str] = Query(default=None),
    since: Optional[str] = Query(default=None),
    until: Optional[str] = Query(default=None),
    status: Optional[str] = Query(default=None),
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    session: AsyncSession = Depends(get_db_session),
) -> dict[str, Any]:
    """List ad sets (optionally filtered by campaign_id) with aggregated metrics."""
    start_str, end_str = _default_date_range(since, until)
    repo = MetaAdsRepository(session)
    total, items = await repo.list_adsets_with_metrics(
        account_id=account_id,
        campaign_id=campaign_id,
        since=start_str,
        until=end_str,
        status=status,
        limit=limit,
        offset=offset,
    )
    return {"total": total, "items": items}


@router.get("/ads")
async def list_meta_ads(
    account_id: Optional[str] = Query(default=None),
    campaign_id: Optional[str] = Query(default=None),
    adset_id: Optional[str] = Query(default=None),
    since: Optional[str] = Query(default=None),
    until: Optional[str] = Query(default=None),
    status: Optional[str] = Query(default=None),
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    session: AsyncSession = Depends(get_db_session),
) -> dict[str, Any]:
    """List individual ads with creative metadata and aggregated metrics."""
    start_str, end_str = _default_date_range(since, until)
    repo = MetaAdsRepository(session)
    total, items = await repo.list_ads_with_metrics(
        account_id=account_id,
        campaign_id=campaign_id,
        adset_id=adset_id,
        since=start_str,
        until=end_str,
        status=status,
        limit=limit,
        offset=offset,
    )
    return {"total": total, "items": items}


@router.get("/video-analytics")
async def get_meta_video_analytics(
    account_id: Optional[str] = Query(default=None),
    since: Optional[str] = Query(default=None),
    until: Optional[str] = Query(default=None),
    sort_by: str = Query(default="hook_rate_pct"),
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    session: AsyncSession = Depends(get_db_session),
) -> dict[str, Any]:
    """List video ad metrics including Hook Rate, Hold Rate, completion milestones, and retention curve."""
    start_str, end_str = _default_date_range(since, until)
    repo = MetaAdsRepository(session)
    total, items = await repo.list_video_analytics(
        account_id=account_id,
        since=start_str,
        until=end_str,
        sort_by=sort_by,
        limit=limit,
        offset=offset,
    )
    return {"total": total, "items": items}


@router.patch("/accounts/{account_id}/targets", response_model=MetaAccountSummary)
async def update_meta_account_targets(
    account_id: str,
    body: UpdateMetaAccountTargetsRequest,
    session: AsyncSession = Depends(get_db_session),
) -> MetaAccountSummary:
    """Update configurable business targets (target CPL and minimum sample spend)."""
    repo = MetaAdsRepository(session)
    updated = await repo.update_account_targets(
        account_id,
        target_cpl=body.target_cpl,
        min_sample_spend=body.min_sample_spend,
    )
    if not updated:
        raise NotFoundAppError(f"Meta Ad Account '{account_id}' not found.")
    return _serialize_account(updated)


@router.get("/sync-runs")
async def list_meta_sync_runs(
    account_id: Optional[str] = Query(default=None),
    limit: int = Query(default=20, ge=1, le=100),
    session: AsyncSession = Depends(get_db_session),
) -> dict[str, Any]:
    """Return recent Meta Ads sync execution history."""
    repo = MetaAdsRepository(session)
    runs = await repo.list_sync_runs(account_id=account_id, limit=limit)
    return {
        "items": [
            MetaSyncRunRow(
                id=r.id,
                account_id=r.account_id,
                sync_type=r.sync_type,
                status=r.status,
                records_upserted=int(r.records_upserted or 0),
                api_usage_pct=float(r.api_usage_pct or 0.0),
                error_message=r.error_message,
                started_at=r.started_at.isoformat(),
                completed_at=r.completed_at.isoformat() if r.completed_at else None,
            ).model_dump(mode="json")
            for r in runs
        ]
    }
