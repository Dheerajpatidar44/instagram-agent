"use client";

import React, { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { ArrowRight, FolderKanban, RefreshCw, Trash2 } from "lucide-react";
import { AppShell } from "@/components/layout/app-shell";
import { useBackgroundJobs } from "@/components/providers/background-jobs-provider";
import { useToast } from "@/components/ui/toast";
import { swalConfirm } from "@/lib/utils/swal";
import { resolveApiUrl } from "@/lib/api/client";
import { deleteGeneration, listGenerations } from "@/lib/api/dashboard";
import {
  badgeClass,
  formatRelativeTime,
  formatStatusLabel,
} from "@/lib/utils/format";
import type { ProjectSummary } from "@/types/dashboard";

function getStorySourceLabel(generationId: string): "Learning" | "News" {
  return generationId.startsWith("learn_") ? "Learning" : "News";
}

function getEffectiveStatus(item: ProjectSummary) {
  if (item.ig_publish_status === "published") {
    return formatStatusLabel("published");
  }
  if (item.ig_publish_status === "scheduled") {
    return formatStatusLabel("scheduled");
  }
  if (item.approval_status === "awaiting_content_approval") {
    return formatStatusLabel("awaiting_content_approval");
  }
  return formatStatusLabel(item.status);
}

export default function ProjectsPage() {
  const PAGE_SIZE = 20;
  const { showToast } = useToast();
  const { dismissJob } = useBackgroundJobs();
  const [filter, setFilter] = useState<"all" | "story" | "carousel">("all");
  const [items, setItems] = useState<ProjectSummary[]>([]);
  const [total, setTotal] = useState(0);
  const [offset, setOffset] = useState(0);
  const [loading, setLoading] = useState(true);
  const [fetching, setFetching] = useState(false);
  const [deletingId, setDeletingId] = useState<string | null>(null);
  const cacheRef = useRef<Map<string, { items: ProjectSummary[]; total: number }>>(
    new Map()
  );
  const reqIdRef = useRef(0);

  async function handleDelete(
    e: React.MouseEvent,
    generationId: string,
    title: string
  ) {
    e.preventDefault();
    e.stopPropagation();
    if (deletingId) return;
    const confirmed = await swalConfirm({
      title: `Delete "${title}"?`,
      text: "This project will be permanently deleted.",
      confirmText: "Yes, Delete",
      variant: "danger",
    });
    if (!confirmed) return;
    setDeletingId(generationId);
    try {
      await deleteGeneration(generationId);
      dismissJob(generationId);
      cacheRef.current.clear();
      setItems((prev) => prev.filter((it) => it.generation_id !== generationId));
      setTotal((prev) => Math.max(0, prev - 1));
      showToast("Project deleted.", "success");
    } catch (err) {
      showToast(
        err instanceof Error ? err.message : "Failed to delete project.",
        "error"
      );
    } finally {
      setDeletingId(null);
    }
  }

  async function load(
    type: "all" | "story" | "carousel",
    pageOffset: number,
    force = false
  ) {
    const cacheKey = `${type}:${pageOffset}`;
    const cached = !force ? cacheRef.current.get(cacheKey) : undefined;
    if (cached) {
      setItems(cached.items);
      setTotal(cached.total);
      setLoading(false);
      setFetching(true);
    } else if (items.length === 0) {
      setLoading(true);
    } else {
      setFetching(true);
    }

    const reqId = ++reqIdRef.current;
    try {
      const data = await listGenerations(
        type === "all" ? undefined : type,
        PAGE_SIZE,
        pageOffset
      );
      if (reqId !== reqIdRef.current) return;
      const nextTotal = data.total ?? data.items.length;
      cacheRef.current.set(cacheKey, { items: data.items, total: nextTotal });
      setItems(data.items);
      setTotal(nextTotal);
    } catch (err) {
      if (reqId !== reqIdRef.current) return;
      showToast(
        err instanceof Error ? err.message : "Failed to load library.",
        "error"
      );
    } finally {
      if (reqId === reqIdRef.current) {
        setLoading(false);
        setFetching(false);
      }
    }
  }

  function handleFilterChange(next: "all" | "story" | "carousel") {
    if (next === filter) return;
    setFilter(next);
    setOffset(0);
  }

  useEffect(() => {
    void load(filter, offset);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [filter, offset]);

  const currentPage = Math.floor(offset / PAGE_SIZE) + 1;
  const totalPages = Math.max(1, Math.ceil(total / PAGE_SIZE));
  const startItem = total === 0 ? 0 : offset + 1;
  const endItem = Math.min(offset + items.length, total);

  return (
    <AppShell
      title="Library"
      subtitle="All generated Instagram Stories & Carousels"
      actions={
        <button
          type="button"
          onClick={() => load(filter, offset, true)}
          disabled={loading || fetching}
          className="inline-flex items-center gap-1.5 rounded-xl border border-slate-200 bg-white px-3.5 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-50"
        >
          <RefreshCw className={`h-4 w-4 ${loading || fetching ? "animate-spin" : ""}`} />
          Refresh
        </button>
      }
    >
      <div className="mb-5 flex flex-wrap items-center justify-between gap-3">
        <div className="inline-flex rounded-xl border border-slate-200 bg-white p-1">
          {(["all", "story", "carousel"] as const).map((tab) => (
            <button
              key={tab}
              type="button"
              onClick={() => handleFilterChange(tab)}
              className={`rounded-lg px-4 py-1.5 text-sm font-medium transition ${
                filter === tab
                  ? "bg-indigo-600 text-white shadow-xs"
                  : "text-slate-600 hover:text-slate-900"
              }`}
            >
              {tab === "all"
                ? "All"
                : tab === "story"
                ? "Stories (9:16)"
                : "Carousels"}
            </button>
          ))}
        </div>
        <span className="text-xs font-medium text-slate-500">
          {items.length} items
        </span>
      </div>

      {loading ? (
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 md:grid-cols-4 lg:grid-cols-5">
          {[1, 2, 3, 4, 5, 6, 7, 8, 9, 10].map((n) => (
            <div
              key={n}
              className="overflow-hidden rounded-xl border border-slate-200 bg-white"
            >
              <div className="h-44 animate-pulse bg-slate-100" />
              <div className="space-y-1.5 p-2.5">
                <div className="h-3 w-14 animate-pulse rounded bg-slate-200" />
                <div className="h-3.5 w-4/5 animate-pulse rounded bg-slate-200" />
              </div>
            </div>
          ))}
        </div>
      ) : items.length === 0 ? (
        <div className="rounded-2xl border border-dashed border-slate-300 bg-white p-12 text-center">
          <FolderKanban className="mx-auto mb-2 h-7 w-7 text-slate-400" />
          <p className="text-sm font-medium text-slate-700">No items found</p>
          <p className="mt-1 text-xs text-slate-500">
            Generate a Story or Carousel to see it appear here.
          </p>
        </div>
      ) : (
        <>
        <div
          className={`grid grid-cols-2 gap-3 transition-opacity duration-200 sm:grid-cols-3 md:grid-cols-4 lg:grid-cols-5 ${
            fetching ? "pointer-events-none opacity-60" : "opacity-100"
          }`}
        >
          {items.map((item) => {
            const isStory = item.content_type === "story";
            const st = getEffectiveStatus(item);
            const displayTitle =
              item.title?.trim() || item.prompt_preview?.trim() || "Untitled";
            const totalSlides = item.requested_images ?? 0;

            return (
              <Link
                key={item.generation_id}
                href={`/projects/${item.generation_id}`}
                className="group flex flex-col overflow-hidden rounded-xl border border-slate-300/90 bg-white shadow-sm transition hover:border-indigo-500 hover:shadow-md"
              >
                {/* Clean badge header ABOVE image so image text is never covered */}
                <div className="flex items-center justify-between gap-1.5 border-b border-indigo-100 bg-indigo-50/80 px-2.5 py-1.5">
                  <div className="flex items-center gap-1">
                    <span className="text-[10px] font-semibold text-slate-700">
                      {isStory ? "Story" : "Carousel"}
                    </span>
                    {isStory && (
                      <span
                        className={`rounded-full px-1.5 py-0.5 text-[9px] font-semibold ${
                          getStorySourceLabel(item.generation_id) === "Learning"
                            ? "bg-indigo-100 text-indigo-700"
                            : "bg-sky-100 text-sky-700"
                        }`}
                      >
                        {getStorySourceLabel(item.generation_id)}
                      </span>
                    )}
                  </div>
                  <span
                    className={`rounded-full border px-1.5 py-0.5 text-[9px] font-semibold ${badgeClass(
                      st.tone
                    )}`}
                  >
                    {st.label}
                  </span>
                </div>

                {/* Shorter clean image area */}
                <div className="relative h-44 w-full overflow-hidden border-b border-slate-200 bg-slate-200/70">
                  {item.thumbnail_url ? (
                    // eslint-disable-next-line @next/next/no-img-element
                    <img
                      src={resolveApiUrl(item.thumbnail_url)}
                      alt={displayTitle}
                      className="h-full w-full object-contain p-1"
                    />
                  ) : (
                    <div className="flex h-full items-center justify-center px-2 text-center text-[11px] text-slate-400">
                      No preview yet
                    </div>
                  )}
                </div>

                <div className="flex flex-1 flex-col justify-between bg-white p-2.5">
                  <p className="line-clamp-2 text-[11px] font-semibold leading-snug text-slate-900 group-hover:text-indigo-700">
                    {displayTitle}
                  </p>
                  <div className="mt-2 flex items-center justify-between border-t border-slate-200/70 pt-1.5 text-[10px] text-slate-500">
                    <span>
                      {!isStory
                        ? `${item.completed_images}/${totalSlides} slides`
                        : formatRelativeTime(item.created_at)}
                    </span>
                    <div className="flex items-center gap-2">
                      <button
                        type="button"
                        onClick={(e) =>
                          handleDelete(e, item.generation_id, displayTitle)
                        }
                        disabled={deletingId === item.generation_id}
                        title="Delete project"
                        aria-label="Delete project"
                        className="rounded-md p-1 text-slate-400 transition hover:bg-red-50 hover:text-red-600 disabled:opacity-50"
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                      </button>
                      <span className="inline-flex items-center gap-0.5 font-medium text-indigo-600">
                        Open <ArrowRight className="h-3 w-3" />
                      </span>
                    </div>
                  </div>
                </div>
              </Link>
            );
          })}
        </div>
        {total > PAGE_SIZE && (
          <div className="mt-6 flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-slate-200 bg-white px-4 py-3">
            <p className="text-xs font-medium text-slate-600">
              Showing <span className="font-semibold text-slate-900">{startItem}–{endItem}</span> of{" "}
              <span className="font-semibold text-slate-900">{total}</span> projects
            </p>
            <div className="flex items-center gap-2">
              <button
                type="button"
                disabled={offset <= 0 || loading}
                onClick={() => {
                  setOffset((prev) => Math.max(0, prev - PAGE_SIZE));
                  window.scrollTo({ top: 0, behavior: "smooth" });
                }}
                className="rounded-xl border border-slate-200 bg-white px-3.5 py-1.5 text-xs font-semibold text-slate-700 transition hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-40"
              >
                ← Previous
              </button>
              <span className="px-2 text-xs font-semibold text-slate-700">
                Page {currentPage} of {totalPages}
              </span>
              <button
                type="button"
                disabled={offset + PAGE_SIZE >= total || loading}
                onClick={() => {
                  setOffset((prev) => prev + PAGE_SIZE);
                  window.scrollTo({ top: 0, behavior: "smooth" });
                }}
                className="rounded-xl border border-slate-200 bg-white px-3.5 py-1.5 text-xs font-semibold text-slate-700 transition hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-40"
              >
                Next →
              </button>
            </div>
          </div>
        )}
        </>
      )}
    </AppShell>
  );
}
