"use client";

import React, { Suspense, useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import {
  ArrowLeft,
  CalendarClock,
  ChevronLeft,
  ChevronRight,
  Download,
  Loader2,
  Pencil,
  RefreshCw,
  Send,
  Sparkles,
  Trash2,
} from "lucide-react";
import { AppShell } from "@/components/layout/app-shell";
import { resolveApiUrl } from "@/lib/api/client";
import {
  deleteGeneration,
  getDownloadZipUrl,
  getGenerationResults,
  publishToInstagram,
  regenerateSlide,
  rewriteCarouselCaption,
  saveGenerationCaption,
  scheduleStory,
} from "@/lib/api/dashboard";
import { badgeClass, formatStatusLabel } from "@/lib/utils/format";
import type { GenerationResults } from "@/types/dashboard";

type PanelTab = "edit" | "caption" | "schedule" | "publish";

function ProjectDetailContent() {
  const params = useParams();
  const router = useRouter();
  const generationId = String(params?.id || "");

  const [data, setData] = useState<GenerationResults | null>(null);
  const [loading, setLoading] = useState(true);
  const [activeSlideIdx, setActiveSlideIdx] = useState(0);
  const [panelTab, setPanelTab] = useState<PanelTab>("publish");
  const [caption, setCaption] = useState("");
  const [aiCaptionInstruction, setAiCaptionInstruction] = useState("");
  const [scheduleInput, setScheduleInput] = useState("");
  const [slideInstruction, setSlideInstruction] = useState("");
  const [busyAction, setBusyAction] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);

  const load = useCallback(async () => {
    if (!generationId) return;
    setError(null);
    try {
      const res = await getGenerationResults(generationId);
      setData(res);
      setCaption(res.ig_caption || "");
      setActiveSlideIdx((prev) =>
        res.images.length > 0 ? Math.min(prev, res.images.length - 1) : 0
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load project.");
    } finally {
      setLoading(false);
    }
  }, [generationId]);

  useEffect(() => {
    load();
  }, [load]);

  useEffect(() => {
    if (!data) return;
    if (data.status === "completed" || data.status === "failed") return;
    const id = setInterval(load, 4000);
    return () => clearInterval(id);
  }, [data, load]);

  const activeSlide = data?.images[activeSlideIdx] ?? null;

  async function handlePublish() {
    if (!confirm("Publish this generation to Instagram now?")) return;
    setBusyAction("publish");
    setError(null);
    setMessage(null);
    try {
      await publishToInstagram(generationId);
      setMessage("Published to Instagram successfully!");
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Publish failed.");
    } finally {
      setBusyAction(null);
    }
  }

  async function handleSchedule(e: React.FormEvent) {
    e.preventDefault();
    if (!scheduleInput) {
      setError("Please select a date and time.");
      return;
    }
    setBusyAction("schedule");
    setError(null);
    setMessage(null);
    try {
      const res = await scheduleStory(generationId, scheduleInput);
      setMessage(`Scheduled for ${res.scheduled_publish_at_ist}`);
      setScheduleInput("");
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to schedule.");
    } finally {
      setBusyAction(null);
    }
  }

  async function handleSaveCaption() {
    setBusyAction("save-caption");
    setError(null);
    setMessage(null);
    try {
      await saveGenerationCaption(generationId, caption);
      setMessage("Caption saved.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to save caption.");
    } finally {
      setBusyAction(null);
    }
  }

  async function handleRewriteCaption() {
    setBusyAction("ai-caption");
    setError(null);
    setMessage(null);
    try {
      const res = await rewriteCarouselCaption(
        generationId,
        aiCaptionInstruction ||
          "Write a punchy, engaging Instagram caption with hashtags."
      );
      setCaption(res.caption);
      setAiCaptionInstruction("");
      setMessage("Caption rewritten with AI.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "AI caption rewrite failed.");
    } finally {
      setBusyAction(null);
    }
  }

  async function handleRegenerateActiveSlide(e: React.FormEvent) {
    e.preventDefault();
    if (!activeSlide) return;
    setBusyAction("edit-slide");
    setError(null);
    setMessage(null);
    try {
      await regenerateSlide(
        generationId,
        activeSlide.slide_number,
        slideInstruction
      );
      setMessage(`Updating Slide ${activeSlide.slide_number}...`);
      setSlideInstruction("");
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Slide update failed.");
    } finally {
      setBusyAction(null);
    }
  }

  async function handleDelete() {
    if (!confirm("Delete this project permanently?")) return;
    setBusyAction("delete");
    try {
      await deleteGeneration(generationId);
      router.replace("/projects");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Delete failed.");
      setBusyAction(null);
    }
  }

  const statusMeta = formatStatusLabel(data?.ig_publish_status || data?.status);

  return (
    <AppShell
      title="Review Studio"
      subtitle={data?.original_input || generationId}
      actions={
        <Link
          href="/projects"
          className="inline-flex items-center gap-1.5 rounded-xl border border-slate-200 bg-white px-3.5 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50"
        >
          <ArrowLeft className="h-4 w-4" />
          Library
        </Link>
      }
    >
      {error && (
        <div className="mb-4 rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700">
          {error}
        </div>
      )}
      {message && (
        <div className="mb-4 rounded-xl border border-emerald-200 bg-emerald-50 px-4 py-3 text-sm text-emerald-700">
          {message}
        </div>
      )}

      {loading ? (
        <div className="mx-auto grid max-w-4xl gap-5 lg:grid-cols-12">
          <div className="h-[400px] animate-pulse rounded-2xl border border-slate-200 bg-white lg:col-span-5" />
          <div className="h-[320px] animate-pulse rounded-2xl border border-slate-200 bg-white lg:col-span-7" />
        </div>
      ) : !data ? (
        <div className="rounded-2xl border border-slate-200 bg-white p-10 text-center text-sm text-slate-500">
          Project not found.
        </div>
      ) : (
        <div className="mx-auto grid max-w-4xl items-start gap-5 lg:grid-cols-12">
          {/* LEFT: Compact Visual Preview Card */}
          <div className="rounded-2xl border border-slate-200 bg-white p-4 lg:col-span-5">
            <div className="mb-3 flex items-center justify-between">
              <div className="flex items-center gap-2">
                <span className="rounded-full bg-slate-100 px-2.5 py-0.5 text-[11px] font-semibold uppercase text-slate-700">
                  {data.content_type}
                </span>
                <span
                  className={`rounded-full border px-2.5 py-0.5 text-[11px] font-semibold ${badgeClass(
                    statusMeta.tone
                  )}`}
                >
                  {statusMeta.label}
                </span>
              </div>
              {data.images.length > 1 && (
                <span className="text-xs font-medium text-slate-500">
                  Slide {activeSlideIdx + 1} / {data.images.length}
                </span>
              )}
            </div>

            <div className="relative overflow-hidden rounded-xl border border-slate-200 bg-slate-50">
              {!activeSlide ? (
                <div className="flex h-[320px] flex-col items-center justify-center gap-2 p-6 text-center">
                  <Loader2 className="h-6 w-6 animate-spin text-indigo-600" />
                  <p className="text-sm font-medium text-slate-700">
                    Generating visual ({data.progress}%)...
                  </p>
                  <p className="text-xs text-slate-500">
                    This page refreshes automatically.
                  </p>
                </div>
              ) : (
                <>
                  {/* eslint-disable-next-line @next/next/no-img-element */}
                  <img
                    src={resolveApiUrl(activeSlide.image_url)}
                    alt={`Slide ${activeSlide.slide_number}`}
                    className="mx-auto max-h-[380px] w-full object-contain p-2"
                  />
                  {data.images.length > 1 && (
                    <>
                      <button
                        type="button"
                        aria-label="Previous slide"
                        onClick={() =>
                          setActiveSlideIdx((i) =>
                            i === 0 ? data.images.length - 1 : i - 1
                          )
                        }
                        className="absolute left-2 top-1/2 -translate-y-1/2 rounded-full bg-white/90 p-2 text-slate-800 shadow-sm hover:bg-white"
                      >
                        <ChevronLeft className="h-4 w-4" />
                      </button>
                      <button
                        type="button"
                        aria-label="Next slide"
                        onClick={() =>
                          setActiveSlideIdx((i) =>
                            i === data.images.length - 1 ? 0 : i + 1
                          )
                        }
                        className="absolute right-2 top-1/2 -translate-y-1/2 rounded-full bg-white/90 p-2 text-slate-800 shadow-sm hover:bg-white"
                      >
                        <ChevronRight className="h-4 w-4" />
                      </button>
                    </>
                  )}
                </>
              )}
            </div>

            {data.images.length > 1 && (
              <div className="mt-3 flex gap-2 overflow-x-auto pb-1">
                {data.images.map((img, idx) => (
                  <button
                    key={img.image_id}
                    type="button"
                    onClick={() => setActiveSlideIdx(idx)}
                    className={`h-14 w-14 shrink-0 overflow-hidden rounded-lg border-2 transition ${
                      idx === activeSlideIdx
                        ? "border-indigo-600"
                        : "border-slate-200 opacity-70 hover:opacity-100"
                    }`}
                  >
                    {/* eslint-disable-next-line @next/next/no-img-element */}
                    <img
                      src={resolveApiUrl(img.image_url)}
                      alt={`Thumb ${img.slide_number}`}
                      className="h-full w-full object-cover"
                    />
                  </button>
                ))}
              </div>
            )}
          </div>

          {/* RIGHT: Tabbed Controls Card */}
          <div className="rounded-2xl border border-slate-200 bg-white lg:col-span-7">
            <div className="grid grid-cols-4 border-b border-slate-200 p-1.5">
              {(
                [
                  { id: "publish", label: "Publish", icon: Send },
                  { id: "schedule", label: "Schedule", icon: CalendarClock },
                  { id: "edit", label: "Edit Slide", icon: Pencil },
                  { id: "caption", label: "Caption", icon: Sparkles },
                ] as const
              ).map(({ id, label, icon: Icon }) => (
                <button
                  key={id}
                  type="button"
                  onClick={() => setPanelTab(id)}
                  className={`flex items-center justify-center gap-1.5 rounded-xl px-2 py-2 text-xs font-medium transition ${
                    panelTab === id
                      ? "bg-indigo-600 text-white shadow-xs"
                      : "text-slate-600 hover:bg-slate-100"
                  }`}
                >
                  <Icon className="h-3.5 w-3.5" />
                  <span className="hidden sm:inline">{label}</span>
                </button>
              ))}
            </div>

            <div className="p-5">
              {panelTab === "publish" && (
                <div className="space-y-4">
                  <div>
                    <h3 className="text-sm font-semibold text-slate-900">
                      Ready to Publish?
                    </h3>
                    <p className="mt-1 text-xs text-slate-500">
                      Publish directly to Instagram, download all slides as a ZIP, or refresh status.
                    </p>
                  </div>
                  <button
                    type="button"
                    onClick={handlePublish}
                    disabled={busyAction !== null || data.images.length === 0}
                    className="inline-flex w-full items-center justify-center gap-2 rounded-xl bg-indigo-600 px-4 py-3 text-sm font-semibold text-white transition hover:bg-indigo-700 disabled:opacity-50"
                  >
                    <Send className="h-4 w-4" />
                    {busyAction === "publish"
                      ? "Publishing..."
                      : "Publish to Instagram Now"}
                  </button>
                  <div className="grid grid-cols-2 gap-3">
                    <a
                      href={getDownloadZipUrl(generationId)}
                      className="inline-flex items-center justify-center gap-2 rounded-xl border border-slate-200 bg-slate-50 px-4 py-2.5 text-sm font-medium text-slate-700 hover:bg-slate-100"
                    >
                      <Download className="h-4 w-4" />
                      Download ZIP
                    </a>
                    <button
                      type="button"
                      onClick={load}
                      className="inline-flex items-center justify-center gap-2 rounded-xl border border-slate-200 bg-slate-50 px-4 py-2.5 text-sm font-medium text-slate-700 hover:bg-slate-100"
                    >
                      <RefreshCw className="h-4 w-4" />
                      Refresh
                    </button>
                  </div>
                  <div className="border-t border-slate-100 pt-4">
                    <button
                      type="button"
                      onClick={handleDelete}
                      disabled={busyAction !== null}
                      className="inline-flex w-full items-center justify-center gap-2 rounded-xl border border-red-200 bg-red-50 px-4 py-2.5 text-xs font-medium text-red-700 hover:bg-red-100 disabled:opacity-50"
                    >
                      <Trash2 className="h-3.5 w-3.5" />
                      Delete Project
                    </button>
                  </div>
                </div>
              )}

              {panelTab === "schedule" && (
                <form onSubmit={handleSchedule} className="space-y-4">
                  <div>
                    <h3 className="text-sm font-semibold text-slate-900">
                      Schedule Publish Time (IST)
                    </h3>
                    <p className="mt-1 text-xs text-slate-500">
                      Choose a future date and time. The background worker will publish it automatically.
                    </p>
                  </div>
                  <input
                    type="datetime-local"
                    value={scheduleInput}
                    onChange={(e) => setScheduleInput(e.target.value)}
                    className="w-full rounded-xl border border-slate-300 px-3.5 py-2.5 text-sm outline-none focus:border-indigo-600 focus:ring-2 focus:ring-indigo-600/15"
                  />
                  <button
                    type="submit"
                    disabled={busyAction !== null || !scheduleInput}
                    className="inline-flex w-full items-center justify-center gap-2 rounded-xl bg-slate-900 px-4 py-2.5 text-sm font-medium text-white hover:bg-indigo-600 disabled:opacity-50"
                  >
                    <CalendarClock className="h-4 w-4" />
                    {busyAction === "schedule" ? "Scheduling..." : "Schedule Story"}
                  </button>
                </form>
              )}

              {panelTab === "edit" && (
                <form onSubmit={handleRegenerateActiveSlide} className="space-y-4">
                  <div>
                    <h3 className="text-sm font-semibold text-slate-900">
                      Edit Slide {activeSlide ? activeSlide.slide_number : ""}
                    </h3>
                    <p className="mt-1 text-xs text-slate-500">
                      Describe what to improve in plain English, or leave blank to regenerate a fresh version.
                    </p>
                  </div>
                  <textarea
                    rows={3}
                    value={slideInstruction}
                    onChange={(e) => setSlideInstruction(e.target.value)}
                    placeholder="e.g. Make headline bolder, increase contrast, keep text shorter"
                    className="w-full rounded-xl border border-slate-300 px-3.5 py-2.5 text-sm outline-none focus:border-indigo-600 focus:ring-2 focus:ring-indigo-600/15"
                  />
                  <button
                    type="submit"
                    disabled={busyAction !== null || !activeSlide}
                    className="inline-flex w-full items-center justify-center gap-2 rounded-xl bg-slate-900 px-4 py-2.5 text-sm font-medium text-white hover:bg-indigo-600 disabled:opacity-50"
                  >
                    <Pencil className="h-4 w-4" />
                    {busyAction === "edit-slide"
                      ? "Updating Slide..."
                      : "Apply Changes"}
                  </button>
                </form>
              )}

              {panelTab === "caption" && (
                <div className="space-y-4">
                  <div>
                    <h3 className="text-sm font-semibold text-slate-900">
                      Instagram Caption
                    </h3>
                    <p className="mt-1 text-xs text-slate-500">
                      Edit manually or ask the AI to rewrite it for Carousels.
                    </p>
                  </div>
                  <textarea
                    rows={5}
                    value={caption}
                    onChange={(e) => setCaption(e.target.value)}
                    placeholder="Write your Instagram caption..."
                    className="w-full rounded-xl border border-slate-300 px-3.5 py-2.5 text-sm outline-none focus:border-indigo-600 focus:ring-2 focus:ring-indigo-600/15"
                  />
                  <button
                    type="button"
                    onClick={handleSaveCaption}
                    disabled={busyAction !== null}
                    className="inline-flex w-full items-center justify-center rounded-xl bg-slate-900 px-4 py-2.5 text-sm font-medium text-white hover:bg-indigo-600 disabled:opacity-50"
                  >
                    {busyAction === "save-caption" ? "Saving..." : "Save Caption"}
                  </button>
                  {data.content_type === "carousel" && (
                    <div className="space-y-2 border-t border-slate-100 pt-4">
                      <input
                        type="text"
                        value={aiCaptionInstruction}
                        onChange={(e) => setAiCaptionInstruction(e.target.value)}
                        placeholder="Rewrite style (e.g. shorter, Hinglish, punchier)"
                        className="w-full rounded-xl border border-slate-300 px-3.5 py-2 text-sm outline-none focus:border-indigo-600"
                      />
                      <button
                        type="button"
                        onClick={handleRewriteCaption}
                        disabled={busyAction !== null}
                        className="inline-flex w-full items-center justify-center gap-2 rounded-xl border border-indigo-200 bg-indigo-50 px-4 py-2 text-sm font-medium text-indigo-700 hover:bg-indigo-100 disabled:opacity-50"
                      >
                        <Sparkles className="h-4 w-4" />
                        {busyAction === "ai-caption"
                          ? "Rewriting..."
                          : "Rewrite Caption with AI"}
                      </button>
                    </div>
                  )}
                </div>
              )}
            </div>
          </div>
        </div>
      )}
    </AppShell>
  );
}

export default function ProjectDetailPage() {
  return (
    <Suspense
      fallback={
        <div className="flex min-h-screen items-center justify-center bg-slate-50 text-sm text-slate-500">
          Loading review studio...
        </div>
      }
    >
      <ProjectDetailContent />
    </Suspense>
  );
}
