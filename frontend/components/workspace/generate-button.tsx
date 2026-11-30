"use client";

import React from "react";
import { Loader2, Wand2 } from "lucide-react";
import { Button } from "@/components/ui/button";

interface GenerateButtonProps {
  onClick: () => void;
  isSubmitting: boolean;
  isActive: boolean;
  disabled?: boolean;
}

export function GenerateButton({
  onClick,
  isSubmitting,
  isActive,
  disabled,
}: GenerateButtonProps) {
  const busy = isSubmitting || isActive;

  return (
    <Button
      type="button"
      size="lg"
      onClick={onClick}
      disabled={disabled || busy}
      className="w-full"
    >
      {busy ? (
        <>
          <Loader2 className="h-4 w-4 animate-spin" />
          <span>{isSubmitting ? "Submitting..." : "Generating Studio Assets..."}</span>
        </>
      ) : (
        <>
          <Wand2 className="h-4 w-4" />
          <span>Generate Images</span>
        </>
      )}
    </Button>
  );
}
