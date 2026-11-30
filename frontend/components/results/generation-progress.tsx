import React from "react";
import { CheckCircle2, Clock, Loader2, XCircle } from "lucide-react";
import { Progress } from "@/components/ui/progress";
import { cn } from "@/lib/utils/cn";
import type {
  GenerationResultsResponse,
  GenerationStatusResponse,
} from "@/types/generation";

const WORKFLOW_STAGES = [
  "Preparing content",
  "Planning visuals",
  "Generating images",
  "Validating images",
  "Finalizing",
];

interface GenerationProgressProps {
  status: GenerationStatusResponse;
  results: GenerationResultsResponse | null;
}

export function GenerationProgress({ status, results }: GenerationProgressProps) {
  const isDone =
    status.status === "completed" ||
    status.status === "partially_completed" ||
    status.status === "failed";

  const activeStageIndex = WORKFLOW_STAGES.findIndex(
    (s) => s.toLowerCase() === status.current_stage.toLowerCase()
  );

  return (
    <div className="rounded-2xl border border-zinc-800/90 bg-[#121318] p-5 shadow-lg">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2.5">
          {status.status === "completed" ? (
            <CheckCircle2 className="h-5 w-5 text-emerald-400" />
          ) : status.status === "failed" ? (
            <XCircle className="h-5 w-5 text-red-400" />
          ) : (
            <Loader2 className="h-5 w-5 animate-spin text-amber-400" />
          )}
          <div>
            <div className="flex items-center gap-2">
              <span className="text-sm font-semibold text-zinc-100">
                {status.current_stage}
              </span>
              <span
                className={cn(
                  "rounded-full border px-2 py-0.5 text-[11px] font-medium capitalize",
                  status.status === "completed" &&
                    "border-emerald-500/30 bg-emerald-500/10 text-emerald-300",
                  status.status === "partially_completed" &&
                    "border-amber-500/30 bg-amber-500/10 text-amber-300",
                  status.status === "failed" &&
                    "border-red-500/30 bg-red-500/10 text-red-300",
                  (status.status === "queued" || status.status === "processing") &&
                    "border-zinc-700 bg-zinc-800 text-zinc-200"
                )}
              >
                {status.status.replace("_", " ")}
              </span>
            </div>
            {results?.design_system?.design_theme && (
              <p className="mt-0.5 text-xs text-zinc-400">
                Design Theme: {results.design_system.design_theme}
              </p>
            )}
          </div>
        </div>

        <div className="flex items-center gap-4 text-xs">
          <div className="flex items-center gap-1.5 text-emerald-300">
            <CheckCircle2 className="h-3.5 w-3.5" />
            <span className="font-medium">{status.completed_images}</span>
            <span className="text-zinc-500">completed</span>
          </div>
          <div className="flex items-center gap-1.5 text-zinc-300">
            <Clock className="h-3.5 w-3.5 text-zinc-400" />
            <span className="font-medium">{status.pending_images}</span>
            <span className="text-zinc-500">pending</span>
          </div>
          {status.failed_images > 0 && (
            <div className="flex items-center gap-1.5 text-red-400">
              <XCircle className="h-3.5 w-3.5" />
              <span className="font-medium">{status.failed_images}</span>
              <span className="text-zinc-500">failed</span>
            </div>
          )}
        </div>
      </div>

      <div className="mt-4">
        <Progress value={status.progress} />
      </div>

      {!isDone && (
        <div className="mt-3 flex flex-wrap gap-1.5">
          {WORKFLOW_STAGES.map((stage, idx) => {
            const isCurrent =
              stage.toLowerCase() === status.current_stage.toLowerCase();
            const isPast = activeStageIndex > -1 && idx < activeStageIndex;
            return (
              <span
                key={stage}
                className={cn(
                  "rounded-md px-2.5 py-0.5 text-[11px] transition-colors",
                  isCurrent && "bg-zinc-100 font-semibold text-zinc-950",
                  isPast && "bg-zinc-800 text-zinc-300",
                  !isCurrent && !isPast && "text-zinc-500"
                )}
              >
                {stage}
              </span>
            );
          })}
        </div>
      )}
    </div>
  );
}
