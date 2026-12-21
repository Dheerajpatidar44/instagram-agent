"use client";

import React, { useCallback, useEffect, useState } from "react";
import { RefreshCw } from "lucide-react";
import { AppShell } from "@/components/layout/app-shell";
import { CampaignsTab } from "@/components/meta-ads/campaigns-tab";
import { OverviewTab } from "@/components/meta-ads/overview-tab";
import { SettingsTab } from "@/components/meta-ads/settings-tab";
import { VideoTab } from "@/components/meta-ads/video-tab";
import {
  getMetaAdsOverview,
  getMetaAdsStatus,
  triggerMetaAdsSync,
} from "@/lib/api/meta-ads";
import type {
  MetaInsightsOverview,
  MetaSyncStatusResponse,
} from "@/types/meta-ads";

type MetaAdsTab = "overview" | "campaigns" | "video" | "settings";

const DATE_RANGES = [
  { id: "today", label: "Today", days: 0 },
  { id: "7d", label: "Last 7 Days", days: 6 },
  { id: "30d", label: "Last 30 Days", days: 29 },
  { id: "90d", label: "Last 90 Days", days: 89 },
] as const;

function computeRange(days: number): { since: string; until: string } {
  const now = new Date();
  const until = now.toISOString().slice(0, 10);
  const start = new Date(now.getTime() - days * 86_400_000);
  return { since: start.toISOString().slice(0, 10), until };
}

