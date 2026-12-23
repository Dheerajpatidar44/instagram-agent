"use client";

import React, { useCallback, useEffect, useRef, useState } from "react";
import {
  BarChart3,
  Bookmark,
  ChevronLeft,
  ChevronRight,
  Clock,
  ExternalLink,
  Eye,
  Lightbulb,
  RefreshCw,
  RotateCcw,
  Share2,
  Target,
  TrendingUp,
  Users,
} from "lucide-react";
import { AppShell } from "@/components/layout/app-shell";
import { AudienceTab } from "@/components/insights/audience-tab";
import { useToast } from "@/components/ui/toast";
import { getInsights, triggerInsightsSync } from "@/lib/api/dashboard";
import type { InsightsResponse, TrendGranularity } from "@/types/dashboard";

type ViewTab = "overview" | "audience" | "topics" | "formats" | "source";
type TrendMetric = "reach" | "saves" | "shares";
type TrendMode = "total" | "avg";
type TableSort = "reach" | "saved" | "shares";

const FORMAT_LABELS: Record<string, string> = {
  reel: "Reels",
  carousel: "Carousels",
  image: "Single Images",
  video: "Videos",
};

const FORMAT_BADGE_LABELS: Record<string, string> = {
  reel: "Reel",
  carousel: "Carousel",
  image: "Single Image",
  video: "Video",
};

const FORMAT_COLORS: Record<string, string> = {
  reel: "#6366f1",
  carousel: "#0ea5e9",
  image: "#f59e0b",
  video: "#94a3b8",
};

function formatCompact(num: number): string {
  if (num >= 1_000_000) return `${(num / 1_000_000).toFixed(2)}M`;
  if (num >= 1_000) return `${(num / 1_000).toFixed(1)}K`;
  return num.toLocaleString();
}

function DeltaPill({ value }: { value?: number | null }) {
  if (value === null || value === undefined) return null;
  const positive = value >= 0;
  return (
    <span
      className={`text-xs font-semibold ${
        positive ? "text-emerald-600" : "text-rose-600"
      }`}
    >
      {positive ? `+${value}% ↑` : `${value}% ↓`}
    </span>
  );
}

