"use client";

import React from "react";
import { Layers, Smartphone } from "lucide-react";
import { cn } from "@/lib/utils/cn";
import type { ContentType } from "@/types/generation";

interface ContentTypeSelectorProps {
  value: ContentType;
  onChange: (value: ContentType) => void;
  disabled?: boolean;
}

export function ContentTypeSelector({
  value,
  onChange,
  disabled,
}: ContentTypeSelectorProps) {
  const options: Array<{
    id: ContentType;
    title: string;
    meta: string;
    icon: React.ReactNode;
  }> = [
    {
      id: "carousel",
      title: "Carousel",
      meta: "1080 × 1350 · 4:5",
      icon: <Layers className="h-4 w-4" />,
    },
    {
      id: "story",
      title: "Story",
      meta: "1080 × 1920 · 9:16",
      icon: <Smartphone className="h-4 w-4" />,
    },
  ];

  return (
    <div className="space-y-2">
      <span className="block text-sm font-medium text-zinc-200">
        Content format
      </span>
      <div className="grid grid-cols-2 gap-2.5">
        {options.map((option) => {
          const active = value === option.id;
          return (
            <button
              key={option.id}
              type="button"
              disabled={disabled}
              onClick={() => onChange(option.id)}
              className={cn(
                "flex items-center gap-3 rounded-xl border p-3 text-left transition-all cursor-pointer disabled:cursor-not-allowed disabled:opacity-60",
                active
                  ? "border-amber-400/60 bg-zinc-800/90 text-white shadow-sm ring-1 ring-amber-400/30"
                  : "border-zinc-800 bg-zinc-950/70 text-zinc-300 hover:border-zinc-700 hover:bg-zinc-900"
              )}
            >
              <div
                className={cn(
                  "flex h-8 w-8 shrink-0 items-center justify-center rounded-lg",
                  active
                    ? "bg-amber-400/15 text-amber-300"
                    : "bg-zinc-900 text-zinc-400"
                )}
              >
                {option.icon}
              </div>
              <div>
                <div className="text-sm font-medium leading-tight">
                  {option.title}
                </div>
                <div
                  className={cn(
                    "mt-0.5 text-[11px]",
                    active ? "text-zinc-300" : "text-zinc-500"
                  )}
                >
                  {option.meta}
                </div>
              </div>
            </button>
          );
        })}
      </div>
    </div>
  );
}
