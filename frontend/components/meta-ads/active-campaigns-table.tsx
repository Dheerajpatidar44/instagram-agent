"use client";

import React, { useState } from "react";
import { ChevronDown, ChevronRight, Megaphone } from "lucide-react";
import type { MetaAdRow, MetaCampaignRow, MetaVideoAdRow } from "@/types/meta-ads";

function fmtMoney(v: number | null | undefined, currency = "INR") {
  if (v == null) return "—";
  const sym = currency === "INR" ? "₹" : `${currency} `;
  return `${sym}${v.toLocaleString("en-IN", { maximumFractionDigits: 1 })}`;
}

function fmtStartIst(iso: string | null | undefined) {
  if (!iso) return "—";
  try {
    return new Intl.DateTimeFormat("en-IN", {
      timeZone: "Asia/Kolkata",
      day: "2-digit",
      month: "short",
      year: "numeric",
      hour: "2-digit",
      minute: "2-digit",
    }).format(new Date(iso));
  } catch {
    return iso.slice(0, 16).replace("T", " ");
  }
}

function freqValue(impressions: number, reach: number, rawFreq?: number): number | null {
  if (rawFreq && rawFreq > 0) return rawFreq;
  if (reach > 0 && impressions > 0) return impressions / reach;
  return null;
}

function freqColorClass(freq: number | null): string {
  if (freq === null) return "text-slate-400";
  if (freq >= 3) return "text-red-600 font-semibold";
  if (freq >= 2) return "text-amber-600 font-semibold";
  return "text-slate-700";
}

