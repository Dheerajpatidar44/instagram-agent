"""Unit & integration tests for the Meta Marketing API (Ads Analyzer) module."""

from unittest.mock import AsyncMock, MagicMock

import pytest

from app.config import get_settings
from app.database.meta_ads_repository import MetaAdsRepository
from app.database.session import get_session_factory
from app.services.meta_ads_client import (
    MetaAdsClient,
    _normalize_budget,
    extract_actions_summary,
    parse_usage_pct,
)
from app.services.meta_ads_sync_service import MetaAdsSyncService
from app.services.meta_ads_video_service import compute_video_metrics
from app.utils.errors import ConfigurationAppError


def test_config_rejects_igaa_token_and_normalizes_account_ids():
    s_igaa = get_settings().model_copy(
        update={
            "meta_ads_access_token": "IGAA1234567890abcdef123456",
            "meta_ads_ad_account_ids": "12345, act_67890",
        }
    )
    assert s_igaa.has_meta_ads_config is False
    assert s_igaa.parsed_meta_ad_account_ids == ["act_12345", "act_67890"]

    s_eaa = get_settings().model_copy(
        update={
            "meta_ads_access_token": "EAAvalidSystemUserToken123",
            "meta_ads_ad_account_ids": "12345",
        }
    )
    assert s_eaa.has_meta_ads_config is True
    assert s_eaa.parsed_meta_ad_account_ids == ["act_12345"]


@pytest.mark.asyncio
async def test_client_enforces_facebook_graph_url_and_blocks_igaa():
    s_igaa = get_settings().model_copy(
        update={"meta_ads_access_token": "IGAA1234567890abcdef123456"}
    )
    client = MetaAdsClient(settings=s_igaa)
    assert client.base_url.startswith("https://graph.facebook.com/")
    with pytest.raises(ConfigurationAppError):
        await client.fetch_ad_account("act_12345")


def test_budget_normalization_and_usage_headers():
    assert _normalize_budget("50000") == 500.0
    assert _normalize_budget(None) is None
    usage = parse_usage_pct(
        {
            "x-ad-account-usage": '{"acc_id_util_pct": 42}',
            "x-business-use-case-usage": '{"123":[{"call_count":88,"total_cputime":12}]}',
        }
    )
    assert usage == 88.0


def test_actions_summary_avoids_double_counting_leads():
    raw = [
        {"action_type": "link_click", "value": "120"},
        {"action_type": "landing_page_view", "value": "95"},
        {"action_type": "lead", "value": "14"},
        {"action_type": "onsite_conversion.lead_grouped", "value": "14"},
        {"action_type": "offsite_conversion.fb_pixel_lead", "value": "10"},
    ]
    summary = extract_actions_summary(raw)
    assert summary["link_clicks"] == 120
    assert summary["landing_page_views"] == 95
    assert summary["leads"] == 14


def test_video_metrics_formulas_and_zero_guards():
    raw_video = {
        "ad_id": "ad_1",
        "date_start": "2026-12-18",
        "impressions": "1000",
        "actions": [{"action_type": "video_view", "value": "350"}],
        "video_play_actions": [{"action_type": "video_view", "value": "800"}],
        "video_thruplay_watched_actions": [{"action_type": "video_view", "value": "140"}],
        "video_p25_watched_actions": [{"action_type": "video_view", "value": "300"}],
        "video_p50_watched_actions": [{"action_type": "video_view", "value": "200"}],
        "video_p75_watched_actions": [{"action_type": "video_view", "value": "120"}],
        "video_p95_watched_actions": [{"action_type": "video_view", "value": "80"}],
        "video_p100_watched_actions": [{"action_type": "video_view", "value": "64"}],
        "video_avg_time_watched_actions": [{"action_type": "video_view", "value": "9.5"}],
        "video_play_curve_actions": [
            {"action_type": "video_view", "value": [100, 62, 48, 35, 28]}
        ],
    }
    vm = compute_video_metrics(raw_video)
    assert vm is not None
    assert vm["hook_rate_pct"] == 35.0
    assert vm["hold_rate_pct"] == 40.0
    assert vm["completion_rate_pct"] == 8.0
    assert vm["play_curve"] == [100.0, 62.0, 48.0, 35.0, 28.0]

    # Non-video static ad returns None cleanly
    assert compute_video_metrics({"ad_id": "ad_img", "impressions": "500", "actions": []}) is None


