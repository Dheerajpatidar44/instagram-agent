export interface MetaAccountSummary {
  id: string;
  name: string;
  currency: string;
  timezone_name: string;
  account_status: number;
  is_active: boolean;
  target_cpl: number;
  min_sample_spend: number;
  automation_level: number;
  sync_status: string;
  backfill_completed: boolean;
  last_api_usage_pct: number;
  last_synced_at: string | null;
  last_error: string | null;
}

export interface MetaSyncStatusResponse {
  enabled: boolean;
  configured: boolean;
  api_version: string;
  automation_level: number;
  token_preview: string | null;
  accounts: MetaAccountSummary[];
}

export interface MetaTrendPoint {
  date: string;
  spend: number;
  impressions: number;
  reach: number;
  clicks: number;
  leads: number;
  cpl: number | null;
}

export interface MetaEntityHighlight {
  id: string;
  name: string;
  effective_status: string;
  spend: number;
  leads: number;
  cpl: number | null;
  reason: string;
}

export interface MetaInsightsOverview {
  account_id: string | null;
  currency: string;
  since: string;
  until: string;
  spend: number;
  impressions: number;
  reach: number;
  clicks: number;
  link_clicks: number;
  leads: number;
  messaging_conversations: number;
  avg_cpl: number | null;
  avg_ctr: number;
  avg_cpc: number;
  avg_hook_rate_pct: number | null;
  avg_hold_rate_pct: number | null;
  active_campaigns: number;
  trend_series: MetaTrendPoint[];
  best_ad: MetaEntityHighlight | null;
  attention_ads: MetaEntityHighlight[];
}

export interface MetaCampaignRow {
  id: string;
  account_id: string;
  name: string;
  objective: string;
  status: string;
  effective_status: string;
  start_time: string | null;
  daily_budget: number | null;
  lifetime_budget: number | null;
  spend: number;
  spend_share_pct: number;
  impressions: number;
  reach: number;
  frequency: number;
  clicks: number;
  ctr: number;
  cpc: number;
  leads: number;
  lead_share_pct: number;
  messaging_conversations: number;
  result_type?: "wa" | "form" | "mixed" | "none" | string;
  cpl: number | null;
  cpr?: number | null;
  cpr_label?: string;
}

export interface MetaAdSetRow {
  id: string;
  account_id: string;
  campaign_id: string;
  name: string;
  status: string;
  effective_status: string;
  optimization_goal: string;
  daily_budget: number | null;
  lifetime_budget: number | null;
  spend: number;
  impressions: number;
  reach: number;
  clicks: number;
  ctr: number;
  cpc: number;
  leads: number;
  cpl: number | null;
}

export interface MetaAdRow {
  id: string;
  account_id: string;
  campaign_id: string;
  adset_id: string;
  name: string;
  status: string;
  effective_status: string;
  creative_format: string;
  thumbnail_url: string | null;
  ad_copy_text: string | null;
  cta_type: string | null;
  spend: number;
  impressions: number;
  reach: number;
  clicks: number;
  ctr: number;
  cpc: number;
  leads: number;
  messaging_conversations?: number;
  result_type?: "wa" | "form" | "mixed" | "none" | string;
  cpl: number | null;
  cpr?: number | null;
  cpr_label?: string;
}

export interface MetaVideoAdRow {
  ad_id: string;
  ad_name: string;
  campaign_id: string;
  campaign_name?: string;
  adset_id: string;
  effective_status: string;
  thumbnail_url: string | null;
  spend: number;
  impressions: number;
  leads: number;
  cpl: number | null;
  video_plays: number;
  video_3s_views: number;
  thruplays: number;
  p25: number;
  p50: number;
  p75: number;
  p95: number;
  p100: number;
  avg_watch_time_sec: number;
  hook_rate_pct: number;
  hold_rate_pct: number;
  completion_rate_pct: number;
  play_curve: number[];
}

export interface MetaSyncRunRow {
  id: string;
  account_id: string;
  sync_type: string;
  status: string;
  records_upserted: number;
  api_usage_pct: number;
  error_message: string | null;
  started_at: string;
  completed_at: string | null;
}

export type MetaAdVerdict =
  | "scale_winner"
  | "pause_waste"
  | "high_cpl"
  | "fix_hook"
  | "fix_hold"
  | "good_views_no_leads"
  | "learning_wait"
  | "awareness_ok";

export interface MetaAdSuggestion {
  entity_level: "campaign" | "ad";
  entity_id: string;
  entity_name: string;
  campaign_id?: string;
  campaign_name?: string;
  verdict: MetaAdVerdict;
  secondary_verdicts?: MetaAdVerdict[];
  confidence: "high" | "needs_more_data";
  severity: "success" | "warning" | "danger" | "info";
  spend: number;
  leads: number;
  cpl: number | null;
  spend_share_pct: number;
  lead_share_pct: number;
  headline: string;
  recommendation: string;
  extra_notes?: string[];
}

export interface MetaActiveDashboardResponse {
  account_id: string | null;
  account_name: string;
  currency: string;
  since: string;
  until: string;
  configured: boolean;
  target_cpl: number;
  min_sample_spend: number;
  total_spend: number;
  total_impressions: number;
  total_reach: number;
  total_leads: number;
  avg_cpl: number | null;
  sync_status: string;
  last_synced_at: string | null;
  data_source: "meta_live_aggregate" | "db_cached";
  active_campaigns: MetaCampaignRow[];
  active_ads: MetaAdRow[];
  active_videos: MetaVideoAdRow[];
  suggestions: MetaAdSuggestion[];
}
