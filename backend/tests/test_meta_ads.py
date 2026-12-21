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
