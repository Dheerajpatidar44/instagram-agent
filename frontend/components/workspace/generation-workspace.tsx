"use client";

import React, { useCallback, useEffect, useMemo, useState } from "react";
import { Header } from "@/components/header";
import { EmptyState } from "@/components/results/empty-state";
import { ErrorState } from "@/components/results/error-state";
import { GenerationProgress } from "@/components/results/generation-progress";
import { ImageLightbox } from "@/components/results/image-lightbox";
import { RegenerateDialog } from "@/components/results/regenerate-dialog";
import { ResultsGallery } from "@/components/results/results-gallery";
import { ContentInput } from "@/components/workspace/content-input";
import { ContentTypeSelector } from "@/components/workspace/content-type-selector";
import { GenerateButton } from "@/components/workspace/generate-button";
import { ImageCountSelector } from "@/components/workspace/image-count-selector";
import { ReferenceUpload } from "@/components/workspace/reference-upload";
import {
  createGeneration,
  fetchGenerationResults,
  fetchGenerationStatus,
  fetchHealth,
  regenerateSlide,
} from "@/lib/api/generations";
import type {
  ContentType,
  GenerationResultsResponse,
  GenerationStatusResponse,
  HealthResponse,
  LocalReferenceFile,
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

export function GenerationWorkspace() {
  const [health, setHealth] = useState<HealthResponse | null>(null);

  // Form state
  const [content, setContent] = useState("");
  const [contentType, setContentType] = useState<ContentType>("carousel");
  const [imageCount, setImageCount] = useState<number>(5);
  const [countTouched, setCountTouched] = useState(false);
  const [referenceFiles, setReferenceFiles] = useState<LocalReferenceFile[]>([]);

  // Generation & polling state
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [generationId, setGenerationId] = useState<string | null>(null);
  const [statusData, setStatusData] = useState<GenerationStatusResponse | null>(
    null
  );
  const [resultsData, setResultsData] =
    useState<GenerationResultsResponse | null>(null);
  const [isPolling, setIsPolling] = useState(false);
  const [errorMessages, setErrorMessages] = useState<string[]>([]);

  // Modal state
  const [previewItem, setPreviewItem] = useState<SlideResultItem | null>(null);
  const [regenTarget, setRegenTarget] = useState<SlideResultItem | null>(null);
  const [isRegenerating, setIsRegenerating] = useState(false);

  useEffect(() => {
    fetchHealth()
      .then(setHealth)
      .catch(() => {
        // Handled when user attempts a generation if backend is down
      });
  }, []);

  const handleContentTypeChange = (nextType: ContentType) => {
    setContentType(nextType);
    if (!countTouched) {
      setImageCount(nextType === "carousel" ? 5 : 3);
    } else if (nextType === "carousel" && imageCount < 2) {
      setImageCount(2);
    }
  };

  const handleImageCountChange = (next: number) => {
    setCountTouched(true);
    setImageCount(next);
  };

  const isWorkflowBusy = useMemo(() => {
    if (!statusData) return false;
    return !TERMINAL_STATUSES.has(statusData.status);
  }, [statusData]);

  const pollOnce = useCallback(async (genId: string) => {
    try {
      const [nextStatus, nextResults] = await Promise.all([
        fetchGenerationStatus(genId),
        fetchGenerationResults(genId),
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

      if (isTerminal && !anySlideActive) {
        setIsPolling(false);
      }
    } catch (err) {
      const msg =
        err instanceof Error ? err.message : "Failed to fetch generation status.";
      setErrorMessages([msg]);
      setIsPolling(false);
    }
  }, []);

  useEffect(() => {
    if (!generationId || !isPolling) return;

    const timer = window.setInterval(() => {
      void pollOnce(generationId);
    }, 2500);

    return () => window.clearInterval(timer);
  }, [generationId, isPolling, pollOnce]);

  const handleGenerate = async () => {
    if (isSubmitting || isWorkflowBusy) return;
    setErrorMessages([]);

    const trimmed = content.trim();
    if (trimmed.length < 3) {
      setErrorMessages([
        "Please describe what you want to create (at least 3 characters).",
      ]);
      return;
    }

    const minCount = contentType === "carousel" ? 2 : 1;
    if (imageCount < minCount || imageCount > 10) {
      setErrorMessages([
        `Number of images for ${contentType} must be between ${minCount} and 10.`,
      ]);
      return;
    }

    setIsSubmitting(true);
    try {
      const created = await createGeneration({
        content: trimmed,
        contentType,
        imageCount,
        referenceFiles: referenceFiles.map((r) => r.file),
      });
      setGenerationId(created.generation_id);
      setStatusData(null);
      setResultsData(null);
      setIsPolling(true);
      await pollOnce(created.generation_id);
    } catch (err) {
      const msg =
        err instanceof Error
          ? err.message
          : "Could not start image generation.";
      setErrorMessages([msg]);
      setIsPolling(false);
    } finally {
      setIsSubmitting(false);
    }
  };

  const handleConfirmRegenerate = async (
    slideNumber: number,
    instructions: string,
    editCurrentImage: boolean
  ) => {
    if (!generationId) return;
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

  return (
    <div className="min-h-screen bg-[#09090B] text-zinc-100">
      <Header health={health} />

      <main className="mx-auto max-w-[1440px] px-4 py-6 sm:px-6 lg:px-8 lg:py-8">
        <div className="grid grid-cols-1 gap-6 lg:grid-cols-[440px_minmax(0,1fr)] lg:items-start xl:grid-cols-[470px_minmax(0,1fr)]">
          {/* Left Panel: Generation Configuration */}
          <section
            aria-label="Generation configuration"
            className="rounded-2xl border border-zinc-800/90 bg-[#121318] p-5 shadow-xl sm:p-6"
          >
            <div className="mb-5 border-b border-zinc-800/80 pb-4">
              <h1 className="text-base font-semibold tracking-tight text-zinc-100">
                Create Instagram Visuals
              </h1>
              <p className="mt-1 text-xs text-zinc-400">
                Describe your idea or script, choose format and references, and
                generate ready-to-post images.
              </p>
            </div>

            <div className="space-y-5">
              <ContentInput
                value={content}
                onChange={setContent}
                disabled={isSubmitting || isWorkflowBusy}
              />

              <ContentTypeSelector
                value={contentType}
                onChange={handleContentTypeChange}
                disabled={isSubmitting || isWorkflowBusy}
              />

              <ImageCountSelector
                contentType={contentType}
                value={imageCount}
                onChange={handleImageCountChange}
                disabled={isSubmitting || isWorkflowBusy}
              />

              <ReferenceUpload
                files={referenceFiles}
                onChange={setReferenceFiles}
                disabled={isSubmitting || isWorkflowBusy}
              />

              <div className="pt-1">
                <GenerateButton
                  onClick={handleGenerate}
                  isSubmitting={isSubmitting}
                  isActive={isWorkflowBusy}
                />
              </div>
            </div>
          </section>

          {/* Right Panel: Preview & Results */}
          <section aria-label="Preview and results" className="space-y-5">
            {errorMessages.length > 0 && (
              <ErrorState
                messages={errorMessages}
                onDismiss={() => setErrorMessages([])}
              />
            )}

            {!generationId || (!statusData && !resultsData) ? (
              <EmptyState contentType={contentType} imageCount={imageCount} />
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
          </section>
        </div>
      </main>

      <ImageLightbox
        item={previewItem}
        allItems={resultsData?.images ?? []}
        contentType={resultsData?.content_type ?? contentType}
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
