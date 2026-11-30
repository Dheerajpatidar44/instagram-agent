import React from "react";
import { Cloud, Layers, Sparkles } from "lucide-react";
import type { ContentType } from "@/types/generation";

interface EmptyStateProps {
  contentType: ContentType;
  imageCount: number;
}

export function EmptyState({ contentType, imageCount }: EmptyStateProps) {
  const dimensions =
    contentType === "carousel" ? "1080 × 1350 (4:5)" : "1080 × 1920 (9:16)";

  return (
    <div className="flex min-h-[540px] flex-col items-center justify-center rounded-2xl border border-zinc-800/90 bg-[#121318] p-8 text-center shadow-lg">
      <div className="mb-5 flex h-14 w-14 items-center justify-center rounded-2xl border border-zinc-700/80 bg-zinc-900 text-amber-400">
        <Layers className="h-6 w-6" />
      </div>

      <h2 className="text-lg font-semibold tracking-tight text-zinc-100">
        Your creative canvas is ready
      </h2>
      <p className="mt-2 max-w-md text-sm leading-relaxed text-zinc-400">
        Describe your post idea, visual scene, or paste a script on the left.
        The studio agent will plan your frames, generate cohesive artwork, and
        deliver ready-to-post PNGs.
      </p>

      <div className="mt-7 grid w-full max-w-lg grid-cols-1 gap-3 text-left sm:grid-cols-3">
        <div className="rounded-xl border border-zinc-800 bg-zinc-950/80 p-3.5">
          <div className="text-[11px] font-medium uppercase tracking-wider text-zinc-500">
            Format
          </div>
          <div className="mt-1 text-xs font-semibold capitalize text-zinc-100">
            {contentType}
          </div>
          <div className="mt-0.5 text-[11px] text-zinc-400">{dimensions}</div>
        </div>
        <div className="rounded-xl border border-zinc-800 bg-zinc-950/80 p-3.5">
          <div className="text-[11px] font-medium uppercase tracking-wider text-zinc-500">
            Output Set
          </div>
          <div className="mt-1 text-xs font-semibold text-zinc-100">
            {imageCount} {contentType === "carousel" ? "Slides" : "Frames"}
          </div>
          <div className="mt-0.5 text-[11px] text-zinc-400">
            PNG + ZIP export
          </div>
        </div>
        <div className="rounded-xl border border-zinc-800 bg-zinc-950/80 p-3.5">
          <div className="text-[11px] font-medium uppercase tracking-wider text-zinc-500">
            Delivery
          </div>
          <div className="mt-1 flex items-center gap-1.5 text-xs font-semibold text-zinc-100">
            <Sparkles className="h-3 w-3 text-amber-400" />
            <span>AI +</span>
            <Cloud className="h-3 w-3 text-sky-400" />
          </div>
          <div className="mt-0.5 text-[11px] text-zinc-400">
            Cloudinary CDN
          </div>
        </div>
      </div>
    </div>
  );
}
