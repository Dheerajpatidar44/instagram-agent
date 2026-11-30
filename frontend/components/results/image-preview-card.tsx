"use client";

import React from "react";
import {
  AlertTriangle,
  CheckCircle2,
  Download,
  Loader2,
  Maximize2,
  RefreshCw,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { getImageAssetUrl } from "@/lib/api/generations";
import { cn } from "@/lib/utils/cn";
import type { ContentType, SlideResultItem } from "@/types/generation";

interface ImagePreviewCardProps {
  item: SlideResultItem;
  contentType: ContentType;
  disableRegenerate?: boolean;
  onPreview: (item: SlideResultItem) => void;
  onRegenerate: (item: SlideResultItem) => void;
}

export function ImagePreviewCard({
  item,
  contentType,
  disableRegenerate,
  onPreview,
  onRegenerate,
}: ImagePreviewCardProps) {
  const aspectClass =
    contentType === "carousel" ? "aspect-[4/5]" : "aspect-[9/16]";
  const imageUrl = getImageAssetUrl(item.image_url);
  const downloadUrl = getImageAssetUrl(item.download_url);
  const isBusy =
    item.status === "pending" ||
    item.status === "generating" ||
    item.status === "generated" ||
    item.status === "composing" ||
    item.status === "reviewing";

  return (
    <div className="flex flex-col overflow-hidden rounded-2xl border border-zinc-800/90 bg-[#121318] shadow-lg">
      {/* Top Bar */}
      <div className="flex items-center justify-between border-b border-zinc-800/80 px-3.5 py-2.5">
        <div className="flex items-center gap-2">
          <span className="rounded-md border border-zinc-700/80 bg-zinc-900 px-2 py-0.5 text-xs font-semibold text-zinc-100">
            Slide {item.slide_number}
          </span>
        </div>

        {item.quality_status && item.status === "completed" && (
          <span
            title={
              item.quality_issues.length
                ? item.quality_issues.join("; ")
                : "Quality check passed"
            }
            className={cn(
              "inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-[11px] font-medium",
              item.quality_status === "pass" &&
                "border-emerald-500/30 bg-emerald-500/10 text-emerald-300",
              item.quality_status === "warning" &&
                "border-amber-500/30 bg-amber-500/10 text-amber-300",
              item.quality_status === "needs_correction" &&
                "border-orange-500/30 bg-orange-500/10 text-orange-300"
            )}
          >
            {item.quality_status === "pass" ? (
              <CheckCircle2 className="h-3 w-3" />
            ) : (
              <AlertTriangle className="h-3 w-3" />
            )}
            <span>
              {item.quality_score
                ? `${item.quality_score.toFixed(1)}/10`
                : item.quality_status}
            </span>
          </span>
        )}
      </div>

      {/* Aspect-Locked Image Canvas */}
      <div
        className={cn(
          "relative w-full overflow-hidden bg-zinc-950",
          aspectClass
        )}
      >
        {imageUrl && item.status === "completed" ? (
          <button
            type="button"
            onClick={() => onPreview(item)}
            className="group relative h-full w-full cursor-pointer focus:outline-none"
            aria-label={`Preview slide ${item.slide_number}`}
          >
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img
              src={imageUrl}
              alt={`Slide ${item.slide_number}`}
              className="h-full w-full object-cover transition-transform duration-300 group-hover:scale-[1.015]"
            />
            <div className="absolute inset-0 flex items-center justify-center bg-black/0 opacity-0 transition-all group-hover:bg-black/35 group-hover:opacity-100">
              <span className="inline-flex items-center gap-1.5 rounded-full border border-white/15 bg-zinc-900/95 px-3 py-1.5 text-xs font-medium text-zinc-100 shadow-lg">
                <Maximize2 className="h-3.5 w-3.5" />
                Preview
              </span>
            </div>
          </button>
        ) : item.status === "failed" ? (
          <div className="flex h-full flex-col items-center justify-center p-5 text-center">
            <AlertTriangle className="mb-2 h-6 w-6 text-red-400" />
            <p className="text-xs font-semibold text-red-300">
              Slide generation failed
            </p>
            <p className="mt-1 line-clamp-4 text-[11px] text-red-400">
              {item.error || "Unable to generate this slide."}
            </p>
          </div>
        ) : (
          <div className="flex h-full flex-col items-center justify-center p-5 text-center">
            <Loader2 className="mb-2.5 h-6 w-6 animate-spin text-amber-400" />
            <p className="text-xs font-medium capitalize text-zinc-300">
              {item.status}...
            </p>
            {item.headline && (
              <p className="mt-1.5 line-clamp-2 max-w-[85%] text-[11px] text-zinc-500">
                {item.headline}
              </p>
            )}
          </div>
        )}
      </div>

      {/* Actions */}
      <div className="flex items-center justify-between gap-2 border-t border-zinc-800/80 p-3">
        {downloadUrl && item.status === "completed" ? (
          <a
            href={downloadUrl}
            download={`slide_${String(item.slide_number).padStart(2, "0")}.png`}
            className="flex-1"
          >
            <Button variant="secondary" size="sm" className="w-full">
              <Download className="h-3.5 w-3.5" />
              <span>Download</span>
            </Button>
          </a>
        ) : (
          <Button variant="secondary" size="sm" disabled className="flex-1">
            <Download className="h-3.5 w-3.5" />
            <span>Download</span>
          </Button>
        )}

        <Button
          variant="ghost"
          size="sm"
          disabled={disableRegenerate || isBusy}
          onClick={() => onRegenerate(item)}
          className="flex-1 border border-zinc-800"
        >
          <RefreshCw className={cn("h-3.5 w-3.5", isBusy && "animate-spin")} />
          <span>Regenerate</span>
        </Button>
      </div>
    </div>
  );
}
