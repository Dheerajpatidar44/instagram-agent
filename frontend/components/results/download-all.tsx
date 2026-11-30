"use client";

import React from "react";
import { Download } from "lucide-react";
import { Button } from "@/components/ui/button";
import { getDownloadAllZipUrl } from "@/lib/api/generations";

interface DownloadAllButtonProps {
  generationId: string;
  completedCount: number;
}

export function DownloadAllButton({
  generationId,
  completedCount,
}: DownloadAllButtonProps) {
  if (completedCount <= 0) return null;

  const zipUrl = getDownloadAllZipUrl(generationId);

  return (
    <a href={zipUrl} download={`${generationId}_images.zip`}>
      <Button variant="primary" size="md">
        <Download className="h-4 w-4" />
        <span>Download All Images</span>
      </Button>
    </a>
  );
}
