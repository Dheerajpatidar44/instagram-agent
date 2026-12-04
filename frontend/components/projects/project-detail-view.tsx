"use client";

import React, { useCallback, useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { ArrowLeft, Loader2, Trash2 } from "lucide-react";
import { Header } from "@/components/header";
import { ErrorState } from "@/components/results/error-state";
import { GenerationProgress } from "@/components/results/generation-progress";
import { ImageLightbox } from "@/components/results/image-lightbox";
import { RegenerateDialog } from "@/components/results/regenerate-dialog";
import { ResultsGallery } from "@/components/results/results-gallery";
import { Button } from "@/components/ui/button";
import {
  deleteProject,
  fetchGenerationResults,
  fetchGenerationStatus,
  fetchHealth,
  regenerateSlide,
} from "@/lib/api/generations";
import type {
  GenerationResultsResponse,
  GenerationStatusResponse,
  HealthResponse,
  SlideResultItem,
} from "@/types/generation";

const TERMINAL_STATUSES = new Set([
  "completed",
  "partially_completed",
  "failed",
]);

const ACTIVE_SLIDE_STATUSES = new Set([
  "generating",
  "generated",
  "composing",
  "reviewing",
]);

export function ProjectDetailView() {
  const params = useParams<{ id: string }>();
  const generationId = decodeURIComponent(params?.id ?? "");
  const router = useRouter();
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [statusData, setStatusData] = useState<GenerationStatusResponse | null>(
    null
  );
  const [resultsData, setResultsData] =
    useState<GenerationResultsResponse | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const [isPolling, setIsPolling] = useState(false);
  const [errorMessages, setErrorMessages] = useState<string[]>([]);

  const [previewItem, setPreviewItem] = useState<SlideResultItem | null>(null);
  const [regenTarget, setRegenTarget] = useState<SlideResultItem | null>(null);
  const [isRegenerating, setIsRegenerating] = useState(false);
  const [isDeleting, setIsDeleting] = useState(false);

  const isWorkflowBusy = useMemo(() => {
    if (!statusData) return false;
    return !TERMINAL_STATUSES.has(statusData.status);
  }, [statusData]);

  const loadProject = useCallback(async () => {
    try {
      const [nextStatus, nextResults] = await Promise.all([
        fetchGenerationStatus(generationId),
        fetchGenerationResults(generationId),
      ]);
      setStatusData(nextStatus);
      setResultsData(nextResults);

      if (nextStatus.errors.length > 0) {
        setErrorMessages(nextStatus.errors);
      }

      const anySlideActive = nextResults.images.some((img) =>
        ACTIVE_SLIDE_STATUSES.has(img.status)
      );
      const isTerminal = TERMINAL_STATUSES.has(nextStatus.status);
      setIsPolling(!(isTerminal && !anySlideActive));
    } catch (err) {
      const msg =
        err instanceof Error ? err.message : "Failed to load project.";
      setErrorMessages([msg]);
      setIsPolling(false);
    } finally {
      setIsLoading(false);
    }
  }, [generationId]);

  useEffect(() => {
    fetchHealth().then(setHealth).catch(() => {});
    if (!generationId) return;

    let cancelled = false;
    Promise.all([
      fetchGenerationStatus(generationId),
      fetchGenerationResults(generationId),
    ])
      .then(([nextStatus, nextResults]) => {
        if (cancelled) return;
        setStatusData(nextStatus);
        setResultsData(nextResults);
        if (nextStatus.errors.length > 0) {
          setErrorMessages(nextStatus.errors);
        }
        const anySlideActive = nextResults.images.some((img) =>
          ACTIVE_SLIDE_STATUSES.has(img.status)
        );
        const isTerminal = TERMINAL_STATUSES.has(nextStatus.status);
        setIsPolling(!(isTerminal && !anySlideActive));
      })
      .catch((err) => {
        if (cancelled) return;
        const msg =
          err instanceof Error ? err.message : "Failed to load project.";
        setErrorMessages([msg]);
        setIsPolling(false);
      })
      .finally(() => {
        if (!cancelled) setIsLoading(false);
      });

    return () => {
      cancelled = true;
    };
  }, [generationId]);

  useEffect(() => {
    if (!isPolling) return;
    const timer = window.setInterval(() => {
      void loadProject();
    }, 2500);
    return () => window.clearInterval(timer);
  }, [isPolling, loadProject]);

  const handleConfirmRegenerate = async (
    slideNumber: number,
    instructions: string,
    editCurrentImage: boolean
  ) => {
    setIsRegenerating(true);
    setErrorMessages([]);
    try {
      await regenerateSlide(
        generationId,
        slideNumber,
        instructions,
        editCurrentImage
      );
      setResultsData((prev) => {
        if (!prev) return prev;
        return {
          ...prev,
          images: prev.images.map((img) =>
            img.slide_number === slideNumber
              ? { ...img, status: "generating", error: null }
              : img
          ),
        };
      });
      setRegenTarget(null);
      setIsPolling(true);
    } catch (err) {
      const msg =
        err instanceof Error ? err.message : "Failed to regenerate slide.";
      setErrorMessages([msg]);
    } finally {
      setIsRegenerating(false);
    }
  };

  const handleDelete = async () => {
    if (!window.confirm("Delete this project and its stored images?")) return;
    setIsDeleting(true);
    try {
      await deleteProject(generationId);
      router.push("/projects");
    } catch (err) {
      const msg =
        err instanceof Error ? err.message : "Could not delete project.";
      setErrorMessages([msg]);
      setIsDeleting(false);
    }
  };

  return (
    <div className="min-h-screen bg-[#09090B] text-zinc-100">
      <Header health={health} />

      <main className="mx-auto max-w-[1440px] space-y-5 px-4 py-6 sm:px-6 lg:px-8 lg:py-8">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <Link href="/projects">
            <Button variant="secondary" size="sm">
              <ArrowLeft className="h-3.5 w-3.5" />
              <span>Back to Projects</span>
            </Button>
          </Link>

          <Button
            variant="ghost"
            size="sm"
            disabled={isWorkflowBusy || isDeleting}
            onClick={handleDelete}
            className="border border-zinc-800 text-zinc-400 hover:border-red-500/40 hover:bg-red-950/40 hover:text-red-300"
          >
            {isDeleting ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin" />
            ) : (
              <Trash2 className="h-3.5 w-3.5" />
            )}
            <span>Delete Project</span>
          </Button>
        </div>

        {errorMessages.length > 0 && (
          <ErrorState
            messages={errorMessages}
            onDismiss={() => setErrorMessages([])}
          />
        )}

        {isLoading ? (
          <div className="flex min-h-[420px] flex-col items-center justify-center rounded-2xl border border-zinc-800 bg-[#121318] p-8">
            <Loader2 className="mb-3 h-6 w-6 animate-spin text-amber-400" />
            <p className="text-sm text-zinc-400">Loading project slides...</p>
          </div>
        ) : (
          <>
            {statusData && (
              <GenerationProgress status={statusData} results={resultsData} />
            )}

            {resultsData && resultsData.images.length > 0 && (
              <ResultsGallery
                results={resultsData}
                isParentBusy={isWorkflowBusy}
                onPreview={setPreviewItem}
                onRegenerate={setRegenTarget}
              />
            )}
          </>
        )}
      </main>

      <ImageLightbox
        item={previewItem}
        allItems={resultsData?.images ?? []}
        contentType={resultsData?.content_type ?? "carousel"}
        onClose={() => setPreviewItem(null)}
        onSelect={setPreviewItem}
        onRegenerate={setRegenTarget}
      />

      <RegenerateDialog
        slide={regenTarget}
        isSubmitting={isRegenerating}
        onClose={() => setRegenTarget(null)}
        onConfirm={handleConfirmRegenerate}
      />
    </div>
  );
}
