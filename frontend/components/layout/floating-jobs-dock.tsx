"use client";

import React, { useState } from "react";
import Link from "next/link";
import {
  AlertCircle,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  ExternalLink,
  Loader2,
  X,
} from "lucide-react";
import { useBackgroundJobs } from "@/components/providers/background-jobs-provider";

export function FloatingJobsDock() {
  const { jobs, dismissJob, clearCompleted } = useBackgroundJobs();
  const [expanded, setExpanded] = useState(true);

  if (jobs.length === 0) return null;

  const running = jobs.filter(
    (j) => j.status === "queued" || j.status === "processing"
  );
  const hasCompleted = jobs.some(
    (j) => j.status === "completed" || j.status === "failed"
  );

  return (
    <div className="fixed bottom-4 right-4 z-40 w-80 max-w-[calc(100vw-2rem)] overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-xl">
      {/* Header Pill */}
      <button
        type="button"
        onClick={() => setExpanded((p) => !p)}
        className="flex w-full items-center justify-between gap-2 bg-slate-900 px-3.5 py-2.5 text-left text-xs font-semibold text-white"
      >
        <span className="flex items-center gap-2 truncate">
          {running.length > 0 ? (
            <Loader2 className="h-3.5 w-3.5 shrink-0 animate-spin text-indigo-300" />
          ) : (
            <CheckCircle2 className="h-3.5 w-3.5 shrink-0 text-emerald-400" />
          )}
          <span className="truncate">
            {running.length > 0
              ? `${running.length} background job${running.length > 1 ? "s" : ""} running`
              : `${jobs.length} finished`}
          </span>
        </span>
        <span className="flex items-center gap-1">
          {expanded ? (
            <ChevronDown className="h-4 w-4 text-slate-300" />
          ) : (
            <ChevronUp className="h-4 w-4 text-slate-300" />
          )}
        </span>
      </button>

      {expanded && (
        <div className="max-h-64 divide-y divide-slate-100 overflow-y-auto">
          {jobs.map((job) => {
            const isActive =
              job.status === "queued" || job.status === "processing";
            return (
              <div key={job.id} className="space-y-1.5 px-3.5 py-3">
                <div className="flex items-start justify-between gap-2">
                  <div className="min-w-0">
                    <p className="truncate text-xs font-semibold text-slate-900">
                      {job.label}
                    </p>
                    <p className="truncate text-[11px] text-slate-500">
                      {job.status === "completed"
                        ? "Ready to review"
                        : job.status === "failed"
                          ? job.error || "Some slides failed — retry available"
                          : job.stage}
                    </p>
                  </div>
                  <div className="flex shrink-0 items-center gap-1">
                    {job.status === "completed" && (
                      <CheckCircle2 className="h-4 w-4 text-emerald-600" />
                    )}
                    {job.status === "failed" && (
                      <AlertCircle className="h-4 w-4 text-amber-600" />
                    )}
                    <Link
                      href={`/projects/${job.id}`}
                      className="rounded p-1 text-slate-500 hover:bg-slate-100 hover:text-indigo-600"
                      title="Open project"
                    >
                      <ExternalLink className="h-3.5 w-3.5" />
                    </Link>
                    {!isActive && (
                      <button
                        type="button"
                        onClick={() => dismissJob(job.id)}
                        className="rounded p-1 text-slate-400 hover:bg-slate-100 hover:text-slate-700"
                        title="Dismiss"
                      >
                        <X className="h-3.5 w-3.5" />
                      </button>
                    )}
                  </div>
                </div>
                {isActive && (
                  <div className="h-1.5 w-full overflow-hidden rounded-full bg-slate-100">
                    <div
                      className="h-full rounded-full bg-indigo-600 transition-all duration-500"
                      style={{ width: `${Math.max(8, Math.min(98, job.progress))}%` }}
                    />
                  </div>
                )}
              </div>
            );
          })}
          {hasCompleted && (
            <div className="bg-slate-50 px-3.5 py-1.5 text-right">
              <button
                type="button"
                onClick={clearCompleted}
                className="text-[11px] font-semibold text-slate-600 hover:text-slate-900"
              >
                Clear finished
              </button>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
