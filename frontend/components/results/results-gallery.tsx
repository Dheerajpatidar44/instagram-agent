"use client";

import React from "react";
import { DownloadAllButton } from "@/components/results/download-all";
import { ImagePreviewCard } from "@/components/results/image-preview-card";
import type {
  GenerationResultsResponse,
  SlideResultItem,
} from "@/types/generation";

interface ResultsGalleryProps {
  results: GenerationResultsResponse;
  isParentBusy: boolean;
  onPreview: (item: SlideResultItem) => void;
  onRegenerate: (item: SlideResultItem) => void;
}

export function ResultsGallery({
  results,
  isParentBusy,
  onPreview,
  onRegenerate,
}: ResultsGalleryProps) {
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-zinc-800/90 bg-[#121318] px-5 py-4 shadow-lg">
        <div>
          <h2 className="text-base font-semibold text-zinc-100">
            {results.content_plan?.title || "Generated Studio Assets"}
          </h2>
          <p className="mt-0.5 text-xs text-zinc-400">
            {results.completed_images} of {results.requested_images} slides
            ready ·{" "}
            {results.content_type === "carousel"
              ? "1080×1350 (4:5)"
              : "1080×1920 (9:16)"}
          </p>
        </div>

        <DownloadAllButton
          generationId={results.generation_id}
          completedCount={results.completed_images}
        />
      </div>

      {results.quality_results?.summary && (
        <div className="rounded-xl border border-zinc-800 bg-zinc-900/70 px-4 py-3 text-xs text-zinc-300">
          <span className="font-semibold text-zinc-100">
            AI Quality Review ({results.quality_results.overall_score.toFixed(1)}/10):{" "}
          </span>
          {results.quality_results.summary}
        </div>
      )}

      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-3">
        {results.images.map((item) => (
          <ImagePreviewCard
            key={item.image_id}
            item={item}
            contentType={results.content_type}
            disableRegenerate={isParentBusy}
            onPreview={onPreview}
            onRegenerate={onRegenerate}
          />
        ))}
      </div>
    </div>
  );
}
