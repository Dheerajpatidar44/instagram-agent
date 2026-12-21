"""Dedicated async SQLAlchemy repository for Meta Marketing API (Ads Analyzer) tables."""

import json
from datetime import datetime, timezone
from typing import Any, Optional

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models import (
    MetaAdAccountRecord,
    MetaAdInsightsDailyRecord,
    MetaAdRecord,
    MetaAdSetRecord,
    MetaCampaignRecord,
    MetaSyncRunRecord,
    MetaVideoInsightsDailyRecord,
)
from app.utils.file_utils import generate_prefixed_id


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _safe_cpl(spend: float, leads: int) -> Optional[float]:
    if leads and leads > 0:
        return round(spend / leads, 2)
    return None


def _effective_results(form_leads: int, wa_msgs: int) -> tuple[int, str]:
    """Combine Instant Form/Pixel leads and WhatsApp/Messaging conversations accurately."""
    fl = int(form_leads or 0)
    wa = int(wa_msgs or 0)
    total = fl + wa
    if fl > 0 and wa > 0:
        return total, "mixed"
    if wa > 0:
        return wa, "wa"
    if fl > 0:
        return fl, "form"
    return 0, "none"


def _compute_cpr(
    spend: float,
    leads: int,
    reach: int,
    objective: str = "",
) -> tuple[Optional[float], str]:
    """Compute Cost Per Result: per lead for lead/WA objectives, per 1k reach for awareness."""
    obj = (objective or "").upper()
    if obj in ("OUTCOME_AWARENESS", "OUTCOME_REACH", "BRAND_AWARENESS"):
        if reach > 0:
            return round((spend / reach) * 1000.0, 2), "1k_reach"
        return None, "1k_reach"
    if leads > 0:
        return round(spend / leads, 2), "lead"
    return None, ""


