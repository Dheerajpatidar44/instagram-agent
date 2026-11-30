"use client";

import React from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { Cloud, FolderKanban, Sparkles, Wand2 } from "lucide-react";
import { cn } from "@/lib/utils/cn";
import type { HealthResponse } from "@/types/generation";

interface HeaderProps {
  health: HealthResponse | null;
}

export function Header({ health }: HeaderProps) {
  const pathname = usePathname();
  const isProjects = pathname?.startsWith("/projects");

  return (
    <header className="sticky top-0 z-30 border-b border-zinc-800/90 bg-[#09090B]/90 backdrop-blur-md">
      <div className="mx-auto flex h-16 max-w-[1440px] items-center justify-between gap-4 px-4 sm:px-6 lg:px-8">
        <div className="flex items-center gap-6">
          <Link href="/" className="flex items-center gap-3">
            <div className="flex h-9 w-9 items-center justify-center rounded-xl border border-zinc-700 bg-zinc-900 text-amber-400 shadow-sm">
              <Sparkles className="h-4 w-4" />
            </div>
            <div className="flex items-baseline gap-2.5">
              <span className="text-base font-semibold tracking-tight text-zinc-100">
                StudioFrame
              </span>
              <span className="hidden rounded-full border border-zinc-800 bg-zinc-900 px-2.5 py-0.5 text-[11px] font-medium tracking-wide text-zinc-400 md:inline-block">
                AI Creative Studio
              </span>
            </div>
          </Link>

          <nav aria-label="Primary navigation" className="flex items-center gap-1 rounded-xl border border-zinc-800 bg-zinc-950 p-1">
            <Link
              href="/"
              className={cn(
                "inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-medium transition-colors",
                !isProjects
                  ? "bg-zinc-100 text-zinc-950 shadow-sm"
                  : "text-zinc-400 hover:bg-zinc-900 hover:text-zinc-100"
              )}
            >
              <Wand2 className="h-3.5 w-3.5" />
              <span>Studio</span>
            </Link>
            <Link
              href="/projects"
              className={cn(
                "inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-medium transition-colors",
                isProjects
                  ? "bg-zinc-100 text-zinc-950 shadow-sm"
                  : "text-zinc-400 hover:bg-zinc-900 hover:text-zinc-100"
              )}
            >
              <FolderKanban className="h-3.5 w-3.5" />
              <span>Projects</span>
            </Link>
          </nav>
        </div>

        <div className="hidden flex-wrap items-center gap-2 text-xs sm:flex">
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
