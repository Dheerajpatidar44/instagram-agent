"use client";

import React, { useState } from "react";
import { Loader2, RefreshCw, Sparkles } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { Textarea } from "@/components/ui/textarea";
import { cn } from "@/lib/utils/cn";
import type { SlideResultItem } from "@/types/generation";

const SUGGESTIONS = [
  "Fix text spelling or wording",
  "Change the background",
  "Make the visual more premium",
  "Improve the lighting",
  "Keep the product unchanged",
];

interface RegenerateDialogProps {
  slide: SlideResultItem | null;
  isSubmitting: boolean;
  onClose: () => void;
  onConfirm: (
    slideNumber: number,
    instructions: string,
    editCurrentImage: boolean
  ) => Promise<void>;
}

export function RegenerateDialog({
  slide,
  isSubmitting,
  onClose,
  onConfirm,
}: RegenerateDialogProps) {
  const [instructions, setInstructions] = useState("");
  const [editCurrentImage, setEditCurrentImage] = useState(true);

  if (!slide) return null;

  const canEditExisting = slide.status === "completed" && Boolean(slide.image_url);
  const activeEditMode = canEditExisting && editCurrentImage;

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    await onConfirm(slide.slide_number, instructions, activeEditMode);
    setInstructions("");
  };

  return (
    <Dialog
      open={Boolean(slide)}
      onClose={() => {
        if (!isSubmitting) {
          setInstructions("");
          onClose();
        }
      }}
      title={`Regenerate Slide ${slide.slide_number}`}
    >
      <form onSubmit={handleSubmit} className="space-y-4">
        {canEditExisting && (
          <div className="grid grid-cols-2 gap-2 rounded-xl border border-zinc-800 bg-zinc-950 p-1">
            <button
              type="button"
              disabled={isSubmitting}
              onClick={() => setEditCurrentImage(true)}
              className={cn(
                "flex items-center justify-center gap-1.5 rounded-lg px-3 py-2 text-xs font-medium transition-colors cursor-pointer",
                activeEditMode
                  ? "bg-zinc-100 text-zinc-950 shadow-sm"
                  : "text-zinc-400 hover:text-zinc-100"
              )}
            >
              <Sparkles className="h-3.5 w-3.5" />
              <span>Edit Current Image</span>
            </button>
            <button
              type="button"
              disabled={isSubmitting}
              onClick={() => setEditCurrentImage(false)}
              className={cn(
                "flex items-center justify-center gap-1.5 rounded-lg px-3 py-2 text-xs font-medium transition-colors cursor-pointer",
                !activeEditMode
                  ? "bg-zinc-100 text-zinc-950 shadow-sm"
                  : "text-zinc-400 hover:text-zinc-100"
              )}
            >
              <RefreshCw className="h-3.5 w-3.5" />
              <span>Fresh Variation</span>
            </button>
          </div>
        )}

        <p className="text-xs leading-relaxed text-zinc-400">
          {activeEditMode
            ? `Preserves Slide ${slide.slide_number} and applies only the fix you describe below.`
            : `Generates a fresh version of Slide ${slide.slide_number} using your existing plan and references.`}
        </p>

        <div className="space-y-2">
          <label
            htmlFor="regen-instructions"
            className="block text-sm font-medium text-zinc-200"
          >
            {activeEditMode ? "Describe what to fix" : "Tell AI what to improve"}{" "}
            <span className="font-normal text-zinc-500">
              {activeEditMode ? "(recommended)" : "(optional)"}
            </span>
          </label>
          <Textarea
            id="regen-instructions"
            rows={3}
            maxLength={1000}
            value={instructions}
            onChange={(e) => setInstructions(e.target.value)}
            disabled={isSubmitting}
            placeholder={
              activeEditMode
                ? "e.g., Fix the headline spelling to '...' or make the background darker..."
                : "Describe visual or composition improvements for this slide..."
            }
          />
          <div className="flex flex-wrap gap-1.5 pt-0.5">
            {SUGGESTIONS.map((item) => (
              <button
                key={item}
                type="button"
                disabled={isSubmitting}
                onClick={() =>
                  setInstructions((prev) =>
                    prev.trim() ? `${prev.trim()}. ${item}.` : `${item}.`
                  )
                }
                className="rounded-full border border-zinc-700/80 bg-zinc-900 px-2.5 py-1 text-[11px] text-zinc-300 transition-colors hover:border-zinc-500 hover:bg-zinc-800 hover:text-white cursor-pointer"
              >
                + {item}
              </button>
            ))}
          </div>
        </div>

        <div className="flex justify-end gap-2.5 pt-2">
          <Button
            type="button"
            variant="secondary"
            disabled={isSubmitting}
            onClick={() => {
              setInstructions("");
              onClose();
            }}
          >
            Cancel
          </Button>
          <Button type="submit" variant="primary" disabled={isSubmitting}>
            {isSubmitting ? (
              <>
                <Loader2 className="h-4 w-4 animate-spin" />
                <span>Applying...</span>
              </>
            ) : (
              <>
                <RefreshCw className="h-4 w-4" />
                <span>
                  {activeEditMode
                    ? `Fix Slide ${slide.slide_number}`
                    : `Regenerate Slide ${slide.slide_number}`}
                </span>
              </>
            )}
          </Button>
        </div>
      </form>
    </Dialog>
  );
}
