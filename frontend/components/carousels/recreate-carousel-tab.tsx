"use client";

import React, { useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import {
  ArrowLeft,
  ArrowRight,
  GripVertical,
  ImagePlus,
  Loader2,
  Sparkles,
  User,
  X,
  ZoomIn,
} from "lucide-react";
import { useToast } from "@/components/ui/toast";
import { useBackgroundJobs } from "@/components/providers/background-jobs-provider";
import { recreateCarousel } from "@/lib/api/dashboard";

interface SlideDraft {
  id: string;
  file: File;
  previewUrl: string;
  note: string;
}

const DEFAULT_BRAND_RULE =
  "Adapt the creator handle/signature area to display @iotaacademy.in matching the exact same font style, color, size, and placement.";

export function RecreateCarouselTab() {
  const router = useRouter();
  const { showToast } = useToast();
  const { addJob } = useBackgroundJobs();
  const slidesInputRef = useRef<HTMLInputElement | null>(null);
  const personInputRef = useRef<HTMLInputElement | null>(null);

  const [slides, setSlides] = useState<SlideDraft[]>([]);
  const [personFile, setPersonFile] = useState<File | null>(null);
  const [personPreview, setPersonPreview] = useState<string | null>(null);
  const [applyPersonTo, setApplyPersonTo] = useState<"cover" | "all" | "none">("cover");
  const [brandRule, setBrandRule] = useState(DEFAULT_BRAND_RULE);
  const [caption, setCaption] = useState("");
  const [submitting, setSubmitting] = useState(false);

  // Drag & Drop state
  const [dragIdx, setDragIdx] = useState<number | null>(null);
  const [dragOverIdx, setDragOverIdx] = useState<number | null>(null);

  // Zoom Lightbox state
  const [zoomedSlide, setZoomedSlide] = useState<{ url: string; num: number } | null>(null);

  const slidesRef = useRef(slides);
  slidesRef.current = slides;
  const personPreviewRef = useRef(personPreview);
  personPreviewRef.current = personPreview;

  useEffect(() => {
    return () => {
      for (const s of slidesRef.current) URL.revokeObjectURL(s.previewUrl);
      if (personPreviewRef.current) URL.revokeObjectURL(personPreviewRef.current);
    };
  }, []);

  useEffect(() => {
    if (!zoomedSlide) return;
    function onKey(e: KeyboardEvent) {
      if (e.key === "Escape") setZoomedSlide(null);
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [zoomedSlide]);

  function handleAddSlides(e: React.ChangeEvent<HTMLInputElement>) {
    const picked = Array.from(e.target.files ?? []);
    if (slidesInputRef.current) slidesInputRef.current.value = "";
    if (picked.length === 0) return;

    const remaining = 20 - slides.length;
    if (remaining <= 0) {
      showToast("Maximum 20 slides allowed per Carousel Recreate.", "error");
      return;
    }
    const sorted = [...picked].sort((a, b) =>
      a.name.localeCompare(b.name, undefined, { numeric: true, sensitivity: "base" })
    );
    const added = sorted.slice(0, remaining).map((file, idx) => ({
      id: `${Date.now()}_${idx}_${file.name}`,
      file,
      previewUrl: URL.createObjectURL(file),
      note: "",
    }));
    setSlides((prev) => [...prev, ...added]);
    if (picked.length > remaining) {
      showToast(`Added ${remaining} slides (max 20 total).`, "info");
    }
  }

  function reorderSlides(fromIdx: number, toIdx: number) {
    if (fromIdx === toIdx || fromIdx < 0 || toIdx < 0) return;
    setSlides((prev) => {
      if (toIdx >= prev.length) return prev;
      const copy = [...prev];
      const [item] = copy.splice(fromIdx, 1);
      copy.splice(toIdx, 0, item);
      return copy;
    });
  }

  function moveSlide(index: number, delta: -1 | 1) {
    reorderSlides(index, index + delta);
  }

  function handleDrop(targetIdx: number) {
    if (dragIdx !== null && dragIdx !== targetIdx) {
      reorderSlides(dragIdx, targetIdx);
    }
    setDragIdx(null);
    setDragOverIdx(null);
  }

  function removeSlide(id: string) {
    setSlides((prev) => {
      const found = prev.find((s) => s.id === id);
      if (found) URL.revokeObjectURL(found.previewUrl);
      return prev.filter((s) => s.id !== id);
    });
  }

  function handlePersonPick(e: React.ChangeEvent<HTMLInputElement>) {
    const f = e.target.files?.[0];
    if (personInputRef.current) personInputRef.current.value = "";
    if (!f) return;
    if (personPreview) URL.revokeObjectURL(personPreview);
    setPersonFile(f);
    setPersonPreview(URL.createObjectURL(f));
  }

  function clearPerson() {
    if (personPreview) URL.revokeObjectURL(personPreview);
    setPersonFile(null);
    setPersonPreview(null);
  }

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (slides.length === 0) {
      showToast("Please upload at least 1 carousel slide.", "error");
      return;
    }
    setSubmitting(true);
    try {
      const res = await recreateCarousel({
        slides: slides.map((s) => s.file),
        person_image: personFile,
        apply_person_to: personFile ? applyPersonTo : "none",
        global_branding_rule: brandRule,
        slide_instructions: slides.map((s) => s.note),
        caption,
      });
      if (res.status === "processing") {
        const count = res.total_slides || slides.length;
        addJob(
          res.generation_id,
          `Recreate Carousel (${count} slides)`,
          `Queued 0/${count} slides`
        );
        showToast(
          `Recreating ${count} slide(s) in background — you can explore freely!`,
          "info"
        );
        router.push(`/projects/${res.generation_id}`);
      } else if (res.failed_count && res.failed_count > 0) {
        showToast(
          `Recreated ${res.rendered_count} slide(s). ${res.failed_count} failed and can be retried.`,
          "info"
        );
        router.push(`/projects/${res.generation_id}`);
      } else {
        showToast(`Recreated ${res.rendered_count} slide(s) successfully!`, "success");
        router.push(`/projects/${res.generation_id}`);
      }
    } catch (err) {
      showToast(
        err instanceof Error ? err.message : "Carousel recreate failed.",
        "error"
      );
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <>
      <form
        onSubmit={handleSubmit}
        className="space-y-5 rounded-2xl border border-slate-200 bg-white p-5"
      >
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="text-lg font-bold text-slate-950">
              Recreate Carousel (1–20 Slides)
            </h2>
            <p className="mt-0.5 text-sm text-slate-700">
              Drag &amp; drop cards to reorder. Click any image to zoom full screen.
            </p>
          </div>
          <div className="flex items-center gap-2">
            <input
              ref={slidesInputRef}
              type="file"
              multiple
              accept="image/png,image/jpeg,image/webp"
              onChange={handleAddSlides}
              className="hidden"
            />
            <button
              type="button"
              disabled={slides.length >= 20 || submitting}
              onClick={() => slidesInputRef.current?.click()}
              className="inline-flex items-center gap-1.5 rounded-xl border border-slate-300 bg-slate-50 px-4 py-2 text-sm font-semibold text-slate-950 hover:bg-slate-100 disabled:opacity-50"
            >
              <ImagePlus className="h-4 w-4 text-indigo-600" />
              Add Slides ({slides.length}/20)
            </button>
          </div>
        </div>

        {/* Global Branding Rule */}
        <div>
          <label className="mb-1.5 block text-sm font-semibold text-slate-950">
            Global Branding Rule (Applied to All Slides)
          </label>
          <input
            type="text"
            value={brandRule}
            disabled={submitting}
            onChange={(e) => setBrandRule(e.target.value)}
            className="w-full rounded-xl border border-slate-300 bg-white px-3.5 py-2.5 text-sm font-medium text-slate-950 outline-none focus:border-indigo-600 focus:ring-2 focus:ring-indigo-600/15 disabled:opacity-60"
          />
        </div>

        {/* Optional Person Swap */}
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-slate-300 bg-slate-50/70 p-3.5">
          <div className="flex items-center gap-3">
            <input
              ref={personInputRef}
              type="file"
              accept="image/png,image/jpeg,image/webp"
              onChange={handlePersonPick}
              className="hidden"
            />
            {personPreview ? (
              /* eslint-disable-next-line @next/next/no-img-element */
              <img
                src={personPreview}
                alt="Replacement person"
                onClick={() => setZoomedSlide({ url: personPreview, num: 0 })}
                className="h-11 w-11 cursor-zoom-in rounded-lg border border-slate-300 object-cover"
              />
            ) : (
              <div className="flex h-11 w-11 items-center justify-center rounded-lg border border-dashed border-slate-400 bg-white text-slate-600">
                <User className="h-5 w-5" />
              </div>
            )}
            <div>
              <p className="text-sm font-semibold text-slate-950">
                Optional Person / Mascot Photo
              </p>
              <p className="text-xs text-slate-700">
                Swap the character on Slide 1 or all slides cleanly.
              </p>
            </div>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            {personFile && (
              <>
                <select
                  value={applyPersonTo}
                  disabled={submitting}
                  onChange={(e) =>
                    setApplyPersonTo(e.target.value as "cover" | "all" | "none")
                  }
                  className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-sm font-medium text-slate-950"
                >
                  <option value="cover">Cover Slide Only</option>
                  <option value="all">All Slides</option>
                </select>
                <button
                  type="button"
                  disabled={submitting}
                  onClick={clearPerson}
                  className="rounded-lg border border-slate-300 bg-white p-1.5 text-slate-700 hover:text-red-600"
                >
                  <X className="h-4 w-4" />
                </button>
              </>
            )}
            <button
              type="button"
              disabled={submitting}
              onClick={() => personInputRef.current?.click()}
              className="rounded-lg border border-slate-300 bg-white px-3.5 py-2 text-sm font-semibold text-slate-950 hover:bg-slate-100 disabled:opacity-50"
            >
              {personFile ? "Change Person" : "Upload Person"}
            </button>
          </div>
        </div>

        {/* Compact Draggable 4:5 Slides Grid */}
        {slides.length === 0 ? (
          <div className="rounded-2xl border border-dashed border-slate-300 bg-slate-50/50 p-10 text-center">
            <ImagePlus className="mx-auto mb-2 h-7 w-7 text-slate-400" />
            <p className="text-sm font-semibold text-slate-800">
              Drop or upload 1–20 carousel slides
            </p>
            <p className="mt-1 text-xs text-slate-500">
              Leave per-slide note blank for clean same-to-same recreate with your @iotaacademy.in branding.
            </p>
          </div>
        ) : (
          <div className="grid grid-cols-2 gap-2.5 sm:grid-cols-3 md:grid-cols-4 lg:grid-cols-5">
            {slides.map((s, idx) => {
              const isDragging = dragIdx === idx;
              const isOver = dragOverIdx === idx && dragIdx !== idx;
              return (
                <div
                  key={s.id}
                  draggable
                  onDragStart={() => setDragIdx(idx)}
                  onDragOver={(e) => {
                    e.preventDefault();
                    if (dragOverIdx !== idx) setDragOverIdx(idx);
                  }}
                  onDragLeave={() => {
                    if (dragOverIdx === idx) setDragOverIdx(null);
                  }}
                  onDrop={(e) => {
                    e.preventDefault();
                    handleDrop(idx);
                  }}
                  onDragEnd={() => {
                    setDragIdx(null);
                    setDragOverIdx(null);
                  }}
                  className={`flex flex-col rounded-xl border bg-slate-50/50 p-2 transition select-none ${
                    isDragging
                      ? "scale-[0.98] border-indigo-400 opacity-50"
                      : isOver
                        ? "border-indigo-500 ring-2 ring-indigo-500/30"
                        : "border-slate-200 hover:border-slate-300"
                  }`}
                >
                  <div className="mb-1.5 flex items-center justify-between gap-1">
                    <span
                      className="inline-flex cursor-grab items-center gap-0.5 rounded-full bg-slate-900 px-2 py-0.5 text-[10px] font-bold text-white active:cursor-grabbing"
                      title="Drag to reorder"
                    >
                      <GripVertical className="h-3 w-3 opacity-75" />
                      {idx + 1}
                    </span>
                    <div className="flex items-center gap-0.5">
                      <button
                        type="button"
                        disabled={idx === 0}
                        onClick={() => moveSlide(idx, -1)}
                        className="rounded border border-slate-200 bg-white p-0.5 text-slate-600 hover:bg-slate-100 disabled:opacity-30"
                        title="Move left"
                      >
                        <ArrowLeft className="h-2.5 w-2.5" />
                      </button>
                      <button
                        type="button"
                        disabled={idx === slides.length - 1}
                        onClick={() => moveSlide(idx, 1)}
                        className="rounded border border-slate-200 bg-white p-0.5 text-slate-600 hover:bg-slate-100 disabled:opacity-30"
                        title="Move right"
                      >
                        <ArrowRight className="h-2.5 w-2.5" />
                      </button>
                      <button
                        type="button"
                        onClick={() => removeSlide(s.id)}
                        className="rounded border border-slate-200 bg-white p-0.5 text-slate-400 hover:text-red-600"
                        title="Remove"
                      >
                        <X className="h-2.5 w-2.5" />
                      </button>
                    </div>
                  </div>

                  {/* Clickable 4:5 Image Preview (Zoom on Click) */}
                  <button
                    type="button"
                    onClick={() => setZoomedSlide({ url: s.previewUrl, num: idx + 1 })}
                    className="group relative mb-1.5 w-full overflow-hidden rounded-lg border border-slate-200 bg-white focus:outline-none focus:ring-2 focus:ring-indigo-500"
                    title="Click to zoom"
                  >
                    {/* eslint-disable-next-line @next/next/no-img-element */}
                    <img
                      src={s.previewUrl}
                      alt={`Slide ${idx + 1}`}
                      draggable={false}
                      className="aspect-[4/5] w-full object-cover transition group-hover:scale-[1.03]"
                    />
                    <span className="pointer-events-none absolute inset-0 flex items-center justify-center bg-slate-900/0 transition group-hover:bg-slate-900/25">
                      <ZoomIn className="h-5 w-5 text-white opacity-0 drop-shadow transition group-hover:opacity-100" />
                    </span>
                  </button>

                  <input
                    type="text"
                    value={s.note}
                    disabled={submitting}
                    onChange={(e) =>
                      setSlides((prev) =>
                        prev.map((it) =>
                          it.id === s.id ? { ...it, note: e.target.value } : it
                        )
                      )
                    }
                    placeholder="Edit note (optional)"
                    className="w-full rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs font-medium text-slate-950 placeholder:text-slate-500 outline-none focus:border-indigo-600 focus:ring-2 focus:ring-indigo-600/15 disabled:opacity-60"
                  />
                </div>
              );
            })}
          </div>
        )}

        {/* Optional Caption + Submit */}
        <div className="space-y-2 border-t border-slate-200 pt-4">
          <label className="block text-sm font-semibold text-slate-950">
            Optional Caption
          </label>
          <div className="flex flex-col gap-3 sm:flex-row sm:items-center">
            <input
              type="text"
              value={caption}
              disabled={submitting}
              onChange={(e) => setCaption(e.target.value)}
              placeholder="Leave blank to auto-generate medium caption from slides"
              className="flex-1 rounded-xl border border-slate-300 bg-white px-3.5 py-2.5 text-sm font-medium text-slate-950 placeholder:text-slate-500 outline-none focus:border-indigo-600 focus:ring-2 focus:ring-indigo-600/15 disabled:opacity-60"
            />
            <button
              type="submit"
              disabled={submitting || slides.length === 0}
              className="inline-flex shrink-0 items-center justify-center gap-2 rounded-xl bg-indigo-600 px-6 py-2.5 text-sm font-semibold text-white shadow-xs transition hover:bg-indigo-700 disabled:cursor-wait disabled:opacity-75"
            >
              {submitting ? (
                <Loader2 className="h-4 w-4 animate-spin" />
              ) : (
                <Sparkles className="h-4 w-4" />
              )}
              {submitting
                ? `Recreating ${slides.length} Slide(s)...`
                : `Recreate ${slides.length || ""} Slide Carousel`}
            </button>
          </div>
        </div>
      </form>

      {/* Full-Screen Zoom Lightbox Modal */}
      {zoomedSlide && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/80 p-4 backdrop-blur-xs"
          onClick={() => setZoomedSlide(null)}
        >
          <div
            className="relative max-h-[90vh] max-w-3xl"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="mb-2 flex items-center justify-between text-white">
              <span className="rounded-full bg-white/15 px-3 py-1 text-xs font-semibold">
                {zoomedSlide.num === 0
                  ? "Person / Mascot Photo"
                  : `Slide ${zoomedSlide.num}`}
              </span>
              <button
                type="button"
                onClick={() => setZoomedSlide(null)}
                className="rounded-full bg-white/15 p-1.5 text-white transition hover:bg-white/25"
                aria-label="Close zoom"
              >
                <X className="h-5 w-5" />
              </button>
            </div>
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img
              src={zoomedSlide.url}
              alt={zoomedSlide.num === 0 ? "Person preview" : `Slide ${zoomedSlide.num} preview`}
              className="max-h-[82vh] w-auto rounded-xl border border-white/15 object-contain shadow-2xl"
            />
          </div>
        </div>
      )}
    </>
  );
}
