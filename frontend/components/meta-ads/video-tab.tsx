"use client";

import React, { useMemo, useState } from "react";
import { Film } from "lucide-react";
import type { MetaVideoAdRow } from "@/types/meta-ads";

export function VideoTab({
  rows,
  loading,
}: {
  rows: MetaVideoAdRow[];
  loading: boolean;
}) {
  const [sortBy, setSortBy] = useState<
    "hook_rate_pct" | "hold_rate_pct" | "completion_rate_pct" | "spend" | "leads"
  >("hook_rate_pct");
  const [statusFilter, setStatusFilter] = useState<"all" | "active" | "paused">("all");
  const [campaignFilter, setCampaignFilter] = useState<string>("all");
  const [expandedId, setExpandedId] = useState<string | null>(null);

  const campaignOptions = useMemo(() => {
    const map = new Map<string, string>();
    for (const r of rows) {
      if (r.campaign_id && r.campaign_name) {
        map.set(r.campaign_id, r.campaign_name);
      }
    }
    return Array.from(map.entries());
  }, [rows]);

  const sorted = useMemo(() => {
    const filtered = rows.filter((r) => {
      if (campaignFilter !== "all" && r.campaign_id !== campaignFilter) return false;
      const st = (r.effective_status || "").toUpperCase();
      if (statusFilter === "active") return st === "ACTIVE";
      if (statusFilter === "paused") return st !== "ACTIVE";
      return true;
    });
    return [...filtered].sort((a, b) => Number(b[sortBy] || 0) - Number(a[sortBy] || 0));
  }, [rows, sortBy, statusFilter, campaignFilter]);

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2 rounded-2xl border border-slate-200 bg-white px-5 py-3">
        <div>
          <h2 className="text-sm font-bold text-slate-900">
            Campaign Videos ({sorted.length})
          </h2>
          <p className="text-[11px] text-slate-500">
            <strong className="text-slate-800">Hook Rate</strong> = 3s Views ÷ Impressions ·{" "}
            <strong className="text-slate-800">Hold Rate</strong> = ThruPlays ÷ 3s Views
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <div className="flex items-center gap-1 rounded-lg bg-slate-100 p-0.5 text-[11px]">
            {(["all", "active", "paused"] as const).map((st) => (
              <button
                key={st}
                type="button"
                onClick={() => setStatusFilter(st)}
                className={`rounded-md px-2.5 py-1 font-semibold capitalize transition ${
                  statusFilter === st
                    ? "bg-indigo-600 text-white"
                    : "text-slate-600 hover:text-slate-900"
                }`}
              >
                {st}
              </button>
            ))}
          </div>
          {campaignOptions.length > 1 && (
            <select
              value={campaignFilter}
              onChange={(e) => setCampaignFilter(e.target.value)}
              className="max-w-[190px] truncate rounded-lg border border-slate-200 bg-slate-50 px-2.5 py-1.5 text-xs font-medium text-slate-800 outline-none focus:border-indigo-500"
            >
              <option value="all">All Campaigns</option>
              {campaignOptions.map(([cid, cname]) => (
                <option key={cid} value={cid}>
                  {cname}
                </option>
              ))}
            </select>
          )}
          <select
            value={sortBy}
            onChange={(e) => setSortBy(e.target.value as typeof sortBy)}
            className="rounded-lg border border-slate-200 bg-slate-50 px-3 py-1.5 text-xs font-medium text-slate-800 outline-none focus:border-indigo-500"
          >
            <option value="hook_rate_pct">Sort: Hook Rate</option>
            <option value="hold_rate_pct">Sort: Hold Rate</option>
            <option value="completion_rate_pct">Sort: Completion</option>
            <option value="spend">Sort: Spend</option>
            <option value="leads">Sort: Leads</option>
          </select>
        </div>
      </div>

      {loading ? (
        <div className="h-32 animate-pulse rounded-2xl border border-slate-200 bg-white" />
      ) : sorted.length === 0 ? (
        <div className="rounded-2xl border border-dashed border-slate-300 bg-white p-10 text-center">
          <Film className="mx-auto mb-2 h-6 w-6 text-slate-300" />
          <p className="text-xs font-semibold text-slate-800">
            No active video ads running right now
          </p>
          <p className="mt-0.5 text-[11px] text-slate-500">
            Only video ads inside currently ACTIVE campaigns and ad sets appear here.
          </p>
        </div>
      ) : (
        <div className="space-y-2.5">
          {sorted.map((v) => {
            const isOpen = expandedId === v.ad_id;
            const curve = v.play_curve || [];
            return (
              <div
                key={v.ad_id}
                className="overflow-hidden rounded-2xl border border-slate-200 bg-white"
              >
                <button
                  type="button"
                  onClick={() => setExpandedId(isOpen ? null : v.ad_id)}
                  className="flex w-full flex-wrap items-center justify-between gap-4 p-4 text-left transition hover:bg-slate-50/70"
                >
                  <div className="flex min-w-0 items-center gap-3">
                    {v.thumbnail_url && (
                      /* eslint-disable-next-line @next/next/no-img-element */
                      <img
                        src={v.thumbnail_url}
                        alt={v.ad_name}
                        className="h-11 w-11 shrink-0 rounded-lg border border-slate-200 object-cover"
                      />
                    )}
                    <div className="min-w-0">
                      <div className="flex flex-wrap items-center gap-1.5">
                        <p className="truncate text-sm font-bold text-slate-900">
                          {v.ad_name}
                        </p>
                        {v.campaign_name && (
                          <span className="shrink-0 rounded-full border border-indigo-100 bg-indigo-50 px-2 py-0.5 text-[9px] font-semibold text-indigo-700">
                            {v.campaign_name}
                          </span>
                        )}
                        <span
                          className={`shrink-0 rounded-full px-2 py-0.5 text-[9px] font-bold ${
                            (v.effective_status || "").toUpperCase() === "ACTIVE"
                              ? "bg-emerald-50 text-emerald-700 border border-emerald-200"
                              : "bg-amber-50 text-amber-700 border border-amber-200"
                          }`}
                        >
                          {v.effective_status || "PAUSED"}
                        </span>
                      </div>
                      <p className="text-[11px] text-slate-500">
                        Spend ₹{Math.round(v.spend).toLocaleString("en-IN")} · 3s Views{" "}
                        {v.video_3s_views.toLocaleString("en-IN")} · ThruPlays{" "}
                        {v.thruplays.toLocaleString("en-IN")} · Avg Watch{" "}
                        {v.avg_watch_time_sec}s
                      </p>
                    </div>
                  </div>
                  <div className="flex flex-wrap items-center gap-5 text-xs">
                    <div>
                      <span className="block text-[10px] text-slate-400">Hook Rate</span>
                      <strong className="text-sm text-indigo-700">
                        {v.hook_rate_pct}%
                      </strong>
                    </div>
                    <div>
                      <span className="block text-[10px] text-slate-400">Hold Rate</span>
                      <strong className="text-sm text-emerald-700">
                        {v.hold_rate_pct}%
                      </strong>
                    </div>
                    <div>
                      <span className="block text-[10px] text-slate-400">Completion</span>
                      <strong className="text-sm text-slate-900">
                        {v.completion_rate_pct}%
                      </strong>
                    </div>
                  </div>
                </button>

                {isOpen && (
                  <div className="border-t border-slate-100 bg-slate-50/40 p-4">
                    <div className="mb-3 grid grid-cols-5 gap-2 text-center text-xs">
                      {[
                        { label: "25%", val: v.p25 },
                        { label: "50%", val: v.p50 },
                        { label: "75%", val: v.p75 },
                        { label: "95%", val: v.p95 },
                        { label: "100%", val: v.p100 },
                      ].map((m) => (
                        <div
                          key={m.label}
                          className="rounded-xl border border-slate-200 bg-white p-2.5"
                        >
                          <span className="block text-[10px] text-slate-400">
                            {m.label} Watched
                          </span>
                          <strong className="text-slate-900">
                            {m.val.toLocaleString("en-IN")}
                          </strong>
                        </div>
                      ))}
                    </div>

                    {curve.length >= 2 ? (
                      <div className="rounded-xl border border-slate-200 bg-white p-3">
                        <p className="mb-2 text-[11px] font-semibold text-slate-700">
                          Retention Play Curve (%)
                        </p>
                        <svg viewBox="0 0 500 120" className="h-28 w-full">
                          <path
                            d={curve
                              .map((pct, i) => {
                                const x = 30 + (i / Math.max(1, curve.length - 1)) * 460;
                                const y =
                                  10 + (1 - Math.min(100, Math.max(0, pct)) / 100) * 95;
                                return `${i === 0 ? "M" : "L"}${x.toFixed(1)},${y.toFixed(1)}`;
                              })
                              .join(" ")}
                            fill="none"
                            stroke="#6366f1"
                            strokeWidth="2.4"
                            strokeLinecap="round"
                          />
                          {[100, 50, 0].map((val) => {
                            const y = 10 + (1 - val / 100) * 95;
                            return (
                              <g key={val}>
                                <line
                                  x1={30}
                                  y1={y}
                                  x2={490}
                                  y2={y}
                                  stroke="#e2e8f0"
                                  strokeDasharray="3 3"
                                />
                                <text
                                  x={24}
                                  y={y + 3}
                                  textAnchor="end"
                                  fontSize="9"
                                  fill="#64748b"
                                >
                                  {val}%
                                </text>
                              </g>
                            );
                          })}
                        </svg>
                      </div>
                    ) : (
                      <p className="text-xs text-slate-500">
                        Play curve array not returned for this video ad.
                      </p>
                    )}
                  </div>
                )}
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}
