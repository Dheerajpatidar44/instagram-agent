"use client";

import React, { useState } from "react";
import {
  AlertTriangle,
  Eye,
  Film,
  IndianRupee,
  MousePointerClick,
  Trophy,
  Users,
} from "lucide-react";
import type { MetaInsightsOverview } from "@/types/meta-ads";

function fmtCompact(n: number): string {
  if (n >= 1_000_000) return `${(n / 1_000_000).toFixed(1)}M`;
  if (n >= 1_000) return `${(n / 1_000).toFixed(1)}K`;
  return String(Math.round(n));
}

function fmtCurrency(amount: number, currency = "INR"): string {
  const sym = currency === "INR" ? "₹" : `${currency} `;
  return `${sym}${amount.toLocaleString("en-IN", { maximumFractionDigits: 0 })}`;
}

export function OverviewTab({
  overview,
  loading,
}: {
  overview: MetaInsightsOverview | null;
  loading: boolean;
}) {
  const [metric, setMetric] = useState<"spend" | "leads" | "clicks">("spend");

  if (loading) {
    return (
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
        {[1, 2, 3, 4, 5, 6].map((i) => (
          <div
            key={i}
            className="h-24 animate-pulse rounded-2xl border border-slate-200 bg-white"
          />
        ))}
      </div>
    );
  }

  const currency = overview?.currency || "INR";
  const trend = overview?.trend_series || [];
  const vals = trend.map((t) => t[metric]);
  const maxVal = Math.max(1, ...vals);

  return (
    <div className="space-y-5">
      {/* KPI Cards */}
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
        <div className="flex items-center gap-3.5 rounded-2xl bg-gradient-to-br from-indigo-600 to-violet-600 p-5 text-white shadow-xs">
          <div className="flex h-11 w-11 shrink-0 items-center justify-center rounded-xl bg-white/15">
            <IndianRupee className="h-5 w-5" />
          </div>
          <div>
            <p className="text-2xl font-bold leading-tight">
              {overview ? fmtCurrency(overview.spend, currency) : "—"}
            </p>
            <p className="text-xs font-medium text-indigo-100">Total Spend</p>
          </div>
        </div>

        <div className="flex items-center gap-3.5 rounded-2xl border border-slate-200 bg-white p-5">
          <div className="flex h-11 w-11 shrink-0 items-center justify-center rounded-xl bg-indigo-50 text-indigo-600">
            <Eye className="h-5 w-5" />
          </div>
          <div>
            <p className="text-2xl font-bold leading-tight text-slate-950">
              {overview ? fmtCompact(overview.impressions) : "—"}
            </p>
            <p className="text-xs font-medium text-slate-500">
              Impressions · Reach {overview ? fmtCompact(overview.reach) : "—"}
            </p>
          </div>
        </div>

        <div className="flex items-center gap-3.5 rounded-2xl border border-slate-200 bg-white p-5">
          <div className="flex h-11 w-11 shrink-0 items-center justify-center rounded-xl bg-sky-50 text-sky-600">
            <MousePointerClick className="h-5 w-5" />
          </div>
          <div>
            <p className="text-2xl font-bold leading-tight text-slate-950">
              {overview ? fmtCompact(overview.clicks) : "—"}
            </p>
            <p className="text-xs font-medium text-slate-500">
              Clicks · CTR {overview ? `${overview.avg_ctr}%` : "—"}
            </p>
          </div>
        </div>

        <div className="flex items-center gap-3.5 rounded-2xl border border-slate-200 bg-white p-5">
          <div className="flex h-11 w-11 shrink-0 items-center justify-center rounded-xl bg-emerald-50 text-emerald-600">
            <Users className="h-5 w-5" />
          </div>
          <div>
            <p className="text-2xl font-bold leading-tight text-slate-950">
              {overview ? fmtCompact(overview.leads) : "—"}
            </p>
            <p className="text-xs font-medium text-slate-500">
              Leads · Avg CPL{" "}
              {overview?.avg_cpl != null ? fmtCurrency(overview.avg_cpl, currency) : "—"}
            </p>
          </div>
        </div>

        <div className="flex items-center gap-3.5 rounded-2xl border border-slate-200 bg-white p-5">
          <div className="flex h-11 w-11 shrink-0 items-center justify-center rounded-xl bg-violet-50 text-violet-600">
            <Film className="h-5 w-5" />
          </div>
          <div>
            <p className="text-2xl font-bold leading-tight text-slate-950">
              {overview?.avg_hook_rate_pct != null ? `${overview.avg_hook_rate_pct}%` : "—"}
            </p>
            <p className="text-xs font-medium text-slate-500">
              Avg Hook Rate (3s ÷ Impressions)
            </p>
          </div>
        </div>

        <div className="flex items-center gap-3.5 rounded-2xl border border-slate-200 bg-white p-5">
          <div className="flex h-11 w-11 shrink-0 items-center justify-center rounded-xl bg-amber-50 text-amber-600">
            <Film className="h-5 w-5" />
          </div>
          <div>
            <p className="text-2xl font-bold leading-tight text-slate-950">
              {overview?.avg_hold_rate_pct != null ? `${overview.avg_hold_rate_pct}%` : "—"}
            </p>
            <p className="text-xs font-medium text-slate-500">
              Avg Hold Rate (ThruPlays ÷ 3s)
            </p>
          </div>
        </div>
      </div>

      {/* Highlights: Winner + Attention */}
      {(overview?.best_ad || (overview?.attention_ads?.length ?? 0) > 0) && (
        <div className="grid gap-4 lg:grid-cols-2">
          {overview?.best_ad && (
            <div className="rounded-2xl border border-emerald-200 bg-emerald-50/50 p-4">
              <div className="mb-1.5 flex items-center gap-2 text-xs font-bold text-emerald-800">
                <Trophy className="h-4 w-4" />
                Best Performing Ad
              </div>
              <p className="text-sm font-semibold text-slate-900">
                {overview.best_ad.name}
              </p>
              <p className="mt-1 text-xs text-slate-600">
                {overview.best_ad.leads} leads · CPL{" "}
                {overview.best_ad.cpl != null
                  ? fmtCurrency(overview.best_ad.cpl, currency)
                  : "—"}{" "}
                · Spend {fmtCurrency(overview.best_ad.spend, currency)}
              </p>
            </div>
          )}

          {overview && overview.attention_ads.length > 0 && (
            <div className="rounded-2xl border border-amber-200 bg-amber-50/50 p-4">
              <div className="mb-1.5 flex items-center gap-2 text-xs font-bold text-amber-800">
                <AlertTriangle className="h-4 w-4" />
                Ads Requiring Attention ({overview.attention_ads.length})
              </div>
              <ul className="space-y-1.5 text-xs text-slate-700">
                {overview.attention_ads.map((ad) => (
                  <li key={ad.id} className="flex items-center justify-between gap-2">
                    <span className="truncate font-semibold text-slate-900">
                      {ad.name}
                    </span>
                    <span className="shrink-0 text-amber-800">{ad.reason}</span>
                  </li>
                ))}
              </ul>
            </div>
          )}
        </div>
      )}

      {/* Daily Trend SVG Chart */}
      <div className="rounded-2xl border border-slate-200 bg-white p-5">
        <div className="mb-4 flex items-center justify-between gap-2">
          <h2 className="text-sm font-bold text-slate-900">Daily Performance Trend</h2>
          <div className="flex items-center gap-1 rounded-lg bg-slate-100 p-0.5 text-[11px]">
            {(["spend", "leads", "clicks"] as const).map((m) => (
              <button
                key={m}
                type="button"
                onClick={() => setMetric(m)}
                className={`rounded-md px-2.5 py-1 font-semibold capitalize transition ${
                  metric === m
                    ? "bg-indigo-600 text-white"
                    : "text-slate-600 hover:text-slate-900"
                }`}
              >
                {m}
              </button>
            ))}
          </div>
        </div>

        {trend.length < 2 ? (
          <p className="py-10 text-center text-xs text-slate-500">
            Daily trend chart will appear once at least 2 days of Meta Ads data are synced.
          </p>
        ) : (
          (() => {
            const padL = 42;
            const padR = 12;
            const padT = 12;
            const padB = 18;
            const w = 640 - padL - padR;
            const h = 170 - padT - padB;
            const pts = trend.map((pt, i) => ({
              x: padL + (i / Math.max(1, trend.length - 1)) * w,
              y: padT + h - (pt[metric] / maxVal) * h,
              pt,
            }));
            const lineD = pts
              .map((p, i) => `${i === 0 ? "M" : "L"}${p.x.toFixed(1)},${p.y.toFixed(1)}`)
              .join(" ");
            const areaD = `${lineD} L${pts[pts.length - 1].x},${padT + h} L${pts[0].x},${padT + h} Z`;

            return (
              <div>
                <svg viewBox="0 0 640 170" className="h-44 w-full select-none">
                  <defs>
                    <linearGradient id="metaTrendGrad" x1="0" y1="0" x2="0" y2="1">
                      <stop offset="0%" stopColor="#6366f1" stopOpacity="0.25" />
                      <stop offset="100%" stopColor="#6366f1" stopOpacity="0.02" />
                    </linearGradient>
                  </defs>
                  {[1, 0.5, 0].map((ratio) => {
                    const y = padT + h * (1 - ratio);
                    const labelVal = maxVal * ratio;
                    return (
                      <g key={ratio}>
                        <line
                          x1={padL}
                          y1={y}
                          x2={padL + w}
                          y2={y}
                          stroke="#e2e8f0"
                          strokeDasharray={ratio === 0 ? undefined : "3 3"}
                          strokeWidth="1"
                        />
                        <text
                          x={padL - 6}
                          y={y + 3}
                          textAnchor="end"
                          fontSize="10"
                          fill="#64748b"
                        >
                          {metric === "spend" ? fmtCompact(labelVal) : Math.round(labelVal)}
                        </text>
                      </g>
                    );
                  })}
                  <path d={areaD} fill="url(#metaTrendGrad)" />
                  <path
                    d={lineD}
                    fill="none"
                    stroke="#6366f1"
                    strokeWidth="2.4"
                    strokeLinecap="round"
                  />
                </svg>
                <div className="mt-1 flex justify-between pl-10 text-[10px] text-slate-500">
                  <span>{trend[0]?.date}</span>
                  <span>{trend[Math.floor(trend.length / 2)]?.date}</span>
                  <span>{trend[trend.length - 1]?.date}</span>
                </div>
              </div>
            );
          })()
        )}
      </div>
    </div>
  );
}