export function ActiveCampaignsTable({
  campaigns,
  activeAds,
  activeVideos = [],
  currency = "INR",
  loading,
}: {
  campaigns: MetaCampaignRow[];
  activeAds: MetaAdRow[];
  activeVideos?: MetaVideoAdRow[];
  currency?: string;
  loading: boolean;
}) {
  const [expandedId, setExpandedId] = useState<string | null>(null);
  const videoByAd = React.useMemo(() => {
    const map = new Map<string, MetaVideoAdRow>();
    for (const v of activeVideos) {
      map.set(v.ad_id, v);
    }
    return map;
  }, [activeVideos]);

  return (
    <div className="overflow-hidden rounded-2xl border border-slate-200 bg-white">
      <div className="flex items-center justify-between border-b border-slate-200 px-5 py-3.5">
        <div className="flex items-center gap-2">
          <h2 className="text-sm font-bold text-slate-900">Active Campaigns</h2>
          <span className="rounded-full bg-emerald-50 px-2.5 py-0.5 text-[11px] font-semibold text-emerald-700">
            {campaigns.length} Live
          </span>
        </div>
        <span className="text-[11px] text-slate-500">
          Only currently ACTIVE campaigns shown
        </span>
      </div>

      <div className="overflow-x-auto">
        <table className="w-full text-left text-xs">
          <thead className="border-b border-slate-100 bg-slate-50/70 text-[11px] font-semibold uppercase tracking-wide text-slate-500">
            <tr>
              <th className="px-5 py-3">Name</th>
              <th className="px-4 py-3">Start Date &amp; Time</th>
              <th className="px-4 py-3">Status</th>
              <th className="px-4 py-3">Spend</th>
              <th className="px-4 py-3">Impressions</th>
              <th className="px-4 py-3">Reach</th>
              <th className="px-4 py-3">Freq</th>
              <th className="px-4 py-3">CTR</th>
              <th className="px-4 py-3">CPL</th>
              <th className="px-4 py-3">CPR</th>
              <th className="px-5 py-3">Results (Leads)</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100">
            {loading ? (
              <tr>
                <td colSpan={11} className="px-5 py-10 text-center text-slate-500">
                  Loading active campaigns...
                </td>
              </tr>
            ) : campaigns.length === 0 ? (
              <tr>
                <td colSpan={11} className="px-5 py-12 text-center text-slate-500">
                  <Megaphone className="mx-auto mb-2 h-6 w-6 text-slate-300" />
                  No active campaigns running right now.
                </td>
              </tr>
            ) : (
              campaigns.map((c) => {
                const isOpen = expandedId === c.id;
                const childAds = activeAds.filter((a) => a.campaign_id === c.id);
                return (
                  <React.Fragment key={c.id}>
                    <tr
                      onClick={() => setExpandedId(isOpen ? null : c.id)}
                      className="cursor-pointer transition hover:bg-indigo-50/40"
                    >
                      <td className="px-5 py-3">
                        <div className="flex items-center gap-2">
                          {isOpen ? (
                            <ChevronDown className="h-3.5 w-3.5 shrink-0 text-indigo-600" />
                          ) : (
                            <ChevronRight className="h-3.5 w-3.5 shrink-0 text-slate-400" />
                          )}
                          <div>
                            <p className="font-semibold text-slate-900">{c.name}</p>
                            <p className="text-[10px] text-slate-500">
                              {childAds.length} active ad{childAds.length === 1 ? "" : "s"}
                            </p>
                          </div>
                        </div>
                      </td>
                      <td className="whitespace-nowrap px-4 py-3 text-slate-600">
                        {fmtStartIst(c.start_time)}
                      </td>
                      <td className="px-4 py-3">
                        <span className="inline-flex items-center gap-1 rounded-full border border-emerald-200 bg-emerald-50 px-2 py-0.5 text-[10px] font-semibold text-emerald-700">
                          <span className="h-1.5 w-1.5 rounded-full bg-emerald-500" />
                          ACTIVE
                        </span>
                      </td>
                      <td className="whitespace-nowrap px-4 py-3 font-semibold text-slate-900">
                        {fmtMoney(c.spend, currency)}
                      </td>
                      <td className="px-4 py-3 text-slate-700">
                        {c.impressions.toLocaleString("en-IN")}
                      </td>
                      <td className="px-4 py-3 text-slate-700">
                        {c.reach.toLocaleString("en-IN")}
                      </td>
                      <td
                        className={`whitespace-nowrap px-4 py-3 ${freqColorClass(
                          freqValue(c.impressions, c.reach, c.frequency)
                        )}`}
                      >
                        {(() => {
                          const f = freqValue(c.impressions, c.reach, c.frequency);
                          return f !== null ? f.toFixed(2) : "—";
                        })()}
                      </td>
                      <td className="px-4 py-3 text-slate-700">{c.ctr}%</td>
                      <td className="whitespace-nowrap px-4 py-3 font-medium text-slate-900">
                        {fmtMoney(c.cpl, currency)}
                      </td>
                      <td className="whitespace-nowrap px-4 py-3 font-medium text-slate-900">
                        {c.cpr != null ? (
                          <span>
                            {fmtMoney(c.cpr, currency)}
                            {c.cpr_label === "1k_reach" && (
                              <span className="ml-1 text-[9px] text-slate-400">/1k</span>
                            )}
                          </span>
                        ) : (
                          "—"
                        )}
                      </td>
                      <td className="whitespace-nowrap px-5 py-3 font-bold text-emerald-700">
                        {c.leads.toLocaleString("en-IN")}
                        {c.result_type === "wa" && (
                          <span className="ml-1 rounded bg-emerald-50 px-1 py-0.5 text-[9px] font-semibold text-emerald-700">
                            WA
                          </span>
                        )}
                        {c.result_type === "form" && (
                          <span className="ml-1 rounded bg-indigo-50 px-1 py-0.5 text-[9px] font-semibold text-indigo-700">
                            Form
                          </span>
                        )}
                      </td>
                    </tr>
                    {isOpen && (
                      <tr className="bg-slate-50/60">
                        <td colSpan={11} className="px-6 py-3">
                          {childAds.length === 0 ? (
                            <p className="text-xs text-slate-500">
                              No ads inside this campaign.
                            </p>
                          ) : (
                            <div className="space-y-2">
                              {childAds.map((ad) => {
                                const isActiveAd = (ad.effective_status || "").toUpperCase() === "ACTIVE";
                                const vid = videoByAd.get(ad.id);
                                return (
                                <div
                                  key={ad.id}
                                  className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-slate-200 bg-white px-3.5 py-2.5 text-xs"
                                >
                                  <div className="flex min-w-0 items-center gap-2.5">
                                    {ad.thumbnail_url && (
                                      /* eslint-disable-next-line @next/next/no-img-element */
                                      <img
                                        src={ad.thumbnail_url}
                                        alt={ad.name}
                                        className="h-9 w-9 shrink-0 rounded-md border border-slate-200 object-cover"
                                      />
                                    )}
                                    <div className="min-w-0">
                                      <div className="flex items-center gap-1.5">
                                        <p className="truncate font-semibold text-slate-900">
                                          {ad.name}
                                        </p>
                                        <span
                                          className={`rounded-full px-1.5 py-0.5 text-[9px] font-bold ${
                                            isActiveAd
                                              ? "bg-emerald-50 text-emerald-700"
                                              : "bg-amber-50 text-amber-700"
                                          }`}
                                        >
                                          {ad.effective_status || "PAUSED"}
                                        </span>
                                      </div>
                                      <p className="text-[10px] uppercase text-slate-500">
                                        {ad.creative_format}
                                      </p>
                                    </div>
                                  </div>
                                  <div className="flex flex-wrap items-center gap-4 text-[11px]">
                                    <span>
                                      Spend:{" "}
                                      <strong className="text-slate-900">
                                        {fmtMoney(ad.spend, currency)}
                                      </strong>
                                    </span>
                                    <span>
                                      Reach:{" "}
                                      <strong className="text-slate-900">
                                        {ad.reach.toLocaleString("en-IN")}
                                      </strong>
                                    </span>
                                    <span>
                                      CTR: <strong className="text-slate-900">{ad.ctr}%</strong>
                                    </span>
                                    <span>
                                      Leads:{" "}
                                      <strong className="text-emerald-700">
                                        {ad.leads}
                                        {ad.result_type === "wa" ? " (WA)" : ad.result_type === "form" ? " (Form)" : ""}
                                      </strong>
                                    </span>
                                    <span>
                                      CPL:{" "}
                                      <strong className="text-slate-900">
                                        {fmtMoney(ad.cpl, currency)}
                                      </strong>
                                    </span>
                                    <span>
                                      CPR:{" "}
                                      <strong className="text-slate-900">
                                        {ad.cpr != null
                                          ? `${fmtMoney(ad.cpr, currency)}${ad.cpr_label === "1k_reach" ? "/1k" : ""}`
                                          : "—"}
                                      </strong>
                                    </span>
                                    {vid && (
                                      <>
                                        <span>
                                          Hook:{" "}
                                          <strong className="text-indigo-700">
                                            {vid.hook_rate_pct}%
                                          </strong>
                                        </span>
                                        <span>
                                          Hold:{" "}
                                          <strong className="text-emerald-700">
                                            {vid.hold_rate_pct}%
                                          </strong>
                                        </span>
                                      </>
                                    )}
                                    <span>
                                      Freq:{" "}
                                      <strong
                                        className={freqColorClass(
                                          freqValue(ad.impressions, ad.reach)
                                        )}
                                      >
                                        {(() => {
                                          const f = freqValue(ad.impressions, ad.reach);
                                          return f !== null ? f.toFixed(2) : "—";
                                        })()}
                                      </strong>
                                    </span>
                                  </div>
                                </div>
                                );
                              })}
                            </div>
                          )}
                        </td>
                      </tr>
                    )}
                  </React.Fragment>
                );
              })
            )}
          </tbody>
        </table>
      </div>
    </div>
  );
}
