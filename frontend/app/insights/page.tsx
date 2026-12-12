"use client";

import React, { useEffect, useState } from "react";
import { BarChart3, ExternalLink, RefreshCw, Trophy } from "lucide-react";
import { AppShell } from "@/components/layout/app-shell";
import { useToast } from "@/components/ui/toast";
import { getInsights } from "@/lib/api/dashboard";
import type { InsightsResponse } from "@/types/dashboard";

export default function InsightsPage() {
  const { showToast } = useToast();
  const [data, setData] = useState<InsightsResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [syncing, setSyncing] = useState(false);

  async function load(forceSync = false) {
    if (forceSync) setSyncing(true);
    else setLoading(true);
    try {
      const res = await getInsights(forceSync);
      setData(res);
      if (forceSync) showToast("Instagram insights synced.", "success");
    } catch (err) {
      showToast(
        err instanceof Error ? err.message : "Failed to load insights.",
        "error"
      );
    } finally {
      setLoading(false);
      setSyncing(false);
    }
  }

  useEffect(() => {
    load(false);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const topDomain = data?.domain_rankings?.[0] ?? null;
  const maxDomainScore = Math.max(
    1,
    ...(data?.domain_rankings?.map((d) => d.avg_score) || [1])
  );

  return (
    <AppShell
      title="Insights"
      subtitle="Instagram Carousel performance & winning topic tracks"
      actions={
        <button
          type="button"
          onClick={() => load(true)}
          disabled={syncing || loading}
          className="inline-flex items-center gap-1.5 rounded-xl bg-indigo-600 px-4 py-2 text-sm font-medium text-white transition hover:bg-indigo-700 disabled:opacity-60"
        >
          <RefreshCw className={`h-4 w-4 ${syncing ? "animate-spin" : ""}`} />
          {syncing ? "Syncing..." : "Sync Insights"}
        </button>
      }
    >
      {data?.sync_warning && (
        <div className="mb-5 rounded-xl border border-amber-200 bg-amber-50 px-4 py-3 text-xs text-amber-800">
          {data.sync_warning}
        </div>
      )}

      {loading ? (
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          {[1, 2, 3, 4].map((n) => (
            <div
              key={n}
              className="h-28 animate-pulse rounded-2xl border border-slate-200 bg-white"
            />
          ))}
        </div>
      ) : !data || data.total_tracked === 0 ? (
        <div className="rounded-2xl border border-dashed border-slate-300 bg-white p-12 text-center">
          <BarChart3 className="mx-auto mb-2 h-7 w-7 text-slate-400" />
          <p className="text-sm font-medium text-slate-700">
            No performance data yet
          </p>
          <p className="mt-1 text-xs text-slate-500">
            Publish a Carousel to Instagram and click &quot;Sync Insights&quot; to see rankings here.
          </p>
        </div>
      ) : (
        <div className="space-y-6">
          {/* KPI + Winning Domain Cards */}
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <div className="rounded-2xl border border-indigo-200 bg-gradient-to-br from-indigo-600 to-slate-900 p-5 text-white">
              <div className="flex items-center justify-between">
                <p className="text-xs font-medium text-indigo-100">
                  Top Winning Track
                </p>
                <Trophy className="h-4 w-4 text-amber-300" />
              </div>
              <p className="mt-2 truncate text-base font-semibold">
                {topDomain?.domain || "—"}
              </p>
              <p className="mt-0.5 text-xs text-indigo-100">
                {topDomain
                  ? `Score ${topDomain.avg_score} · ${topDomain.post_count} posts`
                  : "Needs more posts"}
              </p>
            </div>

            <div className="rounded-2xl border border-slate-200 bg-white p-5">
              <p className="text-xs font-medium text-slate-500">Tracking Mode</p>
              <p className="mt-2 text-base font-semibold text-slate-900">
                {data.insights_mode === "full_insights"
                  ? "Full Insights"
                  : "Basic Engagement"}
              </p>
              <p className="mt-0.5 text-xs text-slate-400">
                {data.insights_mode === "full_insights"
                  ? "Reach, saves & shares"
                  : "Likes & comments"}
              </p>
            </div>

            <div className="rounded-2xl border border-slate-200 bg-white p-5">
              <p className="text-xs font-medium text-slate-500">
                Tracked Carousels
              </p>
              <p className="mt-2 text-2xl font-bold text-slate-900">
                {data.total_tracked}
              </p>
            </div>

            <div className="rounded-2xl border border-slate-200 bg-white p-5">
              <p className="text-xs font-medium text-slate-500">
                Mature Scored (48h+)
              </p>
              <p className="mt-2 text-2xl font-bold text-slate-900">
                {data.mature_scored_count}
              </p>
            </div>
          </div>

          {/* Domain Ranking Progress Bars */}
          {data.domain_rankings.length > 0 && (
            <div className="rounded-2xl border border-slate-200 bg-white p-5">
              <h2 className="mb-4 text-sm font-semibold text-slate-900">
                Domain Performance Rankings
              </h2>
              <div className="space-y-4">
                {data.domain_rankings.map((d) => {
                  const pct = Math.max(
                    6,
                    Math.round((d.avg_score / maxDomainScore) * 100)
                  );
                  return (
                    <div key={d.domain}>
                      <div className="mb-1.5 flex items-center justify-between gap-2 text-sm">
                        <span className="font-medium text-slate-900">
                          {d.domain}
                        </span>
                        <span className="text-xs text-slate-500">
                          {d.post_count} posts ·{" "}
                          <strong className="text-slate-900">
                            Score {d.avg_score}
                          </strong>
                        </span>
                      </div>
                      <div className="h-2.5 w-full overflow-hidden rounded-full bg-slate-100">
                        <div
                          className="h-full rounded-full bg-indigo-600 transition-all"
                          style={{ width: `${pct}%` }}
                        />
                      </div>
                    </div>
                  );
                })}
              </div>
            </div>
          )}

          {/* Top Performing Carousels Table */}
          {data.top_posts.length > 0 && (
            <div className="overflow-hidden rounded-2xl border border-slate-200 bg-white">
              <div className="border-b border-slate-200 px-5 py-3.5">
                <h2 className="text-sm font-semibold text-slate-900">
                  Top Performing Carousels
                </h2>
              </div>
              <div className="overflow-x-auto">
                <table className="w-full text-left text-sm">
                  <thead className="bg-slate-50 text-xs text-slate-500">
                    <tr>
                      <th className="px-5 py-3 font-medium">Post</th>
                      <th className="px-4 py-3 font-medium">Domain</th>
                      <th className="px-4 py-3 font-medium">Reach</th>
                      <th className="px-4 py-3 font-medium">Saves</th>
                      <th className="px-4 py-3 font-medium">Shares</th>
                      <th className="px-4 py-3 font-medium">Likes</th>
                      <th className="px-4 py-3 font-medium">Score</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {data.top_posts.map((post) => (
                      <tr key={post.media_id} className="hover:bg-slate-50">
                        <td className="px-5 py-3">
                          <div className="flex items-center gap-2">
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
                        <td className="px-4 py-3 text-slate-600">
                          {post.domain || "—"}
                        </td>
                        <td className="px-4 py-3 font-medium text-slate-800">
                          {post.reach}
                        </td>
                        <td className="px-4 py-3 font-medium text-emerald-700">
                          {post.saved}
                        </td>
                        <td className="px-4 py-3 font-medium text-indigo-700">
                          {post.shares}
                        </td>
                        <td className="px-4 py-3 text-slate-600">{post.likes}</td>
                        <td className="px-4 py-3">
                          <span className="rounded-full bg-slate-100 px-2 py-0.5 text-xs font-semibold text-slate-800">
                            {post.score}
                          </span>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}
        </div>
      )}
    </AppShell>
  );
}
