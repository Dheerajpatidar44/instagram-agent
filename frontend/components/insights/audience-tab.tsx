"use client";

import React, { useCallback, useEffect, useState } from "react";
import { Globe, Loader2, MapPin, RefreshCw, Users, UserCheck } from "lucide-react";
import { getAudienceInsights } from "@/lib/api/dashboard";
import { useToast } from "@/components/ui/toast";
import type {
  AudienceInsightsResponse,
  AudienceTimeframe,
  AudienceType,
} from "@/types/dashboard";

const AUDIENCE_TABS: Array<{ id: AudienceType; label: string; desc: string }> = [
  { id: "follower", label: "Followers", desc: "People following @iotaacademy.in" },
  { id: "reached", label: "Reached", desc: "Who sees your posts & reels" },
  { id: "engaged", label: "Engaged", desc: "Who likes, saves & comments" },
];

const GENDER_LABEL: Record<string, string> = {
  M: "Male",
  F: "Female",
  U: "Unspecified",
};

const GENDER_COLOR: Record<string, string> = {
  M: "bg-indigo-600",
  F: "bg-pink-500",
  U: "bg-slate-400",
};

export function AudienceTab() {
  const { showToast } = useToast();
  const [audienceType, setAudienceType] = useState<AudienceType>("follower");
  const [timeframe, setTimeframe] = useState<AudienceTimeframe>("this_month");
  const [data, setData] = useState<AudienceInsightsResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [showAllCities, setShowAllCities] = useState(false);

  const load = useCallback(
    async (forceSync = false) => {
      if (forceSync) setRefreshing(true);
      else setLoading(true);
      try {
        const res = await getAudienceInsights({
          audience_type: audienceType,
          timeframe: audienceType === "follower" ? "lifetime" : timeframe,
          force_sync: forceSync,
        });
        setData(res);
        if (forceSync) showToast("Audience insights refreshed!", "success");
      } catch (err) {
        showToast(
          err instanceof Error ? err.message : "Failed to load audience data.",
          "error"
        );
      } finally {
        setLoading(false);
        setRefreshing(false);
      }
    },
    [audienceType, timeframe, showToast]
  );

  useEffect(() => {
    void load(false);
  }, [load]);

  const ageItems = data?.age ?? [];
  const genderItems = data?.gender ?? [];
  const cityItems = data?.city ?? [];
  const countryItems = data?.country ?? [];
  const maxAgeCount = Math.max(1, ...ageItems.map((x) => x.count));
  const topAgeLabel = ageItems.length
    ? ageItems.reduce((a, b) => (b.count > a.count ? b : a)).label
    : "";
  const visibleCities = showAllCities ? cityItems.slice(0, 20) : cityItems.slice(0, 10);

  return (
    <div className="space-y-4">
      {/* Controls Bar */}
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-slate-200 bg-white p-4">
        <div className="flex flex-wrap items-center gap-1.5 rounded-xl bg-slate-100 p-1">
          {AUDIENCE_TABS.map((t) => (
            <button
              key={t.id}
              type="button"
              onClick={() => {
                setAudienceType(t.id);
                setShowAllCities(false);
              }}
              className={`rounded-lg px-3.5 py-1.5 text-xs font-semibold transition ${
                audienceType === t.id
                  ? "bg-white text-indigo-600 shadow-xs"
                  : "text-slate-600 hover:text-slate-900"
              }`}
              title={t.desc}
            >
              {t.label}
            </button>
          ))}
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {audienceType !== "follower" ? (
            <select
              value={timeframe}
              onChange={(e) => setTimeframe(e.target.value as AudienceTimeframe)}
              className="rounded-xl border border-slate-300 bg-white px-3 py-1.5 text-xs font-semibold text-slate-800 outline-none focus:border-indigo-600"
            >
              <option value="this_week">This Week</option>
              <option value="last_14_days">Last 14 Days</option>
              <option value="this_month">This Month</option>
              <option value="last_90_days">Last 90 Days</option>
            </select>
          ) : (
            <span className="rounded-xl bg-slate-100 px-3 py-1.5 text-xs font-medium text-slate-600">
              Lifetime Followers
            </span>
          )}
          <button
            type="button"
            onClick={() => void load(true)}
            disabled={refreshing}
            className="inline-flex items-center gap-1.5 rounded-xl border border-slate-300 bg-white px-3 py-1.5 text-xs font-semibold text-slate-800 hover:bg-slate-50 disabled:opacity-60"
          >
            {refreshing ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin" />
            ) : (
              <RefreshCw className="h-3.5 w-3.5" />
            )}
            Refresh
          </button>
        </div>
      </div>

      {/* Target Audience Summary Strip */}
      {data && data.summary_insights.length > 0 && (
        <div className="flex flex-wrap items-center justify-between gap-2 rounded-2xl border border-indigo-100 bg-indigo-50/70 px-4 py-3">
          <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-xs font-semibold text-indigo-950">
            <span className="inline-flex items-center gap-1.5 text-indigo-700">
              <UserCheck className="h-4 w-4" />
              Target Audience:
            </span>
            {data.summary_insights.map((line, i) => (
              <span key={i} className="rounded-full bg-white px-2.5 py-0.5 text-slate-900 shadow-2xs">
                {line}
              </span>
            ))}
          </div>
          <span className="text-[11px] text-indigo-700">
            Sample: {data.total_count.toLocaleString("en-IN")}
          </span>
        </div>
      )}

      {loading ? (
        <div className="grid gap-4 lg:grid-cols-2">
          {[1, 2, 3, 4].map((n) => (
            <div
              key={n}
              className="h-56 animate-pulse rounded-2xl border border-slate-200 bg-white"
            />
          ))}
        </div>
      ) : ageItems.length === 0 && cityItems.length === 0 ? (
        <div className="rounded-2xl border border-slate-200 bg-white p-10 text-center">
          <Users className="mx-auto mb-2 h-8 w-8 text-slate-300" />
          <p className="text-sm font-semibold text-slate-800">
            No audience demographic data available for this selection.
          </p>
          <p className="mt-1 text-xs text-slate-500">
            Click Refresh to pull the latest breakdown from Instagram Graph API.
          </p>
        </div>
      ) : (
        <div className="grid gap-4 lg:grid-cols-2">
          {/* Card 1: Age Groups */}
          <div className="rounded-2xl border border-slate-200 bg-white p-5">
            <div className="mb-4 flex items-center justify-between">
              <h3 className="flex items-center gap-2 text-sm font-bold text-slate-950">
                <Users className="h-4 w-4 text-indigo-600" />
                Age Group Distribution
              </h3>
              {topAgeLabel && (
                <span className="rounded-full bg-indigo-50 px-2.5 py-0.5 text-[11px] font-semibold text-indigo-700">
                  Core: {topAgeLabel}
                </span>
              )}
            </div>
            <div className="space-y-3">
              {ageItems.map((item) => {
                const isTop = item.label === topAgeLabel;
                const widthPct = Math.max(2, (item.count / maxAgeCount) * 100);
                return (
                  <div key={item.label} className="space-y-1">
                    <div className="flex items-center justify-between text-xs">
                      <span className={`font-semibold ${isTop ? "text-indigo-700" : "text-slate-800"}`}>
                        {item.label} yrs
                      </span>
                      <span className="font-medium text-slate-700">
                        {item.count.toLocaleString("en-IN")}{" "}
                        <span className="text-slate-400">({item.pct}%)</span>
                      </span>
                    </div>
                    <div className="h-2.5 w-full overflow-hidden rounded-full bg-slate-100">
                      <div
                        className={`h-full rounded-full transition-all ${
                          isTop ? "bg-indigo-600" : "bg-indigo-300"
                        }`}
                        style={{ width: `${widthPct}%` }}
                      />
                    </div>
                  </div>
                );
              })}
            </div>
          </div>

          {/* Card 2: Gender Split */}
          <div className="rounded-2xl border border-slate-200 bg-white p-5">
            <h3 className="mb-4 text-sm font-bold text-slate-950">Gender Split</h3>
            <div className="mb-5 flex h-5 w-full overflow-hidden rounded-full bg-slate-100">
              {genderItems.map((g) => (
                <div
                  key={g.label}
                  className={GENDER_COLOR[g.label] || "bg-slate-400"}
                  style={{ width: `${Math.max(1, g.pct)}%` }}
                  title={`${GENDER_LABEL[g.label] || g.label}: ${g.pct}%`}
                />
              ))}
            </div>
            <div className="grid gap-2.5 sm:grid-cols-3">
              {genderItems.map((g) => (
                <div
                  key={g.label}
                  className="rounded-xl border border-slate-200 bg-slate-50/70 p-3"
                >
                  <div className="flex items-center gap-2">
                    <span
                      className={`h-2.5 w-2.5 rounded-full ${GENDER_COLOR[g.label] || "bg-slate-400"}`}
                    />
                    <span className="text-xs font-semibold text-slate-700">
                      {GENDER_LABEL[g.label] || g.label}
                    </span>
                  </div>
                  <p className="mt-1.5 text-lg font-bold text-slate-950">{g.pct}%</p>
                  <p className="text-[11px] text-slate-500">
                    {g.count.toLocaleString("en-IN")}
                  </p>
                </div>
              ))}
            </div>
          </div>

          {/* Card 3: Top Cities */}
          <div className="rounded-2xl border border-slate-200 bg-white p-5">
            <div className="mb-4 flex items-center justify-between">
              <h3 className="flex items-center gap-2 text-sm font-bold text-slate-950">
                <MapPin className="h-4 w-4 text-emerald-600" />
                Top Cities (Geography)
              </h3>
              <span className="text-[11px] text-slate-400">
                Top {cityItems.length} reported
              </span>
            </div>
            <div className="space-y-2.5">
              {visibleCities.map((c, idx) => (
                <div key={c.label} className="space-y-1">
                  <div className="flex items-center justify-between gap-2 text-xs">
                    <span className="truncate font-medium text-slate-800">
                      <span className="mr-1.5 text-slate-400">{idx + 1}.</span>
                      {c.label}
                    </span>
                    <span className="shrink-0 font-semibold text-slate-700">
                      {c.count.toLocaleString("en-IN")}{" "}
                      <span className="font-normal text-slate-400">({c.pct}%)</span>
                    </span>
                  </div>
                  <div className="h-1.5 w-full overflow-hidden rounded-full bg-slate-100">
                    <div
                      className="h-full rounded-full bg-emerald-500"
                      style={{
                        width: `${Math.max(
                          2,
                          (c.count / Math.max(1, cityItems[0]?.count || 1)) * 100
                        )}%`,
                      }}
                    />
                  </div>
                </div>
              ))}
            </div>
            {cityItems.length > 10 && (
              <button
                type="button"
                onClick={() => setShowAllCities((p) => !p)}
                className="mt-3 text-xs font-semibold text-indigo-600 hover:text-indigo-800"
              >
                {showAllCities ? "Show Top 10" : `Show Top ${Math.min(20, cityItems.length)} Cities`}
              </button>
            )}
          </div>

          {/* Card 4: Top Countries */}
          <div className="rounded-2xl border border-slate-200 bg-white p-5">
            <h3 className="mb-4 flex items-center gap-2 text-sm font-bold text-slate-950">
              <Globe className="h-4 w-4 text-sky-600" />
              Top Countries
            </h3>
            <div className="space-y-2.5">
              {countryItems.slice(0, 10).map((c, idx) => (
                <div key={c.label} className="space-y-1">
                  <div className="flex items-center justify-between gap-2 text-xs">
                    <span className="truncate font-medium text-slate-800">
                      <span className="mr-1.5 text-slate-400">{idx + 1}.</span>
                      {c.label}
                    </span>
                    <span className="shrink-0 font-semibold text-slate-700">
                      {c.count.toLocaleString("en-IN")}{" "}
                      <span className="font-normal text-slate-400">({c.pct}%)</span>
                    </span>
                  </div>
                  <div className="h-1.5 w-full overflow-hidden rounded-full bg-slate-100">
                    <div
                      className="h-full rounded-full bg-sky-500"
                      style={{
                        width: `${Math.max(
                          2,
                          (c.count / Math.max(1, countryItems[0]?.count || 1)) * 100
                        )}%`,
                      }}
                    />
                  </div>
                </div>
              ))}
            </div>
            <p className="mt-4 text-[11px] text-slate-400">
              Meta provides top locations above its privacy threshold (account-level snapshot).
            </p>
          </div>
        </div>
      )}
    </div>
  );
}
