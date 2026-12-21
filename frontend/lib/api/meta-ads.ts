import { apiRequest } from "@/lib/api/client";
import type {
  MetaAccountSummary,
  MetaActiveDashboardResponse,
  MetaAdRow,
  MetaAdSetRow,
  MetaCampaignRow,
  MetaInsightsOverview,
  MetaSyncRunRow,
  MetaSyncStatusResponse,
  MetaVideoAdRow,
} from "@/types/meta-ads";

function toQs(params: Record<string, string | number | undefined | null>) {
  const qs = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) {
    if (v !== undefined && v !== null && String(v).trim() !== "") {
      qs.set(k, String(v));
    }
  }
  const str = qs.toString();
  return str ? `?${str}` : "";
}

export function getMetaActiveDashboard(params: {
  account_id?: string;
  since?: string;
  until?: string;
}) {
  return apiRequest<MetaActiveDashboardResponse>(
    `/api/dashboard/meta-ads/active-dashboard${toQs(params)}`
  );
}

export function getMetaAdsStatus() {
  return apiRequest<MetaSyncStatusResponse>("/api/dashboard/meta-ads/status");
}

export function triggerMetaAdsSync(params?: {
  account_id?: string;
  sync_type?: "incremental" | "backfill";
}) {
  return apiRequest<{ started: boolean; message: string }>(
    "/api/dashboard/meta-ads/sync",
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(params || { sync_type: "incremental" }),
    }
  );
}

export function getMetaAdsOverview(params: {
  account_id?: string;
  since?: string;
  until?: string;
}) {
  return apiRequest<MetaInsightsOverview>(
    `/api/dashboard/meta-ads/overview${toQs(params)}`
  );
}

export function listMetaCampaigns(params: {
  account_id?: string;
  since?: string;
  until?: string;
  status?: string;
  search?: string;
  limit?: number;
  offset?: number;
}) {
  return apiRequest<{ total: number; items: MetaCampaignRow[] }>(
    `/api/dashboard/meta-ads/campaigns${toQs(params)}`
  );
}

export function listMetaAdSets(params: {
  account_id?: string;
  campaign_id?: string;
  since?: string;
  until?: string;
  status?: string;
  limit?: number;
  offset?: number;
}) {
  return apiRequest<{ total: number; items: MetaAdSetRow[] }>(
    `/api/dashboard/meta-ads/adsets${toQs(params)}`
  );
}

export function listMetaAds(params: {
  account_id?: string;
  campaign_id?: string;
  adset_id?: string;
  since?: string;
  until?: string;
  status?: string;
  limit?: number;
  offset?: number;
}) {
  return apiRequest<{ total: number; items: MetaAdRow[] }>(
    `/api/dashboard/meta-ads/ads${toQs(params)}`
  );
}

export function getMetaVideoAnalytics(params: {
  account_id?: string;
  since?: string;
  until?: string;
  sort_by?: string;
  limit?: number;
  offset?: number;
}) {
  return apiRequest<{ total: number; items: MetaVideoAdRow[] }>(
    `/api/dashboard/meta-ads/video-analytics${toQs(params)}`
  );
}

export function updateMetaAccountTargets(
  accountId: string,
  payload: { target_cpl: number; min_sample_spend: number }
) {
  return apiRequest<MetaAccountSummary>(
    `/api/dashboard/meta-ads/accounts/${encodeURIComponent(accountId)}/targets`,
    {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }
  );
}

export function listMetaSyncRuns(params?: {
  account_id?: string;
  limit?: number;
}) {
  return apiRequest<{ items: MetaSyncRunRow[] }>(
    `/api/dashboard/meta-ads/sync-runs${toQs(params || {})}`
  );
}
