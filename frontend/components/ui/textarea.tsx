import React from "react";
import { cn } from "@/lib/utils/cn";

type TextareaProps = React.TextareaHTMLAttributes<HTMLTextAreaElement>;

export function Textarea({ className, ...props }: TextareaProps) {
  return (
    <textarea
      className={cn(
        "w-full rounded-xl border border-zinc-800 bg-zinc-950/90 px-3.5 py-3 text-sm text-zinc-100 placeholder:text-zinc-500 transition-colors focus:border-zinc-500 focus:bg-zinc-950 focus:outline-none focus:ring-2 focus:ring-zinc-700/60 disabled:opacity-50 resize-y",
        className
      )}
      {...props}
    />
  );
}
