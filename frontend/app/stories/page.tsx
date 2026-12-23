"use client";

import React, { Suspense, useEffect, useRef, useState } from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import {
  BarChart2,
  BookOpen,
  CheckCircle2,
  Clock,
  Code2,
  ExternalLink,
  Layers,
  ListChecks,
  Loader2,
  Monitor,
  Newspaper,
  RefreshCw,
  Sparkles,
} from "lucide-react";
import { AppShell } from "@/components/layout/app-shell";
import { useBackgroundJobs } from "@/components/providers/background-jobs-provider";
import { PollsSection } from "@/components/stories/polls-section";
import { useToast } from "@/components/ui/toast";
import { resolveApiUrl } from "@/lib/api/client";
import {
  createLearningDigest,
  generateLearningCustom,
  generateLearningFromDigest,
  generateStoryFromNews,
  getGenerationResults,
  getLatestLearningDigest,
  listGenerations,
  listNewsDigests,
  triggerNewsDigest,
} from "@/lib/api/dashboard";
import {
  badgeClass,
  categoryBadgeClass,
  formatRelativeTime,
  formatStatusLabel,
} from "@/lib/utils/format";
import type {
  LearningDigestResponse,
  NewsDigestSummary,
  ProjectSummary,
} from "@/types/dashboard";

type StoryMode = "news" | "learning" | "polls";

const NEWS_CHIPS = ["AI News", "Data Analytics", "Python & Dev", "Tech Jobs"];
const LEARNING_CHIPS = [
  "SQL Joins",
  "Power BI DAX",
  "Excel Shortcuts",
  "Interview Tips",
];