@pytest.mark.asyncio
async def test_sync_account_is_idempotent(initialized_db):
    settings = get_settings().model_copy(
        update={
            "meta_ads_access_token": "EAAmockToken123456",
            "meta_ads_ad_account_ids": "act_999",
            "meta_ads_backfill_days": 7,
        }
    )
    fake_client = MagicMock(spec=MetaAdsClient)
    fake_client.last_usage_pct = 12.0
    fake_client.fetch_ad_account = AsyncMock(
        return_value={
            "account_id": "act_999",
            "name": "IOTA Test Account",
            "currency": "INR",
            "timezone_name": "Asia/Kolkata",
            "account_status": 1,
        }
    )
    fake_client.fetch_campaigns = AsyncMock(
        return_value=[
            {
                "id": "cmp_1",
                "name": "SQL Course Lead Gen",
                "objective": "OUTCOME_LEADS",
                "status": "ACTIVE",
                "effective_status": "ACTIVE",
                "daily_budget": 1000.0,
                "lifetime_budget": None,
                "start_time": None,
                "stop_time": None,
            }
        ]
    )
    fake_client.fetch_adsets = AsyncMock(
        return_value=[
            {
                "id": "as_1",
                "campaign_id": "cmp_1",
                "name": "Tier 1 Students",
                "status": "ACTIVE",
                "effective_status": "ACTIVE",
                "optimization_goal": "LEAD_GENERATION",
                "bid_strategy": None,
                "daily_budget": 500.0,
                "lifetime_budget": None,
                "attribution_spec": [],
                "targeting_summary": {},
            }
        ]
    )
    fake_client.fetch_ads = AsyncMock(
        return_value=[
            {
                "id": "ad_1",
                "campaign_id": "cmp_1",
                "adset_id": "as_1",
                "name": "Hook Video Ad 1",
                "status": "ACTIVE",
                "effective_status": "ACTIVE",
                "creative_id": "cr_1",
                "video_id": "vid_1",
                "creative_format": "video",
                "thumbnail_url": "https://example.com/thumb.jpg",
                "ad_copy_text": "Learn SQL practically.",
                "cta_type": "LEARN_MORE",
            }
        ]
    )

    async def fake_insights(acct_id, *, level, since, until):
        eid = {"campaign": "cmp_1", "adset": "as_1", "ad": "ad_1"}[level]
        return [
            {
                "entity_level": level,
                "entity_id": eid,
                "date_start": until,
                "spend": 450.0,
                "impressions": 2000,
                "reach": 1600,
                "frequency": 1.25,
                "cpm": 225.0,
                "cpc": 9.0,
                "ctr": 2.5,
                "clicks": 50,
                "link_clicks": 40,
                "landing_page_views": 30,
                "leads": 5,
                "messaging_conversations": 0,
                "actions": [{"action_type": "video_view", "value": "600"}],
                "_raw": {
                    "ad_id": "ad_1",
                    "date_start": until,
                    "impressions": "2000",
                    "actions": [{"action_type": "video_view", "value": "600"}],
                    "video_play_actions": [{"action_type": "video_view", "value": "1200"}],
                    "video_thruplay_watched_actions": [{"action_type": "video_view", "value": "240"}],
                    "video_p100_watched_actions": [{"action_type": "video_view", "value": "96"}],
                    "video_play_curve_actions": [
                        {"action_type": "video_view", "value": [100, 58, 42, 30]}
                    ],
                },
            }
        ]

    fake_client.fetch_daily_insights = AsyncMock(side_effect=fake_insights)

    service = MetaAdsSyncService(settings=settings, client=fake_client)
    res1 = await service.sync_account("act_999", sync_type="incremental")
    res2 = await service.sync_account("act_999", sync_type="incremental")
    assert res1["status"] == "completed"
    assert res2["status"] == "completed"

    factory = get_session_factory()
    async with factory() as session:
        repo = MetaAdsRepository(session)
        total_c, campaigns = await repo.list_campaigns_with_metrics(
            account_id="act_999", since="2020-01-01", until="2030-01-01"
        )
        assert total_c == 1
        assert campaigns[0]["leads"] == 5
        assert campaigns[0]["cpl"] == 90.0

        total_v, vids = await repo.list_video_analytics(
            account_id="act_999", since="2020-01-01", until="2030-01-01"
        )
        assert total_v == 1
        assert vids[0]["hook_rate_pct"] == 30.0
        assert vids[0]["hold_rate_pct"] == 40.0
        assert vids[0]["play_curve"] == [100.0, 58.0, 42.0, 30.0]


