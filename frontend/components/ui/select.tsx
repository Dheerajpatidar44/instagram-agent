import React from "react";
import { cn } from "@/lib/utils/cn";

type SelectProps = React.SelectHTMLAttributes<HTMLSelectElement>;

export function Select({ className, children, ...props }: SelectProps) {
  return (
    <select
      className={cn(
        "h-10 w-full rounded-xl border border-zinc-800 bg-zinc-950 px-3 text-sm text-zinc-100 transition-colors focus:border-zinc-500 focus:outline-none focus:ring-2 focus:ring-zinc-700/60 disabled:opacity-50",
        className
      )}
      {...props}
    >
      {children}
    </select>
  );
}
