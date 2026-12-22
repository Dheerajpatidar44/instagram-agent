"use client";

import React, { useState } from "react";
import { useRouter } from "next/navigation";
import {
  AlertTriangle,
  BookOpen,
  Check,
  Copy,
  Layers,
  Lightbulb,
  Loader2,
  Sparkles,
} from "lucide-react";
import { AppShell } from "@/components/layout/app-shell";
import { useToast } from "@/components/ui/toast";
import {
  createCarouselDraft,
  generateLearningCustom,
  reviewIdea,
} from "@/lib/api/dashboard";
import type { IdeaReviewResponse } from "@/types/dashboard";

const IDEA_CHIPS = [
  "5 SQL mistakes freshers make in interviews",
  "Excel vs Power BI for Data Analysts",
  "How to use Window Functions easily",
];

function verdictTone(score: number): string {
  if (score >= 7.5) return "border-emerald-200 bg-emerald-50 text-emerald-700";
  if (score >= 5.5) return "border-amber-200 bg-amber-50 text-amber-700";
  return "border-red-200 bg-red-50 text-red-700";
}

export default function IdeaReviewPage() {
  const router = useRouter();
  const { showToast } = useToast();
  const [idea, setIdea] = useState("");
  const [review, setReview] = useState<IdeaReviewResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [launching, setLaunching] = useState<"story" | "carousel" | null>(null);
  const [copiedIdx, setCopiedIdx] = useState<number | null>(null);

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (!idea.trim()) {
      showToast("Please enter your content idea first.", "error");
      return;
    }
    setLoading(true);
    try {
      const res = await reviewIdea(idea);
      setReview(res);
      showToast("Idea review ready!", "success");
    } catch (err) {
      showToast(
        err instanceof Error ? err.message : "Failed to review idea.",
        "error"
      );
    } finally {
      setLoading(false);
    }
  }

  async function handleCreateStory() {
    if (!review) return;
    setLaunching("story");
    try {
      const res = await generateLearningCustom(review.idea);
      showToast("Learning Story created — opening Studio.", "success");
      router.push(`/projects/${res.generation_id}`);
    } catch (err) {
      showToast(
        err instanceof Error ? err.message : "Failed to create Learning Story.",
        "error"
      );
    } finally {
      setLaunching(null);
    }
  }

  async function handleCreateCarousel() {
    if (!review) return;
    setLaunching("carousel");
    try {
      await createCarouselDraft(review.idea);
      showToast("Carousel draft created — opening Studio.", "success");
      router.push("/carousels");
    } catch (err) {
      showToast(
        err instanceof Error ? err.message : "Failed to create Carousel draft.",
        "error"
      );
    } finally {
      setLaunching(null);
    }
  }

  function handleCopyHook(hook: string, idx: number) {
    navigator.clipboard.writeText(hook).catch(() => {});
    setCopiedIdx(idx);
    showToast("Hook copied to clipboard.", "info");
    setTimeout(() => setCopiedIdx(null), 1500);
  }

  return (
    <AppShell
      title="Idea Check"
      subtitle="Score any Story or Carousel idea against past Instagram performance"
    >
      {/* Input Card */}
      <form
        onSubmit={handleSubmit}
        className="mb-6 rounded-2xl border border-slate-200 bg-white p-5"
      >
        <label className="mb-2 block text-sm font-semibold text-slate-900">
          What&apos;s your content idea?
        </label>
        <textarea
          rows={3}
          value={idea}
          onChange={(e) => setIdea(e.target.value)}
          placeholder="e.g. 5 common SQL mistakes freshers make in Data Analyst interviews"
          className="w-full rounded-xl border border-slate-300 px-3.5 py-2.5 text-sm text-slate-900 outline-none focus:border-indigo-600 focus:ring-2 focus:ring-indigo-600/15"
        />
        <div className="mt-3 flex flex-wrap items-center justify-between gap-3">
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-[11px] font-medium text-slate-400">Try:</span>
            {IDEA_CHIPS.map((chip) => (
              <button
                key={chip}
                type="button"
                onClick={() => setIdea(chip)}
                className="rounded-full border border-slate-200 bg-slate-50 px-3 py-1 text-xs font-medium text-slate-600 transition hover:border-indigo-300 hover:bg-indigo-50 hover:text-indigo-700"
              >
                {chip}
              </button>
            ))}
          </div>
          <button
            type="submit"
            disabled={loading}
            className="inline-flex items-center gap-2 rounded-xl bg-indigo-600 px-5 py-2.5 text-sm font-medium text-white transition hover:bg-indigo-700 disabled:opacity-60"
          >
            {loading ? (
              <Loader2 className="h-4 w-4 animate-spin" />
            ) : (
              <Sparkles className="h-4 w-4" />
            )}
            {loading ? "Analyzing..." : "Evaluate Idea"}
          </button>
        </div>
      </form>

      {loading ? (
        <div className="grid gap-4 md:grid-cols-3">
          {[1, 2, 3].map((n) => (
            <div
              key={n}
              className="h-36 animate-pulse rounded-2xl border border-slate-200 bg-white p-5"
            />
          ))}
        </div>
      ) : !review ? (
        <div className="rounded-2xl border border-dashed border-slate-300 bg-white p-12 text-center">
          <Lightbulb className="mx-auto mb-2 h-7 w-7 text-slate-400" />
          <p className="text-sm font-medium text-slate-700">
            Test before you create
          </p>
          <p className="mt-1 text-xs text-slate-500">
            Get a predicted score, duplicate check, best format advice, and upgraded hooks.
          </p>
        </div>
      ) : (
        <div className="space-y-5">
          {/* Top Score + Verdict + Format Grid */}
          <div className="grid gap-4 md:grid-cols-3">
            <div className="flex items-center justify-between rounded-2xl border border-slate-200 bg-white p-5">
              <div>
                <p className="text-xs font-medium text-slate-500">Predicted Score</p>
                <p className="mt-1 text-3xl font-bold tracking-tight text-slate-900">
                  {review.result.predicted_score.toFixed(1)}
                  <span className="text-base font-normal text-slate-400">/10</span>
                </p>
              </div>
              <div
                className={`rounded-full border px-3 py-1 text-xs font-semibold ${verdictTone(
                  review.result.predicted_score
                )}`}
              >
                {review.result.verdict}
              </div>
            </div>

            <div className="rounded-2xl border border-slate-200 bg-white p-5 md:col-span-2">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <p className="text-xs font-medium text-slate-500">
                  Recommended Format
                </p>
                <span className="rounded-full bg-indigo-50 px-2.5 py-0.5 text-xs font-semibold text-indigo-700">
                  {review.result.recommended_format}
                </span>
              </div>
              <p className="mt-2 text-sm leading-relaxed text-slate-700">
                {review.result.format_reason}
              </p>
            </div>
          </div>

          {review.result.duplicate_warning?.trim() && (
            <div className="flex items-start gap-2.5 rounded-2xl border border-amber-200 bg-amber-50 p-4 text-sm text-amber-900">
              <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-amber-600" />
              <span>{review.result.duplicate_warning}</span>
            </div>
          )}

          {/* Reasoning + Improvements */}
          <div className="grid gap-4 lg:grid-cols-2">
            <div className="rounded-2xl border border-slate-200 bg-white p-5">
              <h3 className="text-xs font-semibold uppercase tracking-wide text-slate-400">
                Data-Backed Reasoning
              </h3>
              <p className="mt-2.5 text-sm leading-relaxed text-slate-700">
                {review.result.data_backed_reasoning}
              </p>
            </div>
            <div className="rounded-2xl border border-slate-200 bg-white p-5">
              <h3 className="text-xs font-semibold uppercase tracking-wide text-slate-400">
                Suggested Improvements
              </h3>
              <ul className="mt-2.5 space-y-2 text-sm text-slate-700">
                {review.result.improvements.map((imp, idx) => (
                  <li key={idx} className="flex items-start gap-2">
                    <span className="mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full bg-indigo-500" />
                    <span>{imp}</span>
                  </li>
                ))}
              </ul>
            </div>
          </div>

          {/* 2-Col Upgraded Hook Cards */}
          <div>
            <h3 className="mb-3 text-sm font-semibold text-slate-900">
              Upgraded Hook Options
            </h3>
            <div className="grid gap-3 md:grid-cols-2">
              {review.result.upgraded_hooks.map((hook, idx) => (
                <div
                  key={idx}
                  className="flex flex-col justify-between gap-3 rounded-2xl border border-slate-200 bg-white p-4"
                >
                  <p className="text-sm font-medium leading-snug text-slate-800">
                    &ldquo;{hook}&rdquo;
                  </p>
                  <div className="flex justify-end">
                    <button
                      type="button"
                      onClick={() => handleCopyHook(hook, idx)}
                      className="inline-flex items-center gap-1 rounded-lg border border-slate-200 bg-slate-50 px-2.5 py-1 text-xs font-medium text-slate-600 transition hover:border-indigo-300 hover:bg-indigo-50 hover:text-indigo-700"
                    >
                      {copiedIdx === idx ? (
                        <Check className="h-3.5 w-3.5 text-emerald-600" />
                      ) : (
                        <Copy className="h-3.5 w-3.5" />
                      )}
                      {copiedIdx === idx ? "Copied" : "Copy Hook"}
                    </button>
                  </div>
                </div>
              ))}
            </div>
          </div>

          {/* Direct Launch Cards */}
          <div className="grid gap-4 sm:grid-cols-2">
            <button
              type="button"
              onClick={handleCreateStory}
              disabled={launching !== null}
              className="flex items-center justify-between rounded-2xl bg-indigo-600 p-5 text-left text-white transition hover:bg-indigo-700 disabled:opacity-60"
            >
              <div>
                <p className="text-sm font-semibold">
                  {launching === "story"
                    ? "Creating Story..."
                    : "Turn into Learning Story"}
                </p>
                <p className="mt-0.5 text-xs text-indigo-100">
                  Generates a 9:16 branded Story visual directly.
                </p>
              </div>
              <BookOpen className="h-5 w-5 shrink-0" />
            </button>

            <button
              type="button"
              onClick={handleCreateCarousel}
              disabled={launching !== null}
              className="flex items-center justify-between rounded-2xl border border-slate-200 bg-white p-5 text-left text-slate-900 transition hover:border-indigo-400 disabled:opacity-60"
            >
              <div>
                <p className="text-sm font-semibold">
                  {launching === "carousel"
                    ? "Creating Draft..."
                    : "Turn into 10-Slide Carousel"}
                </p>
                <p className="mt-0.5 text-xs text-slate-500">
                  Opens Carousel Studio with a fresh draft script.
                </p>
              </div>
              <Layers className="h-5 w-5 shrink-0 text-indigo-600" />
            </button>
          </div>
        </div>
      )}
    </AppShell>
  );
}
