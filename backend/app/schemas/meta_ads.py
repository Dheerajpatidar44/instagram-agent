"""Pydantic schemas for the Meta Marketing API (Ads Analyzer) module."""

from typing import Literal, Optional

from pydantic import BaseModel, Field


class MetaAccountSummary(BaseModel):
    id: str
    name: str
    currency: str = "INR"
    timezone_name: str = "Asia/Kolkata"
    account_status: int = 1
    is_active: bool = True
    target_cpl: float = 0.0
    min_sample_spend: float = 500.0
    automation_level: int = 1
    sync_status: str = "idle"
    backfill_completed: bool = False
    last_api_usage_pct: float = 0.0
    last_synced_at: Optional[str] = None
    last_error: Optional[str] = None


class MetaSyncStatusResponse(BaseModel):
    enabled: bool
    configured: bool
    api_version: str
    automation_level: int = 1
    token_preview: Optional[str] = None
    accounts: list[MetaAccountSummary] = Field(default_factory=list)


class TriggerMetaAdsSyncRequest(BaseModel):
    account_id: Optional[str] = None
    sync_type: Literal["incremental", "backfill"] = "incremental"


class UpdateMetaAccountTargetsRequest(BaseModel):
    target_cpl: float = Field(..., ge=0.0, le=1_000_000.0)
    min_sample_spend: float = Field(..., ge=0.0, le=10_000_000.0)


class MetaTrendPoint(BaseModel):
    date: str
    spend: float = 0.0
    impressions: int = 0
    reach: int = 0
    clicks: int = 0
    leads: int = 0
    cpl: Optional[float] = None


class MetaEntityHighlight(BaseModel):
    id: str
    name: str
    effective_status: str = ""
    spend: float = 0.0
    leads: int = 0
    cpl: Optional[float] = None
    hook_rate_pct: Optional[float] = None
    hold_rate_pct: Optional[float] = None
    reason: str = ""


class MetaInsightsOverview(BaseModel):
    account_id: Optional[str] = None
    currency: str = "INR"
    since: str
    until: str
    spend: float = 0.0
    impressions: int = 0
    reach: int = 0
    clicks: int = 0
    link_clicks: int = 0
    leads: int = 0
    messaging_conversations: int = 0
    avg_cpl: Optional[float] = None
    avg_ctr: float = 0.0
    avg_cpc: float = 0.0
    avg_hook_rate_pct: Optional[float] = None
    avg_hold_rate_pct: Optional[float] = None
    active_campaigns: int = 0
    trend_series: list[MetaTrendPoint] = Field(default_factory=list)
    best_ad: Optional[MetaEntityHighlight] = None
    attention_ads: list[MetaEntityHighlight] = Field(default_factory=list)


class MetaCampaignRow(BaseModel):
    id: str
    account_id: str
    name: str
    objective: str = ""
    status: str = ""
    effective_status: str = ""
    start_time: Optional[str] = None
    daily_budget: Optional[float] = None
    lifetime_budget: Optional[float] = None
    spend: float = 0.0
    spend_share_pct: float = 0.0
    impressions: int = 0
    reach: int = 0
    frequency: float = 0.0
    clicks: int = 0
    ctr: float = 0.0
    cpc: float = 0.0
    leads: int = 0
    lead_share_pct: float = 0.0
    messaging_conversations: int = 0
    result_type: str = "none"
    cpl: Optional[float] = None
    cpr: Optional[float] = None
    cpr_label: str = ""


class MetaAdSetRow(BaseModel):
    id: str
    account_id: str
    campaign_id: str
    name: str
    status: str = ""
    effective_status: str = ""
    optimization_goal: str = ""
    daily_budget: Optional[float] = None
    lifetime_budget: Optional[float] = None
    spend: float = 0.0
    impressions: int = 0
    reach: int = 0
    clicks: int = 0
    ctr: float = 0.0
    cpc: float = 0.0
    leads: int = 0
    cpl: Optional[float] = None


class MetaAdRow(BaseModel):
    id: str
    account_id: str
    campaign_id: str
    adset_id: str
    name: str
    status: str = ""
    effective_status: str = ""
    creative_format: str = "unknown"
    thumbnail_url: Optional[str] = None
    ad_copy_text: Optional[str] = None
    cta_type: Optional[str] = None
    spend: float = 0.0
    impressions: int = 0
    reach: int = 0
    clicks: int = 0
    ctr: float = 0.0
    cpc: float = 0.0
    leads: int = 0
    messaging_conversations: int = 0
    result_type: str = "none"
    cpl: Optional[float] = None
    cpr: Optional[float] = None
    cpr_label: str = ""


class MetaVideoAdRow(BaseModel):
    ad_id: str
    ad_name: str
    campaign_id: str
    campaign_name: str = ""
    adset_id: str
    effective_status: str = ""
    thumbnail_url: Optional[str] = None
    spend: float = 0.0
    impressions: int = 0
    leads: int = 0
    cpl: Optional[float] = None
    video_plays: int = 0
    video_3s_views: int = 0
    thruplays: int = 0
    p25: int = 0
    p50: int = 0
    p75: int = 0
    p95: int = 0
    p100: int = 0
    avg_watch_time_sec: float = 0.0
    hook_rate_pct: float = 0.0
    hold_rate_pct: float = 0.0
    completion_rate_pct: float = 0.0
    play_curve: list[float] = Field(default_factory=list)


class MetaSyncRunRow(BaseModel):
    id: str
    account_id: str
    sync_type: str
    status: str
    records_upserted: int = 0
    api_usage_pct: float = 0.0
    error_message: Optional[str] = None
    started_at: str
    completed_at: Optional[str] = None


class MetaAdSuggestion(BaseModel):
    entity_level: Literal["campaign", "ad"]
    entity_id: str
    entity_name: str
    campaign_id: str = ""
    campaign_name: str = ""
    verdict: Literal[
        "scale_winner",
        "pause_waste",
        "high_cpl",
        "fix_hook",
        "fix_hold",
        "good_views_no_leads",
        "learning_wait",
        "awareness_ok",
    ]
    secondary_verdicts: list[str] = Field(default_factory=list)
    confidence: Literal["high", "needs_more_data"] = "high"
    severity: Literal["success", "warning", "danger", "info"] = "info"
    spend: float = 0.0
    leads: int = 0
    cpl: Optional[float] = None
    spend_share_pct: float = 0.0
    lead_share_pct: float = 0.0
    headline: str
    recommendation: str
    extra_notes: list[str] = Field(default_factory=list)


class MetaActiveDashboardResponse(BaseModel):
    account_id: Optional[str] = None
    account_name: str = ""
    currency: str = "INR"
    since: str
    until: str
    configured: bool = False
    target_cpl: float = 0.0
    min_sample_spend: float = 500.0
    total_spend: float = 0.0
    total_impressions: int = 0
    total_reach: int = 0
    total_leads: int = 0
    avg_cpl: Optional[float] = None
    sync_status: str = "idle"
    last_synced_at: Optional[str] = None
    data_source: Literal["meta_live_aggregate", "db_cached"] = "db_cached"
    active_campaigns: list[MetaCampaignRow] = Field(default_factory=list)
    active_ads: list[MetaAdRow] = Field(default_factory=list)
    active_videos: list[MetaVideoAdRow] = Field(default_factory=list)
    suggestions: list[MetaAdSuggestion] = Field(default_factory=list)