export default function MetaAdsPage() {
  const [activeTab, setActiveTab] = useState<MetaAdsTab>("overview");
  const [rangeId, setRangeId] = useState<(typeof DATE_RANGES)[number]["id"]>("30d");
  const [selectedAccountId, setSelectedAccountId] = useState<string>("");
  const [status, setStatus] = useState<MetaSyncStatusResponse | null>(null);
  const [overview, setOverview] = useState<MetaInsightsOverview | null>(null);
  const [loading, setLoading] = useState(true);
  const [syncing, setSyncing] = useState(false);
  const [bannerMsg, setBannerMsg] = useState<string | null>(null);

  const [dateRange, setDateRange] = useState<{ since: string; until: string }>({
    since: "",
    until: "",
  });

  useEffect(() => {
    const found = DATE_RANGES.find((r) => r.id === rangeId) || DATE_RANGES[2];
    setDateRange(computeRange(found.days));
  }, [rangeId]);

  const loadStatusAndOverview = useCallback(async () => {
    if (!dateRange.since || !dateRange.until) return;
    setLoading(true);
    try {
      const st = await getMetaAdsStatus();
      setStatus(st);
      const acctId = selectedAccountId || st.accounts[0]?.id || "";
      if (!selectedAccountId && acctId) {
        setSelectedAccountId(acctId);
      }
      const ov = await getMetaAdsOverview({
        account_id: acctId || undefined,
        since: dateRange.since,
        until: dateRange.until,
      });
      setOverview(ov);
    } catch {
      setStatus(null);
      setOverview(null);
    } finally {
      setLoading(false);
    }
  }, [selectedAccountId, dateRange.since, dateRange.until]);

  useEffect(() => {
    loadStatusAndOverview();
  }, [loadStatusAndOverview]);

  async function handleSync() {
    setSyncing(true);
    setBannerMsg(null);
    try {
      const res = await triggerMetaAdsSync({
        account_id: selectedAccountId || undefined,
        sync_type: "incremental",
      });
      setBannerMsg(res.message);
      if (res.started) {
        setTimeout(() => {
          loadStatusAndOverview();
        }, 4000);
      }
    } catch (err) {
      setBannerMsg(err instanceof Error ? err.message : "Failed to trigger sync.");
    } finally {
      setSyncing(false);
    }
  }

  const selectedAccount =
    status?.accounts.find((a) => a.id === selectedAccountId) ||
    status?.accounts[0] ||
    null;

  return (
    <AppShell
      title="Meta Ads"
      subtitle="Campaign, Ad Set, Ad & Video Retention Analytics"
      actions={
        <div className="flex flex-wrap items-center gap-2.5">
          {status && status.accounts.length > 1 && (
            <select
              value={selectedAccountId}
              onChange={(e) => setSelectedAccountId(e.target.value)}
              className="rounded-xl border border-slate-200 bg-white px-3 py-2 text-xs font-medium text-slate-700 outline-none focus:border-indigo-500"
            >
              {status.accounts.map((a) => (
                <option key={a.id} value={a.id}>
                  {a.name}
                </option>
              ))}
            </select>
          )}
          <select
            value={rangeId}
            onChange={(e) =>
              setRangeId(e.target.value as (typeof DATE_RANGES)[number]["id"])
            }
            className="rounded-xl border border-slate-200 bg-white px-3 py-2 text-xs font-medium text-slate-700 outline-none focus:border-indigo-500"
          >
            {DATE_RANGES.map((r) => (
              <option key={r.id} value={r.id}>
                {r.label}
              </option>
            ))}
          </select>
          <button
            type="button"
            onClick={handleSync}
            disabled={syncing || !status?.configured}
            className="inline-flex items-center gap-1.5 rounded-xl bg-indigo-600 px-4 py-2 text-xs font-semibold text-white transition hover:bg-indigo-700 disabled:cursor-not-allowed disabled:opacity-60"
            title={
              status?.configured
                ? "Sync latest Meta Ads metrics"
                : "Set META_ADS_ACCESS_TOKEN and META_ADS_AD_ACCOUNT_IDS in backend/.env"
            }
          >
            <RefreshCw className={`h-3.5 w-3.5 ${syncing ? "animate-spin" : ""}`} />
            {syncing ? "Syncing..." : "Sync Ads"}
          </button>
        </div>
      }
    >
      <div className="space-y-5">
        {status && !status.configured && (
          <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-amber-200 bg-amber-50/70 px-5 py-3.5">
            <div className="flex items-center gap-2.5 text-xs text-amber-900">
              <span className="h-2 w-2 rounded-full bg-amber-500" />
              <span>
                <strong className="font-semibold">Meta Ads credentials missing.</strong>{" "}
                Add <code className="rounded bg-white px-1">META_ADS_ACCESS_TOKEN</code>{" "}
                (Business System User <code className="rounded bg-white px-1">EAA...</code>{" "}
                token) and{" "}
                <code className="rounded bg-white px-1">META_ADS_AD_ACCOUNT_IDS</code> in{" "}
                <code className="rounded bg-white px-1">backend/.env</code> to start syncing.
              </span>
            </div>
          </div>
        )}

        {bannerMsg && (
          <div className="rounded-xl border border-indigo-200 bg-indigo-50/70 px-4 py-2.5 text-xs text-indigo-900">
            {bannerMsg}
          </div>
        )}

        {/* Tabs */}
        <div className="flex flex-wrap items-center gap-2">
          {(
            [
              { id: "overview", label: "Overview" },
              { id: "campaigns", label: "Campaigns" },
              { id: "video", label: "Video Analytics" },
              { id: "settings", label: "Settings & History" },
            ] as const
          ).map((t) => (
            <button
              key={t.id}
              type="button"
              onClick={() => setActiveTab(t.id)}
              className={`rounded-xl px-4 py-2 text-xs font-semibold transition ${
                activeTab === t.id
                  ? "bg-indigo-600 text-white shadow-xs"
                  : "border border-slate-200 bg-white text-slate-700 hover:bg-slate-50"
              }`}
            >
              {t.label}
            </button>
          ))}
        </div>

        {activeTab === "overview" && (
          <OverviewTab overview={overview} loading={loading} />
        )}
        {activeTab === "campaigns" && (
          <CampaignsTab
            accountId={selectedAccountId || undefined}
            since={dateRange.since}
            until={dateRange.until}
            currency={selectedAccount?.currency || "INR"}
          />
        )}
        {activeTab === "video" && (
          <VideoTab
            accountId={selectedAccountId || undefined}
            since={dateRange.since}
            until={dateRange.until}
          />
        )}
        {activeTab === "settings" && (
          <SettingsTab
            status={status}
            selectedAccount={selectedAccount}
            onUpdated={loadStatusAndOverview}
          />
        )}
      </div>
    </AppShell>
  );
}
