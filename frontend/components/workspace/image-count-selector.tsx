"use client";

import React from "react";
import { Minus, Plus } from "lucide-react";
import { cn } from "@/lib/utils/cn";
import type { ContentType } from "@/types/generation";

interface ImageCountSelectorProps {
  contentType: ContentType;
  value: number;
  onChange: (value: number) => void;
  disabled?: boolean;
}

export function ImageCountSelector({
  contentType,
  value,
  onChange,
  disabled,
}: ImageCountSelectorProps) {
  const min = contentType === "carousel" ? 2 : 1;
  const max = 10;

  const setSafe = (next: number) => {
    const clamped = Math.max(min, Math.min(max, next));
    onChange(clamped);
  };

  return (
    <div className="space-y-2">
      <div className="flex items-center justify-between">
        <span className="text-sm font-medium text-zinc-200">
          Number of images
        </span>
        <span className="text-xs text-zinc-400">
          {min} to {max} {contentType === "carousel" ? "slides" : "frames"}
        </span>
      </div>

      <div className="flex items-center justify-between gap-2 rounded-xl border border-zinc-800 bg-zinc-950/70 px-2.5 py-2">
        <button
          type="button"
          disabled={disabled || value <= min}
          onClick={() => setSafe(value - 1)}
          aria-label="Decrease image count"
          className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg border border-zinc-800 bg-zinc-900 text-zinc-300 transition-colors hover:border-zinc-700 hover:bg-zinc-800 hover:text-white disabled:opacity-35 cursor-pointer disabled:cursor-not-allowed"
        >
          <Minus className="h-3.5 w-3.5" />
        </button>

        <div className="flex flex-wrap items-center justify-center gap-1">
          {Array.from({ length: max - min + 1 }, (_, i) => min + i).map((num) => (
            <button
              key={num}
              type="button"
              disabled={disabled}
              onClick={() => setSafe(num)}
              className={cn(
                "h-7 w-7 rounded-lg text-xs font-medium transition-colors cursor-pointer disabled:cursor-not-allowed",
                value === num
                  ? "bg-zinc-100 text-zinc-950 font-semibold shadow-sm"
                  : "text-zinc-400 hover:bg-zinc-800 hover:text-zinc-100"
              )}
            >
              {num}
            </button>
          ))}
        </div>

        <button
          type="button"
          disabled={disabled || value >= max}
          onClick={() => setSafe(value + 1)}
          aria-label="Increase image count"
          className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg border border-zinc-800 bg-zinc-900 text-zinc-300 transition-colors hover:border-zinc-700 hover:bg-zinc-800 hover:text-white disabled:opacity-35 cursor-pointer disabled:cursor-not-allowed"
        >
          <Plus className="h-3.5 w-3.5" />
        </button>
      </div>
    </div>
  );
}
