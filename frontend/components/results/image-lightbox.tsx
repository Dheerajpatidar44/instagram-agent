"use client";

import React from "react";
import { ChevronLeft, ChevronRight, Download, RefreshCw } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { getImageAssetUrl } from "@/lib/api/generations";
import { cn } from "@/lib/utils/cn";
import type { ContentType, SlideResultItem } from "@/types/generation";

interface ImageLightboxProps {
  item: SlideResultItem | null;
  allItems: SlideResultItem[];
  contentType: ContentType;
  onClose: () => void;
  onSelect: (item: SlideResultItem) => void;
  onRegenerate: (item: SlideResultItem) => void;
}

export function ImageLightbox({
  item,
  allItems,
  contentType,
  onClose,
  onSelect,
  onRegenerate,
}: ImageLightboxProps) {
  if (!item) return null;

  const completedItems = allItems.filter(
    (x) => x.status === "completed" && x.image_url
  );
  const currentIndex = completedItems.findIndex(
    (x) => x.slide_number === item.slide_number
  );
  const prevItem = currentIndex > 0 ? completedItems[currentIndex - 1] : null;
  const nextItem =
    currentIndex >= 0 && currentIndex < completedItems.length - 1
      ? completedItems[currentIndex + 1]
      : null;

  const imageUrl = getImageAssetUrl(item.image_url);
  const downloadUrl = getImageAssetUrl(item.download_url);

  return (
    <Dialog
      open={Boolean(item)}
      onClose={onClose}
      title={`Slide ${item.slide_number} Preview`}
      maxWidthClass="max-w-3xl"
    >
      <div className="grid gap-6 md:grid-cols-[minmax(0,1fr)_240px]">
        <div className="flex items-center justify-center rounded-xl border border-zinc-800 bg-zinc-950 p-3">
          {imageUrl && (
            // eslint-disable-next-line @next/next/no-img-element
            <img
              src={imageUrl}
              alt={`Slide ${item.slide_number}`}
              className={cn(
                "max-h-[70vh] w-auto rounded-lg object-contain shadow-lg",
                contentType === "carousel" ? "aspect-[4/5]" : "aspect-[9/16]"
              )}
            />
          )}
        </div>

        <div className="flex flex-col justify-between space-y-4">
          <div className="space-y-3">
            {item.headline && (
              <div>
                <div className="text-[11px] font-medium uppercase tracking-wider text-zinc-500">
                  Headline
                </div>
                <p className="mt-1 text-sm font-semibold text-zinc-100">
                  {item.headline}
                </p>
              </div>
            )}
            {item.supporting_text && (
              <div>
                <div className="text-[11px] font-medium uppercase tracking-wider text-zinc-500">
                  Supporting Text
                </div>
                <p className="mt-1 text-xs leading-relaxed text-zinc-300">
                  {item.supporting_text}
                </p>
              </div>
            )}
            {item.quality_status && (
              <div>
                <div className="text-[11px] font-medium uppercase tracking-wider text-zinc-500">
                  AI Quality Review
                </div>
                <p className="mt-1 text-xs capitalize text-zinc-200">
                  {item.quality_status.replace("_", " ")}
                  {item.quality_score ? ` · ${item.quality_score.toFixed(1)} / 10` : ""}
                </p>
                {item.quality_issues.length > 0 && (
                  <ul className="mt-1 list-disc pl-4 text-[11px] text-zinc-400">
                    {item.quality_issues.map((issue, idx) => (
                      <li key={idx}>{issue}</li>
                    ))}
                  </ul>
                )}
              </div>
            )}
          </div>

          <div className="space-y-2.5 pt-2">
            <div className="flex items-center gap-2">
              <Button
                variant="secondary"
                size="sm"
                disabled={!prevItem}
                onClick={() => prevItem && onSelect(prevItem)}
                className="flex-1"
              >
                <ChevronLeft className="h-4 w-4" />
                <span>Prev</span>
              </Button>
              <Button
                variant="secondary"
                size="sm"
                disabled={!nextItem}
                onClick={() => nextItem && onSelect(nextItem)}
                className="flex-1"
              >
                <span>Next</span>
                <ChevronRight className="h-4 w-4" />
              </Button>
            </div>

            {downloadUrl && (
              <a
                href={downloadUrl}
                download={`slide_${String(item.slide_number).padStart(2, "0")}.png`}
                className="block"
              >
                <Button variant="primary" size="md" className="w-full">
                  <Download className="h-4 w-4" />
                  <span>Download Slide {item.slide_number}</span>
                </Button>
              </a>
            )}

            <Button
              variant="secondary"
              size="md"
              className="w-full"
              onClick={() => {
                onClose();
                onRegenerate(item);
              }}
            >
              <RefreshCw className="h-4 w-4" />
              <span>Regenerate Slide</span>
            </Button>
          </div>
        </div>
      </div>
    </Dialog>
  );
}
