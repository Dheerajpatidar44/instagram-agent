"use client";

import React from "react";
import { Textarea } from "@/components/ui/textarea";

interface ContentInputProps {
  value: string;
  onChange: (value: string) => void;
  disabled?: boolean;
}

export function ContentInput({ value, onChange, disabled }: ContentInputProps) {
  return (
    <div className="space-y-2">
      <div className="flex items-center justify-between">
        <label
          htmlFor="content-input"
          className="text-sm font-medium text-zinc-200"
        >
          Describe what you want to create
        </label>
        <span className="font-mono text-[11px] text-zinc-500">
          {value.length.toLocaleString()} / 12,000
        </span>
      </div>
      <Textarea
        id="content-input"
        rows={7}
        maxLength={12000}
        value={value}
        onChange={(e) => onChange(e.target.value)}
        disabled={disabled}
        placeholder="Write your Instagram post idea, script, product description, topic or creative brief..."
        className="min-h-[172px] leading-relaxed"
      />
      <p className="text-xs text-zinc-400">
        Enter a creative prompt, topic, or detailed script — visuals and any
        typography follow your brief directly.
      </p>
    </div>
  );
}
