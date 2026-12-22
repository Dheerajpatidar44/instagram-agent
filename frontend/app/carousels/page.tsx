"use client";

import React, { useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import {
  CheckCircle2,
  ImagePlus,
  Layers,
  Loader2,
  Pencil,
  RefreshCw,
  Sparkles,
  Wand2,
  X,
} from "lucide-react";
import { AppShell } from "@/components/layout/app-shell";
import { RecreateCarouselTab } from "@/components/carousels/recreate-carousel-tab";
import { useToast } from "@/components/ui/toast";
import {
  createAutonomousDraft,
  createCarouselDraft,
  editCarouselScript,
  exactRecreateSingleImage,
  proposeAutonomousIdeas,
  refineAutonomousDraft,
  regenerateCarouselDraft,
  renderAutonomousPost,
  renderCarouselSlides,
} from "@/lib/api/dashboard";
import type {
  AutonomousPostPlan,
  CarouselDraftResponse,
  CreativeConceptProposal,
  PreferredMedium,
  ReferenceMode,
} from "@/types/dashboard";

const REFERENCE_MODE_OPTIONS: Array<{ id: ReferenceMode; label: string }> = [
  { id: "auto", label: "Auto" },
  { id: "person", label: "Use Person" },
  { id: "template", label: "Match Template" },
];

type StudioMedium = PreferredMedium | "classic_comparison";

const MEDIUM_OPTIONS: Array<{
  id: StudioMedium;
  label: string;
  hint: string;
}> = [
  { id: "auto", label: "AI Auto Pick", hint: "AI picks format & slides" },
  { id: "single_post", label: "Single Image", hint: "1 punchy frame" },
  { id: "carousel", label: "Carousel", hint: "Multi-slide story" },
  {
    id: "classic_comparison",
    label: "Do's & Don'ts (Classic)",
    hint: "10-slide comparison",
  },
];

type ActiveDraft =
  | { kind: "comparison"; data: CarouselDraftResponse }
  | {
      kind: "autonomous";
      generation_id: string;
      plan: AutonomousPostPlan;
      caption: string;
      has_reference_image: boolean;
    };

export default function CarouselsPage() {
  const router = useRouter();
  const { showToast } = useToast();
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  // Section 1: Autonomous AI Ideas
  const [ideas, setIdeas] = useState<CreativeConceptProposal[]>([]);
  const [ideasLoading, setIdeasLoading] = useState(false);

  // Section 2: Create Anything (Prompt + Medium + Optional References up to 4)
  const [selectedMedium, setSelectedMedium] = useState<StudioMedium>("auto");
  const [topicInput, setTopicInput] = useState("");
  const [referenceItems, setReferenceItems] = useState<
    Array<{ id: string; file: File; previewUrl: string; mode: ReferenceMode }>
  >([]);
  const referenceItemsRef = React.useRef(referenceItems);
  referenceItemsRef.current = referenceItems;

  // Section 3: Active Plan / Draft Review
  const [activeDraft, setActiveDraft] = useState<ActiveDraft | null>(null);
  const [refineInstruction, setRefineInstruction] = useState("");
  const [loading, setLoading] = useState(false);
  const [recreating, setRecreating] = useState(false);
  const [refining, setRefining] = useState(false);
  const [rendering, setRendering] = useState(false);
  const [studioMode, setStudioMode] = useState<"create" | "recreate">("create");

  useEffect(() => {
    return () => {
      for (const item of referenceItemsRef.current) {
        URL.revokeObjectURL(item.previewUrl);
      }
    };
  }, []);

  function handleReferenceChange(e: React.ChangeEvent<HTMLInputElement>) {
    const picked = Array.from(e.target.files ?? []);
    if (fileInputRef.current) {
      fileInputRef.current.value = "";
    }
    if (picked.length === 0) return;

    const remaining = 4 - referenceItems.length;
    if (remaining <= 0) {
      showToast("You can attach up to 4 reference images per post.", "error");
      return;
    }
    if (picked.length > remaining) {
      showToast(
        `Only ${remaining} more reference image(s) added (max 4 total).`,
        "error"
      );
    }
    const accepted = picked.slice(0, remaining).map((file, idx) => ({
      id: `${Date.now()}-${idx}-${file.name}`,
      file,
      previewUrl: URL.createObjectURL(file),
      mode: "auto" as ReferenceMode,
    }));
    setReferenceItems((prev) => [...prev, ...accepted]);
  }

  function updateReferenceItemMode(id: string, mode: ReferenceMode) {
    setReferenceItems((prev) =>
      prev.map((item) => (item.id === id ? { ...item, mode } : item))
    );
  }

  function removeReferenceItem(id: string) {
    setReferenceItems((prev) => {
      const target = prev.find((item) => item.id === id);
      if (target) URL.revokeObjectURL(target.previewUrl);
      return prev.filter((item) => item.id !== id);
    });
  }

  function clearReferenceImages() {
    for (const item of referenceItems) {
      URL.revokeObjectURL(item.previewUrl);
    }
    setReferenceItems([]);
    if (fileInputRef.current) {
      fileInputRef.current.value = "";
    }
  }

  async function handleSuggestIdeas() {
    setIdeasLoading(true);
    try {
      const res = await proposeAutonomousIdeas(3, topicInput);
      setIdeas(res.ideas);
      showToast("AI proposed 3 fresh content concepts!", "success");
    } catch (err) {
      showToast(
        err instanceof Error ? err.message : "Failed to generate AI ideas.",
        "error"
      );
    } finally {
      setIdeasLoading(false);
    }
  }

  async function handleLaunchAutonomous(
    topic?: string,
    medium: PreferredMedium = "auto"
  ) {
    setLoading(true);
    try {
      const res = await createAutonomousDraft({
        topic,
        preferred_medium: medium,
        reference_mode: "auto",
        reference_roles: referenceItems.map((item) => item.mode),
        reference_images: referenceItems.map((item) => item.file),
      });
      setActiveDraft({
        kind: "autonomous",
        generation_id: res.generation_id,
        plan: res.plan,
        caption: res.formatted_caption,
        has_reference_image: res.has_reference_image,
      });
      showToast("Creative plan ready! Review below before generating visuals.", "success");
    } catch (err) {
      showToast(
        err instanceof Error ? err.message : "Failed to create creative plan.",
        "error"
      );
    } finally {
      setLoading(false);
    }
  }

  async function handleIdeaDraft(idea: CreativeConceptProposal, hook?: string) {
    const topic = hook ? `${idea.topic_title} — Hook: ${hook}` : idea.topic_title;
    setSelectedMedium(idea.recommended_medium);
    await handleLaunchAutonomous(topic, idea.recommended_medium);
  }

  async function handleBuilderSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (selectedMedium === "classic_comparison") {
      setLoading(true);
      try {
        const res = await createCarouselDraft(topicInput.trim() || undefined);
        setActiveDraft({ kind: "comparison", data: res });
        showToast("Do's & Don'ts draft ready for review.", "success");
      } catch (err) {
        showToast(
          err instanceof Error ? err.message : "Failed to create classic draft.",
          "error"
        );
      } finally {
        setLoading(false);
      }
      return;
    }

    await handleLaunchAutonomous(topicInput.trim() || undefined, selectedMedium);
  }

  async function handleRegenerateClassic() {
    if (!activeDraft || activeDraft.kind !== "comparison") return;
    setLoading(true);
    try {
      const res = await regenerateCarouselDraft(
        activeDraft.data.generation_id,
        topicInput
      );
      setActiveDraft({ kind: "comparison", data: res });
      showToast("Generated a fresh Do's & Don'ts topic.", "success");
    } catch (err) {
      showToast(
        err instanceof Error ? err.message : "Failed to regenerate topic.",
        "error"
      );
    } finally {
      setLoading(false);
    }
  }

  async function handleRefineDraft(e: React.FormEvent) {
    e.preventDefault();
    if (!activeDraft || !refineInstruction.trim()) return;
    setRefining(true);
    try {
      if (activeDraft.kind === "comparison") {
        const res = await editCarouselScript(
          activeDraft.data.generation_id,
          refineInstruction
        );
        setActiveDraft({ kind: "comparison", data: res });
        showToast(res.summary || "Script updated.", "success");
      } else {
        const res = await refineAutonomousDraft(
          activeDraft.generation_id,
          refineInstruction
        );
        setActiveDraft({
          kind: "autonomous",
          generation_id: res.generation_id,
          plan: res.plan,
          caption: res.formatted_caption,
          has_reference_image: activeDraft.has_reference_image,
        });
        showToast("Creative plan refined.", "success");
      }
      setRefineInstruction("");
    } catch (err) {
      showToast(
        err instanceof Error ? err.message : "Failed to refine plan.",
        "error"
      );
    } finally {
      setRefining(false);
    }
  }

  async function handleExactRecreate() {
    if (referenceItems.length === 0) {
      showToast("Please upload a reference image first.", "error");
      return;
    }
    setRecreating(true);
    try {
      const res = await exactRecreateSingleImage({
        reference_image: referenceItems[0].file,
        instruction: topicInput.trim() || undefined,
      });
      showToast(
        res.qc_status === "needs_review"
          ? "Image recreated (please review visually)."
          : "Same-to-same image created!",
        "success"
      );
      router.push(`/projects/${res.generation_id}`);
    } catch (err) {
      showToast(
        err instanceof Error ? err.message : "Exact recreation failed.",
        "error"
      );
    } finally {
      setRecreating(false);
    }
  }

  async function handleRender() {
    if (!activeDraft || rendering) return;
    setRendering(true);
    try {
      const generationId =
        activeDraft.kind === "comparison"
          ? activeDraft.data.generation_id
          : activeDraft.generation_id;
      if (activeDraft.kind === "comparison") {
        await renderCarouselSlides(generationId);
      } else {
        await renderAutonomousPost(generationId);
      }
      setRendering(false);
      showToast("Visuals ready! Opening preview...", "success");
      router.push(`/projects/${generationId}`);
    } catch (err) {
      showToast(
        err instanceof Error ? err.message : "Failed to generate visuals.",
        "error"
      );
    } finally {
      setRendering(false);
    }
  }

  return (
    <AppShell
      title="Autonomous AI Creative Studio"
      subtitle="Think, research, design, and generate original Instagram posts & carousels"
    >
      {/* Top Studio Mode Switcher */}
      <div className="mb-5 flex flex-wrap items-center gap-2">
        <button
          type="button"
          onClick={() => setStudioMode("create")}
          className={`rounded-xl px-4 py-2 text-xs font-semibold transition ${
            studioMode === "create"
              ? "bg-indigo-600 text-white shadow-xs"
              : "border border-slate-200 bg-white text-slate-700 hover:bg-slate-50"
          }`}
        >
          Create with AI
        </button>
        <button
          type="button"
          onClick={() => setStudioMode("recreate")}
          className={`rounded-xl px-4 py-2 text-xs font-semibold transition ${
            studioMode === "recreate"
              ? "bg-indigo-600 text-white shadow-xs"
              : "border border-slate-200 bg-white text-slate-700 hover:bg-slate-50"
          }`}
        >
          Recreate Carousel (1–20)
        </button>
      </div>

      {studioMode === "recreate" ? (
        <RecreateCarouselTab />
      ) : (
      <>
      {/* SECTION 1: AI Ideas ("What Should We Create?") */}
      <section className="mb-6 rounded-2xl border border-slate-200 bg-white p-5 shadow-xs">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="text-sm font-bold text-slate-950">
              What Should We Create?
            </h2>
            <p className="text-xs text-slate-700">
              AI analyzes your IG Insights &amp; past posts to propose fresh, non-repeating ideas.
            </p>
          </div>
          <button
            type="button"
            onClick={handleSuggestIdeas}
            disabled={ideasLoading || loading}
            className="inline-flex items-center gap-1.5 rounded-xl bg-indigo-600 px-4 py-2 text-xs font-semibold text-white transition hover:bg-indigo-700 disabled:opacity-60"
          >
            {ideasLoading ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin" />
            ) : (
              <Wand2 className="h-3.5 w-3.5" />
            )}
            {ideasLoading ? "Thinking..." : "Suggest Ideas"}
          </button>
        </div>

        {ideas.length > 0 && (
          <div className="mt-4 grid gap-3 lg:grid-cols-3">
            {ideas.map((idea) => (
              <div
                key={idea.rank}
                className="flex flex-col justify-between rounded-xl border border-slate-200 bg-slate-50/60 p-4"
              >
                <div>
                  <div className="flex flex-wrap items-center justify-between gap-1.5">
                    <span className="rounded-full bg-indigo-50 px-2.5 py-0.5 text-[10px] font-bold text-indigo-700">
                      {idea.domain}
                    </span>
                    <span className="rounded-full bg-slate-200/80 px-2 py-0.5 text-[10px] font-semibold text-slate-800">
                      {idea.recommended_medium === "single_post"
                        ? "Single Image"
                        : `${idea.suggested_slides}-Slide Carousel`}
                    </span>
                  </div>
                  <h3 className="mt-2 text-sm font-bold text-slate-950">
                    {idea.topic_title}
                  </h3>
                  <p className="mt-1 text-xs leading-relaxed text-slate-700">
                    {idea.creative_angle}
                  </p>
                  <p className="mt-1.5 text-[11px] font-medium text-indigo-800">
                    Why it works: {idea.why_it_will_perform}
                  </p>
                  {idea.forecast && (
                    <div className="mt-2 flex flex-wrap items-center gap-1.5 text-[10px]">
                      <span className="rounded-full bg-emerald-50 px-2 py-0.5 font-semibold text-emerald-700">
                        Save {idea.forecast.save_potential}/10 · Share{" "}
                        {idea.forecast.share_potential}/10
                      </span>
                      <span className="rounded-full bg-slate-200/70 px-2 py-0.5 font-medium text-slate-700">
                        {idea.forecast.audience_segment.replace(/_/g, " ")}
                      </span>
                    </div>
                  )}

                  {idea.hook_options?.length > 0 && (
                    <div className="mt-3 space-y-1.5">
                      <p className="text-[10px] font-bold uppercase tracking-wide text-slate-500">
                        Pick a hook to draft:
                      </p>
                      {idea.hook_options.map((hook, idx) => (
                        <button
                          key={idx}
                          type="button"
                          disabled={loading}
                          onClick={() => handleIdeaDraft(idea, hook)}
                          className="block w-full rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-left text-[11px] font-medium text-slate-800 transition hover:border-indigo-300 hover:bg-indigo-50/40 disabled:opacity-50"
                        >
                          &ldquo;{hook}&rdquo;
                        </button>
                      ))}
                    </div>
                  )}
                </div>

                <button
                  type="button"
                  disabled={loading}
                  onClick={() => handleIdeaDraft(idea)}
                  className="mt-3 inline-flex w-full items-center justify-center gap-1.5 rounded-lg bg-slate-900 px-3 py-2 text-xs font-semibold text-white transition hover:bg-slate-800 disabled:opacity-60"
                >
                  <Sparkles className="h-3.5 w-3.5" />
                  Create Draft
                </button>
              </div>
            ))}
          </div>
        )}
      </section>

      {/* SECTION 2: Create Anything (Prompt + Optional Reference Image) */}
      <form
        onSubmit={handleBuilderSubmit}
        className="mb-6 rounded-2xl border border-slate-200 bg-white p-5 shadow-xs"
      >
        <div className="mb-3">
          <h2 className="text-sm font-bold text-slate-950">Create Anything</h2>
          <p className="text-xs text-slate-700">
            Describe any topic or goal (or leave blank and let the AI decide everything from scratch).
          </p>
        </div>

        {/* Medium Preference */}
        <div className="mb-4 grid grid-cols-2 gap-2 sm:grid-cols-4">
          {MEDIUM_OPTIONS.map((opt) => {
            const active = selectedMedium === opt.id;
            return (
              <button
                key={opt.id}
                type="button"
                onClick={() => setSelectedMedium(opt.id)}
                className={`rounded-xl border px-3 py-2.5 text-left transition ${
                  active
                    ? "border-indigo-600 bg-indigo-50/70 ring-1 ring-indigo-600"
                    : "border-slate-200 bg-white hover:border-slate-300 hover:bg-slate-50"
                }`}
              >
                <div className="text-xs font-bold text-slate-950">
                  {opt.label}
                </div>
                <div className="text-[10px] font-medium text-slate-600">
                  {opt.hint}
                </div>
              </button>
            );
          })}
        </div>

        <div className="flex flex-col gap-3 sm:flex-row sm:items-end">
          <div className="flex-1">
            <label className="mb-1 block text-xs font-medium text-slate-700">
              Topic or Creative Goal (optional)
            </label>
            <input
              type="text"
              value={topicInput}
              onChange={(e) => setTopicInput(e.target.value)}
              placeholder="e.g. Any tech, data, AI, or career topic (or leave blank for AI)"
              className="w-full rounded-xl border border-slate-300 px-3.5 py-2.5 text-sm text-slate-950 placeholder:text-slate-500 outline-none focus:border-indigo-600"
            />
          </div>

          {selectedMedium !== "classic_comparison" && (
            <div>
              <input
                ref={fileInputRef}
                type="file"
                multiple
                accept="image/png,image/jpeg,image/webp"
                onChange={handleReferenceChange}
                className="hidden"
              />
              <button
                type="button"
                disabled={referenceItems.length >= 4}
                onClick={() => fileInputRef.current?.click()}
                className="inline-flex items-center justify-center gap-1.5 rounded-xl border border-slate-300 bg-slate-50 px-3.5 py-2.5 text-xs font-semibold text-slate-800 transition hover:bg-slate-100 disabled:opacity-50"
              >
                <ImagePlus className="h-4 w-4 text-indigo-600" />
                {referenceItems.length > 0
                  ? `Add Reference (${referenceItems.length}/4)`
                  : "Reference Images (up to 4)"}
              </button>
            </div>
          )}

          {selectedMedium === "single_post" && referenceItems.length === 1 && (
            <button
              type="button"
              onClick={handleExactRecreate}
              disabled={loading || rendering || recreating}
              className="inline-flex items-center justify-center gap-2 rounded-xl border border-indigo-300 bg-indigo-50 px-4 py-2.5 text-sm font-semibold text-indigo-700 transition hover:bg-indigo-100 disabled:opacity-60"
            >
              {recreating ? (
                <Loader2 className="h-4 w-4 animate-spin" />
              ) : (
                <Wand2 className="h-4 w-4" />
              )}
              {recreating ? "Recreating..." : "Same-to-Same Image"}
            </button>
          )}

          <button
            type="submit"
            disabled={loading || rendering || recreating}
            className="inline-flex items-center justify-center gap-2 rounded-xl bg-slate-900 px-5 py-2.5 text-sm font-semibold text-white transition hover:bg-slate-800 disabled:opacity-60"
          >
            {loading ? (
              <Loader2 className="h-4 w-4 animate-spin" />
            ) : (
              <Sparkles className="h-4 w-4" />
            )}
            {loading
              ? "Creating Plan..."
              : selectedMedium === "classic_comparison"
                ? "Create Do's & Don'ts Draft"
                : "Create Plan with AI"}
          </button>
        </div>

        {referenceItems.length > 0 && selectedMedium !== "classic_comparison" && (
          <div className="mt-3 space-y-2 rounded-xl border border-indigo-200 bg-indigo-50/40 p-3">
            <div className="flex items-center justify-between">
              <p className="text-[11px] font-semibold text-indigo-900">
                Attached References ({referenceItems.length}/4) — AI auto-detects Person, Template &amp; Style when set to Auto
              </p>
              {referenceItems.length > 1 && (
                <button
                  type="button"
                  onClick={clearReferenceImages}
                  className="text-[11px] font-semibold text-slate-600 hover:text-slate-900"
                >
                  Clear all
                </button>
              )}
            </div>
            <div className="grid gap-2 sm:grid-cols-2">
              {referenceItems.map((item, idx) => (
                <div
                  key={item.id}
                  className="flex flex-wrap items-center gap-2.5 rounded-lg border border-indigo-100 bg-white p-2"
                >
                  {/* eslint-disable-next-line @next/next/no-img-element */}
                  <img
                    src={item.previewUrl}
                    alt={`Reference ${idx + 1}`}
                    className="h-11 w-11 shrink-0 rounded-md border border-slate-200 object-cover"
                  />
                  <div className="min-w-0 flex-1">
                    <p className="truncate text-xs font-semibold text-slate-900">
                      #{idx + 1} · {item.file.name}
                    </p>
                    <p className="text-[11px] text-slate-600">
                      {item.mode === "person"
                        ? "Keep this person's face & identity"
                        : item.mode === "template"
                          ? "Match this layout & format"
                          : "AI auto-picks person / template / style"}
                    </p>
                  </div>
                  <div className="flex items-center gap-1">
                    {REFERENCE_MODE_OPTIONS.map((opt) => (
                      <button
                        key={opt.id}
                        type="button"
                        onClick={() => updateReferenceItemMode(item.id, opt.id)}
                        className={`rounded-md px-2 py-1 text-[10px] font-semibold transition ${
                          item.mode === opt.id
                            ? "bg-indigo-600 text-white"
                            : "border border-slate-200 bg-slate-50 text-slate-700 hover:bg-slate-100"
                        }`}
                      >
                        {opt.label}
                      </button>
                    ))}
                  </div>
                  <button
                    type="button"
                    onClick={() => removeReferenceItem(item.id)}
                    className="rounded-md p-1 text-slate-400 hover:bg-slate-100 hover:text-slate-700"
                    aria-label={`Remove reference ${idx + 1}`}
                  >
                    <X className="h-3.5 w-3.5" />
                  </button>
                </div>
              ))}
            </div>
          </div>
        )}
      </form>

      {/* Empty State */}
      {!activeDraft && (
        <div className="rounded-2xl border border-dashed border-slate-300 bg-white p-12 text-center">
          <Layers className="mx-auto mb-3 h-8 w-8 text-slate-400" />
          <p className="text-sm font-semibold text-slate-900">
            No active plan yet
          </p>
          <p className="mt-1 text-xs text-slate-700">
            Click &ldquo;Suggest Ideas&rdquo; above or describe any topic to let the AI design your post.
          </p>
        </div>
      )}

      {/* SECTION 3: Creative Plan Review */}
      {activeDraft && (
        <div className="space-y-6">
          <div className="rounded-2xl border border-slate-200 bg-white p-5">
            <div className="flex flex-wrap items-center justify-between gap-4">
              <div>
                <div className="flex flex-wrap items-center gap-2">
                  <span className="rounded-full bg-indigo-50 px-2.5 py-0.5 text-[11px] font-bold text-indigo-700">
                    {activeDraft.kind === "comparison"
                      ? "Do's & Don'ts (Classic)"
                      : activeDraft.plan.medium === "single_post"
                        ? "Single Image Post"
                        : `${activeDraft.plan.slides.length}-Slide Carousel`}
                  </span>
                  {activeDraft.kind === "autonomous" &&
                    activeDraft.has_reference_image && (
                      <span className="rounded-full bg-emerald-50 px-2.5 py-0.5 text-[11px] font-semibold text-emerald-700">
                        Reference Attached
                      </span>
                    )}
                  {activeDraft.kind === "autonomous" &&
                    activeDraft.plan.forecast && (
                      <span className="rounded-full bg-slate-100 px-2.5 py-0.5 text-[11px] font-semibold text-slate-700">
                        Reach {activeDraft.plan.forecast.reach_potential}/10 · Save{" "}
                        {activeDraft.plan.forecast.save_potential}/10 (
                        {activeDraft.plan.forecast.calibration_status === "calibrated"
                          ? "Calibrated"
                          : "Baseline"}
                        )
                      </span>
                    )}
                </div>
                <h2 className="mt-1.5 text-base font-bold text-slate-950">
                  {activeDraft.kind === "comparison"
                    ? activeDraft.data.script.topic_title
                    : activeDraft.plan.title}
                </h2>
              </div>

              <div className="flex flex-wrap items-center gap-2">
                {activeDraft.kind === "comparison" && (
                  <button
                    type="button"
                    onClick={handleRegenerateClassic}
                    disabled={loading || rendering}
                    className="inline-flex items-center gap-1.5 rounded-xl border border-slate-200 bg-white px-3.5 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-60"
                  >
                    <RefreshCw
                      className={`h-4 w-4 ${loading ? "animate-spin" : ""}`}
                    />
                    New Topic
                  </button>
                )}
                <button
                  type="button"
                  onClick={handleRender}
                  disabled={rendering || loading}
                  className="inline-flex items-center gap-1.5 rounded-xl bg-indigo-600 px-4 py-2 text-sm font-semibold text-white hover:bg-indigo-700 disabled:opacity-60"
                >
                  {rendering ? (
                    <Loader2 className="h-4 w-4 animate-spin" />
                  ) : (
                    <CheckCircle2 className="h-4 w-4" />
                  )}
                  {rendering
                    ? "Generating Visuals..."
                    : "Approve & Generate Images"}
                </button>
              </div>
            </div>

            <form
              onSubmit={handleRefineDraft}
              className="mt-4 flex flex-col gap-2 border-t border-slate-100 pt-4 sm:flex-row"
            >
              <input
                type="text"
                value={refineInstruction}
                onChange={(e) => setRefineInstruction(e.target.value)}
                placeholder="Ask AI to refine (e.g. Make copy punchier, switch to a warmer editorial look, add a real-world example)"
                className="flex-1 rounded-xl border border-slate-300 px-3.5 py-2 text-sm text-slate-950 placeholder:text-slate-500 outline-none focus:border-indigo-600"
              />
              <button
                type="submit"
                disabled={refining || !refineInstruction.trim()}
                className="inline-flex items-center justify-center gap-1.5 rounded-xl border border-slate-300 bg-slate-50 px-4 py-2 text-sm font-semibold text-slate-800 hover:bg-slate-100 disabled:opacity-50"
              >
                <Pencil className="h-4 w-4" />
                {refining ? "Refining..." : "Refine Plan"}
              </button>
            </form>
          </div>

          {/* Classic Do's & Don'ts Preview */}
          {activeDraft.kind === "comparison" && (
            <div className="grid gap-4 md:grid-cols-2 lg:grid-cols-3">
              {activeDraft.data.script.slides.map((s) => (
                <div
                  key={s.slide_number}
                  className="flex flex-col rounded-2xl border border-slate-200 bg-white p-4 shadow-2xs"
                >
                  <div className="mb-3 flex items-center justify-between gap-2">
                    <span className="inline-flex h-6 items-center rounded-full bg-slate-900 px-2.5 text-[11px] font-semibold text-white">
                      Slide {s.slide_number}
                    </span>
                    <span className="truncate rounded-full bg-slate-100 px-2.5 py-0.5 text-[10px] font-medium text-slate-700">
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
          )}

          {/* Autonomous Slide Content Preview (Only On-Image Copy) */}
          {activeDraft.kind === "autonomous" && (
            <div
              className={
                activeDraft.plan.slides.length === 1
                  ? "grid grid-cols-1"
                  : "grid gap-4 sm:grid-cols-2 lg:grid-cols-3"
              }
            >
              {activeDraft.plan.slides.map((s) => (
                <div
                  key={s.slide_number}
                  className="flex flex-col rounded-2xl border border-slate-200 bg-white p-5 shadow-2xs"
                >
                  <div className="mb-3 flex items-center justify-between gap-2">
                    <span className="inline-flex shrink-0 items-center whitespace-nowrap rounded-full bg-slate-900 px-3 py-1 text-[11px] font-semibold text-white">
                      {activeDraft.plan.slides.length === 1
                        ? "Single Post"
                        : `Slide ${s.slide_number}`}
                    </span>
                  </div>

                  {s.on_image_copy.length > 0 ? (
                    <div className="flex-1 rounded-xl border border-slate-200 bg-slate-50/70 p-4">
                      <ul className="space-y-2 text-sm font-medium leading-relaxed text-slate-900">
                        {s.on_image_copy.map((line, i) => (
                          <li key={i}>{line}</li>
                        ))}
                      </ul>
                    </div>
                  ) : (
                    <p className="text-xs italic text-slate-500">
                      Visual-only frame (no overlay text)
                    </p>
                  )}
                </div>
              ))}
            </div>
          )}

          {/* Caption Preview */}
          <div className="rounded-2xl border border-slate-200 bg-white p-5">
            <h3 className="mb-2 text-sm font-bold text-slate-950">
              Draft Instagram Caption
            </h3>
            <p className="whitespace-pre-line text-sm leading-relaxed text-slate-800">
              {activeDraft.kind === "comparison"
                ? activeDraft.data.formatted_caption ||
                  activeDraft.data.script.instagram_caption
                : activeDraft.caption}
            </p>
          </div>
        </div>
      )}
      </>
      )}
    </AppShell>
  );
}
