"use client";

import React, { useCallback, useEffect, useState } from "react";
import { IndianRupee, RefreshCw } from "lucide-react";
import { AppShell } from "@/components/layout/app-shell";
import { ActiveCampaignsTable } from "@/components/meta-ads/active-campaigns-table";
import { AiSuggestionsPanel } from "@/components/meta-ads/ai-suggestions-panel";
import { VideoTab } from "@/components/meta-ads/video-tab";
import {
  getMetaActiveDashboard,
  triggerMetaAdsSync,
  updateMetaAccountTargets,
} from "@/lib/api/meta-ads";
import type { MetaActiveDashboardResponse } from "@/types/meta-ads";

const DATE_RANGES = [
  { id: "today", label: "Today" },
  { id: "yesterday", label: "Yesterday" },
  { id: "7d", label: "Last 7 Days" },
  { id: "30d", label: "Last 30 Days" },
  { id: "custom", label: "Custom" },
] as const;

function istDateStr(offsetDays = 0): string {
  const now = new Date(Date.now() + offsetDays * 86_400_000);
  return new Intl.DateTimeFormat("en-CA", {
    timeZone: "Asia/Kolkata",
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
  }).format(now);
}

export default function MetaAdsPage() {
  const [rangeId, setRangeId] = useState<(typeof DATE_RANGES)[number]["id"]>("30d");
  const [since, setSince] = useState("");
  const [until, setUntil] = useState("");
  const [data, setData] = useState<MetaActiveDashboardResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [syncing, setSyncing] = useState(false);
  const [bannerMsg, setBannerMsg] = useState<string | null>(null);
  const [targetCplInput, setTargetCplInput] = useState("");
  const [savingTarget, setSavingTarget] = useState(false);

  useEffect(() => {
    if (rangeId === "today") {
      const t = istDateStr(0);
      setSince(t);
      setUntil(t);
    } else if (rangeId === "yesterday") {
      const y = istDateStr(-1);
      setSince(y);
      setUntil(y);
    } else if (rangeId === "7d") {
      setSince(istDateStr(-6));
      setUntil(istDateStr(0));
    } else if (rangeId === "30d") {
      setSince(istDateStr(-29));
      setUntil(istDateStr(0));
    }
  }, [rangeId]);

  const load = useCallback(async () => {
    if (!since || !until) return;
    setLoading(true);
    try {
      const res = await getMetaActiveDashboard({ since, until });
      setData(res);
      setTargetCplInput(String(res.target_cpl || 0));
    } catch {
      setData(null);
    } finally {
      setLoading(false);
    }
  }, [since, until]);

  useEffect(() => {
    load();
  }, [load]);

  async function handleSync() {
    setSyncing(true);
    setBannerMsg(null);
    try {
      const res = await triggerMetaAdsSync({ sync_type: "incremental" });
      setBannerMsg(res.message);
      if (res.started) {
        setTimeout(() => {
          load();
        }, 4000);
      }
    } catch (err) {
      setBannerMsg(err instanceof Error ? err.message : "Failed to trigger sync.");
    } finally {
      setSyncing(false);
    }
  }

  async function handleSaveTargetCpl() {
    if (!data?.account_id) return;
    setSavingTarget(true);
    try {
      await updateMetaAccountTargets(data.account_id, {
        target_cpl: Math.max(0, Number(targetCplInput) || 0),
        min_sample_spend: data.min_sample_spend || 500,
      });
      await load();
      setBannerMsg("Target CPL updated.");
    } catch {
      setBannerMsg("Could not save Target CPL.");
    } finally {
      setSavingTarget(false);
    }
  }

  const currency = data?.currency || "INR";
  const sym = currency === "INR" ? "₹" : `${currency} `;

  return (
    <AppShell
      title="Meta Ads"
      subtitle="Active campaigns, active video analytics & AI recommendations"
      actions={
        <div className="flex flex-wrap items-center gap-2">
          {data?.last_synced_at && (
            <span className="rounded-full border border-slate-200 bg-white px-3 py-1.5 text-[11px] font-medium text-slate-600">
              {data.data_source === "meta_live_aggregate" ? "Live · " : "Cached · "}
              Synced{" "}
              {new Intl.DateTimeFormat("en-IN", {
                timeZone: "Asia/Kolkata",
                hour: "2-digit",
                minute: "2-digit",
              }).format(new Date(data.last_synced_at))}
            </span>
          )}
          <button
            type="button"
            onClick={handleSync}
            disabled={syncing || !data?.configured}
            className="inline-flex items-center gap-1.5 rounded-xl bg-indigo-600 px-4 py-2 text-xs font-semibold text-white transition hover:bg-indigo-700 disabled:cursor-not-allowed disabled:opacity-60"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${syncing ? "animate-spin" : ""}`} />
            {syncing ? "Syncing..." : "Sync Ads"}
          </button>
        </div>
      }
    >
      <div className="space-y-5">
        {data && !data.configured && (
          <div className="rounded-2xl border border-amber-200 bg-amber-50/70 px-5 py-3 text-xs text-amber-900">
            <strong>Meta Ads credentials missing.</strong> Add{" "}
            <code className="rounded bg-white px-1">META_ADS_ACCESS_TOKEN</code> (Business
            System User <code className="rounded bg-white px-1">EAA...</code> token) and{" "}
            <code className="rounded bg-white px-1">META_ADS_AD_ACCOUNT_IDS</code> in{" "}
            <code className="rounded bg-white px-1">backend/.env</code> to load live active
            campaigns.
          </div>
        )}

        {bannerMsg && (
          <div className="rounded-xl border border-indigo-200 bg-indigo-50/70 px-4 py-2.5 text-xs text-indigo-900">
            {bannerMsg}
          </div>
        )}

        {/* Minimal Top Bar: Total Spend + IST Date Filter + Inline Target CPL */}
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-slate-200 bg-white p-4">
          <div className="flex items-center gap-3">
            <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-gradient-to-br from-indigo-600 to-violet-600 text-white">
              <IndianRupee className="h-5 w-5" />
            </div>
            <div>
              <p className="text-[11px] font-medium text-slate-500">
                Total Active Spend
              </p>
              <p className="text-xl font-bold leading-tight text-slate-950">
                {data
                  ? `${sym}${data.total_spend.toLocaleString("en-IN", { maximumFractionDigits: 1 })}`
                  : "—"}
              </p>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <select
              value={rangeId}
              onChange={(e) =>
                setRangeId(e.target.value as (typeof DATE_RANGES)[number]["id"])
              }
              className="rounded-xl border border-slate-200 bg-slate-50 px-3 py-2 text-xs font-medium text-slate-800 outline-none focus:border-indigo-500"
            >
              {DATE_RANGES.map((r) => (
                <option key={r.id} value={r.id}>
                  {r.label}
                </option>
              ))}
            </select>

            {rangeId === "custom" && (
              <div className="flex items-center gap-1.5 text-xs">
                <input
                  type="date"
                  value={since}
                  onChange={(e) => setSince(e.target.value)}
                  className="rounded-lg border border-slate-200 bg-slate-50 px-2 py-1.5 text-xs text-slate-800"
                />
                <span className="text-slate-400">to</span>
                <input
                  type="date"
                  value={until}
                  onChange={(e) => setUntil(e.target.value)}
                  className="rounded-lg border border-slate-200 bg-slate-50 px-2 py-1.5 text-xs text-slate-800"
                />
              </div>
            )}

            {data?.account_id && (
              <div className="flex items-center gap-1.5 rounded-xl border border-slate-200 bg-slate-50 px-2.5 py-1.5 text-xs">
                <span className="text-[11px] text-slate-500">Target CPL ({sym})</span>
                <input
                  type="number"
                  min="0"
                  step="5"
                  value={targetCplInput}
                  onChange={(e) => setTargetCplInput(e.target.value)}
                  className="w-16 rounded border border-slate-200 bg-white px-1.5 py-0.5 text-xs font-semibold text-slate-900 outline-none"
                />
                <button
                  type="button"
                  onClick={handleSaveTargetCpl}
                  disabled={savingTarget}
                  className="rounded-md bg-slate-900 px-2 py-0.5 text-[10px] font-semibold text-white hover:bg-slate-800 disabled:opacity-50"
                >
                  {savingTarget ? "..." : "Set"}
                </button>
              </div>
            )}
          </div>
        </div>

        {/* 1. Active Campaigns Table */}
        <ActiveCampaignsTable
          campaigns={data?.active_campaigns || []}
          activeAds={data?.active_ads || []}
          activeVideos={data?.active_videos || []}
          currency={currency}
          loading={loading}
        />

        {/* 2. Active Video Ads Analytics */}
        <VideoTab rows={data?.active_videos || []} loading={loading} />

        {/* 3. AI Agent Suggestions */}
        <AiSuggestionsPanel
          suggestions={data?.suggestions || []}
          currency={currency}
        />
      </div>
    </AppShell>
  );
}
