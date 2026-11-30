import React from "react";
import { Cloud, Sparkles } from "lucide-react";
import type { HealthResponse } from "@/types/generation";

interface HeaderProps {
  health: HealthResponse | null;
}

export function Header({ health }: HeaderProps) {
  return (
    <header className="sticky top-0 z-30 border-b border-zinc-800/90 bg-[#09090B]/90 backdrop-blur-md">
      <div className="mx-auto flex h-16 max-w-[1440px] items-center justify-between gap-3 px-4 sm:px-6 lg:px-8">
        <div className="flex items-center gap-3">
          <div className="flex h-9 w-9 items-center justify-center rounded-xl border border-zinc-700 bg-zinc-900 text-amber-400 shadow-sm">
            <Sparkles className="h-4 w-4" />
          </div>
          <div className="flex items-baseline gap-2.5">
            <span className="text-base font-semibold tracking-tight text-zinc-100">
              StudioFrame
            </span>
            <span className="hidden rounded-full border border-zinc-800 bg-zinc-900 px-2.5 py-0.5 text-[11px] font-medium tracking-wide text-zinc-400 sm:inline-block">
              AI Creative Studio
            </span>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2 text-xs">
          {health ? (
            <>
              {health.dev_mock_mode ? (
                <span className="inline-flex items-center gap-1.5 rounded-full border border-amber-500/30 bg-amber-500/10 px-2.5 py-1 font-medium text-amber-300">
                  <span className="h-1.5 w-1.5 rounded-full bg-amber-400" />
                  Dev Mock Mode
                </span>
              ) : health.api_key_configured ? (
                <span className="inline-flex items-center gap-1.5 rounded-full border border-emerald-500/30 bg-emerald-500/10 px-2.5 py-1 font-medium text-emerald-300">
                  <span className="h-1.5 w-1.5 rounded-full bg-emerald-400" />
                  Gemini Ready
                </span>
              ) : (
                <span className="inline-flex items-center gap-1.5 rounded-full border border-red-500/30 bg-red-500/10 px-2.5 py-1 font-medium text-red-300">
                  <span className="h-1.5 w-1.5 rounded-full bg-red-400" />
                  API Key Missing
                </span>
              )}

              {!health.dev_mock_mode && (
                <span
                  className={
                    health.cloudinary_configured
                      ? "inline-flex items-center gap-1.5 rounded-full border border-sky-500/30 bg-sky-500/10 px-2.5 py-1 font-medium text-sky-300"
                      : "inline-flex items-center gap-1.5 rounded-full border border-zinc-700 bg-zinc-900 px-2.5 py-1 font-medium text-zinc-400"
                  }
                >
                  <Cloud className="h-3 w-3" />
                  {health.cloudinary_configured ? "Cloudinary" : "Cloudinary Unset"}
                </span>
              )}
            </>
          ) : (
            <span className="text-zinc-500">Instagram Visual Agent</span>
          )}
        </div>
      </div>
    </header>
  );
}
