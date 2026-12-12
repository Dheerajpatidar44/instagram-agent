"use client";

import React, { useState } from "react";
import { useRouter } from "next/navigation";
import {
  ArrowRight,
  CheckCircle2,
  Layers,
  Loader2,
  Pencil,
  RefreshCw,
  Sparkles,
} from "lucide-react";
import { AppShell } from "@/components/layout/app-shell";
import {
  createCarouselDraft,
  editCarouselScript,
  regenerateCarouselDraft,
  renderCarouselSlides,
} from "@/lib/api/dashboard";
import type { CarouselDraftResponse } from "@/types/dashboard";

const CAROUSEL_CHIPS = [
  "SQL Interview Mistakes",
  "Excel vs Power BI",
  "Data Analyst Resume Tips",
  "Python for Beginners",
];

export default function CarouselsPage() {
  const router = useRouter();
  const [topicHint, setTopicHint] = useState("");
  const [draft, setDraft] = useState<CarouselDraftResponse | null>(null);
  const [editInstruction, setEditInstruction] = useState("");
  const [loading, setLoading] = useState(false);
  const [editing, setEditing] = useState(false);
  const [rendering, setRendering] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);

  async function handleCreateDraft(e: React.FormEvent) {
    e.preventDefault();
    setLoading(true);
    setError(null);
    setMessage(null);
    try {
      const res = await createCarouselDraft(topicHint);
      setDraft(res);
      setMessage("10-slide draft ready! Review the cards below before rendering.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to create carousel draft.");
    } finally {
      setLoading(false);
    }
  }

  async function handleRegenerate() {
    if (!draft) return;
    setLoading(true);
    setError(null);
    setMessage(null);
    try {
      const res = await regenerateCarouselDraft(draft.generation_id, topicHint);
      setDraft(res);
      setMessage("Generated a fresh carousel topic draft.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to regenerate topic.");
    } finally {
      setLoading(false);
    }
  }

  async function handleEditScript(e: React.FormEvent) {
    e.preventDefault();
    if (!draft || !editInstruction.trim()) return;
    setEditing(true);
    setError(null);
    setMessage(null);
    try {
      const res = await editCarouselScript(draft.generation_id, editInstruction);
      setDraft(res);
      setEditInstruction("");
      setMessage(res.summary || "Slide content updated.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update slide content.");
    } finally {
      setEditing(false);
    }
  }

  async function handleRenderSlides() {
    if (!draft) return;
    setRendering(true);
    setError(null);
    try {
      await renderCarouselSlides(draft.generation_id);
      router.push(`/projects/${draft.generation_id}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to render slides.");
      setRendering(false);
    }
  }

  return (
    <AppShell
      title="Carousel Studio"
      subtitle="Draft, refine, and render 10-slide comparison Carousels"
    >
      {/* Step Flow Indicator */}
      <div className="mb-5 flex flex-wrap items-center gap-2 text-xs font-medium text-slate-500">
        <span
          className={`inline-flex items-center gap-1.5 rounded-full px-3 py-1 ${
            !draft
              ? "bg-indigo-50 text-indigo-700"
              : "bg-emerald-50 text-emerald-700"
          }`}
        >
          <span className="font-bold">1</span> Draft Script
        </span>
        <ArrowRight className="h-3.5 w-3.5 text-slate-300" />
        <span
          className={`inline-flex items-center gap-1.5 rounded-full px-3 py-1 ${
            draft && !rendering
              ? "bg-indigo-50 text-indigo-700"
              : "bg-white text-slate-600 ring-1 ring-slate-200"
          }`}
        >
          <span className="font-bold">2</span> Review &amp; Edit Slides
        </span>
        <ArrowRight className="h-3.5 w-3.5 text-slate-300" />
        <span
          className={`inline-flex items-center gap-1.5 rounded-full px-3 py-1 ${
            rendering
              ? "bg-indigo-50 text-indigo-700"
              : "bg-white text-slate-600 ring-1 ring-slate-200"
          }`}
        >
          <span className="font-bold">3</span> Render &amp; Publish
        </span>
      </div>

      {/* Topic Input Card */}
      <div className="mb-6 rounded-2xl border border-slate-200 bg-white p-5">
        <form onSubmit={handleCreateDraft} className="flex flex-col gap-3 sm:flex-row">
          <input
            type="text"
            value={topicHint}
            onChange={(e) => setTopicHint(e.target.value)}
            placeholder="Optional topic hint (leave blank for AI to pick the best topic)"
            className="flex-1 rounded-xl border border-slate-300 px-3.5 py-2.5 text-sm text-slate-900 outline-none focus:border-indigo-600 focus:ring-2 focus:ring-indigo-600/15"
          />
          <button
            type="submit"
            disabled={loading || rendering}
            className="inline-flex items-center justify-center gap-2 rounded-xl bg-indigo-600 px-5 py-2.5 text-sm font-medium text-white transition hover:bg-indigo-700 disabled:opacity-60"
          >
            <Sparkles className="h-4 w-4" />
            {loading ? "Researching..." : "Create 10-Slide Draft"}
          </button>
        </form>
        <div className="mt-3 flex flex-wrap items-center gap-2">
          <span className="text-[11px] font-medium text-slate-400">Ideas:</span>
          {CAROUSEL_CHIPS.map((chip) => (
            <button
              key={chip}
              type="button"
              onClick={() => setTopicHint(chip)}
              className="rounded-full border border-slate-200 bg-slate-50 px-3 py-1 text-xs font-medium text-slate-600 transition hover:border-indigo-300 hover:bg-indigo-50 hover:text-indigo-700"
            >
              {chip}
            </button>
          ))}
        </div>
      </div>

      {rendering && (
        <div className="mb-6 flex items-center gap-3 rounded-2xl border border-indigo-200 bg-indigo-50 p-4 text-indigo-900">
          <Loader2 className="h-5 w-5 shrink-0 animate-spin text-indigo-600" />
          <div>
            <p className="text-sm font-semibold">Rendering all 10 Carousel slides...</p>
            <p className="text-xs text-indigo-700">
              This takes a few seconds. You will be redirected to the Review Studio automatically.
            </p>
          </div>
        </div>
      )}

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

      {!draft ? (
        <div className="rounded-2xl border border-dashed border-slate-300 bg-white p-12 text-center">
          <Layers className="mx-auto mb-2 h-7 w-7 text-slate-400" />
          <p className="text-sm font-medium text-slate-700">No active draft yet</p>
          <p className="mt-1 text-xs text-slate-500">
            Generate a draft script first — nothing gets rendered until you approve the slides.
          </p>
        </div>
      ) : (
        <div className="space-y-6">
          {/* Sticky Draft Control Bar */}
          <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-xs">
            <div className="flex flex-col justify-between gap-4 sm:flex-row sm:items-start">
              <div>
                <span className="rounded-full bg-indigo-50 px-2.5 py-0.5 text-xs font-semibold text-indigo-700">
                  {draft.script.domain}
                </span>
                <h2 className="mt-2 text-lg font-semibold text-slate-900">
                  {draft.script.topic_title}
                </h2>
                <p className="mt-0.5 text-xs text-slate-500">
                  Target Audience: {draft.script.target_audience_segment}
                </p>
              </div>
              <div className="flex flex-wrap gap-2">
                <button
                  type="button"
                  onClick={handleRegenerate}
                  disabled={loading || rendering}
                  className="inline-flex items-center gap-1.5 rounded-xl border border-slate-200 bg-white px-3.5 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-60"
                >
                  <RefreshCw className={`h-4 w-4 ${loading ? "animate-spin" : ""}`} />
                  New Topic
                </button>
                <button
                  type="button"
                  onClick={handleRenderSlides}
                  disabled={rendering || loading}
                  className="inline-flex items-center gap-1.5 rounded-xl bg-indigo-600 px-4 py-2 text-sm font-medium text-white hover:bg-indigo-700 disabled:opacity-60"
                >
                  <CheckCircle2 className="h-4 w-4" />
                  {rendering ? "Rendering..." : "Approve & Generate Slides"}
                </button>
              </div>
            </div>

            <form
              onSubmit={handleEditScript}
              className="mt-4 flex flex-col gap-2 border-t border-slate-100 pt-4 sm:flex-row"
            >
              <input
                type="text"
                value={editInstruction}
                onChange={(e) => setEditInstruction(e.target.value)}
                placeholder="Ask AI to edit (e.g. Make slide 3 shorter, use Hinglish tone)"
                className="flex-1 rounded-xl border border-slate-300 px-3.5 py-2 text-sm outline-none focus:border-indigo-600"
              />
              <button
                type="submit"
                disabled={editing || !editInstruction.trim()}
                className="inline-flex items-center justify-center gap-1.5 rounded-xl border border-slate-300 bg-slate-50 px-4 py-2 text-sm font-medium text-slate-800 hover:bg-slate-100 disabled:opacity-50"
              >
                <Pencil className="h-4 w-4" />
                {editing ? "Updating..." : "Update Script"}
              </button>
            </form>
          </div>

          {/* 3-Column Mini Slide Mockup Cards */}
          <div className="grid gap-4 md:grid-cols-2 lg:grid-cols-3">
            {draft.script.slides.map((s) => (
              <div
                key={s.slide_number}
                className="flex flex-col rounded-2xl border border-slate-200 bg-white p-4 shadow-2xs"
              >
                <div className="mb-3 flex items-center justify-between gap-2">
                  <span className="inline-flex h-6 items-center rounded-full bg-slate-900 px-2.5 text-[11px] font-semibold text-white">
                    Slide {s.slide_number}
                  </span>
                  <span className="truncate rounded-full bg-slate-100 px-2.5 py-0.5 text-[10px] font-medium text-slate-600">
                    {s.slide_number === 10 ? "CTA" : s.concept_title}
                  </span>
                </div>
                <div className="grid flex-1 grid-cols-1 gap-2 text-xs">
                  <div className="rounded-xl border border-red-100 bg-red-50/70 p-2.5 text-red-900">
                    <span className="mb-0.5 block text-[10px] font-bold uppercase tracking-wide text-red-600">
                      Wrong
                    </span>
                    {s.wrong_text}
                  </div>
                  <div className="rounded-xl border border-emerald-100 bg-emerald-50/70 p-2.5 text-emerald-900">
                    <span className="mb-0.5 block text-[10px] font-bold uppercase tracking-wide text-emerald-600">
                      Right
                    </span>
                    {s.right_text}
                  </div>
                </div>
              </div>
            ))}
          </div>

          {/* Caption Card */}
          <div className="rounded-2xl border border-slate-200 bg-white p-5">
            <h3 className="mb-2 text-sm font-semibold text-slate-900">
              Draft Instagram Caption
            </h3>
            <p className="whitespace-pre-line text-sm leading-relaxed text-slate-600">
              {draft.formatted_caption || draft.script.instagram_caption}
            </p>
          </div>
        </div>
      )}
    </AppShell>
  );
}
