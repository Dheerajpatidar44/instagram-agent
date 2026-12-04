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

      {results.news_source && (
        <div className="rounded-xl border border-emerald-500/20 bg-emerald-500/5 px-4 py-3 text-xs text-zinc-300">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <span className="font-semibold text-emerald-300">
                Verified News Source ({results.news_source.category.toUpperCase()}):{" "}
              </span>
              <span className="text-zinc-100">{results.news_source.source_name}</span>
              {" · "}
              <a
                href={results.news_source.source_url}
                target="_blank"
                rel="noopener noreferrer"
                className="text-amber-400 underline hover:text-amber-300"
              >
                Open Original Article
              </a>
            </div>
            {results.ig_publish_status && results.ig_publish_status !== "not_published" && (
              <span className="rounded-full border border-zinc-700 bg-zinc-900 px-2.5 py-0.5 text-[11px] font-medium text-zinc-200">
                IG: {results.ig_publish_status}
                {results.ig_media_id ? ` (${results.ig_media_id})` : ""}
              </span>
            )}
          </div>
          {results.ig_caption && (
            <p className="mt-2 whitespace-pre-line text-zinc-400">
              <span className="font-medium text-zinc-200">Caption: </span>
              {results.ig_caption}
            </p>
          )}
        </div>
      )}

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
