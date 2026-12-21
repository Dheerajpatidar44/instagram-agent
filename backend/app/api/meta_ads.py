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
    MetaSyncRunRow,
    MetaSyncStatusResponse,
    TriggerMetaAdsSyncRequest,
    UpdateMetaAccountTargetsRequest,
)
from app.utils.errors import NotFoundAppError
from app.workers.meta_ads_sync_worker import get_meta_ads_sync_worker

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
