"use client";

import React, { useRef, useState } from "react";
import { ImagePlus, X } from "lucide-react";
import { cn } from "@/lib/utils/cn";
import type { LocalReferenceFile } from "@/types/generation";

const ALLOWED_TYPES = new Set([
  "image/png",
  "image/jpeg",
  "image/jpg",
  "image/webp",
]);
const ALLOWED_EXTS = [".png", ".jpg", ".jpeg", ".webp"];
const MAX_FILES = 5;
const MAX_SIZE_BYTES = 10 * 1024 * 1024;

interface ReferenceUploadProps {
  files: LocalReferenceFile[];
  onChange: (files: LocalReferenceFile[]) => void;
  disabled?: boolean;
}

export function ReferenceUpload({
  files,
  onChange,
  disabled,
}: ReferenceUploadProps) {
  const inputRef = useRef<HTMLInputElement | null>(null);
  const [isDragging, setIsDragging] = useState(false);
  const [uploadError, setUploadError] = useState<string | null>(null);

  const handleFiles = (incoming: FileList | null) => {
    if (!incoming || disabled) return;
    setUploadError(null);

    const next = [...files];
    for (const file of Array.from(incoming)) {
      if (next.length >= MAX_FILES) {
        setUploadError(`Maximum ${MAX_FILES} reference images allowed.`);
        break;
      }

      const lowerName = file.name.toLowerCase();
      const validExt = ALLOWED_EXTS.some((ext) => lowerName.endsWith(ext));
      const validMime = !file.type || ALLOWED_TYPES.has(file.type.toLowerCase());
      if (!validExt || !validMime) {
        setUploadError(
          `'${file.name}' is not supported. Use PNG, JPG, JPEG, or WebP.`
        );
        continue;
      }

      if (file.size === 0 || file.size > MAX_SIZE_BYTES) {
        setUploadError(`'${file.name}' must be between 1 byte and 10 MB.`);
        continue;
      }

      next.push({
        id: `${file.name}-${file.size}-${crypto.randomUUID()}`,
        file,
        previewUrl: URL.createObjectURL(file),
      });
    }

    onChange(next);
  };

  const removeFile = (id: string) => {
    const target = files.find((f) => f.id === id);
    if (target) {
      URL.revokeObjectURL(target.previewUrl);
    }
    onChange(files.filter((f) => f.id !== id));
    setUploadError(null);
  };

  return (
    <div className="space-y-2">
      <div className="flex items-center justify-between">
        <span className="text-sm font-medium text-zinc-200">
          Reference images{" "}
          <span className="font-normal text-zinc-500">(optional)</span>
        </span>
        <span className="text-xs text-zinc-400">
          {files.length} / {MAX_FILES} · PNG, JPG, WebP
        </span>
      </div>

      <div
        onDragOver={(e) => {
          e.preventDefault();
          if (!disabled) setIsDragging(true);
        }}
        onDragLeave={() => setIsDragging(false)}
        onDrop={(e) => {
          e.preventDefault();
          setIsDragging(false);
          handleFiles(e.dataTransfer.files);
        }}
        onClick={() => !disabled && inputRef.current?.click()}
        className={cn(
          "flex cursor-pointer flex-col items-center justify-center rounded-xl border border-dashed px-4 py-5 text-center transition-colors",
          isDragging
            ? "border-amber-400/70 bg-amber-400/5"
            : "border-zinc-700/80 bg-zinc-950/60 hover:border-zinc-500 hover:bg-zinc-900/70",
          disabled && "cursor-not-allowed opacity-60"
        )}
      >
        <input
          ref={inputRef}
          type="file"
          multiple
          accept=".png,.jpg,.jpeg,.webp,image/png,image/jpeg,image/webp"
          disabled={disabled}
          className="hidden"
          onChange={(e) => {
            handleFiles(e.target.files);
            e.target.value = "";
          }}
        />
        <ImagePlus className="mb-2 h-5 w-5 text-zinc-400" />
        <p className="text-xs font-medium text-zinc-200">
          Drop product, brand, logo, or style references here
        </p>
        <p className="mt-0.5 text-[11px] text-zinc-500">
          Click to browse · up to 10 MB each
        </p>
      </div>

      {uploadError && (
        <p className="text-xs text-red-400" role="alert">
          {uploadError}
        </p>
      )}

      {files.length > 0 && (
        <div className="grid grid-cols-3 gap-2.5 pt-1 sm:grid-cols-5">
          {files.map((item) => (
            <div
              key={item.id}
              className="group relative overflow-hidden rounded-lg border border-zinc-800 bg-zinc-950"
            >
              <div className="aspect-square w-full overflow-hidden bg-zinc-900">
                {/* eslint-disable-next-line @next/next/no-img-element */}
                <img
                  src={item.previewUrl}
                  alt={item.file.name}
                  className="h-full w-full object-cover"
                />
              </div>
              <button
                type="button"
                disabled={disabled}
                onClick={(e) => {
                  e.stopPropagation();
                  removeFile(item.id);
                }}
                aria-label={`Remove ${item.file.name}`}
                className="absolute right-1 top-1 flex h-5 w-5 items-center justify-center rounded-full bg-black/80 text-zinc-100 ring-1 ring-white/20 transition hover:bg-black cursor-pointer"
              >
                <X className="h-3 w-3" />
              </button>
              <div className="truncate px-1.5 py-1 text-[10px] text-zinc-400">
                {item.file.name}
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
