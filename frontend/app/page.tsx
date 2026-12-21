"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import {
  ArrowRight,
  CalendarClock,
  CheckCircle2,
  FolderKanban,
  Layers,
  Lightbulb,
  Newspaper,
  RefreshCw,
  Sparkles,
  XCircle,
} from "lucide-react";
import { AppShell } from "@/components/layout/app-shell";
import { useToast } from "@/components/ui/toast";
import { resolveApiUrl } from "@/lib/api/client";
import { getDashboardStatus, listGenerations } from "@/lib/api/dashboard";
import {
  badgeClass,
  formatRelativeTime,
  formatStatusLabel,
} from "@/lib/utils/format";
import type { DashboardStatus, ProjectSummary } from "@/types/dashboard";

function MiniPill({ ok, label }: { ok: boolean; label: string }) {
  return (
    <span
      className={`inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-[11px] font-medium ${
        ok
          ? "border-emerald-200 bg-emerald-50 text-emerald-700"
          : "border-slate-200 bg-slate-100 text-slate-600"
      }`}
    >
      {ok ? (
        <CheckCircle2 className="h-3 w-3" />
      ) : (
        <XCircle className="h-3 w-3" />
      )}
      {label}
    </span>
  );
}

export default function DashboardPage() {
  const { showToast } = useToast();
  const [status, setStatus] = useState<DashboardStatus | null>(null);
  const [recentItems, setRecentItems] = useState<ProjectSummary[]>([]);
  const [loading, setLoading] = useState(true);

  async function load() {
    setLoading(true);
    try {
      const [data, gens] = await Promise.all([
        getDashboardStatus(),
        listGenerations().catch(() => ({ items: [], total: 0 })),
      ]);
      setStatus(data);
      setRecentItems(gens.items.slice(0, 6));
    } catch (err) {
      showToast(
        err instanceof Error ? err.message : "Failed to load status.",
        "error"
      );
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const createCards = [
    {
      href: "/stories",
      title: "Create Story",
      desc: "Turn trending news, AI learning ideas, or a custom topic into a 9:16 Story.",
      tag: "9:16 Visual",
      icon: Sparkles,
    },
    {
      href: "/carousels",
      title: "Draft Carousel",
      desc: "Research a 10-slide comparison script, edit copy, then render slides.",
      tag: "10 Slides",
      icon: Layers,
    },
    {
      href: "/idea-review",
      title: "Check an Idea",
      desc: "Score any content idea against past Instagram performance & get hooks.",
      tag: "AI Critique",
      icon: Lightbulb,
    },
  ];

  return (
    <AppShell
      title="Overview"
      subtitle="Your Instagram AI content agent at a glance"
      actions={
        <button
          type="button"
          onClick={load}
          disabled={loading}
          className="inline-flex items-center gap-1.5 rounded-xl border border-slate-200 bg-white px-3.5 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-50"
        >
          <RefreshCw className={`h-4 w-4 ${loading ? "animate-spin" : ""}`} />
          Refresh
        </button>
      }
    >
      {/* Agent Brief Hero Card */}
      <section className="mb-6 overflow-hidden rounded-2xl border border-indigo-100 bg-gradient-to-br from-slate-900 via-slate-900 to-indigo-950 p-6 text-white shadow-sm">
        <div className="flex flex-col justify-between gap-5 lg:flex-row lg:items-center">
          <div>
            <div className="mb-2 inline-flex items-center gap-2 rounded-full bg-white/10 px-3 py-1 text-xs font-medium text-indigo-200">
              <span className="h-2 w-2 rounded-full bg-emerald-400" />
              Agent Status · {status?.server_time_ist ?? "IST"}
            </div>
            <h2 className="text-xl font-semibold tracking-tight">
              Ready to create today&apos;s Instagram content
            </h2>
            <p className="mt-1.5 text-sm text-slate-300">
              News scheduler{" "}
              <span className="font-semibold text-white">
                {status?.daily_news_scheduler.enabled
                  ? `active (${status.daily_news_scheduler.time_ist} IST)`
                  : "paused"}
              </span>{" "}
              ·{" "}
              <span className="font-semibold text-white">
                {status?.counts.scheduled_count ?? 0} stories
              </span>{" "}
              in queue · Instagram is{" "}
              <span className="font-semibold text-white">
                {status?.instagram_publisher.label ?? "checking..."}
              </span>
              .
            </p>
          </div>
          <div className="flex shrink-0 flex-wrap gap-2.5">
            <Link
              href="/stories"
              className="inline-flex items-center gap-1.5 rounded-xl bg-indigo-500 px-4 py-2.5 text-sm font-medium text-white transition hover:bg-indigo-400"
            >
              <Sparkles className="h-4 w-4" />
              New Story
            </Link>
            <Link
              href="/carousels"
              className="inline-flex items-center gap-1.5 rounded-xl bg-white/10 px-4 py-2.5 text-sm font-medium text-white transition hover:bg-white/20"
            >
              <Layers className="h-4 w-4" />
              New Carousel
            </Link>
          </div>
        </div>
      </section>

      {/* Compact System Cards */}
      <section className="mb-6 grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <div className="rounded-2xl border border-slate-200 bg-white p-4">
          <div className="flex items-center justify-between">
            <p className="text-xs font-medium text-slate-500">News Scheduler</p>
            <MiniPill
              ok={Boolean(status?.daily_news_scheduler.enabled)}
              label={status?.daily_news_scheduler.enabled ? "On" : "Off"}
            />
          </div>
          <p className="mt-2 text-lg font-semibold text-slate-900">
            {status ? `${status.daily_news_scheduler.time_ist}` : "—"}
            <span className="ml-1 text-xs font-normal text-slate-400">IST</span>
          </p>
        </div>

        <div className="rounded-2xl border border-slate-200 bg-white p-4">
          <div className="flex items-center justify-between">
            <p className="text-xs font-medium text-slate-500">Learning Scheduler</p>
            <MiniPill
              ok={Boolean(status?.learning_story_scheduler.enabled)}
              label={status?.learning_story_scheduler.enabled ? "On" : "Off"}
            />
          </div>
          <p className="mt-2 text-lg font-semibold text-slate-900">
            {status ? `${status.learning_story_scheduler.time_ist}` : "—"}
            <span className="ml-1 text-xs font-normal text-slate-400">IST</span>
          </p>
        </div>

        <Link
          href="/scheduled"
          className="rounded-2xl border border-slate-200 bg-white p-4 transition hover:border-indigo-300"
        >
          <div className="flex items-center justify-between">
            <p className="text-xs font-medium text-slate-500">Scheduled Queue</p>
            <CalendarClock className="h-4 w-4 text-indigo-500" />
          </div>
          <p className="mt-2 text-lg font-semibold text-slate-900">
            {status?.counts.scheduled_count ?? "—"}
            <span className="ml-1 text-xs font-normal text-slate-400">pending</span>
          </p>
        </Link>

        <Link
          href="/projects"
          className="rounded-2xl border border-slate-200 bg-white p-4 transition hover:border-indigo-300"
        >
          <div className="flex items-center justify-between">
            <p className="text-xs font-medium text-slate-500">Total Library</p>
            <FolderKanban className="h-4 w-4 text-indigo-500" />
          </div>
          <p className="mt-2 text-lg font-semibold text-slate-900">
            {status?.counts.total_projects ?? "—"}
            <span className="ml-1 text-xs font-normal text-slate-400">items</span>
          </p>
        </Link>
      </section>

      {/* 3 Balanced Create Cards */}
      <section className="mb-6">
        <h2 className="mb-3 text-sm font-semibold text-slate-900">
          Create Something New
        </h2>
        <div className="grid gap-4 md:grid-cols-3">
          {createCards.map(({ href, title, desc, tag, icon: Icon }) => (
            <Link
              key={href}
              href={href}
              className="group flex flex-col justify-between rounded-2xl border border-slate-200 bg-white p-5 transition hover:border-indigo-400 hover:shadow-xs"
            >
              <div>
                <div className="mb-3 flex items-center justify-between">
                  <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-indigo-50 text-indigo-600 transition group-hover:bg-indigo-600 group-hover:text-white">
                    <Icon className="h-5 w-5" />
                  </div>
                  <span className="rounded-full bg-slate-100 px-2.5 py-0.5 text-[11px] font-medium text-slate-600">
                    {tag}
                  </span>
                </div>
                <h3 className="text-sm font-semibold text-slate-900">{title}</h3>
                <p className="mt-1 text-xs leading-relaxed text-slate-500">{desc}</p>
              </div>
              <div className="mt-4 inline-flex items-center gap-1 text-xs font-semibold text-indigo-600">
                Open studio <ArrowRight className="h-3.5 w-3.5 transition group-hover:translate-x-0.5" />
              </div>
            </Link>
          ))}
        </div>
      </section>

      {/* Recent Activity Grid (Compact Thumbnail Cards) */}
      <section>
        <div className="mb-3 flex items-center justify-between">
          <h2 className="text-sm font-semibold text-slate-900">Recent Projects</h2>
          <Link
            href="/projects"
            className="text-xs font-medium text-indigo-600 hover:text-indigo-700"
          >
            View all →
          </Link>
        </div>
        {!loading && recentItems.length === 0 ? (
          <div className="rounded-2xl border border-dashed border-slate-300 bg-white p-8 text-center">
            <Newspaper className="mx-auto mb-2 h-6 w-6 text-slate-400" />
            <p className="text-sm text-slate-500">
              No projects created yet. Start with a Story or Carousel above.
            </p>
          </div>
        ) : (
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
            {recentItems.map((p) => {
              const st = formatStatusLabel(p.status);
              return (
                <Link
                  key={p.generation_id}
                  href={`/projects/${p.generation_id}`}
                  className="group flex overflow-hidden rounded-2xl border border-slate-200 bg-white transition hover:border-indigo-400 hover:shadow-xs"
                >
                  <div className="h-24 w-20 shrink-0 bg-slate-100">
                    {p.thumbnail_url ? (
                      // eslint-disable-next-line @next/next/no-img-element
                      <img
                        src={resolveApiUrl(p.thumbnail_url)}
                        alt={p.title || p.prompt_preview || "Project"}
                        className="h-full w-full object-cover"
                      />
                    ) : (
                      <div className="flex h-full items-center justify-center text-[10px] text-slate-400">
                        No img
                      </div>
                    )}
                  </div>
                  <div className="flex min-w-0 flex-1 flex-col justify-between p-3.5">
                    <div>
                      <div className="mb-1.5 flex items-center justify-between gap-2">
                        <span className="rounded-full bg-slate-100 px-2 py-0.5 text-[10px] font-semibold uppercase text-slate-700">
                          {p.content_type}
                        </span>
                        <span
                          className={`rounded-full border px-2 py-0.5 text-[10px] font-semibold ${badgeClass(
                            st.tone
                          )}`}
                        >
                          {st.label}
                        </span>
                      </div>
                      <p className="line-clamp-1 text-xs font-semibold text-slate-900 group-hover:text-indigo-700">
                        {p.title || p.prompt_preview || "Untitled"}
                      </p>
                    </div>
                    <div className="mt-2 flex items-center justify-between text-[11px] text-slate-400">
                      <span>{formatRelativeTime(p.created_at)}</span>
                      <span className="inline-flex items-center gap-0.5 font-medium text-indigo-600">
                        Open <ArrowRight className="h-3 w-3" />
                      </span>
                    </div>
                  </div>
                </Link>
              );
            })}
          </div>
        )}
      </section>
    </AppShell>
  );
}
