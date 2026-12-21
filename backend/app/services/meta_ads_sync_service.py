"""Orchestrates Meta Ads backfill, incremental sync, daily reconciliation, and video metric parsing."""

from datetime import datetime, timedelta, timezone
from typing import Any

from app.config import Settings, get_settings
from app.database.meta_ads_repository import MetaAdsRepository
from app.database.session import get_session_factory
from app.services.meta_ads_client import MetaAdsClient
from app.services.meta_ads_video_service import compute_video_metrics
from app.utils.errors import ErrorCategory, AppError
from app.utils.logging import get_logger

logger = get_logger(__name__)


class MetaAdsSyncService:
    """Syncs connected Meta Ad Accounts, entities, daily insights, and video curves into Neon PostgreSQL."""

    def __init__(
        self,
        settings: Settings | None = None,
        client: MetaAdsClient | None = None,
    ) -> None:
        self.settings = settings or get_settings()
        self.client = client or MetaAdsClient(self.settings)

    async def sync_account(
        self,
        ad_account_id: str,
        *,
        sync_type: str = "incremental",
    ) -> dict[str, Any]:
        """Run an idempotent sync for one Meta Ad Account."""
        factory = get_session_factory()
        acct_meta = await self.client.fetch_ad_account(ad_account_id)

        async with factory() as session:
            repo = MetaAdsRepository(session)
            acct = await repo.upsert_account(
                account_id=acct_meta["account_id"],
                name=acct_meta["name"],
                currency=acct_meta["currency"],
                timezone_name=acct_meta["timezone_name"],
                account_status=acct_meta["account_status"],
                default_target_cpl=self.settings.meta_ads_target_cpl,
                default_min_sample_spend=self.settings.meta_ads_min_sample_spend,
                default_automation_level=self.settings.meta_ads_automation_level,
            )
            run = await repo.start_sync_run(acct.id, sync_type=sync_type)
            await repo.update_account_sync_state(
                acct.id, sync_status="syncing", clear_error=True
            )
            backfill_done = acct.backfill_completed

        total_upserted = 0
        try:
            # 1. Entities: Campaigns -> Ad Sets -> Ads
            campaigns = await self.client.fetch_campaigns(acct_meta["account_id"])
            adsets = await self.client.fetch_adsets(acct_meta["account_id"])
            ads = await self.client.fetch_ads(acct_meta["account_id"])
            async with factory() as session:
                repo = MetaAdsRepository(session)
                total_upserted += await repo.upsert_campaigns(acct_meta["account_id"], campaigns)
                total_upserted += await repo.upsert_adsets(acct_meta["account_id"], adsets)
                total_upserted += await repo.upsert_ads(acct_meta["account_id"], ads)

            # 2. Date window (chunked 30d chunks for backfill; 7d for incremental/reconciliation)
            today_ist = datetime.now(timezone(timedelta(hours=5, minutes=30))).date()
            effective_days = (
                int(self.settings.meta_ads_backfill_days)
                if (sync_type == "backfill" or not backfill_done)
                else 7
            )
            start_date = today_ist - timedelta(days=effective_days)

            cursor = start_date
            while cursor <= today_ist:
                chunk_end = min(cursor + timedelta(days=29), today_ist)
                since_str = cursor.isoformat()
                until_str = chunk_end.isoformat()

                for level in ("campaign", "adset", "ad"):
                    rows = await self.client.fetch_daily_insights(
                        acct_meta["account_id"],
                        level=level,
                        since=since_str,
                        until=until_str,
                    )
                    if rows:
                        video_rows: list[dict[str, Any]] = []
                        if level == "ad":
                            for r in rows:
                                raw = r.pop("_raw", None)
                                if isinstance(raw, dict):
                                    vm = compute_video_metrics(raw)
                                    if vm and vm.get("ad_id"):
                                        video_rows.append(vm)
                        else:
                            for r in rows:
                                r.pop("_raw", None)

                        async with factory() as session:
                            repo = MetaAdsRepository(session)
                            total_upserted += await repo.upsert_daily_insights(
                                acct_meta["account_id"], rows
                            )
                            if video_rows:
                                total_upserted += await repo.upsert_video_insights(
                                    acct_meta["account_id"], video_rows
                                )
                cursor = chunk_end + timedelta(days=1)

            now_utc = datetime.now(timezone.utc)
            async with factory() as session:
                repo = MetaAdsRepository(session)
                await repo.update_account_sync_state(
                    acct_meta["account_id"],
                    sync_status="completed",
                    api_usage_pct=self.client.last_usage_pct,
                    backfill_completed=True,
                    last_synced_at=now_utc,
                    clear_error=True,
                )
                await repo.finish_sync_run(
                    run.id,
                    status="completed",
                    records_upserted=total_upserted,
                    api_usage_pct=self.client.last_usage_pct,
                )
            return {
                "account_id": acct_meta["account_id"],
                "status": "completed",
                "records_upserted": total_upserted,
                "api_usage_pct": self.client.last_usage_pct,
            }
        except Exception as exc:
            err_msg = exc.user_message if isinstance(exc, AppError) else str(exc)
            is_rl = isinstance(exc, AppError) and exc.category == ErrorCategory.RATE_LIMIT
            reset_at = (
                datetime.now(timezone.utc) + timedelta(minutes=15) if is_rl else None
            )
            logger.warning(
                "Meta Ads sync failed for %s: %s", acct_meta["account_id"], err_msg
            )
            async with factory() as session:
                repo = MetaAdsRepository(session)
                await repo.update_account_sync_state(
                    acct_meta["account_id"],
                    sync_status="rate_limited" if is_rl else "failed",
                    api_usage_pct=self.client.last_usage_pct,
                    rate_limit_reset_at=reset_at,
                    last_error=err_msg,
                )
                await repo.finish_sync_run(
                    run.id,
                    status="rate_limited" if is_rl else "failed",
                    records_upserted=total_upserted,
                    api_usage_pct=self.client.last_usage_pct,
                    error_message=err_msg,
                )
            return {
                "account_id": acct_meta["account_id"],
                "status": "rate_limited" if is_rl else "failed",
                "records_upserted": total_upserted,
                "error": err_msg,
            }

    async def sync_all_configured(
        self,
        *,
        target_account_id: str | None = None,
        sync_type: str = "incremental",
    ) -> list[dict[str, Any]]:
        if not self.settings.has_meta_ads_config:
            return []
        account_ids = (
            [target_account_id]
            if target_account_id
            else self.settings.parsed_meta_ad_account_ids
        )
        results: list[dict[str, Any]] = []
        for aid in account_ids:
            results.append(await self.sync_account(aid, sync_type=sync_type))
        return results