export default function InsightsPage() {
  const { showToast } = useToast();
  const [data, setData] = useState<InsightsResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [fetching, setFetching] = useState(false);
  const [syncing, setSyncing] = useState(false);
  const cacheRef = useRef<Map<string, InsightsResponse>>(new Map());
  const reqIdRef = useRef(0);

  // Filters
  const [daysFilter, setDaysFilter] = useState<number>(90);
  const [mediaFormat, setMediaFormat] = useState("all");
  const [sourceOrigin, setSourceOrigin] = useState("all");
  const [topicFilter, setTopicFilter] = useState("all");
  const [tableSort, setTableSort] = useState<TableSort>("reach");
  const [postsOffset, setPostsOffset] = useState(0);
  const POSTS_PAGE_SIZE = 20;

  // Tabs & Chart toggles
  const [activeTab, setActiveTab] = useState<ViewTab>("overview");
  const [trendMetric, setTrendMetric] = useState<TrendMetric>("reach");
  const [trendGranularity, setTrendGranularity] = useState<TrendGranularity>("weekly");
  const [trendMode, setTrendMode] = useState<TrendMode>("total");
  const [hoveredTrendIdx, setHoveredTrendIdx] = useState<number | null>(null);

  const load = useCallback(async () => {
    const cacheKey = `${mediaFormat}|${sourceOrigin}|${topicFilter}|${daysFilter}|${tableSort}|${postsOffset}|${trendGranularity}`;
    const cached = cacheRef.current.get(cacheKey);
    if (cached) {
      setData(cached);
      setLoading(false);
      setFetching(true);
    } else if (!data) {
      setLoading(true);
    } else {
      setFetching(true);
    }

    const reqId = ++reqIdRef.current;
    try {
      const res = await getInsights({
        media_format: mediaFormat,
        source_origin: sourceOrigin,
        domain: topicFilter,
        days: daysFilter > 0 ? daysFilter : undefined,
        sort_by: tableSort,
        posts_limit: POSTS_PAGE_SIZE,
        posts_offset: postsOffset,
        trend_granularity: trendGranularity,
      });
      if (reqId !== reqIdRef.current) return;
      cacheRef.current.set(cacheKey, res);
      setData(res);
    } catch (err) {
      if (reqId !== reqIdRef.current) return;
      showToast(
        err instanceof Error ? err.message : "Failed to load insights.",
        "error"
      );
    } finally {
      if (reqId === reqIdRef.current) {
        setLoading(false);
        setFetching(false);
      }
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [
    mediaFormat,
    sourceOrigin,
    topicFilter,
    daysFilter,
    tableSort,
    postsOffset,
    trendGranularity,
    showToast,
  ]);

  useEffect(() => {
    load();
  }, [load]);

  async function handleBackgroundSync() {
    setSyncing(true);
    try {
      const res = await triggerInsightsSync();
      showToast(res.message, "success");
      await load();
    } catch (err) {
      showToast(
        err instanceof Error ? err.message : "Failed to start background sync.",
        "error"
      );
    } finally {
      setSyncing(false);
    }
  }

  function handleResetFilters() {
    setDaysFilter(90);
    setMediaFormat("all");
    setSourceOrigin("all");
    setTopicFilter("all");
    setTableSort("reach");
  }

  const syncState = data?.sync_state;
  const totalFeedPosts =
    syncState?.ig_media_count ||
    data?.ig_media_count ||
    syncState?.total_discovered ||
    data?.total_tracked ||
    0;
  const followersCount =
    data?.followers_count || syncState?.followers_count || 0;
  const totalReach = data?.total_reach ?? 0;
  const totalSaves = data?.total_saves ?? 0;
  const totalShares = data?.total_shares ?? 0;

  // Format Donut geometry
  const formatEntries = Object.entries(data?.format_comparison || {}).filter(
    ([, s]) => (s.reach_share_pct ?? 0) > 0 || s.count > 0
  );
  const donutSegments = (() => {
    const r = 46;
    const c = 2 * Math.PI * r;
    let offset = 0;
    return formatEntries.map(([fmt, stats]) => {
      const pct = Math.max(0, stats.reach_share_pct ?? 0);
      const len = (pct / 100) * c;
      const seg = {
        fmt,
        pct,
        color: FORMAT_COLORS[fmt] || "#94a3b8",
        dashArray: `${len} ${c - len}`,
        dashOffset: -offset,
      };
      offset += len;
      return seg;
    });
  })();

  // Top 5 Topics by Save Rate
  const topTopics = (data?.domain_rankings || []).slice(0, 5);
  const maxTopicSaveRate = Math.max(
    1,
    ...topTopics.map((t) => t.save_rate_pct ?? 0)
  );

  // Trend SVG line chart points
  const trendSeries = data?.trend_series || [];
  const getTrendVal = (pt: (typeof trendSeries)[number]) => {
    if (trendMode === "avg") {
      if (trendMetric === "reach") return pt.avg_reach ?? pt.reach;
      if (trendMetric === "saves") return pt.avg_saves ?? pt.saves;
      return pt.avg_shares ?? pt.shares;
    }
    return pt[trendMetric];
  };
  const trendValues = trendSeries.map(getTrendVal);
  const maxTrendVal = Math.max(1, ...trendValues);

  return (
    <AppShell
      title="Insights – Growth Insights"
      subtitle={`Instagram Feed Performance (${totalFeedPosts} posts)`}
      actions={
        <div className="flex flex-wrap items-center gap-2.5">
          {syncState && (
            <span className="inline-flex items-center gap-1.5 rounded-full border border-slate-200 bg-white px-3 py-1.5 text-xs font-medium text-slate-700">
              <span
                className={`h-2 w-2 rounded-full ${
                  syncState.sync_status === "syncing"
                    ? "animate-pulse bg-amber-500"
                    : syncState.sync_status === "failed" ||
                        syncState.sync_status === "rate_limited"
                      ? "bg-amber-500"
                      : "bg-emerald-500"
                }`}
              />
              {syncState.sync_status === "syncing"
                ? `Syncing (${syncState.total_synced ?? 0}/${syncState.total_discovered})`
                : syncState.last_sync_completed_at
                  ? `Last Sync: ${new Date(syncState.last_sync_completed_at).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}`
                  : "Ready to Sync"}
            </span>
          )}
          <button
            type="button"
            onClick={handleBackgroundSync}
            disabled={syncing || loading}
            className="inline-flex items-center gap-1.5 rounded-xl bg-indigo-600 px-4 py-2 text-xs font-semibold text-white transition hover:bg-indigo-700 disabled:opacity-60"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${syncing ? "animate-spin" : ""}`} />
            {syncing ? "Syncing..." : "Sync Insights"}
          </button>
        </div>
      }
    >
      {/* Clean Filter Bar */}
      <div className="mb-5 flex flex-wrap items-center gap-2.5 rounded-2xl border border-slate-200 bg-white p-3">
        <select
          value={daysFilter}
          onChange={(e) => {
            setDaysFilter(Number(e.target.value));
            setPostsOffset(0);
          }}
          className="rounded-xl border border-slate-200 bg-slate-50 px-3 py-2 text-xs font-medium text-slate-800 outline-none focus:border-indigo-500"
        >
          <option value={7}>Last 7 Days</option>
          <option value={14}>Last 14 Days</option>
          <option value={30}>Last 30 Days</option>
          <option value={90}>Last 90 Days</option>
          <option value={180}>Last 180 Days</option>
          <option value={0}>All Time</option>
        </select>

        <select
          value={mediaFormat}
          onChange={(e) => {
            setMediaFormat(e.target.value);
            setPostsOffset(0);
          }}
          className="rounded-xl border border-slate-200 bg-slate-50 px-3 py-2 text-xs font-medium text-slate-800 outline-none focus:border-indigo-500"
        >
          <option value="all">All Formats</option>
          <option value="reel">Reels</option>
          <option value="carousel">Carousels</option>
          <option value="image">Single Images</option>
        </select>

        <select
          value={sourceOrigin}
          onChange={(e) => {
            setSourceOrigin(e.target.value);
            setPostsOffset(0);
          }}
          className="rounded-xl border border-slate-200 bg-slate-50 px-3 py-2 text-xs font-medium text-slate-800 outline-none focus:border-indigo-500"
        >
          <option value="all">All (Manual + AI)</option>
          <option value="ai_agent">AI Agent</option>
          <option value="manual">Manual</option>
        </select>

        <select
          value={topicFilter}
          onChange={(e) => {
            setTopicFilter(e.target.value);
            setPostsOffset(0);
          }}
          className="rounded-xl border border-slate-200 bg-slate-50 px-3 py-2 text-xs font-medium text-slate-800 outline-none focus:border-indigo-500"
        >
          <option value="all">All Topics</option>
          {(data?.available_topics || []).map((t) => (
            <option key={t} value={t}>
              {t}
            </option>
          ))}
        </select>

        <button
          type="button"
          onClick={handleResetFilters}
          className="ml-auto inline-flex items-center gap-1 rounded-xl border border-slate-200 bg-white px-3 py-2 text-xs font-medium text-slate-600 hover:bg-slate-50"
        >
          <RotateCcw className="h-3.5 w-3.5" />
          Reset
        </button>
      </div>

      {data?.sync_warning && (
        <div className="mb-4 rounded-xl border border-amber-200 bg-amber-50 px-4 py-2.5 text-xs text-amber-800">
          {data.sync_warning}
        </div>
      )}

      {loading ? (
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          {[1, 2, 3, 4].map((n) => (
            <div
              key={n}
              className="h-24 animate-pulse rounded-2xl border border-slate-200 bg-white"
            />
          ))}
        </div>
      ) : !data || data.total_tracked === 0 ? (
        <div className="rounded-2xl border border-dashed border-slate-300 bg-white p-12 text-center">
          <BarChart3 className="mx-auto mb-2 h-7 w-7 text-slate-400" />
          <p className="text-sm font-semibold text-slate-800">
            No performance data yet
          </p>
          <p className="mt-1 text-xs text-slate-500">
            Click &quot;Sync Insights&quot; above to pull your Instagram feed metrics.
          </p>
        </div>
      ) : (
        <div
          className={`space-y-5 transition-opacity duration-200 ${
            fetching ? "pointer-events-none opacity-65" : "opacity-100"
          }`}
        >
          {/* 4 Clean KPI Cards */}
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <div className="flex items-center gap-3.5 rounded-2xl bg-gradient-to-br from-indigo-600 to-violet-600 p-5 text-white shadow-xs">
              <div className="flex h-11 w-11 shrink-0 items-center justify-center rounded-xl bg-white/15">
                <Users className="h-5 w-5" />
              </div>
              <div>
                <p className="text-2xl font-bold leading-tight">
                  {followersCount > 0 ? followersCount.toLocaleString("en-IN") : "—"}
                </p>
                <p className="text-xs font-medium text-indigo-100">Total Followers</p>
              </div>
            </div>

            <div className="flex items-center justify-between rounded-2xl border border-slate-200 bg-white p-5">
              <div className="flex items-center gap-3.5">
                <div className="flex h-11 w-11 shrink-0 items-center justify-center rounded-xl bg-indigo-50 text-indigo-600">
                  <Eye className="h-5 w-5" />
                </div>
                <div>
                  <p className="text-2xl font-bold text-slate-950 leading-tight">
                    {formatCompact(totalReach)}
                  </p>
                  <p className="text-xs font-medium text-slate-500">Reach</p>
                </div>
              </div>
              <DeltaPill value={data.period_deltas?.reach_delta_pct} />
            </div>

            <div className="flex items-center justify-between rounded-2xl border border-slate-200 bg-white p-5">
              <div className="flex items-center gap-3.5">
                <div className="flex h-11 w-11 shrink-0 items-center justify-center rounded-xl bg-violet-50 text-violet-600">
                  <Bookmark className="h-5 w-5" />
                </div>
                <div>
                  <p className="text-2xl font-bold text-slate-950 leading-tight">
                    {formatCompact(totalSaves)}
                  </p>
                  <p className="text-xs font-medium text-slate-500">Saves</p>
                </div>
              </div>
              <DeltaPill value={data.period_deltas?.saves_delta_pct} />
            </div>

            <div className="flex items-center justify-between rounded-2xl border border-slate-200 bg-white p-5">
              <div className="flex items-center gap-3.5">
                <div className="flex h-11 w-11 shrink-0 items-center justify-center rounded-xl bg-sky-50 text-sky-600">
                  <Share2 className="h-5 w-5" />
                </div>
                <div>
                  <p className="text-2xl font-bold text-slate-950 leading-tight">
                    {formatCompact(totalShares)}
                  </p>
                  <p className="text-xs font-medium text-slate-500">Shares</p>
                </div>
              </div>
              <DeltaPill value={data.period_deltas?.shares_delta_pct} />
            </div>
          </div>

          {/* Key Insights Card (100% Real Data-Backed, Zero Hardcoding) */}
          {data.key_insights && data.key_insights.length > 0 && (
            <div className="rounded-2xl border border-indigo-100 bg-indigo-50/40 p-5">
              <div className="mb-3.5 flex items-center gap-2">
                <Lightbulb className="h-4 w-4 text-indigo-600" />
                <h2 className="text-sm font-bold text-slate-900">
                  Key Insights{" "}
                  <span className="font-normal text-slate-500">
                    ({daysFilter > 0 ? `Last ${daysFilter} Days` : "All Time"})
                  </span>
                </h2>
              </div>
              <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
                {data.key_insights.map((ins, idx) => {
                  const IconComp =
                    ins.icon === "reach"
                      ? TrendingUp
                      : ins.icon === "saves"
                        ? Bookmark
                        : ins.icon === "topic"
                          ? Target
                          : ins.icon === "source"
                            ? Users
                            : Clock;
                  const iconColor =
                    ins.icon === "reach" ? "text-emerald-600" : "text-indigo-600";
                  return (
                    <div
                      key={idx}
                      className="flex items-start gap-2.5 rounded-xl border border-slate-200/80 bg-white p-3.5 shadow-2xs"
                    >
                      <IconComp className={`mt-0.5 h-4 w-4 shrink-0 ${iconColor}`} />
                      <p className="text-xs leading-relaxed text-slate-700">
                        <strong className="font-semibold text-slate-900">
                          {ins.headline}
                        </strong>{" "}
                        {ins.detail}
                      </p>
                    </div>
                  );
                })}
              </div>
            </div>
          )}

          {/* 5 View Tabs */}
          <div className="flex flex-wrap items-center gap-2">
            {(
              [
                { id: "overview", label: "Overview" },
                { id: "audience", label: "Audience & Geography" },
                { id: "topics", label: "Topics" },
                { id: "formats", label: "Formats" },
                { id: "source", label: "Manual vs AI" },
              ] as const
            ).map((tab) => (
              <button
                key={tab.id}
                type="button"
                onClick={() => setActiveTab(tab.id)}
                className={`rounded-xl px-4 py-2 text-xs font-semibold transition ${
                  activeTab === tab.id
                    ? "bg-indigo-600 text-white shadow-xs"
                    : "border border-slate-200 bg-white text-slate-700 hover:bg-slate-50"
                }`}
              >
                {tab.label}
              </button>
            ))}
          </div>

          {/* TAB 2: Audience Demographics & Geography */}
          {activeTab === "audience" && <AudienceTab />}

          {/* TAB 1: Overview (Donut + Top Topics + Performance Trend) */}
          {activeTab === "overview" && (
            <div className="grid gap-4 lg:grid-cols-3">
              {/* Format Performance Donut */}
              <div className="rounded-2xl border border-slate-200 bg-white p-5">
                <h2 className="mb-4 text-sm font-bold text-slate-900">
                  Format Performance
                </h2>
                <div className="flex items-center gap-5">
                  <div className="relative h-32 w-32 shrink-0">
                    <svg viewBox="0 0 120 120" className="h-full w-full -rotate-90">
                      <circle
                        cx="60"
                        cy="60"
                        r="46"
                        fill="none"
                        stroke="#f1f5f9"
                        strokeWidth="16"
                      />
                      {donutSegments.map((seg) => (
                        <circle
                          key={seg.fmt}
                          cx="60"
                          cy="60"
                          r="46"
                          fill="none"
                          stroke={seg.color}
                          strokeWidth="16"
                          strokeDasharray={seg.dashArray}
                          strokeDashoffset={seg.dashOffset}
                        />
                      ))}
                    </svg>
                    <div className="absolute inset-0 flex flex-col items-center justify-center text-center">
                      <span className="text-sm font-bold text-slate-950">
                        {formatCompact(totalReach)}
                      </span>
                      <span className="text-[10px] text-slate-500">
                        Total Reach
                      </span>
                    </div>
                  </div>
                  <div className="flex-1 space-y-2.5 text-xs">
                    {formatEntries.map(([fmt, stats]) => (
                      <div
                        key={fmt}
                        className="flex items-center justify-between gap-2"
                      >
                        <div className="flex items-center gap-2">
                          <span
                            className="h-2.5 w-2.5 rounded-full"
                            style={{
                              backgroundColor: FORMAT_COLORS[fmt] || "#94a3b8",
                            }}
                          />
                          <span className="font-medium text-slate-800">
                            {FORMAT_LABELS[fmt] || fmt}
                          </span>
                        </div>
                        <span className="font-semibold text-slate-900">
                          {Math.round(stats.reach_share_pct ?? 0)}%
                        </span>
                      </div>
                    ))}
                  </div>
                </div>
              </div>

              {/* Top Topics (by Save Rate) */}
              <div className="rounded-2xl border border-slate-200 bg-white p-5">
                <h2 className="mb-4 text-sm font-bold text-slate-900">
                  Top Topics{" "}
                  <span className="font-normal text-slate-500">
                    (by Save Rate)
                  </span>
                </h2>
                {topTopics.length === 0 ? (
                  <p className="text-xs text-slate-500">
                    Sync posts to classify topics automatically.
                  </p>
                ) : (
                  <div className="space-y-3">
                    {topTopics.map((t) => {
                      const rate = t.save_rate_pct ?? 0;
                      const widthPct = Math.max(
                        10,
                        Math.round((rate / maxTopicSaveRate) * 100)
                      );
                      return (
                        <div key={t.domain} className="flex items-center gap-3">
                          <span className="w-32 truncate text-xs font-medium text-slate-800">
                            {t.domain}
                          </span>
                          <div className="h-2.5 flex-1 overflow-hidden rounded-full bg-slate-100">
                            <div
                              className="h-full rounded-full bg-gradient-to-r from-indigo-600 to-violet-500"
                              style={{ width: `${widthPct}%` }}
                            />
                          </div>
                          <span className="w-11 text-right text-xs font-bold text-slate-900">
                            {rate}%
                          </span>
                        </div>
                      );
                    })}
                  </div>
                )}
              </div>

              {/* Performance Trend */}
              <div className="rounded-2xl border border-slate-200 bg-white p-5">
                <div className="mb-3 space-y-2">
                  <div className="flex items-center justify-between gap-2">
                    <h2 className="text-sm font-bold text-slate-900">
                      Performance Trend
                    </h2>
                    <div className="flex items-center gap-1 rounded-lg bg-slate-100 p-0.5 text-[11px]">
                      {(["reach", "saves", "shares"] as const).map((m) => (
                        <button
                          key={m}
                          type="button"
                          onClick={() => setTrendMetric(m)}
                          className={`rounded-md px-2 py-0.5 font-semibold capitalize transition ${
                            trendMetric === m
                              ? "bg-indigo-600 text-white"
                              : "text-slate-600 hover:text-slate-900"
                          }`}
                        >
                          {m}
                        </button>
                      ))}
                    </div>
                  </div>
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex items-center gap-1 rounded-lg bg-slate-100 p-0.5 text-[10px]">
                      {(["daily", "weekly", "monthly"] as const).map((g) => (
                        <button
                          key={g}
                          type="button"
                          onClick={() => setTrendGranularity(g)}
                          className={`rounded-md px-2 py-0.5 font-semibold capitalize transition ${
                            trendGranularity === g
                              ? "bg-white text-indigo-700 shadow-2xs"
                              : "text-slate-600 hover:text-slate-900"
                          }`}
                        >
                          {g}
                        </button>
                      ))}
                    </div>
                    <div className="flex items-center gap-1 rounded-lg bg-slate-100 p-0.5 text-[10px]">
                      {(
                        [
                          { id: "total", label: "Total" },
                          { id: "avg", label: "Avg / Post" },
                        ] as const
                      ).map((m) => (
                        <button
                          key={m.id}
                          type="button"
                          onClick={() => setTrendMode(m.id)}
                          className={`rounded-md px-2 py-0.5 font-semibold transition ${
                            trendMode === m.id
                              ? "bg-white text-slate-900 shadow-2xs"
                              : "text-slate-600 hover:text-slate-900"
                          }`}
                        >
                          {m.label}
                        </button>
                      ))}
                    </div>
                  </div>
                </div>
                {trendSeries.length < 2 ? (
                  <p className="py-10 text-center text-xs text-slate-500">
                    Trend chart appears once multiple date buckets are synced.
                  </p>
                ) : (
                  (() => {
                    const peakVal = Math.max(...trendValues);
                    const avgVal = Math.round(
                      trendValues.reduce((a, b) => a + b, 0) /
                        Math.max(1, trendValues.length)
                    );
                    const latestVal = trendValues[trendValues.length - 1] ?? 0;

                    const padLeft = 38;
                    const padRight = 10;
                    const padTop = 10;
                    const padBottom = 14;
                    const chartW = 300 - padLeft - padRight;
                    const chartH = 120 - padTop - padBottom;

                    const pts = trendSeries.map((pt, i) => {
                      const x =
                        padLeft +
                        (i / Math.max(1, trendSeries.length - 1)) * chartW;
                      const y =
                        padTop + chartH - (getTrendVal(pt) / maxTrendVal) * chartH;
                      return { x, y, pt };
                    });

                    // Smooth cubic curve path
                    let lineD = `M${pts[0].x},${pts[0].y}`;
                    for (let i = 1; i < pts.length; i++) {
                      const prev = pts[i - 1];
                      const curr = pts[i];
                      const cx = (prev.x + curr.x) / 2;
                      lineD += ` C${cx},${prev.y} ${cx},${curr.y} ${curr.x},${curr.y}`;
                    }
                    const baseY = padTop + chartH;
                    const areaD = `${lineD} L${pts[pts.length - 1].x},${baseY} L${pts[0].x},${baseY} Z`;

                    const activeIdx =
                      hoveredTrendIdx !== null && hoveredTrendIdx < pts.length
                        ? hoveredTrendIdx
                        : null;
                    const activePt = activeIdx !== null ? pts[activeIdx] : null;

                    return (
                      <div className="space-y-2">
                        {/* Quick Peak / Avg / Latest Strip */}
                        <div className="flex flex-wrap items-center gap-3 rounded-xl bg-slate-50 px-3 py-1.5 text-[11px]">
                          <span className="text-slate-500">
                            Peak:{" "}
                            <strong className="text-slate-900">
                              {formatCompact(peakVal)}
                            </strong>
                          </span>
                          <span className="text-slate-300">•</span>
                          <span className="text-slate-500">
                            Avg:{" "}
                            <strong className="text-slate-900">
                              {formatCompact(avgVal)}
                            </strong>
                          </span>
                          <span className="text-slate-300">•</span>
                          <span className="text-slate-500">
                            Latest:{" "}
                            <strong className="text-indigo-700">
                              {formatCompact(latestVal)}
                            </strong>
                          </span>
                        </div>

                        <div className="relative">
                          {activePt && (
                            <div className="pointer-events-none absolute top-0 right-1 z-10 rounded-lg border border-slate-200 bg-slate-900 px-2.5 py-1.5 text-[10px] text-white shadow-md">
                              <p className="font-semibold text-indigo-300">
                                {activePt.pt.label}
                              </p>
                              <p>
                                Reach: {formatCompact(activePt.pt.reach)} · Saves:{" "}
                                {formatCompact(activePt.pt.saves)} · Shares:{" "}
                                {formatCompact(activePt.pt.shares)}
                              </p>
                            </div>
                          )}

                          <svg
                            viewBox="0 0 300 120"
                            className="h-32 w-full select-none"
                            onMouseLeave={() => setHoveredTrendIdx(null)}
                          >
                            <defs>
                              <linearGradient id="trendGrad" x1="0" y1="0" x2="0" y2="1">
                                <stop offset="0%" stopColor="#6366f1" stopOpacity="0.28" />
                                <stop offset="100%" stopColor="#6366f1" stopOpacity="0.02" />
                              </linearGradient>
                            </defs>

                            {/* Y-Axis Gridlines + Labels */}
                            {[1, 0.5, 0].map((ratio) => {
                              const gy = padTop + chartH * (1 - ratio);
                              const gVal = Math.round(maxTrendVal * ratio);
                              return (
                                <g key={ratio}>
                                  <line
                                    x1={padLeft}
                                    y1={gy}
                                    x2={padLeft + chartW}
                                    y2={gy}
                                    stroke="#e2e8f0"
                                    strokeDasharray={ratio === 0 ? undefined : "3 3"}
                                    strokeWidth="1"
                                  />
                                  <text
                                    x={padLeft - 5}
                                    y={gy + 3}
                                    textAnchor="end"
                                    fontSize="8.5"
                                    fill="#64748b"
                                  >
                                    {formatCompact(gVal)}
                                  </text>
                                </g>
                              );
                            })}

                            <path d={areaD} fill="url(#trendGrad)" />
                            <path
                              d={lineD}
                              fill="none"
                              stroke="#6366f1"
                              strokeWidth="2.4"
                              strokeLinecap="round"
                            />

                            {activePt && (
                              <line
                                x1={activePt.x}
                                y1={padTop}
                                x2={activePt.x}
                                y2={baseY}
                                stroke="#6366f1"
                                strokeDasharray="3 3"
                                strokeWidth="1"
                              />
                            )}

                            {pts.map((p, idx) => {
                              const isActive = activeIdx === idx;
                              return (
                                <g
                                  key={idx}
                                  className="cursor-pointer"
                                  onMouseEnter={() => setHoveredTrendIdx(idx)}
                                >
                                  <circle
                                    cx={p.x}
                                    cy={p.y}
                                    r={isActive ? 4.5 : 2.8}
                                    fill={isActive ? "#6366f1" : "#ffffff"}
                                    stroke="#6366f1"
                                    strokeWidth="2"
                                  />
                                  <circle
                                    cx={p.x}
                                    cy={p.y}
                                    r="11"
                                    fill="transparent"
                                  />
                                </g>
                              );
                            })}
                          </svg>
                        </div>

                        <div className="flex justify-between pl-9 text-[10px] text-slate-500">
                          <span>{trendSeries[0]?.label}</span>
                          <span>
                            {trendSeries[Math.floor(trendSeries.length / 2)]?.label}
                          </span>
                          <span>{trendSeries[trendSeries.length - 1]?.label}</span>
                        </div>
                      </div>
                    );
                  })()
                )}
              </div>
            </div>
          )}

          {/* TAB 2: Topics Breakdown */}
          {activeTab === "topics" && (
            <div className="rounded-2xl border border-slate-200 bg-white p-5">
              <h2 className="mb-4 text-sm font-bold text-slate-900">
                All AI-Detected Topics
              </h2>
              <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
                {(data.domain_rankings || []).map((t) => (
                  <div
                    key={t.domain}
                    className="rounded-xl border border-slate-200 bg-slate-50/60 p-4"
                  >
                    <div className="flex items-center justify-between">
                      <span className="text-xs font-bold text-slate-900">
                        {t.domain}
                      </span>
                      <span className="text-[11px] font-medium text-slate-500">
                        {t.post_count} posts
                      </span>
                    </div>
                    <div className="mt-2.5 grid grid-cols-3 gap-2 text-xs">
                      <div>
                        <span className="block text-[10px] text-slate-400">
                          Reach
                        </span>
                        <strong className="text-slate-900">
                          {formatCompact(t.total_reach ?? 0)}
                        </strong>
                      </div>
                      <div>
                        <span className="block text-[10px] text-slate-400">
                          Saves
                        </span>
                        <strong className="text-emerald-700">
                          {formatCompact(t.total_saves ?? 0)}
                        </strong>
                      </div>
                      <div>
                        <span className="block text-[10px] text-slate-400">
                          Save Rate
                        </span>
                        <strong className="text-indigo-700">
                          {t.save_rate_pct ?? 0}%
                        </strong>
                      </div>
                    </div>
                  </div>
                ))}
              </div>
            </div>
          )}

          {/* TAB 3: Formats Breakdown */}
          {activeTab === "formats" && (
            <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
              {Object.entries(data.format_comparison || {}).map(([fmt, stats]) => (
                <div
                  key={fmt}
                  className="rounded-2xl border border-slate-200 bg-white p-5"
                >
                  <div className="flex items-center justify-between">
                    <span className="text-sm font-bold text-slate-950">
                      {FORMAT_LABELS[fmt] || fmt}
                    </span>
                    <span className="rounded-full bg-slate-100 px-2.5 py-0.5 text-[11px] font-semibold text-slate-700">
                      {stats.count} posts
                    </span>
                  </div>
                  <div className="mt-3 space-y-1.5 text-xs text-slate-700">
                    <div className="flex justify-between">
                      <span>Total Reach</span>
                      <strong className="text-slate-950">
                        {formatCompact(stats.total_reach ?? 0)}
                      </strong>
                    </div>
                    <div className="flex justify-between">
                      <span>Avg Reach / Post</span>
                      <span>{formatCompact(Math.round(stats.avg_reach))}</span>
                    </div>
                    <div className="flex justify-between">
                      <span>Save Rate</span>
                      <strong className="text-emerald-700">
                        {stats.avg_save_rate_pct}%
                      </strong>
                    </div>
                    <div className="flex justify-between">
                      <span>Share Rate</span>
                      <strong className="text-indigo-700">
                        {stats.avg_share_rate_pct}%
                      </strong>
                    </div>
                  </div>
                </div>
              ))}
            </div>
          )}

          {/* TAB 4: Manual vs AI */}
          {activeTab === "source" && (
            <div className="grid gap-4 sm:grid-cols-2">
              {Object.entries(data.source_comparison || {}).map(([src, stats]) => (
                <div
                  key={src}
                  className="rounded-2xl border border-slate-200 bg-white p-5"
                >
                  <div className="flex items-center justify-between">
                    <span className="text-sm font-bold text-slate-950">
                      {src === "ai_agent" ? "AI Agent" : "Manual Posts"}
                    </span>
                    <span className="rounded-full bg-indigo-50 px-2.5 py-0.5 text-[11px] font-semibold text-indigo-700">
                      {stats.count} posts
                    </span>
                  </div>
                  <div className="mt-3 grid grid-cols-3 gap-3 text-xs">
                    <div>
                      <span className="block text-slate-400">Avg Reach</span>
                      <strong className="text-sm text-slate-950">
                        {formatCompact(Math.round(stats.avg_reach))}
                      </strong>
                    </div>
                    <div>
                      <span className="block text-slate-400">Save Rate</span>
                      <strong className="text-sm text-emerald-700">
                        {stats.avg_save_rate_pct}%
                      </strong>
                    </div>
                    <div>
                      <span className="block text-slate-400">Share Rate</span>
                      <strong className="text-sm text-indigo-700">
                        {stats.avg_share_rate_pct}%
                      </strong>
                    </div>
                  </div>
                </div>
              ))}
            </div>
          )}

          {/* Bottom Table: Top Performing Posts (Clean Topic Text, NO Dropdown) */}
          {data.top_posts.length > 0 && (
            <div className="overflow-hidden rounded-2xl border border-slate-200 bg-white">
              <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-200 px-5 py-3.5">
                <h2 className="text-sm font-bold text-slate-900">
                  Top Performing Posts{" "}
                  <span className="font-normal text-slate-500">
                    ({daysFilter > 0 ? `Last ${daysFilter} Days` : "All Time"})
                  </span>
                </h2>
                <div className="flex items-center gap-1 rounded-xl bg-slate-100 p-1 text-xs">
                  {(
                    [
                      { id: "reach", label: "Reach" },
                      { id: "saved", label: "Saves" },
                      { id: "shares", label: "Shares" },
                    ] as const
                  ).map((opt) => (
                    <button
                      key={opt.id}
                      type="button"
                      onClick={() => setTableSort(opt.id)}
                      className={`rounded-lg px-3 py-1 font-semibold transition ${
                        tableSort === opt.id
                          ? "bg-indigo-600 text-white"
                          : "text-slate-600 hover:text-slate-900"
                      }`}
                    >
                      {opt.label}
                    </button>
                  ))}
                </div>
              </div>

              <div className="overflow-x-auto">
                <table className="w-full text-left text-sm">
                  <thead className="bg-slate-50 text-xs text-slate-500">
                    <tr>
                      <th className="px-5 py-3 font-medium">Post</th>
                      <th className="px-4 py-3 font-medium">Format</th>
                      <th className="px-4 py-3 font-medium">Source</th>
                      <th className="px-4 py-3 font-medium">Topic</th>
                      <th className="px-4 py-3 font-medium text-right">Reach</th>
                      <th className="px-4 py-3 font-medium text-right">Saves</th>
                      <th className="px-4 py-3 font-medium text-right">Shares</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {data.top_posts.map((post) => (
                      <tr key={post.media_id} className="hover:bg-slate-50">
                        <td className="px-5 py-3">
                          <div className="flex items-center gap-3">
                            {post.thumbnail_url ? (
                              /* eslint-disable-next-line @next/next/no-img-element */
                              <img
                                src={post.thumbnail_url}
                                alt=""
                                className="h-9 w-9 shrink-0 rounded-lg border border-slate-200 object-cover"
                              />
                            ) : (
                              <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-slate-100 text-[10px] font-bold text-slate-500">
                                IG
                              </div>
                            )}
                            <span className="max-w-xs truncate font-medium text-slate-900">
                              {post.title || post.media_id}
                            </span>
                            {post.permalink && (
                              <a
                                href={post.permalink}
                                target="_blank"
                                rel="noreferrer"
                                className="text-slate-400 hover:text-indigo-600"
                              >
                                <ExternalLink className="h-3.5 w-3.5" />
                              </a>
                            )}
                          </div>
                        </td>
                        <td className="px-4 py-3 text-xs">
                          <span className="rounded-full bg-indigo-50 px-2.5 py-0.5 font-semibold text-indigo-700">
                            {FORMAT_BADGE_LABELS[post.normalized_format || ""] ||
                              post.normalized_format ||
                              "Post"}
                          </span>
                        </td>
                        <td className="px-4 py-3 text-xs">
                          <span
                            className={`rounded-full px-2.5 py-0.5 font-semibold ${
                              post.source_origin === "ai_agent"
                                ? "bg-emerald-50 text-emerald-700"
                                : "bg-sky-50 text-sky-700"
                            }`}
                          >
                            {post.source_origin === "ai_agent"
                              ? "AI Agent"
                              : "Manual"}
                          </span>
                        </td>
                        <td className="px-4 py-3 text-xs font-medium text-slate-700">
                          {post.domain || "General"}
                        </td>
                        <td className="px-4 py-3 text-right font-semibold text-slate-900">
                          {post.reach.toLocaleString()}
                        </td>
                        <td className="px-4 py-3 text-right font-semibold text-emerald-600">
                          {post.saved.toLocaleString()}
                        </td>
                        <td className="px-4 py-3 text-right font-semibold text-indigo-600">
                          {post.shares.toLocaleString()}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              {(() => {
                const totalPosts = data.top_posts_total ?? data.top_posts.length;
                const currentPage = Math.floor(postsOffset / POSTS_PAGE_SIZE) + 1;
                const totalPages = Math.max(1, Math.ceil(totalPosts / POSTS_PAGE_SIZE));
                const startIdx = totalPosts === 0 ? 0 : postsOffset + 1;
                const endIdx = Math.min(totalPosts, postsOffset + data.top_posts.length);
                return (
                  <div className="flex flex-wrap items-center justify-between gap-3 border-t border-slate-100 bg-slate-50/70 px-5 py-3 text-xs text-slate-600">
                    <span>
                      Showing <strong>{startIdx}–{endIdx}</strong> of{" "}
                      <strong>{totalPosts}</strong> posts · Page {currentPage} of{" "}
                      {totalPages}
                    </span>
                    <div className="flex items-center gap-2">
                      <button
                        type="button"
                        disabled={postsOffset === 0 || loading}
                        onClick={() =>
                          setPostsOffset((prev) => Math.max(0, prev - POSTS_PAGE_SIZE))
                        }
                        className="inline-flex items-center gap-1 rounded-lg border border-slate-200 bg-white px-3 py-1.5 font-semibold text-slate-700 transition hover:bg-slate-100 disabled:cursor-not-allowed disabled:opacity-50"
                      >
                        <ChevronLeft className="h-3.5 w-3.5" />
                        Prev
                      </button>
                      <button
                        type="button"
                        disabled={postsOffset + POSTS_PAGE_SIZE >= totalPosts || loading}
                        onClick={() =>
                          setPostsOffset((prev) => prev + POSTS_PAGE_SIZE)
                        }
                        className="inline-flex items-center gap-1 rounded-lg border border-slate-200 bg-white px-3 py-1.5 font-semibold text-slate-700 transition hover:bg-slate-100 disabled:cursor-not-allowed disabled:opacity-50"
                      >
                        Next
                        <ChevronRight className="h-3.5 w-3.5" />
                      </button>
                    </div>
                  </div>
                );
              })()}
            </div>
          )}
        </div>
      )}
    </AppShell>
  );
}