class MetaAdsRepository:
    """Async CRUD & aggregation queries strictly scoped to meta_* tables."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    # ------------------------------------------------------------------
    # Accounts
    # ------------------------------------------------------------------

    async def upsert_account(
        self,
        *,
        account_id: str,
        name: str,
        currency: str = "INR",
        timezone_name: str = "Asia/Kolkata",
        account_status: int = 1,
        default_target_cpl: float = 0.0,
        default_min_sample_spend: float = 500.0,
        default_automation_level: int = 1,
    ) -> MetaAdAccountRecord:
        existing = await self.session.get(MetaAdAccountRecord, account_id)
        if existing is None:
            existing = MetaAdAccountRecord(
                id=account_id,
                name=name or account_id,
                currency=currency or "INR",
                timezone_name=timezone_name or "Asia/Kolkata",
                account_status=account_status,
                target_cpl=default_target_cpl,
                min_sample_spend=default_min_sample_spend,
                automation_level=default_automation_level,
            )
            self.session.add(existing)
        else:
            existing.name = name or existing.name
            existing.currency = currency or existing.currency
            existing.timezone_name = timezone_name or existing.timezone_name
            existing.account_status = account_status
            existing.updated_at = _utcnow()
        await self.session.commit()
        await self.session.refresh(existing)
        return existing

    async def list_accounts(self) -> list[MetaAdAccountRecord]:
        res = await self.session.execute(
            select(MetaAdAccountRecord).order_by(MetaAdAccountRecord.name.asc())
        )
        return list(res.scalars().all())

    async def get_account(self, account_id: str) -> MetaAdAccountRecord | None:
        return await self.session.get(MetaAdAccountRecord, account_id)

    async def update_account_sync_state(
        self,
        account_id: str,
        *,
        sync_status: str,
        api_usage_pct: float | None = None,
        backfill_completed: bool | None = None,
        rate_limit_reset_at: datetime | None = None,
        last_synced_at: datetime | None = None,
        last_error: str | None = None,
        clear_error: bool = False,
    ) -> None:
        rec = await self.session.get(MetaAdAccountRecord, account_id)
        if rec is None:
            return
        rec.sync_status = sync_status
        if api_usage_pct is not None:
            rec.last_api_usage_pct = float(api_usage_pct)
        if backfill_completed is not None:
            rec.backfill_completed = backfill_completed
        if rate_limit_reset_at is not None:
            rec.rate_limit_reset_at = rate_limit_reset_at
        if last_synced_at is not None:
            rec.last_synced_at = last_synced_at
        if clear_error:
            rec.last_error = None
        elif last_error is not None:
            rec.last_error = last_error
        rec.updated_at = _utcnow()
        await self.session.commit()

    async def update_account_targets(
        self,
        account_id: str,
        *,
        target_cpl: float,
        min_sample_spend: float,
    ) -> MetaAdAccountRecord | None:
        rec = await self.session.get(MetaAdAccountRecord, account_id)
        if rec is None:
            return None
        rec.target_cpl = float(target_cpl)
        rec.min_sample_spend = float(min_sample_spend)
        rec.updated_at = _utcnow()
        await self.session.commit()
        await self.session.refresh(rec)
        return rec

    # ------------------------------------------------------------------
    # Sync Runs
    # ------------------------------------------------------------------

    async def start_sync_run(
        self, account_id: str, sync_type: str = "incremental"
    ) -> MetaSyncRunRecord:
        run = MetaSyncRunRecord(
            id=generate_prefixed_id("msync"),
            account_id=account_id,
            sync_type=sync_type,
            status="running",
            started_at=_utcnow(),
        )
        self.session.add(run)
        await self.session.commit()
        await self.session.refresh(run)
        return run

    async def finish_sync_run(
        self,
        run_id: str,
        *,
        status: str,
        records_upserted: int = 0,
        api_usage_pct: float = 0.0,
        error_message: str | None = None,
    ) -> None:
        run = await self.session.get(MetaSyncRunRecord, run_id)
        if run is None:
            return
        run.status = status
        run.records_upserted = int(records_upserted)
        run.api_usage_pct = float(api_usage_pct)
        run.error_message = error_message
        run.completed_at = _utcnow()
        await self.session.commit()

    async def list_sync_runs(
        self, account_id: str | None = None, limit: int = 20
    ) -> list[MetaSyncRunRecord]:
        stmt = select(MetaSyncRunRecord)
        if account_id:
            stmt = stmt.where(MetaSyncRunRecord.account_id == account_id)
        stmt = stmt.order_by(MetaSyncRunRecord.started_at.desc()).limit(limit)
        res = await self.session.execute(stmt)
        return list(res.scalars().all())

    # ------------------------------------------------------------------
    # Entities Upsert (Campaigns / Ad Sets / Ads)
    # ------------------------------------------------------------------

    async def upsert_campaigns(
        self, account_id: str, rows: list[dict[str, Any]]
    ) -> int:
        count = 0
        for row in rows:
            cid = str(row.get("id") or "").strip()
            if not cid:
                continue
            existing = await self.session.get(MetaCampaignRecord, cid)
            if existing is None:
                existing = MetaCampaignRecord(
                    id=cid,
                    account_id=account_id,
                    name=str(row.get("name") or cid)[:255],
                )
                self.session.add(existing)
            existing.name = str(row.get("name") or existing.name)[:255]
            existing.objective = str(row.get("objective") or "")[:64]
            existing.status = str(row.get("status") or "")[:32]
            existing.effective_status = str(row.get("effective_status") or "")[:32]
            existing.daily_budget = row.get("daily_budget")
            existing.lifetime_budget = row.get("lifetime_budget")
            existing.start_time = row.get("start_time")
            existing.stop_time = row.get("stop_time")
            existing.updated_at = _utcnow()
            count += 1
        await self.session.commit()
        return count

    async def upsert_adsets(
        self, account_id: str, rows: list[dict[str, Any]]
    ) -> int:
        count = 0
        for row in rows:
            asid = str(row.get("id") or "").strip()
            cid = str(row.get("campaign_id") or "").strip()
            if not asid or not cid:
                continue
            existing = await self.session.get(MetaAdSetRecord, asid)
            if existing is None:
                existing = MetaAdSetRecord(
                    id=asid,
                    account_id=account_id,
                    campaign_id=cid,
                    name=str(row.get("name") or asid)[:255],
                )
                self.session.add(existing)
            existing.campaign_id = cid
            existing.name = str(row.get("name") or existing.name)[:255]
            existing.status = str(row.get("status") or "")[:32]
            existing.effective_status = str(row.get("effective_status") or "")[:32]
            existing.optimization_goal = str(row.get("optimization_goal") or "")[:64]
            existing.bid_strategy = row.get("bid_strategy")
            existing.daily_budget = row.get("daily_budget")
            existing.lifetime_budget = row.get("lifetime_budget")
            existing.attribution_spec_json = json.dumps(
                row.get("attribution_spec") or []
            )
            existing.targeting_summary_json = json.dumps(
                row.get("targeting_summary") or {}
            )
            existing.updated_at = _utcnow()
            count += 1
        await self.session.commit()
        return count

    async def upsert_ads(self, account_id: str, rows: list[dict[str, Any]]) -> int:
        count = 0
        for row in rows:
            aid = str(row.get("id") or "").strip()
            cid = str(row.get("campaign_id") or "").strip()
            asid = str(row.get("adset_id") or "").strip()
            if not aid or not cid or not asid:
                continue
            existing = await self.session.get(MetaAdRecord, aid)
            if existing is None:
                existing = MetaAdRecord(
                    id=aid,
                    account_id=account_id,
                    campaign_id=cid,
                    adset_id=asid,
                    name=str(row.get("name") or aid)[:255],
                )
                self.session.add(existing)
            existing.campaign_id = cid
            existing.adset_id = asid
            existing.name = str(row.get("name") or existing.name)[:255]
            existing.status = str(row.get("status") or "")[:32]
            existing.effective_status = str(row.get("effective_status") or "")[:32]
            existing.creative_id = row.get("creative_id")
            existing.video_id = row.get("video_id")
            existing.creative_format = str(row.get("creative_format") or "unknown")[:24]
            existing.thumbnail_url = row.get("thumbnail_url")
            existing.ad_copy_text = row.get("ad_copy_text")
            existing.cta_type = row.get("cta_type")
            existing.updated_at = _utcnow()
            count += 1
        await self.session.commit()
        return count

    # ------------------------------------------------------------------
    # Daily Insights & Video Insights Upsert (Idempotent)
    # ------------------------------------------------------------------

    async def upsert_daily_insights(
        self, account_id: str, rows: list[dict[str, Any]]
    ) -> int:
        count = 0
        for row in rows:
            level = str(row.get("entity_level") or "ad")
            eid = str(row.get("entity_id") or "").strip()
            dt = str(row.get("date_start") or "").strip()[:10]
            if not eid or not dt:
                continue
            pk = f"{level}:{eid}:{dt}"
            existing = await self.session.get(MetaAdInsightsDailyRecord, pk)
            if existing is None:
                existing = MetaAdInsightsDailyRecord(
                    id=pk,
                    account_id=account_id,
                    entity_level=level,
                    entity_id=eid,
                    date_start=dt,
                )
                self.session.add(existing)
            existing.spend = float(row.get("spend") or 0.0)
            existing.impressions = int(row.get("impressions") or 0)
            existing.reach = int(row.get("reach") or 0)
            existing.frequency = float(row.get("frequency") or 0.0)
            existing.cpm = float(row.get("cpm") or 0.0)
            existing.cpc = float(row.get("cpc") or 0.0)
            existing.ctr = float(row.get("ctr") or 0.0)
            existing.clicks = int(row.get("clicks") or 0)
            existing.link_clicks = int(row.get("link_clicks") or 0)
            existing.landing_page_views = int(row.get("landing_page_views") or 0)
            existing.leads = int(row.get("leads") or 0)
            existing.messaging_conversations = int(
                row.get("messaging_conversations") or 0
            )
            existing.actions_json = json.dumps(row.get("actions") or [])
            existing.fetched_at = _utcnow()
            count += 1
        await self.session.commit()
        return count

    async def upsert_video_insights(
        self, account_id: str, rows: list[dict[str, Any]]
    ) -> int:
        count = 0
        for row in rows:
            ad_id = str(row.get("ad_id") or "").strip()
            dt = str(row.get("date_start") or "").strip()[:10]
            if not ad_id or not dt:
                continue
            # Ensure ad exists so FK stays valid
            ad_exists = await self.session.get(MetaAdRecord, ad_id)
            if ad_exists is None:
                continue
            pk = f"vid:{ad_id}:{dt}"
            existing = await self.session.get(MetaVideoInsightsDailyRecord, pk)
            if existing is None:
                existing = MetaVideoInsightsDailyRecord(
                    id=pk,
                    account_id=account_id,
                    ad_id=ad_id,
                    date_start=dt,
                )
                self.session.add(existing)
            existing.video_plays = int(row.get("video_plays") or 0)
            existing.video_3s_views = int(row.get("video_3s_views") or 0)
            existing.thruplays = int(row.get("thruplays") or 0)
            existing.p25 = int(row.get("p25") or 0)
            existing.p50 = int(row.get("p50") or 0)
            existing.p75 = int(row.get("p75") or 0)
            existing.p95 = int(row.get("p95") or 0)
            existing.p100 = int(row.get("p100") or 0)
            existing.avg_watch_time_sec = float(row.get("avg_watch_time_sec") or 0.0)
            existing.hook_rate_pct = float(row.get("hook_rate_pct") or 0.0)
            existing.hold_rate_pct = float(row.get("hold_rate_pct") or 0.0)
            existing.completion_rate_pct = float(row.get("completion_rate_pct") or 0.0)
            existing.play_curve_json = json.dumps(row.get("play_curve") or [])
            existing.fetched_at = _utcnow()
            count += 1
        await self.session.commit()
        return count

    # ------------------------------------------------------------------
    # Aggregation & Query Helpers
    # ------------------------------------------------------------------

    async def _aggregate_insights_by_entity(
        self,
        *,
        account_id: str | None,
        entity_level: str,
        since: str,
        until: str,
    ) -> dict[str, dict[str, Any]]:
        stmt = select(MetaAdInsightsDailyRecord).where(
            MetaAdInsightsDailyRecord.entity_level == entity_level,
            MetaAdInsightsDailyRecord.date_start >= since,
            MetaAdInsightsDailyRecord.date_start <= until,
        )
        if account_id:
            stmt = stmt.where(MetaAdInsightsDailyRecord.account_id == account_id)
        rows = (await self.session.execute(stmt)).scalars().all()
        agg: dict[str, dict[str, Any]] = {}
        for r in rows:
            b = agg.setdefault(
                r.entity_id,
                {
                    "spend": 0.0,
                    "impressions": 0,
                    "reach": 0,
                    "clicks": 0,
                    "link_clicks": 0,
                    "landing_page_views": 0,
                    "leads": 0,
                    "messaging_conversations": 0,
                },
            )
            b["spend"] += float(r.spend or 0.0)
            b["impressions"] += int(r.impressions or 0)
            b["reach"] += int(r.reach or 0)
            b["clicks"] += int(r.clicks or 0)
            b["link_clicks"] += int(r.link_clicks or 0)
            b["landing_page_views"] += int(r.landing_page_views or 0)
            b["leads"] += int(r.leads or 0)
            b["messaging_conversations"] += int(r.messaging_conversations or 0)
        return agg

    async def get_overview_data(
        self,
        *,
        account_id: str | None,
        since: str,
        until: str,
    ) -> dict[str, Any]:
        stmt = select(MetaAdInsightsDailyRecord).where(
            MetaAdInsightsDailyRecord.entity_level == "ad",
            MetaAdInsightsDailyRecord.date_start >= since,
            MetaAdInsightsDailyRecord.date_start <= until,
        )
        if account_id:
            stmt = stmt.where(MetaAdInsightsDailyRecord.account_id == account_id)
        rows = (await self.session.execute(stmt)).scalars().all()

        spend = 0.0
        impressions = 0
        reach = 0
        clicks = 0
        link_clicks = 0
        leads = 0
        msgs = 0
        by_date: dict[str, dict[str, Any]] = {}
        for r in rows:
            spend += float(r.spend or 0.0)
            impressions += int(r.impressions or 0)
            reach += int(r.reach or 0)
            clicks += int(r.clicks or 0)
            link_clicks += int(r.link_clicks or 0)
            leads += int(r.leads or 0)
            msgs += int(r.messaging_conversations or 0)
            d = by_date.setdefault(
                r.date_start,
                {"date": r.date_start, "spend": 0.0, "impressions": 0, "reach": 0, "clicks": 0, "leads": 0},
            )
            d["spend"] += float(r.spend or 0.0)
            d["impressions"] += int(r.impressions or 0)
            d["reach"] += int(r.reach or 0)
            d["clicks"] += int(r.clicks or 0)
            d["leads"] += int(r.leads or 0)

        trend = []
        for dt in sorted(by_date.keys()):
            pt = by_date[dt]
            trend.append(
                {
                    **pt,
                    "spend": round(pt["spend"], 2),
                    "cpl": _safe_cpl(pt["spend"], pt["leads"]),
                }
            )

        # Video averages
        v_stmt = select(MetaVideoInsightsDailyRecord).where(
            MetaVideoInsightsDailyRecord.date_start >= since,
            MetaVideoInsightsDailyRecord.date_start <= until,
        )
        if account_id:
            v_stmt = v_stmt.where(MetaVideoInsightsDailyRecord.account_id == account_id)
        v_rows = (await self.session.execute(v_stmt)).scalars().all()
        total_3s = sum(int(v.video_3s_views or 0) for v in v_rows)
        total_thru = sum(int(v.thruplays or 0) for v in v_rows)
        avg_hook = round((total_3s / impressions) * 100.0, 2) if (impressions > 0 and total_3s > 0) else None
        avg_hold = round((total_thru / total_3s) * 100.0, 2) if (total_3s > 0 and total_thru > 0) else None

        # Active campaigns count
        c_stmt = select(func.count(MetaCampaignRecord.id)).where(
            MetaCampaignRecord.effective_status == "ACTIVE"
        )
        if account_id:
            c_stmt = c_stmt.where(MetaCampaignRecord.account_id == account_id)
        active_campaigns = int((await self.session.execute(c_stmt)).scalar() or 0)

        # Account currency & target CPL
        currency = "INR"
        target_cpl = 0.0
        min_sample_spend = 500.0
        if account_id:
            acct = await self.get_account(account_id)
            if acct:
                currency = acct.currency
                target_cpl = float(acct.target_cpl or 0.0)
                min_sample_spend = float(acct.min_sample_spend or 500.0)

        # Best ad & attention ads
        ad_agg = await self._aggregate_insights_by_entity(
            account_id=account_id, entity_level="ad", since=since, until=until
        )
        ad_stmt = select(MetaAdRecord)
        if account_id:
            ad_stmt = ad_stmt.where(MetaAdRecord.account_id == account_id)
        ad_map = {a.id: a for a in (await self.session.execute(ad_stmt)).scalars().all()}

        scored = []
        for aid, m in ad_agg.items():
            a_rec = ad_map.get(aid)
            if not a_rec:
                continue
            cpl_val = _safe_cpl(m["spend"], m["leads"])
            scored.append(
                {
                    "id": aid,
                    "name": a_rec.name,
                    "effective_status": a_rec.effective_status,
                    "spend": round(m["spend"], 2),
                    "leads": m["leads"],
                    "cpl": cpl_val,
                }
            )
        winners = [s for s in scored if s["leads"] > 0 and s["cpl"] is not None]
        winners.sort(key=lambda x: (x["cpl"], -x["leads"]))
        best_ad = (
            {**winners[0], "reason": "Lowest cost per lead in selected period"}
            if winners
            else None
        )
        attention: list[dict[str, Any]] = []
        for s in sorted(scored, key=lambda x: -x["spend"]):
            if s["spend"] >= min_sample_spend and s["leads"] == 0:
                attention.append(
                    {
                        **s,
                        "reason": f"Spent {currency} {s['spend']:.0f} with 0 leads",
                    }
                )
            elif (
                target_cpl > 0
                and s["cpl"] is not None
                and s["cpl"] > target_cpl * 1.25
                and s["spend"] >= min_sample_spend
            ):
                attention.append(
                    {
                        **s,
                        "reason": f"CPL above target ({currency} {target_cpl:.0f})",
                    }
                )
            if len(attention) >= 4:
                break

        return {
            "account_id": account_id,
            "currency": currency,
            "since": since,
            "until": until,
            "spend": round(spend, 2),
            "impressions": impressions,
            "reach": reach,
            "clicks": clicks,
            "link_clicks": link_clicks,
            "leads": leads,
            "messaging_conversations": msgs,
            "avg_cpl": _safe_cpl(spend, leads),
            "avg_ctr": round((clicks / impressions) * 100.0, 2) if impressions > 0 else 0.0,
            "avg_cpc": round(spend / clicks, 2) if clicks > 0 else 0.0,
            "avg_hook_rate_pct": avg_hook,
            "avg_hold_rate_pct": avg_hold,
            "active_campaigns": active_campaigns,
            "trend_series": trend,
            "best_ad": best_ad,
            "attention_ads": attention,
        }

    async def list_campaigns_with_metrics(
        self,
        *,
        account_id: str | None,
        since: str,
        until: str,
        status: str | None = None,
        active_only: bool = False,
        search: str | None = None,
        period_override: dict[str, dict[str, Any]] | None = None,
        limit: int = 25,
        offset: int = 0,
    ) -> tuple[int, list[dict[str, Any]]]:
        stmt = select(MetaCampaignRecord)
        if account_id:
            stmt = stmt.where(MetaCampaignRecord.account_id == account_id)
        if active_only:
            stmt = stmt.where(MetaCampaignRecord.effective_status == "ACTIVE")
        elif status and status != "all":
            stmt = stmt.where(MetaCampaignRecord.effective_status == status.upper())
        if search and search.strip():
            stmt = stmt.where(MetaCampaignRecord.name.ilike(f"%{search.strip()}%"))
        recs = list((await self.session.execute(stmt)).scalars().all())
        agg = (
            period_override
            if period_override is not None
            else await self._aggregate_insights_by_entity(
                account_id=account_id, entity_level="campaign", since=since, until=until
            )
        )
        items = []
        total_spend = 0.0
        total_leads = 0
        for c in recs:
            m = agg.get(c.id, {})
            spend = float(m.get("spend") or 0.0)
            imp = int(m.get("impressions") or 0)
            clicks = int(m.get("clicks") or 0)
            form_leads = int(m.get("leads") or 0)
            msgs = int(m.get("messaging_conversations") or 0)
            eff_results = form_leads + msgs
            result_type = (
                "mixed" if (form_leads > 0 and msgs > 0)
                else ("wa" if msgs > 0 else ("form" if form_leads > 0 else "none"))
            )
            reach_val = int(m.get("reach") or 0)
            cpr_val, cpr_label = _compute_cpr(spend, eff_results, reach_val, c.objective)
            total_spend += spend
            total_leads += eff_results
            ctr_val = (
                round(float(m.get("ctr")), 2)
                if period_override is not None and m.get("ctr") is not None
                else (round((clicks / imp) * 100.0, 2) if imp > 0 else 0.0)
            )
            items.append(
                {
                    "id": c.id,
                    "account_id": c.account_id,
                    "name": c.name,
                    "objective": c.objective,
                    "status": c.status,
                    "effective_status": c.effective_status,
                    "start_time": c.start_time.isoformat() if c.start_time else None,
                    "daily_budget": c.daily_budget,
                    "lifetime_budget": c.lifetime_budget,
                    "spend": round(spend, 2),
                    "spend_share_pct": 0.0,
                    "impressions": imp,
                    "reach": reach_val,
                    "frequency": round(float(m.get("frequency") or 0.0), 2),
                    "clicks": clicks,
                    "ctr": ctr_val,
                    "cpc": round(spend / clicks, 2) if clicks > 0 else 0.0,
                    "leads": eff_results,
                    "lead_share_pct": 0.0,
                    "messaging_conversations": msgs,
                    "result_type": result_type,
                    "cpl": _safe_cpl(spend, eff_results),
                    "cpr": cpr_val,
                    "cpr_label": cpr_label,
                }
            )
        for item in items:
            item["spend_share_pct"] = (
                round((item["spend"] / total_spend) * 100.0, 1) if total_spend > 0 else 0.0
            )
            item["lead_share_pct"] = (
                round((item["leads"] / total_leads) * 100.0, 1) if total_leads > 0 else 0.0
            )
        items.sort(key=lambda x: -x["spend"])
        return len(items), items[offset : offset + limit]

    async def list_adsets_with_metrics(
        self,
        *,
        account_id: str | None,
        campaign_id: str | None,
        since: str,
        until: str,
        status: str | None = None,
        limit: int = 25,
        offset: int = 0,
    ) -> tuple[int, list[dict[str, Any]]]:
        stmt = select(MetaAdSetRecord)
        if account_id:
            stmt = stmt.where(MetaAdSetRecord.account_id == account_id)
        if campaign_id:
            stmt = stmt.where(MetaAdSetRecord.campaign_id == campaign_id)
        if status and status != "all":
            stmt = stmt.where(MetaAdSetRecord.effective_status == status.upper())
        recs = list((await self.session.execute(stmt)).scalars().all())
        agg = await self._aggregate_insights_by_entity(
            account_id=account_id, entity_level="adset", since=since, until=until
        )
        items = []
        for s in recs:
            m = agg.get(s.id, {})
            spend = float(m.get("spend") or 0.0)
            imp = int(m.get("impressions") or 0)
            clicks = int(m.get("clicks") or 0)
            leads = int(m.get("leads") or 0)
            items.append(
                {
                    "id": s.id,
                    "account_id": s.account_id,
                    "campaign_id": s.campaign_id,
                    "name": s.name,
                    "status": s.status,
                    "effective_status": s.effective_status,
                    "optimization_goal": s.optimization_goal,
                    "daily_budget": s.daily_budget,
                    "lifetime_budget": s.lifetime_budget,
                    "spend": round(spend, 2),
                    "impressions": imp,
                    "reach": int(m.get("reach") or 0),
                    "clicks": clicks,
                    "ctr": round((clicks / imp) * 100.0, 2) if imp > 0 else 0.0,
                    "cpc": round(spend / clicks, 2) if clicks > 0 else 0.0,
                    "leads": leads,
                    "cpl": _safe_cpl(spend, leads),
                }
            )
        items.sort(key=lambda x: -x["spend"])
        return len(items), items[offset : offset + limit]

    async def list_ads_with_metrics(
        self,
        *,
        account_id: str | None,
        campaign_id: str | None,
        adset_id: str | None,
        since: str,
        until: str,
        status: str | None = None,
        active_only: bool = False,
        active_campaigns_only: bool = False,
        period_override: dict[str, dict[str, Any]] | None = None,
        limit: int = 25,
        offset: int = 0,
    ) -> tuple[int, list[dict[str, Any]]]:
        stmt = select(MetaAdRecord)
        if active_only:
            stmt = (
                stmt.join(MetaCampaignRecord, MetaAdRecord.campaign_id == MetaCampaignRecord.id)
                .join(MetaAdSetRecord, MetaAdRecord.adset_id == MetaAdSetRecord.id)
                .where(
                    MetaCampaignRecord.effective_status == "ACTIVE",
                    MetaAdSetRecord.effective_status == "ACTIVE",
                    MetaAdRecord.effective_status == "ACTIVE",
                )
            )
        elif active_campaigns_only:
            stmt = stmt.join(
                MetaCampaignRecord, MetaAdRecord.campaign_id == MetaCampaignRecord.id
            ).where(MetaCampaignRecord.effective_status == "ACTIVE")
        elif status and status != "all":
            stmt = stmt.where(MetaAdRecord.effective_status == status.upper())
        if account_id:
            stmt = stmt.where(MetaAdRecord.account_id == account_id)
        if campaign_id:
            stmt = stmt.where(MetaAdRecord.campaign_id == campaign_id)
        if adset_id:
            stmt = stmt.where(MetaAdRecord.adset_id == adset_id)
        recs = list((await self.session.execute(stmt)).scalars().all())
        cmp_obj_map = {
            c.id: c.objective
            for c in (await self.session.execute(select(MetaCampaignRecord))).scalars().all()
        }
        agg = (
            period_override
            if period_override is not None
            else await self._aggregate_insights_by_entity(
                account_id=account_id, entity_level="ad", since=since, until=until
            )
        )
        items = []
        for a in recs:
            m = agg.get(a.id, {})
            spend = float(m.get("spend") or 0.0)
            imp = int(m.get("impressions") or 0)
            reach_val = int(m.get("reach") or 0)
            clicks = int(m.get("clicks") or 0)
            form_leads = int(m.get("leads") or 0)
            msgs = int(m.get("messaging_conversations") or 0)
            eff_results = form_leads + msgs
            result_type = (
                "mixed" if (form_leads > 0 and msgs > 0)
                else ("wa" if msgs > 0 else ("form" if form_leads > 0 else "none"))
            )
            cpr_val, cpr_label = _compute_cpr(
                spend, eff_results, reach_val, cmp_obj_map.get(a.campaign_id, "")
            )
            items.append(
                {
                    "id": a.id,
                    "account_id": a.account_id,
                    "campaign_id": a.campaign_id,
                    "adset_id": a.adset_id,
                    "name": a.name,
                    "status": a.status,
                    "effective_status": a.effective_status,
                    "creative_format": a.creative_format,
                    "thumbnail_url": a.thumbnail_url,
                    "ad_copy_text": a.ad_copy_text,
                    "cta_type": a.cta_type,
                    "spend": round(spend, 2),
                    "impressions": imp,
                    "reach": reach_val,
                    "clicks": clicks,
                    "ctr": round((clicks / imp) * 100.0, 2) if imp > 0 else 0.0,
                    "cpc": round(spend / clicks, 2) if clicks > 0 else 0.0,
                    "leads": eff_results,
                    "messaging_conversations": msgs,
                    "result_type": result_type,
                    "cpl": _safe_cpl(spend, eff_results),
                    "cpr": cpr_val,
                    "cpr_label": cpr_label,
                }
            )
        items.sort(key=lambda x: -x["spend"])
        return len(items), items[offset : offset + limit]

    async def list_video_analytics(
        self,
        *,
        account_id: str | None,
        since: str,
        until: str,
        active_only: bool = False,
        active_campaigns_only: bool = False,
        sort_by: str = "hook_rate_pct",
        period_ad_override: dict[str, dict[str, Any]] | None = None,
        limit: int = 25,
        offset: int = 0,
    ) -> tuple[int, list[dict[str, Any]]]:
        ad_stmt = select(MetaAdRecord)
        if active_only:
            ad_stmt = (
                ad_stmt.join(MetaCampaignRecord, MetaAdRecord.campaign_id == MetaCampaignRecord.id)
                .join(MetaAdSetRecord, MetaAdRecord.adset_id == MetaAdSetRecord.id)
                .where(
                    MetaCampaignRecord.effective_status == "ACTIVE",
                    MetaAdSetRecord.effective_status == "ACTIVE",
                    MetaAdRecord.effective_status == "ACTIVE",
                )
            )
        elif active_campaigns_only:
            ad_stmt = ad_stmt.join(
                MetaCampaignRecord, MetaAdRecord.campaign_id == MetaCampaignRecord.id
            ).where(MetaCampaignRecord.effective_status == "ACTIVE")
        if account_id:
            ad_stmt = ad_stmt.where(MetaAdRecord.account_id == account_id)
        ad_map = {a.id: a for a in (await self.session.execute(ad_stmt)).scalars().all()}
        if not ad_map:
            return 0, []
        cmp_name_map = {
            c.id: c.name
            for c in (await self.session.execute(select(MetaCampaignRecord))).scalars().all()
        }

        v_stmt = select(MetaVideoInsightsDailyRecord).where(
            MetaVideoInsightsDailyRecord.date_start >= since,
            MetaVideoInsightsDailyRecord.date_start <= until,
        )
        if account_id:
            v_stmt = v_stmt.where(MetaVideoInsightsDailyRecord.account_id == account_id)
        v_rows = list((await self.session.execute(v_stmt)).scalars().all())

        ad_agg = (
            period_ad_override
            if period_ad_override is not None
            else await self._aggregate_insights_by_entity(
                account_id=account_id, entity_level="ad", since=since, until=until
            )
        )

        grouped: dict[str, dict[str, Any]] = {}
        for v in v_rows:
            if v.ad_id not in ad_map:
                continue
            g = grouped.setdefault(
                v.ad_id,
                {
                    "video_plays": 0,
                    "video_3s_views": 0,
                    "thruplays": 0,
                    "p25": 0,
                    "p50": 0,
                    "p75": 0,
                    "p95": 0,
                    "p100": 0,
                    "watch_sum": 0.0,
                    "watch_days": 0,
                    "curve_latest": [],
                    "curve_date": "",
                },
            )
            g["video_plays"] += int(v.video_plays or 0)
            g["video_3s_views"] += int(v.video_3s_views or 0)
            g["thruplays"] += int(v.thruplays or 0)
            g["p25"] += int(v.p25 or 0)
            g["p50"] += int(v.p50 or 0)
            g["p75"] += int(v.p75 or 0)
            g["p95"] += int(v.p95 or 0)
            g["p100"] += int(v.p100 or 0)
            if v.avg_watch_time_sec > 0:
                g["watch_sum"] += float(v.avg_watch_time_sec)
                g["watch_days"] += 1
            if v.date_start >= g["curve_date"]:
                try:
                    parsed_curve = json.loads(v.play_curve_json or "[]")
                except Exception:
                    parsed_curve = []
                if isinstance(parsed_curve, list) and parsed_curve:
                    g["curve_latest"] = [float(x) for x in parsed_curve]
                    g["curve_date"] = v.date_start

        items: list[dict[str, Any]] = []
        for aid, g in grouped.items():
            ad = ad_map.get(aid)
            if not ad:
                continue
            m = ad_agg.get(aid, {})
            spend = float(m.get("spend") or 0.0)
            imp = int(m.get("impressions") or 0)
            form_leads = int(m.get("leads") or 0)
            msgs = int(m.get("messaging_conversations") or 0)
            eff_results = form_leads + msgs
            plays = g["video_plays"]
            v3s = g["video_3s_views"]
            thru = g["thruplays"]
            hook_rate = round((v3s / imp) * 100.0, 2) if imp > 0 else 0.0
            hold_rate = round((thru / v3s) * 100.0, 2) if v3s > 0 else 0.0
            comp_rate = round((g["p100"] / plays) * 100.0, 2) if plays > 0 else 0.0
            avg_watch = (
                round(g["watch_sum"] / g["watch_days"], 2) if g["watch_days"] > 0 else 0.0
            )
            items.append(
                {
                    "ad_id": aid,
                    "ad_name": ad.name,
                    "campaign_id": ad.campaign_id,
                    "campaign_name": cmp_name_map.get(ad.campaign_id, ""),
                    "adset_id": ad.adset_id,
                    "effective_status": ad.effective_status,
                    "thumbnail_url": ad.thumbnail_url,
                    "spend": round(spend, 2),
                    "impressions": imp,
                    "leads": eff_results,
                    "cpl": _safe_cpl(spend, eff_results),
                    "video_plays": plays,
                    "video_3s_views": v3s,
                    "thruplays": thru,
                    "p25": g["p25"],
                    "p50": g["p50"],
                    "p75": g["p75"],
                    "p95": g["p95"],
                    "p100": g["p100"],
                    "avg_watch_time_sec": avg_watch,
                    "hook_rate_pct": hook_rate,
                    "hold_rate_pct": hold_rate,
                    "completion_rate_pct": comp_rate,
                    "play_curve": g["curve_latest"],
                }
            )

        sort_key = sort_by if sort_by in ("hook_rate_pct", "hold_rate_pct", "completion_rate_pct", "spend", "leads") else "hook_rate_pct"
        items.sort(key=lambda x: float(x.get(sort_key) or 0.0), reverse=True)
        return len(items), items[offset : offset + limit]
