"use client";

import React, { useCallback, useEffect, useState } from "react";
import { ChevronRight, Megaphone, Search } from "lucide-react";
import {
  listMetaAds,
  listMetaAdSets,
  listMetaCampaigns,
} from "@/lib/api/meta-ads";
import type {
  MetaAdRow,
  MetaAdSetRow,
  MetaCampaignRow,
} from "@/types/meta-ads";

function statusBadge(status: string) {
  const s = (status || "").toUpperCase();
  if (s === "ACTIVE") return "bg-emerald-50 text-emerald-700 border-emerald-200";
  if (s === "PAUSED") return "bg-amber-50 text-amber-700 border-amber-200";
  return "bg-slate-100 text-slate-600 border-slate-200";
}

function fmtMoney(v: number | null | undefined, currency = "INR") {
  if (v == null) return "—";
  const sym = currency === "INR" ? "₹" : `${currency} `;
  return `${sym}${v.toLocaleString("en-IN", { maximumFractionDigits: 1 })}`;
}

export function CampaignsTab({
  accountId,
  since,
  until,
  currency = "INR",
}: {
  accountId?: string;
  since: string;
  until: string;
  currency?: string;
}) {
  const [selectedCampaign, setSelectedCampaign] = useState<MetaCampaignRow | null>(null);
  const [selectedAdSet, setSelectedAdSet] = useState<MetaAdSetRow | null>(null);
  const [search, setSearch] = useState("");
  const [loading, setLoading] = useState(false);

  const [campaigns, setCampaigns] = useState<MetaCampaignRow[]>([]);
  const [adSets, setAdSets] = useState<MetaAdSetRow[]>([]);
  const [ads, setAds] = useState<MetaAdRow[]>([]);

  const loadData = useCallback(async () => {
    setLoading(true);
    try {
      if (selectedAdSet) {
        const res = await listMetaAds({
          account_id: accountId,
          adset_id: selectedAdSet.id,
          since,
          until,
          limit: 50,
        });
        setAds(res.items);
      } else if (selectedCampaign) {
        const res = await listMetaAdSets({
          account_id: accountId,
          campaign_id: selectedCampaign.id,
          since,
          until,
          limit: 50,
        });
        setAdSets(res.items);
      } else {
        const res = await listMetaCampaigns({
          account_id: accountId,
          since,
          until,
          search: search || undefined,
          limit: 50,
        });
        setCampaigns(res.items);
      }
    } catch {
      // handled gracefully by empty state
    } finally {
      setLoading(false);
    }
  }, [accountId, since, until, selectedCampaign, selectedAdSet, search]);

  useEffect(() => {
    loadData();
  }, [loadData]);

  return (
    <div className="overflow-hidden rounded-2xl border border-slate-200 bg-white">
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-200 px-5 py-3.5">
        <div className="flex flex-wrap items-center gap-1.5 text-xs font-semibold text-slate-700">
          <button
            type="button"
            onClick={() => {
              setSelectedCampaign(null);
              setSelectedAdSet(null);
            }}
            className="hover:text-indigo-600"
          >
            Campaigns
          </button>
          {selectedCampaign && (
            <>
              <ChevronRight className="h-3.5 w-3.5 text-slate-400" />
              <button
                type="button"
                onClick={() => setSelectedAdSet(null)}
                className="max-w-[200px] truncate hover:text-indigo-600"
              >
                {selectedCampaign.name}
              </button>
            </>
          )}
          {selectedAdSet && (
            <>
              <ChevronRight className="h-3.5 w-3.5 text-slate-400" />
              <span className="max-w-[200px] truncate text-indigo-700">
                {selectedAdSet.name}
              </span>
            </>
          )}
        </div>

        {!selectedCampaign && (
          <div className="relative">
            <Search className="pointer-events-none absolute left-2.5 top-2 h-3.5 w-3.5 text-slate-400" />
            <input
              type="text"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search campaigns..."
              className="rounded-lg border border-slate-200 bg-slate-50 py-1.5 pl-8 pr-3 text-xs text-slate-800 outline-none focus:border-indigo-500"
            />
          </div>
        )}
      </div>

      <div className="overflow-x-auto">
        <table className="w-full text-left text-xs">
          <thead className="border-b border-slate-100 bg-slate-50/70 text-[11px] font-semibold uppercase tracking-wide text-slate-500">
            <tr>
              <th className="px-5 py-3">Name</th>
              <th className="px-4 py-3">Status</th>
              <th className="px-4 py-3">Spend</th>
              <th className="px-4 py-3">Reach</th>
              <th className="px-4 py-3">Clicks</th>
              <th className="px-4 py-3">CTR</th>
              <th className="px-4 py-3">Leads</th>
              <th className="px-5 py-3">CPL</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100">
            {loading ? (
              <tr>
                <td colSpan={8} className="px-5 py-10 text-center text-slate-500">
                  Loading...
                </td>
              </tr>
            ) : !selectedCampaign ? (
              campaigns.length === 0 ? (
                <tr>
                  <td colSpan={8} className="px-5 py-12 text-center text-slate-500">
                    <Megaphone className="mx-auto mb-2 h-6 w-6 text-slate-300" />
                    No campaigns synced yet.
                  </td>
                </tr>
              ) : (
                campaigns.map((c) => (
                  <tr
                    key={c.id}
                    onClick={() => setSelectedCampaign(c)}
                    className="cursor-pointer transition hover:bg-indigo-50/40"
                  >
                    <td className="px-5 py-3">
                      <p className="font-semibold text-slate-900">{c.name}</p>
                      <p className="text-[10px] text-slate-500">{c.objective || "—"}</p>
                    </td>
                    <td className="px-4 py-3">
                      <span
                        className={`inline-flex rounded-full border px-2 py-0.5 text-[10px] font-semibold ${statusBadge(c.effective_status)}`}
                      >
                        {c.effective_status || "UNKNOWN"}
                      </span>
                    </td>
                    <td className="px-4 py-3 font-medium text-slate-900">
                      {fmtMoney(c.spend, currency)}
                    </td>
                    <td className="px-4 py-3 text-slate-700">{c.reach.toLocaleString()}</td>
                    <td className="px-4 py-3 text-slate-700">{c.clicks.toLocaleString()}</td>
                    <td className="px-4 py-3 text-slate-700">{c.ctr}%</td>
                    <td className="px-4 py-3 font-semibold text-emerald-700">{c.leads}</td>
                    <td className="px-5 py-3 font-medium text-slate-900">
                      {fmtMoney(c.cpl, currency)}
                    </td>
                  </tr>
                ))
              )
            ) : !selectedAdSet ? (
              adSets.length === 0 ? (
                <tr>
                  <td colSpan={8} className="px-5 py-12 text-center text-slate-500">
                    No ad sets found for this campaign.
                  </td>
                </tr>
              ) : (
                adSets.map((s) => (
                  <tr
                    key={s.id}
                    onClick={() => setSelectedAdSet(s)}
                    className="cursor-pointer transition hover:bg-indigo-50/40"
                  >
                    <td className="px-5 py-3">
                      <p className="font-semibold text-slate-900">{s.name}</p>
                      <p className="text-[10px] text-slate-500">
                        {s.optimization_goal || "—"}
                      </p>
                    </td>
                    <td className="px-4 py-3">
                      <span
                        className={`inline-flex rounded-full border px-2 py-0.5 text-[10px] font-semibold ${statusBadge(s.effective_status)}`}
                      >
                        {s.effective_status || "UNKNOWN"}
                      </span>
                    </td>
                    <td className="px-4 py-3 font-medium text-slate-900">
                      {fmtMoney(s.spend, currency)}
                    </td>
                    <td className="px-4 py-3 text-slate-700">{s.reach.toLocaleString()}</td>
                    <td className="px-4 py-3 text-slate-700">{s.clicks.toLocaleString()}</td>
                    <td className="px-4 py-3 text-slate-700">{s.ctr}%</td>
                    <td className="px-4 py-3 font-semibold text-emerald-700">{s.leads}</td>
                    <td className="px-5 py-3 font-medium text-slate-900">
                      {fmtMoney(s.cpl, currency)}
                    </td>
                  </tr>
                ))
              )
            ) : ads.length === 0 ? (
              <tr>
                <td colSpan={8} className="px-5 py-12 text-center text-slate-500">
                  No ads found for this ad set.
                </td>
              </tr>
            ) : (
              ads.map((a) => (
                <tr key={a.id} className="hover:bg-slate-50">
                  <td className="px-5 py-3">
                    <div className="flex items-center gap-2.5">
                      {a.thumbnail_url && (
                        /* eslint-disable-next-line @next/next/no-img-element */
                        <img
                          src={a.thumbnail_url}
                          alt={a.name}
                          className="h-9 w-9 rounded-md border border-slate-200 object-cover"
                        />
                      )}
                      <div className="min-w-0">
                        <p className="truncate font-semibold text-slate-900">{a.name}</p>
                        <p className="text-[10px] uppercase text-slate-500">
                          {a.creative_format}
                        </p>
                      </div>
                    </div>
                  </td>
                  <td className="px-4 py-3">
                    <span
                      className={`inline-flex rounded-full border px-2 py-0.5 text-[10px] font-semibold ${statusBadge(a.effective_status)}`}
                    >
                      {a.effective_status || "UNKNOWN"}
                    </span>
                  </td>
                  <td className="px-4 py-3 font-medium text-slate-900">
                    {fmtMoney(a.spend, currency)}
                  </td>
                  <td className="px-4 py-3 text-slate-700">{a.reach.toLocaleString()}</td>
                  <td className="px-4 py-3 text-slate-700">{a.clicks.toLocaleString()}</td>
                  <td className="px-4 py-3 text-slate-700">{a.ctr}%</td>
                  <td className="px-4 py-3 font-semibold text-emerald-700">{a.leads}</td>
                  <td className="px-5 py-3 font-medium text-slate-900">
                    {fmtMoney(a.cpl, currency)}
                  </td>
                </tr>
              ))
            )}
          </tbody>
        </table>
      </div>
    </div>
  );
}