@pytest.mark.asyncio
async def test_active_only_3_level_filter_and_period_override(initialized_db):
    from datetime import datetime, timezone

    from app.services.meta_ads_advisor_service import generate_active_ad_suggestions

    factory = get_session_factory()
    async with factory() as session:
        repo = MetaAdsRepository(session)
        await repo.upsert_account(account_id="act_active", name="Active Acct", currency="INR")
        await repo.upsert_campaigns(
            "act_active",
            [
                {
                    "id": "c_active",
                    "name": "Live Campaign",
                    "objective": "OUTCOME_LEADS",
                    "status": "ACTIVE",
                    "effective_status": "ACTIVE",
                    "start_time": datetime(2026, 12, 10, 6, 30, tzinfo=timezone.utc),
                },
                {
                    "id": "c_paused",
                    "name": "Paused Campaign",
                    "objective": "OUTCOME_LEADS",
                    "status": "PAUSED",
                    "effective_status": "PAUSED",
                },
            ],
        )
        await repo.upsert_adsets(
            "act_active",
            [
                {
                    "id": "as_active",
                    "campaign_id": "c_active",
                    "name": "Live AdSet",
                    "status": "ACTIVE",
                    "effective_status": "ACTIVE",
                },
                {
                    "id": "as_under_paused",
                    "campaign_id": "c_paused",
                    "name": "Orphan Active AdSet",
                    "status": "ACTIVE",
                    "effective_status": "ACTIVE",
                },
            ],
        )
        await repo.upsert_ads(
            "act_active",
            [
                {
                    "id": "ad_live",
                    "campaign_id": "c_active",
                    "adset_id": "as_active",
                    "name": "Real Live Video Ad",
                    "status": "ACTIVE",
                    "effective_status": "ACTIVE",
                    "creative_format": "video",
                },
                {
                    "id": "ad_hidden",
                    "campaign_id": "c_paused",
                    "adset_id": "as_under_paused",
                    "name": "Hidden Child Video Ad",
                    "status": "ACTIVE",
                    "effective_status": "ACTIVE",
                    "creative_format": "video",
                },
            ],
        )
        await repo.upsert_video_insights(
            "act_active",
            [
                {
                    "ad_id": "ad_live",
                    "date_start": "2026-12-20",
                    "video_plays": 1000,
                    "video_3s_views": 300,
                    "thruplays": 60,
                    "p100": 50,
                },
                {
                    "ad_id": "ad_hidden",
                    "date_start": "2026-12-20",
                    "video_plays": 1000,
                    "video_3s_views": 400,
                    "thruplays": 120,
                    "p100": 90,
                },
            ],
        )

        # Period override supplies deduplicated reach (NOT daily sum)
        cmp_override = {
            "c_active": {
                "spend": 2000.0,
                "impressions": 10000,
                "reach": 6420,
                "frequency": 1.56,
                "clicks": 180,
                "ctr": 1.8,
                "leads": 10,
                "messaging_conversations": 0,
            }
        }
        tot_c, cmps = await repo.list_campaigns_with_metrics(
            account_id="act_active",
            since="2026-12-01",
            until="2026-12-21",
            active_only=True,
            period_override=cmp_override,
        )
        assert tot_c == 1
        assert cmps[0]["id"] == "c_active"
        assert cmps[0]["reach"] == 6420
        assert cmps[0]["start_time"] is not None
        assert cmps[0]["spend_share_pct"] == 100.0

        # 3-level ACTIVE filter hides ad_hidden whose parent campaign is PAUSED
        tot_v, vids = await repo.list_video_analytics(
            account_id="act_active",
            since="2026-12-01",
            until="2026-12-21",
            active_only=True,
        )
        assert tot_v == 1
        assert vids[0]["ad_id"] == "ad_live"

    # AI Advisor verdicts check
    verdicts = generate_active_ad_suggestions(
        active_campaigns=[{"id": "c1", "spend": 3000.0, "leads": 20}],
        active_ads=[
            {"id": "a_win", "name": "Winner", "spend": 1000.0, "impressions": 5000, "ctr": 2.0, "leads": 18, "cpl": 55.6},
            {"id": "a_waste", "name": "Waste", "spend": 900.0, "impressions": 4000, "ctr": 0.6, "leads": 0, "cpl": None},
            {"id": "a_early", "name": "Early", "spend": 120.0, "impressions": 500, "ctr": 1.0, "leads": 0, "cpl": None},
            {"id": "a_high", "name": "High CPL", "spend": 980.0, "impressions": 4000, "ctr": 1.2, "leads": 2, "cpl": 490.0},
        ],
        active_videos=[
            {"ad_id": "a_win", "hook_rate_pct": 14.0, "hold_rate_pct": 40.0, "video_3s_views": 700},
        ],
        currency="INR",
        target_cpl=100.0,
        min_sample_spend=500.0,
    )
    codes = {v["verdict"] for v in verdicts}
    assert "scale_winner" in codes
    assert "pause_waste" in codes
    assert "learning_wait" in codes
    assert "high_cpl" in codes
    # 1 card per ad: fix_hook is merged into Winner's secondary_verdicts
    win_card = next(v for v in verdicts if v["entity_id"] == "a_win")
    assert "fix_hook" in win_card["secondary_verdicts"]
    assert len(win_card["extra_notes"]) == 1

    # Awareness campaign with 0 leads MUST NOT be flagged as pause_waste
    awr_verdicts = generate_active_ad_suggestions(
        active_campaigns=[{"id": "c_awr", "objective": "OUTCOME_AWARENESS", "spend": 1400.0, "leads": 0}],
        active_ads=[
            {"id": "a_awr", "campaign_id": "c_awr", "name": "Awareness Video", "spend": 1400.0, "impressions": 500000, "ctr": 0.06, "leads": 0, "cpl": None}
        ],
        active_videos=[
            {"ad_id": "a_awr", "hook_rate_pct": 28.0, "hold_rate_pct": 35.0, "video_3s_views": 140000}
        ],
        currency="INR",
        target_cpl=100.0,
        min_sample_spend=500.0,
    )
    assert len(awr_verdicts) == 1
    assert awr_verdicts[0]["verdict"] == "awareness_ok"

    # Effective results combine WA messaging conversations accurately
    from app.database.meta_ads_repository import _compute_cpr, _effective_results
    assert _effective_results(0, 48) == (48, "wa")
    assert _effective_results(12, 0) == (12, "form")
    assert _effective_results(5, 10) == (15, "mixed")
    assert _effective_results(0, 0) == (0, "none")

    # CPR formula: per lead for lead campaigns, per 1k reach for awareness
    assert _compute_cpr(2906.77, 48, 54709, "OUTCOME_LEADS") == (60.56, "lead")
    assert _compute_cpr(1000.0, 0, 500000, "OUTCOME_AWARENESS") == (2.0, "1k_reach")

    # Already-PAUSED ad MUST be skipped by AI advisor (no duplicate "Pause waste" suggestion)
    paused_verdicts = generate_active_ad_suggestions(
        active_campaigns=[{"id": "c1", "objective": "OUTCOME_LEADS", "spend": 1000.0, "leads": 0}],
        active_ads=[
            {"id": "a_p", "campaign_id": "c1", "name": "Already Paused", "effective_status": "PAUSED", "spend": 1000.0, "impressions": 5000, "ctr": 0.5, "leads": 0, "cpl": None}
        ],
        active_videos=[],
        currency="INR",
        target_cpl=100.0,
        min_sample_spend=500.0,
    )
    assert paused_verdicts == []
