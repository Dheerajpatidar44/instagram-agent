"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import {
  ArrowRight,
  CalendarClock,
  RefreshCw,
  Trash2,
} from "lucide-react";
import { AppShell } from "@/components/layout/app-shell";
import { useToast } from "@/components/ui/toast";
import { swalConfirm } from "@/lib/utils/swal";
import { cancelScheduledStory, listScheduledStories } from "@/lib/api/dashboard";
import type { ScheduledItem } from "@/types/dashboard";

export default function ScheduledPage() {
  const { showToast } = useToast();
  const [items, setItems] = useState<ScheduledItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [cancellingId, setCancellingId] = useState<string | null>(null);

  async function load() {
    setLoading(true);
    try {
      const data = await listScheduledStories();
      setItems(data.items);
    } catch (err) {
      showToast(
        err instanceof Error ? err.message : "Failed to load scheduled queue.",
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

  async function handleCancel(generationId: string) {
    const confirmed = await swalConfirm({
      title: "Cancel scheduled item?",
      text: "This scheduled Instagram post/story will no longer be auto-published.",
      confirmText: "Yes, Cancel It",
      variant: "danger",
    });
    if (!confirmed) return;
    setCancellingId(generationId);
    try {
      await cancelScheduledStory(generationId);
      setItems((prev) =>
        prev.filter((item) => item.generation_id !== generationId)
      );
      showToast("Scheduled item cancelled.", "success");
    } catch (err) {
      showToast(
        err instanceof Error ? err.message : "Failed to cancel schedule.",
        "error"
      );
    } finally {
      setCancellingId(null);
    }
  }

  return (
    <AppShell
      title="Scheduled Queue"
      subtitle="Upcoming Instagram Stories, Posts & Carousels queued for auto-publish (IST)"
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
      {loading ? (
        <div className="grid gap-4 md:grid-cols-2 lg:grid-cols-3">
          {[1, 2, 3].map((n) => (
            <div
              key={n}
              className="h-36 animate-pulse rounded-2xl border border-slate-200 bg-white p-5"
            />
          ))}
        </div>
      ) : items.length === 0 ? (
        <div className="rounded-2xl border border-dashed border-slate-300 bg-white p-12 text-center">
          <CalendarClock className="mx-auto mb-2 h-7 w-7 text-slate-400" />
          <p className="text-sm font-medium text-slate-700">Queue is empty</p>
          <p className="mt-1 text-xs text-slate-500">
            Open any Story, Post, or Carousel in Library to schedule it.
          </p>
        </div>
      ) : (
        <div className="grid gap-4 md:grid-cols-2 lg:grid-cols-3">
          {items.map((item) => (
            <div
              key={item.generation_id}
              className="flex flex-col justify-between rounded-2xl border border-slate-200 bg-white p-5 transition hover:border-slate-300 hover:shadow-xs"
            >
              <div>
                <div className="mb-3 flex items-center justify-between gap-2">
                  <span
                    className={`rounded-full px-2.5 py-0.5 text-[11px] font-semibold ${
                      item.content_type === "carousel"
                        ? "bg-violet-50 text-violet-700"
                        : item.trigger_source === "learning_story"
                          ? "bg-indigo-50 text-indigo-700"
                          : "bg-sky-50 text-sky-700"
                    }`}
                  >
                    {item.content_type === "carousel"
                      ? "Carousel"
                      : item.trigger_source === "learning_story"
                        ? "Learning Story"
                        : "News Story"}
                  </span>
                  <span className="rounded-full bg-emerald-50 px-2 py-0.5 text-[10px] font-semibold text-emerald-700">
                    Queued
                  </span>
                </div>
                <p className="line-clamp-2 text-sm font-semibold text-slate-900">
                  {item.original_input || item.generation_id}
                </p>
                <div className="mt-3 flex items-center gap-1.5 rounded-lg bg-slate-50 px-3 py-2 text-xs font-medium text-slate-700">
                  <CalendarClock className="h-3.5 w-3.5 text-indigo-600" />
                  {item.scheduled_publish_at_ist || "Unknown time"}
                </div>
              </div>

              <div className="mt-4 flex items-center justify-between gap-2 border-t border-slate-100 pt-3">
                <Link
                  href={`/projects/${item.generation_id}`}
                  className="inline-flex items-center gap-1 text-xs font-medium text-slate-600 hover:text-indigo-700"
                >
                  Review <ArrowRight className="h-3 w-3" />
                </Link>
                <button
                  type="button"
                  disabled={cancellingId === item.generation_id}
                  onClick={() => handleCancel(item.generation_id)}
                  className="inline-flex items-center gap-1 rounded-lg border border-red-200 bg-red-50 px-2.5 py-1.5 text-xs font-medium text-red-700 hover:bg-red-100 disabled:opacity-50"
                >
                  <Trash2 className="h-3 w-3" />
                  {cancellingId === item.generation_id
                    ? "Cancelling..."
                    : "Cancel"}
                </button>
              </div>
            </div>
          ))}
        </div>
      )}
    </AppShell>
  );
}
