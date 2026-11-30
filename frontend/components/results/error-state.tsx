import React from "react";
import { AlertCircle } from "lucide-react";

interface ErrorStateProps {
  title?: string;
  messages: string[];
  onDismiss?: () => void;
}

export function ErrorState({
  title = "Generation issue",
  messages,
  onDismiss,
}: ErrorStateProps) {
  if (!messages.length) return null;

  return (
    <div
      className="rounded-2xl border border-red-500/30 bg-red-950/40 p-4 text-red-100"
      role="alert"
    >
      <div className="flex items-start justify-between gap-3">
        <div className="flex items-start gap-2.5">
          <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-red-400" />
          <div className="space-y-1">
            <h3 className="text-sm font-semibold text-red-200">{title}</h3>
            <ul className="space-y-0.5 text-xs text-red-300">
              {messages.map((msg, idx) => (
                <li key={idx}>{msg}</li>
              ))}
            </ul>
          </div>
        </div>
        {onDismiss && (
          <button
            type="button"
            onClick={onDismiss}
            className="text-xs font-medium text-red-300 underline-offset-2 hover:text-red-100 hover:underline cursor-pointer"
          >
            Dismiss
          </button>
        )}
      </div>
    </div>
  );
}
