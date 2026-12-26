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
  Maximize2,
  Pencil,
  RefreshCw,
  Send,
  Sparkles,
  Trash2,
  X,
} from "lucide-react";
import { AppShell } from "@/components/layout/app-shell";
import { resolveApiUrl } from "@/lib/api/client";
import {
  deleteGeneration,
  editAllCreatorSlides,
  editLearningStory,
  editOrRegenerateSlide,
  getCarouselDraft,
  getDownloadZipUrl,
  getGenerationResults,
  publishToInstagram,
  regenerateLearningStory,
  regenerateSlide,
  renderAutonomousPost,
  renderCarouselSlides,
  repurposeGeneration,
  retryMissingCreatorSlides,
  rewriteCarouselCaption,
  saveGenerationCaption,
  scheduleStory,
} from "@/lib/api/dashboard";
import { useBackgroundJobs } from "@/components/providers/background-jobs-provider";
import { swalConfirm, swalToast } from "@/lib/utils/swal";
import { badgeClass, formatStatusLabel } from "@/lib/utils/format";
import type { GenerationResults } from "@/types/dashboard";

type PanelTab = "edit" | "caption" | "schedule" | "publish";

function ProjectDetailContent() {
  const params = useParams();
  const router = useRouter();
  const { addJob, dismissJob } = useBackgroundJobs();
  const generationId = String(params?.id || "");

  const [data, setData] = useState<GenerationResults | null>(null);
  const [isDraftCarousel, setIsDraftCarousel] = useState(false);
  const [loading, setLoading] = useState(true);
  const [activeSlideIdx, setActiveSlideIdx] = useState(0);
  const [lightboxOpen, setLightboxOpen] = useState(false);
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
      if (
        (generationId.startsWith("car_") ||
          generationId.startsWith("dcar_") ||
          generationId.startsWith("post_")) &&
        res.images.every((img) => !img.image_url)
      ) {
        try {
          const draftInfo = await getCarouselDraft(generationId);
          setIsDraftCarousel(
            draftInfo.approval_status === "awaiting_content_approval"
          );
        } catch {
          setIsDraftCarousel(false);
        }
      } else {
        setIsDraftCarousel(false);
      }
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
    if (!data || isDraftCarousel) return;
    if (data.status === "completed" || data.status === "failed") return;
    const id = setInterval(load, 4000);
    return () => clearInterval(id);
  }, [data, isDraftCarousel, load]);

  const activeSlide = data?.images[activeSlideIdx] ?? null;
  const isStory = data?.content_type === "story";
  const hasAnyRenderedImage = Boolean(
    data?.images.some((img) => Boolean(img.image_url))
  );

  const prevSlide = useCallback(() => {
    if (!data || data.images.length <= 1) return;
    setActiveSlideIdx((i) => (i === 0 ? data.images.length - 1 : i - 1));
  }, [data]);

  const nextSlide = useCallback(() => {
    if (!data || data.images.length <= 1) return;
    setActiveSlideIdx((i) => (i === data.images.length - 1 ? 0 : i + 1));
  }, [data]);

  useEffect(() => {
    if (!lightboxOpen) return;
    function onKeyDown(e: KeyboardEvent) {
      if (e.key === "Escape") setLightboxOpen(false);
      else if (e.key === "ArrowLeft") prevSlide();
      else if (e.key === "ArrowRight") nextSlide();
    }
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [lightboxOpen, prevSlide, nextSlide]);

  useEffect(() => {
    if (isStory && panelTab === "caption") {
      setPanelTab("publish");
    }
  }, [isStory, panelTab]);

  async function handleRenderDraftCarousel() {
    setBusyAction("render-draft");
    setError(null);
    setMessage(null);
    try {
      if (generationId.startsWith("acre_")) {
        await renderAutonomousPost(generationId);
        setMessage("Autonomous AI visuals rendered!");
      } else {
        await renderCarouselSlides(generationId);
        swalToast.success("Carousel slides rendered!");
      }
      setIsDraftCarousel(false);
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to render slides.");
    } finally {
      setBusyAction(null);
    }
  }

  async function handlePublish() {
    const confirmed = await swalConfirm({
      title: "Publish to Instagram?",
      text: "This generation will be published to @iotaacademy.in immediately.",
      confirmText: "Yes, Publish Now",
      variant: "primary",
    });
    if (!confirmed) return;
    setBusyAction("publish");
    setError(null);
    setMessage(null);
    try {
      await publishToInstagram(generationId);
      setMessage("Published to Instagram successfully!");
      swalToast.success("Published to Instagram successfully!");
      await load();
    } catch (err) {
      const msg = err instanceof Error ? err.message : "Publish failed.";
      setError(msg);
      swalToast.error(msg);
    } finally {
      setBusyAction(null);
    }
  }

  async function handleSchedule(e: React.FormEvent) {
    e.preventDefault();
    if (!scheduleInput) {
      const msg = "Please select a date and time.";
      setError(msg);
      swalToast.error(msg);
      return;
    }
    setBusyAction("schedule");
    setError(null);
    setMessage(null);
    try {
      const res = await scheduleStory(generationId, scheduleInput);
      const msg = `Scheduled for ${res.scheduled_publish_at_ist}`;
      setMessage(msg);
      swalToast.success(msg);
      setScheduleInput("");
      await load();
    } catch (err) {
      const msg = err instanceof Error ? err.message : "Failed to schedule.";
      setError(msg);
      swalToast.error(msg);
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
      swalToast.success("Caption saved successfully!");
    } catch (err) {
      const msg = err instanceof Error ? err.message : "Failed to save caption.";
      setError(msg);
      swalToast.error(msg);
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
          "Write a concise, relatable medium-length Instagram caption with relevant hashtags."
      );
      setCaption(res.caption);
      setAiCaptionInstruction("");
      setMessage("Caption updated with AI.");
      swalToast.success("Caption updated with AI!");
    } catch (err) {
      const msg = err instanceof Error ? err.message : "AI caption rewrite failed.";
      setError(msg);
      swalToast.error(msg);
    } finally {
      setBusyAction(null);
    }
  }

  async function handleEditAllSlides() {
    if (!slideInstruction.trim()) {
      const msg = "Please write an instruction to apply to all slides.";
      setError(msg);
      swalToast.error(msg);
      return;
    }
    const slideCount = data?.images?.length ?? 0;
    const confirmed = await swalConfirm({
      title: `Edit all ${slideCount} slides?`,
      text: "This will regenerate every slide using your instruction and incur AI image cost.",
      confirmText: `Yes, Edit All ${slideCount}`,
      variant: "primary",
    });
    if (!confirmed) return;
    setBusyAction("edit-all");
    setError(null);
    setMessage(null);
    try {
      const res = await editAllCreatorSlides(generationId, slideInstruction);
      setSlideInstruction("");
      const msg = `Updated all ${res.updated_count} slides!`;
      setMessage(msg);
      swalToast.success(msg);
      await load();
    } catch (err) {
      const msg = err instanceof Error ? err.message : "Bulk slide edit failed.";
      setError(msg);
      swalToast.error(msg);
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
      if (generationId.startsWith("learn_")) {
        const res = slideInstruction.trim()
          ? await editLearningStory(generationId, slideInstruction)
          : await regenerateLearningStory(generationId);
        setSlideInstruction("");
        if (res.generation_id && res.generation_id !== generationId) {
          swalToast.success("Learning Story updated successfully!");
          router.push(`/projects/${res.generation_id}`);
          return;
        }
        swalToast.success("Learning Story updated successfully!");
        await load();
      } else if (generationId.startsWith("acre_")) {
        const res = await editOrRegenerateSlide(
          generationId,
          activeSlide.slide_number,
          slideInstruction
        );
        setSlideInstruction("");
        const itemLabel = isStory
          ? "Story"
          : (data?.images?.length ?? 0) === 1
            ? "Post image"
            : `Carousel slide ${activeSlide.slide_number}`;
        if (res.qc_status === "needs_review" && res.qc_issues.length > 0) {
          swalToast.info(
            `${itemLabel} updated (Needs Review: ${res.qc_issues.join("; ")})`
          );
        } else if (res.qc_status === "qc_skipped") {
          swalToast.info(
            `${itemLabel} updated (Quality check skipped — please review visually).`
          );
        } else {
          swalToast.success(`${itemLabel} updated successfully!`);
        }
        await load();
      } else {
        await regenerateSlide(
          generationId,
          activeSlide.slide_number,
          slideInstruction
        );
        const itemLabel = isStory
          ? "Story"
          : (data?.images?.length ?? 0) === 1
            ? "Post image"
            : `Carousel slide ${activeSlide.slide_number}`;
        addJob(generationId, `Update ${itemLabel}`, `Updating ${itemLabel}...`);
        swalToast.info(`${itemLabel} update started in background!`);
        setSlideInstruction("");
        await load();
      }
    } catch (err) {
      const msg = err instanceof Error ? err.message : "Slide update failed.";
      setError(msg);
      swalToast.error(msg);
    } finally {
      setBusyAction(null);
    }
  }

  async function handleRepurpose() {
    setBusyAction("repurpose");
    setError(null);
    setMessage(null);
    try {
      const res = await repurposeGeneration(generationId);
      const msg =
        "Repurposed into an autonomous post plan! Opening Review Studio...";
      setMessage(msg);
      swalToast.success(msg);
      router.push(`/projects/${res.generation_id}`);
    } catch (err) {
      const msg =
        err instanceof Error ? err.message : "Failed to repurpose story.";
      setError(msg);
      swalToast.error(msg);
    } finally {
      setBusyAction(null);
    }
  }

  async function handleRetryMissingSlides() {
    const completedCount = (data?.images || []).filter(
      (img) => Boolean(img.image_url)
    ).length;
    const missing = Math.max(
      0,
      (data?.image_count ?? 0) - completedCount,
      (data?.images || []).filter((img) => !img.image_url).length
    );
    if (missing === 0) return;
    const confirmed = await swalConfirm({
      title: `Retry ${missing} missing slide(s)?`,
      text: "Only the pending/failed slides will run in the background using saved references.",
      confirmText: `Yes, Retry ${missing}`,
      variant: "primary",
    });
    if (!confirmed) return;
    setBusyAction("retry-missing");
    try {
      const res = await retryMissingCreatorSlides(generationId);
      if (res.missing_count > 0) {
        addJob(
          generationId,
          `Retry ${res.missing_count} slide(s)`,
          `Retrying ${res.missing_count} missing slide(s)`
        );
        swalToast.info(
          `Retrying ${res.missing_count} missing slide(s) in background!`
        );
        await load();
      } else {
        swalToast.success("All slides are already completed.");
      }
    } catch (err) {
      swalToast.error(
        err instanceof Error ? err.message : "Failed to start retry."
      );
    } finally {
      setBusyAction(null);
    }
  }

  async function handleDelete() {
    const confirmed = await swalConfirm({
      title: "Delete this project?",
      text: "This project and all its slides will be permanently removed.",
      confirmText: "Yes, Delete Project",
      variant: "danger",
    });
    if (!confirmed) return;
    setBusyAction("delete");
    try {
      await deleteGeneration(generationId);
      dismissJob(generationId);
      swalToast.success("Project deleted.");
      router.replace("/projects");
    } catch (err) {
      const msg = err instanceof Error ? err.message : "Delete failed.";
      setError(msg);
      swalToast.error(msg);
    } finally {
      setBusyAction(null);
    }
  }

  const statusMeta = formatStatusLabel(data?.ig_publish_status || data?.status);

  return (
    <AppShell
      title="Review Studio"
      subtitle={data?.original_input || generationId}
    >
      <div className="relative">
        <div className="mb-4 lg:absolute lg:left-0 lg:top-0 lg:mb-0">
          <Link
            href="/projects"
            className="inline-flex items-center gap-1.5 rounded-xl border border-slate-200 bg-white px-3.5 py-2 text-sm font-medium text-slate-700 shadow-2xs transition hover:bg-slate-50"
          >
            <ArrowLeft className="h-4 w-4" />
            Library
          </Link>
        </div>
        {error && !data && (
        <div className="mb-4 rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700">
          {error}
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
              {isDraftCarousel ? (
                <div className="flex h-[320px] flex-col items-center justify-center gap-3 p-6 text-center">
                  <Sparkles className="h-6 w-6 text-indigo-600" />
                  <div>
                    <p className="text-sm font-semibold text-slate-800">
                      Carousel Script Draft
                    </p>
                    <p className="mt-1 text-xs text-slate-500">
                      Slides have not been rendered yet. Click below to generate all 10 PNGs.
                    </p>
                  </div>
                  <button
                    type="button"
                    onClick={handleRenderDraftCarousel}
                    disabled={busyAction !== null}
                    className="inline-flex items-center gap-1.5 rounded-xl bg-indigo-600 px-4 py-2 text-xs font-semibold text-white hover:bg-indigo-700 disabled:opacity-50"
                  >
                    {busyAction === "render-draft" ? (
                      <Loader2 className="h-3.5 w-3.5 animate-spin" />
                    ) : (
                      <Sparkles className="h-3.5 w-3.5" />
                    )}
                    {busyAction === "render-draft"
                      ? "Rendering Slides..."
                      : "Approve & Generate 10 Slides"}
                  </button>
                </div>
              ) : !activeSlide || !activeSlide.image_url ? (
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
                <div className="group relative overflow-hidden">
                  <div
                    className="flex transition-transform duration-300 ease-out"
                    style={{
                      transform: `translateX(-${activeSlideIdx * 100}%)`,
                    }}
                  >
                    {data.images.map((img) => (
                      <div key={img.image_id} className="w-full shrink-0">
                        {img.image_url ? (
                          <button
                            type="button"
                            onClick={() => setLightboxOpen(true)}
                            title="Click to view full image"
                            className="block w-full cursor-zoom-in focus:outline-none"
                          >
                            {/* eslint-disable-next-line @next/next/no-img-element */}
                            <img
                              src={resolveApiUrl(img.image_url)}
                              alt={`Slide ${img.slide_number}`}
                              className="mx-auto max-h-[380px] w-full object-contain p-2"
                            />
                          </button>
                        ) : (
                          <div className="flex h-[320px] items-center justify-center text-xs text-slate-400">
                            Slide {img.slide_number} pending...
                          </div>
                        )}
                      </div>
                    ))}
                  </div>
                  <span className="pointer-events-none absolute right-2.5 top-2.5 inline-flex items-center gap-1 rounded-full bg-slate-900/75 px-2.5 py-1 text-[10px] font-medium text-white opacity-0 transition group-hover:opacity-100">
                    <Maximize2 className="h-3 w-3" /> Full view
                  </span>
                  {data.images.length > 1 && (
                    <>
                      <button
                        type="button"
                        aria-label="Previous slide"
                        onClick={(e) => {
                          e.stopPropagation();
                          prevSlide();
                        }}
                        className="absolute left-2 top-1/2 -translate-y-1/2 rounded-full bg-white/95 p-2 text-slate-800 shadow-sm transition hover:scale-105 hover:bg-white"
                      >
                        <ChevronLeft className="h-4 w-4" />
                      </button>
                      <button
                        type="button"
                        aria-label="Next slide"
                        onClick={(e) => {
                          e.stopPropagation();
                          nextSlide();
                        }}
                        className="absolute right-2 top-1/2 -translate-y-1/2 rounded-full bg-white/95 p-2 text-slate-800 shadow-sm transition hover:scale-105 hover:bg-white"
                      >
                        <ChevronRight className="h-4 w-4" />
                      </button>
                    </>
                  )}
                </div>
              )}
            </div>

            {data.images.length > 1 && hasAnyRenderedImage && (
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
                    {img.image_url ? (
                      // eslint-disable-next-line @next/next/no-img-element
                      <img
                        src={resolveApiUrl(img.image_url)}
                        alt={`Thumb ${img.slide_number}`}
                        className="h-full w-full object-cover"
                      />
                    ) : (
                      <div className="flex h-full w-full items-center justify-center bg-slate-100 text-[10px] text-slate-400">
                        {img.slide_number}
                      </div>
                    )}
                  </button>
                ))}
              </div>
            )}
          </div>

          {/* RIGHT: Tabbed Controls Card */}
          <div className="rounded-2xl border border-slate-200 bg-white lg:col-span-7">
            <div
              className={`grid border-b border-slate-200 p-1.5 ${
                isStory ? "grid-cols-3" : "grid-cols-4"
              }`}
            >
              {(
                [
                  { id: "publish", label: "Publish", icon: Send },
                  { id: "schedule", label: "Schedule", icon: CalendarClock },
                  {
                    id: "edit",
                    label: isStory
                      ? "Edit Story"
                      : (data?.images?.length ?? 0) === 1
                        ? "Edit Post"
                        : "Edit Slide",
                    icon: Pencil,
                  },
                  ...(!isStory
                    ? [{ id: "caption" as const, label: "Caption", icon: Sparkles }]
                    : []),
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
                  {(() => {
                    const completedCount = (data?.images || []).filter(
                      (img) => Boolean(img.image_url)
                    ).length;
                    const missingCount = Math.max(
                      0,
                      (data?.image_count ?? 0) - completedCount,
                      (data?.images || []).filter((img) => !img.image_url).length
                    );
                    return (
                      <>
                        {missingCount > 0 && data?.status !== "processing" && (
                          <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-amber-200 bg-amber-50 px-3.5 py-2.5">
                            <p className="text-xs font-semibold text-amber-900">
                              {missingCount} slide(s) still missing or failed.
                            </p>
                            <button
                              type="button"
                              onClick={handleRetryMissingSlides}
                              disabled={busyAction !== null}
                              className="inline-flex items-center gap-1.5 rounded-lg bg-amber-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-amber-700 disabled:opacity-60"
                            >
                              {busyAction === "retry-missing" ? (
                                <Loader2 className="h-3.5 w-3.5 animate-spin" />
                              ) : (
                                <RefreshCw className="h-3.5 w-3.5" />
                              )}
                              Retry Missing
                            </button>
                          </div>
                        )}
                        {!isStory && completedCount > 10 && (
                          <div className="rounded-xl border border-indigo-200 bg-indigo-50/80 px-3.5 py-2.5 text-xs text-indigo-900">
                            Instagram allows a maximum of <strong>10 slides</strong> per single carousel post. Download ZIP to post all <strong>{completedCount}</strong> slides manually.
                          </div>
                        )}
                      </>
                    );
                  })()}
                  <div>
                    <h3 className="text-sm font-semibold text-slate-900">
                      Ready to Publish?
                    </h3>
                    <p className="mt-1 text-xs text-slate-500">
                      {isStory
                        ? "Publish directly to Instagram, download the Story image, or delete this project."
                        : "Publish directly to Instagram, download all slides as a ZIP, or delete this project."}
                    </p>
                  </div>
                  <button
                    type="button"
                    onClick={handlePublish}
                    disabled={busyAction !== null || !hasAnyRenderedImage}
                    className="inline-flex w-full items-center justify-center gap-2 rounded-xl bg-indigo-600 px-4 py-3 text-sm font-semibold text-white transition hover:bg-indigo-700 disabled:opacity-50"
                  >
                    <Send className="h-4 w-4" />
                    {busyAction === "publish"
                      ? "Publishing..."
                      : "Publish to Instagram Now"}
                  </button>
                  <div className="grid grid-cols-2 gap-3">
                    {isStory ? (
                      activeSlide?.image_id ? (
                        <a
                          href={resolveApiUrl(
                            `/api/images/${encodeURIComponent(activeSlide.image_id)}?download=true`
                          )}
                          download
                          className="inline-flex items-center justify-center gap-2 rounded-xl border border-slate-200 bg-slate-50 px-4 py-2.5 text-sm font-medium text-slate-700 hover:bg-slate-100"
                        >
                          <Download className="h-4 w-4" />
                          Download
                        </a>
                      ) : (
                        <button
                          type="button"
                          disabled
                          className="inline-flex items-center justify-center gap-2 rounded-xl border border-slate-200 bg-slate-50 px-4 py-2.5 text-sm font-medium text-slate-400 opacity-60"
                        >
                          <Download className="h-4 w-4" />
                          Download
                        </button>
                      )
                    ) : (
                      <a
                        href={getDownloadZipUrl(generationId)}
                        className="inline-flex items-center justify-center gap-2 rounded-xl border border-slate-200 bg-slate-50 px-4 py-2.5 text-sm font-medium text-slate-700 hover:bg-slate-100"
                      >
                        <Download className="h-4 w-4" />
                        Download ZIP
                      </a>
                    )}
                    <button
                      type="button"
                      onClick={handleDelete}
                      disabled={busyAction !== null}
                      className="inline-flex items-center justify-center gap-2 rounded-xl border border-red-200 bg-red-50 px-4 py-2.5 text-sm font-medium text-red-700 hover:bg-red-100 disabled:opacity-50"
                    >
                      <Trash2 className="h-4 w-4" />
                      Delete Project
                    </button>
                  </div>
                  {isStory && (
                    <div className="border-t border-slate-100 pt-4">
                      <div className="space-y-2">
                        <p className="text-[11px] font-semibold uppercase tracking-wide text-slate-500">
                          1-Click Repurpose
                        </p>
                        <button
                          type="button"
                          onClick={handleRepurpose}
                          disabled={busyAction !== null}
                          className="inline-flex w-full items-center justify-center gap-1.5 rounded-xl border border-indigo-200 bg-indigo-50 px-3 py-2 text-xs font-semibold text-indigo-700 hover:bg-indigo-100 disabled:opacity-50"
                        >
                          <Sparkles className="h-3.5 w-3.5" />
                          {busyAction === "repurpose"
                            ? "Repurposing..."
                            : "Repurpose with AI"}
                        </button>
                      </div>
                    </div>
                  )}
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
                    {busyAction === "schedule"
                      ? "Scheduling..."
                      : isStory
                        ? "Schedule Story"
                        : (data?.images?.length ?? 0) === 1
                          ? "Schedule Post"
                          : "Schedule Carousel"}
                  </button>
                </form>
              )}

              {panelTab === "edit" && (
                <form onSubmit={handleRegenerateActiveSlide} className="space-y-4">
                  <div>
                    <h3 className="text-sm font-semibold text-slate-900">
                      {isStory
                        ? "Edit Story"
                        : (data?.images?.length ?? 0) === 1
                          ? "Edit Post"
                          : `Edit Slide ${activeSlide ? activeSlide.slide_number : ""}`}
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
                  {generationId.startsWith("acre_") &&
                    data &&
                    data.images.length > 1 && (
                      <button
                        type="button"
                        onClick={handleEditAllSlides}
                        disabled={busyAction !== null || !slideInstruction.trim()}
                        className="inline-flex w-full items-center justify-center gap-2 rounded-xl border border-indigo-200 bg-indigo-50 px-4 py-2.5 text-sm font-semibold text-indigo-700 hover:bg-indigo-100 disabled:opacity-50"
                      >
                        <Sparkles className="h-4 w-4" />
                        {busyAction === "edit-all"
                          ? "Updating All Slides..."
                          : `Apply to All ${data.images.length} Slides`}
                      </button>
                    )}
                </form>
              )}

              {!isStory && panelTab === "caption" && (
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
                    className="inline-flex w-full items-center justify-center gap-2 rounded-xl bg-slate-900 px-4 py-2.5 text-sm font-medium text-white hover:bg-indigo-600 disabled:opacity-60"
                  >
                    {busyAction === "save-caption" && (
                      <Loader2 className="h-4 w-4 animate-spin" />
                    )}
                    {busyAction === "save-caption" ? "Saving..." : "Save Caption"}
                  </button>
                  {data.content_type === "carousel" && (
                    <div className="space-y-2 border-t border-slate-100 pt-4">
                      <input
                        type="text"
                        value={aiCaptionInstruction}
                        onChange={(e) => setAiCaptionInstruction(e.target.value)}
                        placeholder="Style note (e.g. shorter, Hinglish, punchier)"
                        className="w-full rounded-xl border border-slate-300 px-3.5 py-2 text-sm outline-none focus:border-indigo-600"
                      />
                      <button
                        type="button"
                        onClick={handleRewriteCaption}
                        disabled={busyAction !== null}
                        className="inline-flex w-full items-center justify-center gap-2 rounded-xl border border-indigo-200 bg-indigo-50 px-4 py-2.5 text-sm font-medium text-indigo-700 hover:bg-indigo-100 disabled:opacity-60"
                      >
                        {busyAction === "ai-caption" ? (
                          <Loader2 className="h-4 w-4 animate-spin" />
                        ) : (
                          <Sparkles className="h-4 w-4" />
                        )}
                        {busyAction === "ai-caption"
                          ? caption.trim()
                            ? "Rewriting Caption..."
                            : "Generating Caption..."
                          : caption.trim()
                            ? "Rewrite Caption with AI"
                            : "Generate Caption with AI"}
                      </button>
                    </div>
                  )}
                </div>
              )}
            </div>
          </div>
        </div>
      )}

      {/* Full Image Lightbox Modal */}
      {lightboxOpen && activeSlide?.image_url && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/85 p-4 backdrop-blur-xs"
          onClick={() => setLightboxOpen(false)}
        >
          <button
            type="button"
            aria-label="Close full view"
            onClick={() => setLightboxOpen(false)}
            className="absolute right-4 top-4 rounded-full bg-white/15 p-2 text-white transition hover:bg-white/25"
          >
            <X className="h-5 w-5" />
          </button>

          {data && data.images.length > 1 && (
            <>
              <button
                type="button"
                aria-label="Previous slide"
                onClick={(e) => {
                  e.stopPropagation();
                  prevSlide();
                }}
                className="absolute left-4 top-1/2 -translate-y-1/2 rounded-full bg-white/15 p-3 text-white transition hover:scale-105 hover:bg-white/25"
              >
                <ChevronLeft className="h-6 w-6" />
              </button>
              <button
                type="button"
                aria-label="Next slide"
                onClick={(e) => {
                  e.stopPropagation();
                  nextSlide();
                }}
                className="absolute right-4 top-1/2 -translate-y-1/2 rounded-full bg-white/15 p-3 text-white transition hover:scale-105 hover:bg-white/25"
              >
                <ChevronRight className="h-6 w-6" />
              </button>
            </>
          )}

          <div
            className="relative flex max-h-[90vh] w-full max-w-2xl flex-col items-center overflow-hidden"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="w-full overflow-hidden rounded-xl">
              <div
                className="flex transition-transform duration-300 ease-out"
                style={{
                  transform: `translateX(-${activeSlideIdx * 100}%)`,
                }}
              >
                {(data?.images || []).map((img) => (
                  <div
                    key={img.image_id}
                    className="flex w-full shrink-0 items-center justify-center"
                  >
                    {img.image_url ? (
                      // eslint-disable-next-line @next/next/no-img-element
                      <img
                        src={resolveApiUrl(img.image_url)}
                        alt={`Slide ${img.slide_number}`}
                        className="max-h-[84vh] w-auto rounded-xl object-contain shadow-2xl"
                      />
                    ) : (
                      <div className="flex h-[50vh] items-center justify-center text-sm text-white/60">
                        Slide {img.slide_number} pending...
                      </div>
                    )}
                  </div>
                ))}
              </div>
            </div>
            {data && data.images.length > 1 && (
              <p className="mt-3 rounded-full bg-white/15 px-3.5 py-1 text-xs font-medium text-white">
                Slide {activeSlideIdx + 1} / {data.images.length}
              </p>
            )}
          </div>
        </div>
      )}
      </div>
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
