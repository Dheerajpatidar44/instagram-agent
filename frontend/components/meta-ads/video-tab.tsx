"use client";

import React, { useCallback, useEffect, useState } from "react";
import { Film } from "lucide-react";
import { getMetaVideoAnalytics } from "@/lib/api/meta-ads";
import type { MetaVideoAdRow } from "@/types/meta-ads";

export function VideoTab({
  accountId,
  since,
  until,
}: {
  accountId?: string;
  since: string;
  until: string;
}) {
  const [rows, setRows] = useState<MetaVideoAdRow[]>([]);
  const [sortBy, setSortBy] = useState("hook_rate_pct");
  const [loading, setLoading] = useState(false);
  const [expandedId, setExpandedId] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const res = await getMetaVideoAnalytics({
        account_id: accountId,
        since,
        until,
        sort_by: sortBy,
        limit: 30,
      });
      setRows(res.items);
    } catch {
      setRows([]);
    } finally {
      setLoading(false);
    }
  }, [accountId, since, until, sortBy]);

  useEffect(() => {
    load();
  }, [load]);

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2 rounded-2xl border border-slate-200 bg-white px-5 py-3">
        <div className="text-xs text-slate-600">
          <strong className="text-slate-900">Hook Rate</strong> = 3s Views ÷ Impressions ·{" "}
          <strong className="text-slate-900">Hold Rate</strong> = ThruPlays ÷ 3s Views
        </div>
        <select
          value={sortBy}
          onChange={(e) => setSortBy(e.target.value)}
          className="rounded-lg border border-slate-200 bg-slate-50 px-3 py-1.5 text-xs font-medium text-slate-800 outline-none focus:border-indigo-500"
        >
          <option value="hook_rate_pct">Sort: Hook Rate</option>
          <option value="hold_rate_pct">Sort: Hold Rate</option>
          <option value="completion_rate_pct">Sort: Completion</option>
          <option value="spend">Sort: Spend</option>
          <option value="leads">Sort: Leads</option>
        </select>
      </div>

      {loading ? (
        <div className="h-40 animate-pulse rounded-2xl border border-slate-200 bg-white" />
      ) : rows.length === 0 ? (
        <div className="rounded-2xl border border-dashed border-slate-300 bg-white p-12 text-center">
          <Film className="mx-auto mb-2 h-7 w-7 text-slate-300" />
          <p className="text-sm font-semibold text-slate-800">No video metrics yet</p>
          <p className="mt-1 text-xs text-slate-500">
            Sync an ad account containing video ads to analyze Hook Rate, Hold Rate, and Retention Curves.
          </p>
        </div>
      ) : (
        <div className="space-y-3">
          {rows.map((v) => {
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
                        className="h-12 w-12 shrink-0 rounded-lg border border-slate-200 object-cover"
                      />
                    )}
                    <div className="min-w-0">
                      <p className="truncate text-sm font-bold text-slate-900">
                        {v.ad_name}
                      </p>
                      <p className="text-xs text-slate-500">
                        Plays {v.video_plays.toLocaleString()} · 3s Views{" "}
                        {v.video_3s_views.toLocaleString()} · Avg Watch{" "}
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
                            {m.val.toLocaleString()}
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
                                const y = 10 + (1 - Math.min(100, Math.max(0, pct)) / 100) * 95;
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
                                <text x={24} y={y + 3} textAnchor="end" fontSize="9" fill="#64748b">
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