function StoriesContent() {
  const router = useRouter();
  const { showToast } = useToast();
  const { addJob } = useBackgroundJobs();
  const searchParams = useSearchParams();
  const tabParam = searchParams.get("tab");
  const initialMode: StoryMode =
    tabParam === "learning" || tabParam === "custom"
      ? "learning"
      : tabParam === "polls"
      ? "polls"
      : "news";

  const [mode, setMode] = useState<StoryMode>(initialMode);

  // News state
  const [digests, setDigests] = useState<NewsDigestSummary[]>([]);
  const [newsFocusHint, setNewsFocusHint] = useState("");
  const [newsLoading, setNewsLoading] = useState(true);
  const [newsFetching, setNewsFetching] = useState(false);

  function renderCategoryIcon(category?: string) {
    const c = (category || "").toLowerCase();
    if (c.includes("ai")) return <Sparkles className="h-3 w-3" />;
    if (c.includes("dev") || c.includes("python") || c.includes("code"))
      return <Code2 className="h-3 w-3" />;
    if (c.includes("data")) return <BarChart2 className="h-3 w-3" />;
    if (c.includes("tech")) return <Layers className="h-3 w-3" />;
    if (c.includes("it")) return <Monitor className="h-3 w-3" />;
    return <Newspaper className="h-3 w-3" />;
  }

  // Learning state
  const [learningHint, setLearningHint] = useState("");
  const [learningDigest, setLearningDigest] =
    useState<LearningDigestResponse | null>(null);
  const [learningLoading, setLearningLoading] = useState(false);

  // Recent stories strip
  const [recentStories, setRecentStories] = useState<ProjectSummary[]>([]);

  // Shared status
  const [generatingLabel, setGeneratingLabel] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const mountedRef = useRef(true);

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
    };
  }, []);

  async function loadNewsDigests() {
    setNewsLoading(true);
    try {
      const data = await listNewsDigests(5);
      setDigests(data.items);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load news digests.");
    } finally {
      setNewsLoading(false);
    }
  }

  async function loadRecentStories() {
    try {
      const data = await listGenerations("story");
      setRecentStories(data.items.slice(0, 4));
    } catch {
      // non-blocking
    }
  }

  async function loadLatestLearningDigest() {
    try {
      const res = await getLatestLearningDigest();
      if (res.digest) {
        setLearningDigest(res.digest);
      }
    } catch {
      // non-blocking
    }
  }

  useEffect(() => {
    loadNewsDigests();
    loadLatestLearningDigest();
    loadRecentStories();
  }, []);

  function switchMode(next: StoryMode) {
    setMode(next);
    setError(null);
    setMessage(null);
  }

  async function handleFetchNews(e: React.FormEvent) {
    e.preventDefault();
    setNewsFetching(true);
    setError(null);
    setMessage(null);
    try {
      const res = await triggerNewsDigest(newsFocusHint);
      setMessage(`Fetched ${res.items_count} verified stories ready to create.`);
      setNewsFocusHint("");
      await loadNewsDigests();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to fetch news.");
    } finally {
      setNewsFetching(false);
    }
  }

  async function pollAndOpenStory(generationId: string) {
    const maxAttempts = 60; // Poll up to ~120s (every 2s)
    for (let attempt = 0; attempt < maxAttempts; attempt++) {
      if (!mountedRef.current) return;
      let terminalError: Error | null = null;
      try {
        const result = await getGenerationResults(generationId);
        if (!mountedRef.current) return;
        if (result.status === "completed") {
          setGeneratingLabel(null);
          router.push(`/projects/${generationId}`);
          return;
        }
        if (result.status === "failed") {
          terminalError = new Error(
            result.errors?.[0] || "Story generation failed."
          );
        }
      } catch (err) {
        if (attempt === maxAttempts - 1) {
          throw err;
        }
      }
      if (terminalError) {
        throw terminalError;
      }
      await new Promise((resolve) => setTimeout(resolve, 2000));
    }
    if (mountedRef.current) {
      setGeneratingLabel(null);
      router.push(`/projects/${generationId}`);
    }
  }

  async function handleGenerateNewsStory(digestId: string, rank: number, title: string) {
    if (generatingLabel) return;
    setGeneratingLabel(title);
    setError(null);
    try {
      const res = await generateStoryFromNews(digestId, rank);
      const shortTitle = title.length > 36 ? `${title.slice(0, 36)}…` : title;
      addJob(res.generation_id, `News Story: ${shortTitle}`, "Designing 9:16 Story...");
      showToast("Designing News Story in background — you can explore freely!", "info");
      await pollAndOpenStory(res.generation_id);
    } catch (err) {
      if (mountedRef.current) {
        const msg = err instanceof Error ? err.message : "Failed to generate story.";
        setError(msg);
        showToast(msg, "error");
      }
    } finally {
      if (mountedRef.current) {
        setGeneratingLabel(null);
      }
    }
  }

  async function handleResearchTop5(e: React.FormEvent) {
    e.preventDefault();
    setLearningLoading(true);
    setError(null);
    setMessage(null);
    try {
      const res = await createLearningDigest(learningHint);
      setLearningDigest(res);
      setMessage("5 fresh non-repeating learning topics are ready.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to research topics.");
    } finally {
      setLearningLoading(false);
    }
  }

  async function handlePickLearningTopic(rank: number, title: string) {
    if (!learningDigest || generatingLabel) return;
    setGeneratingLabel(title);
    setError(null);
    try {
      const res = await generateLearningFromDigest(learningDigest.digest_id, rank);
      setLearningDigest((prev) => {
        if (!prev) return prev;
        const existing = new Set(
          prev.selected_ranks ?? (prev.selected_rank ? [prev.selected_rank] : [])
        );
        existing.add(rank);
        return {
          ...prev,
          selected_rank: rank,
          selected_ranks: Array.from(existing).sort((a, b) => a - b),
          selected_generation_by_rank: {
            ...(prev.selected_generation_by_rank || {}),
            [String(rank)]: res.generation_id,
          },
        };
      });
      const shortTitle = title.length > 36 ? `${title.slice(0, 36)}…` : title;
      addJob(
        res.generation_id,
        `Learning Story: ${shortTitle}`,
        "Designing 9:16 Story..."
      );
      showToast(
        "Designing Learning Story in background — you can explore freely!",
        "info"
      );
      await pollAndOpenStory(res.generation_id);
    } catch (err) {
      if (mountedRef.current) {
        const msg =
          err instanceof Error ? err.message : "Failed to generate learning story.";
        setError(msg);
        showToast(msg, "error");
      }
    } finally {
      if (mountedRef.current) {
        setGeneratingLabel(null);
      }
    }
  }

  async function handleDirectLearningCreate() {
    if (generatingLabel) return;
    if (!learningHint.trim()) {
      setError("Please enter a topic first to create a Story directly.");
      return;
    }
    setGeneratingLabel(learningHint.trim());
    setError(null);
    try {
      const res = await generateLearningCustom(learningHint);
      const t = learningHint.trim();
      const shortTitle = t.length > 36 ? `${t.slice(0, 36)}…` : t;
      addJob(
        res.generation_id,
        `Learning Story: ${shortTitle}`,
        "Designing 9:16 Story..."
      );
      showToast(
        "Designing Learning Story in background — you can explore freely!",
        "info"
      );
      await pollAndOpenStory(res.generation_id);
    } catch (err) {
      if (mountedRef.current) {
        const msg =
          err instanceof Error ? err.message : "Failed to generate learning story.";
        setError(msg);
        showToast(msg, "error");
      }
    } finally {
      if (mountedRef.current) {
        setGeneratingLabel(null);
      }
    }
  }

  const latestDigest = digests[0] ?? null;

  const sourceCards: Array<{
    id: StoryMode;
    title: string;
    desc: string;
    icon: React.ElementType;
  }> = [
   {
  id: "news",
  title: "News Stories",
  desc: "Turn today's latest AI & Tech news into an Instagram Story.",
  icon: Newspaper,
},
{
  id: "learning",
  title: "Learning Stories",
  desc: "Turn fresh learning topics into an Instagram Story.",
  icon: BookOpen,
},
{
  id: "polls",
  title: "Story Polls",
  desc: "Generate quick quiz polls for Instagram Stories.",
  icon: ListChecks,
},
  ];

  return (
    <AppShell
      title="Stories Studio"
      subtitle="Create News Stories, Learning Stories, or Interactive Story Polls"
    >
      {/* 3 Side-by-Side Source Mode Cards */}
      <section className="mb-6 grid gap-4 md:grid-cols-3">
        {sourceCards.map(({ id, title, desc, icon: Icon }) => {
          const active = mode === id;
          return (
            <button
              key={id}
              type="button"
              onClick={() => switchMode(id)}
              className={`group flex flex-col items-start rounded-2xl border p-4 text-left transition-all ${
                active
                  ? "border-indigo-600 bg-white ring-2 ring-indigo-600/15 shadow-sm"
                  : "border-slate-200 bg-white hover:border-slate-300 hover:shadow-xs"
              }`}
            >
              <div className="mb-2 flex items-center gap-3">
                <div
                  className={`flex h-9 w-9 shrink-0 items-center justify-center rounded-xl transition ${
                    active
                      ? "bg-indigo-600 text-white"
                      : "bg-slate-100 text-slate-700 group-hover:bg-slate-200"
                  }`}
                >
                  <Icon className="h-4 w-4" />
                </div>
                <h2 className="text-base font-semibold text-slate-950">
                  {title}
                </h2>
              </div>
              <p className="text-xs leading-relaxed text-slate-800">{desc}</p>
            </button>
          );
        })}
      </section>

      {/* Active Generation Banner */}
      {generatingLabel && (
        <div className="mb-6 flex items-center gap-3 rounded-2xl border border-indigo-200 bg-indigo-50 p-4 text-indigo-900">
          <Loader2 className="h-5 w-5 shrink-0 animate-spin text-indigo-600" />
          <div>
            <p className="text-sm font-semibold">
              Designing your 9:16 Story...
            </p>
            <p className="text-xs text-indigo-700">
              Topic: &quot;{generatingLabel}&quot; — this usually takes 15–30 seconds.
              Preview will open automatically when ready.
            </p>
          </div>
        </div>
      )}

      {error && (
        <div className="mb-5 rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700">
          {error}
        </div>
      )}
      {message && (
        <div className="mb-5 flex items-center gap-2 rounded-xl border border-emerald-200 bg-emerald-50 px-4 py-3 text-sm text-emerald-700">
          <CheckCircle2 className="h-4 w-4 shrink-0" />
          {message}
        </div>
      )}

      {/* MODE 1: TRENDING NEWS */}
      {mode === "news" && (
        <div className="space-y-5">
          <div className="rounded-2xl border border-slate-200 bg-white p-5">
            <form onSubmit={handleFetchNews} className="flex flex-col gap-3 sm:flex-row">
              <input
                type="text"
                value={newsFocusHint}
                onChange={(e) => setNewsFocusHint(e.target.value)}
                placeholder="Optional focus topic (e.g. OpenAI, Python, Data Engineering)"
                className="flex-1 rounded-xl border border-slate-300 px-3.5 py-2.5 text-sm text-slate-950 placeholder:text-slate-500 outline-none focus:border-indigo-600 focus:ring-2 focus:ring-indigo-600/15"
              />
              <button
                type="submit"
                disabled={newsFetching || generatingLabel !== null}
                className="inline-flex items-center justify-center gap-2 rounded-xl bg-indigo-600 px-5 py-2.5 text-sm font-medium text-white transition hover:bg-indigo-700 disabled:opacity-60"
              >
                <RefreshCw className={`h-4 w-4 ${newsFetching ? "animate-spin" : ""}`} />
                {newsFetching ? "Fetching..." : "Fetch Latest News"}
              </button>
            </form>
            <div className="mt-3 flex flex-wrap items-center gap-2">
              <span className="text-[11px] font-semibold text-slate-700">Quick focus:</span>
              {NEWS_CHIPS.map((chip) => (
                <button
                  key={chip}
                  type="button"
                  onClick={() => setNewsFocusHint(chip)}
                  className="rounded-full border border-slate-300 bg-slate-50 px-3 py-1 text-xs font-medium text-slate-800 transition hover:border-indigo-300 hover:bg-indigo-50 hover:text-indigo-700"
                >
                  {chip}
                </button>
              ))}
            </div>
          </div>

          {newsLoading ? (
            <div className="grid gap-4 md:grid-cols-2 lg:grid-cols-3">
              {[1, 2, 3, 4, 5, 6].map((n) => (
                <div
                  key={n}
                  className="h-52 animate-pulse rounded-2xl border border-slate-200 bg-white p-4"
                >
                  <div className="h-4 w-16 rounded bg-slate-200" />
                  <div className="mt-3 h-4 w-11/12 rounded bg-slate-200" />
                  <div className="mt-2 h-3 w-2/3 rounded bg-slate-100" />
                  <div className="mt-6 h-8 w-full rounded bg-slate-100" />
                </div>
              ))}
            </div>
          ) : !latestDigest || latestDigest.items.length === 0 ? (
            <div className="rounded-2xl border border-dashed border-slate-300 bg-white p-10 text-center">
              <Newspaper className="mx-auto mb-2 h-7 w-7 text-slate-600" />
              <p className="text-sm font-semibold text-slate-900">No verified news yet</p>
              <p className="mt-1 text-xs text-slate-700">
                Click &quot;Fetch Latest News&quot; above to pull today&apos;s top AI &amp; Tech stories.
              </p>
            </div>
          ) : (
            <div>
              <div className="mb-3 flex items-center justify-between px-1">
                <h3 className="text-sm font-semibold text-slate-950">
                  Verified Digest · {latestDigest.digest_date}
                </h3>
                <span className="text-xs font-medium text-slate-700">
                  {latestDigest.items.length} stories
                </span>
              </div>
              <div className="grid gap-4 md:grid-cols-2 lg:grid-cols-3">
                {latestDigest.items.map((item) => {
                  const isAvailable = item.status === "available";
                  const shortSummary =
                    item.verified_facts?.[0] || item.why_relevant || "";

                  return (
                    <article
                      key={item.news_item_id}
                      className="flex flex-col justify-between rounded-2xl border border-slate-200 bg-white p-4 shadow-xs transition hover:border-indigo-300 hover:shadow-sm"
                    >
                      <div>
                        {/* Top row: Category pill + Clock time */}
                        <div className="mb-2.5 flex items-center justify-between gap-2">
                          <span
                            className={`inline-flex items-center gap-1 rounded-full border px-2.5 py-0.5 text-[11px] font-semibold uppercase ${categoryBadgeClass(
                              item.category
                            )}`}
                          >
                            {renderCategoryIcon(item.category)}
                            {item.category}
                          </span>
                          <div className="flex items-center gap-1.5">
                            {!isAvailable && (
                              <span className="rounded-full bg-emerald-50 px-2 py-0.5 text-[10px] font-semibold text-emerald-700">
                                Selected
                              </span>
                            )}
                            <span className="inline-flex items-center gap-1 text-[11px] font-medium text-slate-700">
                              <Clock className="h-3 w-3 text-slate-600" />
                              {formatRelativeTime(item.published_at)}
                            </span>
                          </div>
                        </div>

                        {/* Title + Source */}
                        <h4 className="line-clamp-2 text-[14px] font-bold leading-snug text-slate-950">
                          {item.title}
                        </h4>
                        <p className="mt-1 text-xs font-semibold text-slate-700">
                          {item.source_name}
                        </p>

                        {/* 2-line preview */}
                        {shortSummary && (
                          <p className="mt-2 line-clamp-2 text-xs leading-relaxed text-slate-800">
                            {shortSummary}
                          </p>
                        )}
                      </div>

                      <div className="mt-4">
                        {/* Inline Action row */}
                        <div className="flex items-center justify-between gap-2">
                          <a
                            href={item.source_url}
                            target="_blank"
                            rel="noreferrer"
                            className="inline-flex items-center gap-1 text-xs font-semibold text-indigo-600 hover:text-indigo-700"
                          >
                            Verify <ExternalLink className="h-3 w-3" />
                          </a>
                          {isAvailable ? (
                            <button
                              type="button"
                              disabled={generatingLabel !== null}
                              onClick={() =>
                                handleGenerateNewsStory(
                                  latestDigest.digest_id,
                                  item.rank,
                                  item.title
                                )
                              }
                              className="inline-flex items-center gap-1.5 rounded-full bg-indigo-600 px-3.5 py-1.5 text-xs font-semibold text-white shadow-xs transition hover:bg-indigo-700 disabled:opacity-50"
                            >
                              <Sparkles className="h-3 w-3" />
                              Create Story
                            </button>
                          ) : (
                            <button
                              type="button"
                              onClick={() =>
                                showToast(
                                  "This story is already created. Open Library to view or publish it.",
                                  "info"
                                )
                              }
                              className="inline-flex items-center gap-1.5 rounded-full border border-emerald-200 bg-emerald-50 px-3.5 py-1.5 text-xs font-semibold text-emerald-700 transition hover:bg-emerald-100"
                            >
                              <CheckCircle2 className="h-3.5 w-3.5" />
                              Already Created
                            </button>
                          )}
                        </div>
                      </div>
                    </article>
                  );
                })}
              </div>
            </div>
          )}
        </div>
      )}

      {/* MODE 2: AI LEARNING */}
      {mode === "learning" && (
        <div className="space-y-5">
          <div className="rounded-2xl border border-slate-200 bg-white p-5">
            <form onSubmit={handleResearchTop5} className="flex flex-col gap-3 sm:flex-row">
              <input
                type="text"
                value={learningHint}
                onChange={(e) => setLearningHint(e.target.value)}
                placeholder="Enter a topic (e.g. SQL Joins, Power BI) or leave blank for Top 5"
                className="flex-1 rounded-xl border border-slate-300 px-3.5 py-2.5 text-sm text-slate-950 placeholder:text-slate-500 outline-none focus:border-indigo-600 focus:ring-2 focus:ring-indigo-600/15"
              />
              <div className="flex flex-wrap gap-2">
                <button
                  type="submit"
                  disabled={learningLoading || generatingLabel !== null}
                  className="inline-flex items-center justify-center gap-2 rounded-xl border border-slate-300 bg-white px-4 py-2.5 text-sm font-medium text-slate-800 transition hover:bg-slate-50 disabled:opacity-60"
                >
                  <RefreshCw
                    className={`h-4 w-4 ${learningLoading ? "animate-spin" : ""}`}
                  />
                  {learningLoading ? "Researching..." : "Find 5 Topics"}
                </button>
                <button
                  type="button"
                  onClick={handleDirectLearningCreate}
                  disabled={
                    learningLoading ||
                    generatingLabel !== null ||
                    !learningHint.trim()
                  }
                  className="inline-flex items-center justify-center gap-2 rounded-xl bg-indigo-600 px-4 py-2.5 text-sm font-medium text-white transition hover:bg-indigo-700 disabled:opacity-50"
                >
                  <Sparkles className="h-4 w-4" />
                  Create Story
                </button>
              </div>
            </form>
            <div className="mt-3 flex flex-wrap items-center gap-2">
              <span className="text-[11px] font-semibold text-slate-700">Suggestions:</span>
              {LEARNING_CHIPS.map((chip) => (
                <button
                  key={chip}
                  type="button"
                  onClick={() => setLearningHint(chip)}
                  className="rounded-full border border-slate-300 bg-slate-50 px-3 py-1 text-xs font-medium text-slate-800 transition hover:border-indigo-300 hover:bg-indigo-50 hover:text-indigo-700"
                >
                  {chip}
                </button>
              ))}
            </div>
          </div>

          {!learningDigest ? (
            <div className="rounded-2xl border border-dashed border-slate-300 bg-white p-10 text-center">
              <BookOpen className="mx-auto mb-2 h-7 w-7 text-slate-600" />
              <p className="text-sm font-semibold text-slate-900">Ready to brainstorm</p>
              <p className="mt-1 text-xs text-slate-700">
                Click &quot;Find 5 Fresh Topics&quot; above — the agent checks past topics so nothing repeats.
              </p>
            </div>
          ) : (
            <div className="grid gap-4 md:grid-cols-2 lg:grid-cols-3">
              {learningDigest.topics.map((topic) => {
                const selectedRanks =
                  learningDigest.selected_ranks ??
                  (learningDigest.selected_rank
                    ? [learningDigest.selected_rank]
                    : []);
                const isSelected = selectedRanks.includes(topic.rank);
                return (
                <article
                  key={topic.rank}
                  className="flex flex-col justify-between rounded-2xl border border-slate-200 bg-white p-5 transition hover:border-slate-300 hover:shadow-xs"
                >
                  <div>
                    <div className="mb-2.5 flex items-center justify-between gap-2">
                      <span
                        className={`rounded-full border px-2.5 py-0.5 text-[11px] font-semibold ${categoryBadgeClass(
                          topic.domain
                        )}`}
                      >
                        {topic.domain}
                      </span>
                      <div className="flex items-center gap-1.5">
                        {isSelected && (
                          <span className="rounded-full bg-emerald-50 px-2 py-0.5 text-[10px] font-semibold text-emerald-700">
                            Selected
                          </span>
                        )}
                        <span className="text-xs font-bold text-slate-700">
                          #{topic.rank}
                        </span>
                      </div>
                    </div>
                    <h4 className="text-sm font-bold leading-snug text-slate-950">
                      {topic.topic_title}
                    </h4>
                    <p className="mt-2 text-xs leading-relaxed text-slate-800">
                      {topic.key_takeaway}
                    </p>
                  </div>

                  <div className="mt-4 space-y-3 border-t border-slate-100 pt-3">
                    <p className="line-clamp-1 text-[11px] font-medium text-slate-700">
                      Style: {topic.suggested_visual_style}
                    </p>
                    {isSelected ? (
                      <button
                        type="button"
                        onClick={() => {
                          const linkedId =
                            learningDigest.selected_generation_by_rank?.[
                              String(topic.rank)
                            ];
                          if (linkedId) {
                            router.push(`/projects/${linkedId}`);
                          } else {
                            showToast(
                              "This learning story is already created. Open Library to view or publish it.",
                              "info"
                            );
                          }
                        }}
                        className="inline-flex w-full items-center justify-center gap-1.5 rounded-lg border border-emerald-200 bg-emerald-50 px-3.5 py-2 text-xs font-semibold text-emerald-700 transition hover:bg-emerald-100"
                      >
                        <CheckCircle2 className="h-3.5 w-3.5" />
                        Already Created — Open
                      </button>
                    ) : (
                      <button
                        type="button"
                        disabled={generatingLabel !== null}
                        onClick={() =>
                          handlePickLearningTopic(topic.rank, topic.topic_title)
                        }
                        className="inline-flex w-full items-center justify-center gap-1.5 rounded-lg bg-slate-900 px-3.5 py-2 text-xs font-medium text-white transition hover:bg-indigo-600 disabled:opacity-50"
                      >
                        <Sparkles className="h-3.5 w-3.5" />
                        Create Story
                      </button>
                    )}
                  </div>
                </article>
                );
              })}
            </div>
          )}
        </div>
      )}

      {/* MODE 3: STORY POLLS (kept mounted so switching tabs is instant with zero flash) */}
      <div className={mode === "polls" ? "block" : "hidden"}>
        <PollsSection />
      </div>

      {/* Recent Stories Strip */}
      {mode !== "polls" && recentStories.length > 0 && (
        <section className="mt-8">
          <div className="mb-3 flex items-center justify-between px-1">
            <h3 className="text-sm font-semibold text-slate-950">
              Recently Created Stories
            </h3>
            <Link
              href="/projects"
              className="text-xs font-medium text-indigo-600 hover:text-indigo-700"
            >
              View Library →
            </Link>
          </div>
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            {recentStories.map((story) => {
              const st = formatStatusLabel(story.status);
              return (
                <Link
                  key={story.generation_id}
                  href={`/projects/${story.generation_id}`}
                  className="group overflow-hidden rounded-2xl border border-slate-200 bg-white transition hover:border-indigo-400 hover:shadow-xs"
                >
                  <div className="aspect-[9/10] bg-slate-100">
                    {story.thumbnail_url ? (
                      // eslint-disable-next-line @next/next/no-img-element
                      <img
                        src={resolveApiUrl(story.thumbnail_url)}
                        alt={story.title || story.prompt_preview || "Story"}
                        className="h-full w-full object-cover"
                      />
                    ) : (
                      <div className="flex h-full items-center justify-center text-xs text-slate-400">
                        Preview pending
                      </div>
                    )}
                  </div>
                  <div className="p-3.5">
                    <div className="mb-1.5 flex items-center justify-between gap-2">
                      <span
                        className={`rounded-full border px-2 py-0.5 text-[10px] font-semibold ${badgeClass(
                          st.tone
                        )}`}
                      >
                        {st.label}
                      </span>
                      <span className="text-[10px] font-medium text-slate-700">
                        {formatRelativeTime(story.created_at)}
                      </span>
                    </div>
                    <p className="line-clamp-2 text-xs font-semibold text-slate-950 group-hover:text-indigo-700">
                      {story.title || story.prompt_preview || "Untitled"}
                    </p>
                  </div>
                </Link>
              );
            })}
          </div>
        </section>
      )}
    </AppShell>
  );
}

export default function StoriesPage() {
  return (
    <Suspense
      fallback={
        <div className="flex min-h-screen items-center justify-center bg-slate-50 text-sm text-slate-500">
          Loading stories studio...
        </div>
      }
    >
      <StoriesContent />
    </Suspense>
  );
}
