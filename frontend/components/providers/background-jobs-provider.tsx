"use client";

import React, {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useRef,
  useState,
} from "react";
import { ApiError } from "@/lib/api/client";
import { getGenerationStatus } from "@/lib/api/dashboard";
import { swalToast } from "@/lib/utils/swal";

export interface TrackedJob {
  id: string;
  label: string;
  status: "queued" | "processing" | "completed" | "failed";
  progress: number;
  stage: string;
  startedAt: number;
  error?: string | null;
}

interface BackgroundJobsContextValue {
  jobs: TrackedJob[];
  addJob: (id: string, label: string, initialStage?: string) => void;
  dismissJob: (id: string) => void;
  clearCompleted: () => void;
}

const STORAGE_KEY = "iota_bg_jobs_v1";
const MAX_JOB_AGE_MS = 12 * 60 * 60 * 1000; // Auto-drop stale jobs older than 12h
const BackgroundJobsContext = createContext<BackgroundJobsContextValue | null>(
  null
);

export function BackgroundJobsProvider({
  children,
}: {
  children: React.ReactNode;
}) {
  const [jobs, setJobs] = useState<TrackedJob[]>([]);
  const notifiedRef = useRef<Set<string>>(new Set());

  // Restore saved jobs from localStorage after mount (Next.js SSR-safe)
  useEffect(() => {
    try {
      const raw = window.localStorage.getItem(STORAGE_KEY);
      if (raw) {
        const parsed = JSON.parse(raw) as TrackedJob[];
        if (Array.isArray(parsed)) {
          const now = Date.now();
          const fresh = parsed.filter(
            (j) => j && j.id && now - (j.startedAt || 0) < MAX_JOB_AGE_MS
          );
          setJobs(fresh.slice(0, 8));
        }
      }
    } catch {
      // ignore corrupted storage
    }
  }, []);

  // Persist to localStorage
  useEffect(() => {
    try {
      window.localStorage.setItem(STORAGE_KEY, JSON.stringify(jobs.slice(0, 8)));
    } catch {
      // ignore storage quota errors
    }
  }, [jobs]);

  const addJob = useCallback(
    (id: string, label: string, initialStage = "Queued...") => {
      notifiedRef.current.delete(id);
      setJobs((prev) => {
        const filtered = prev.filter((j) => j.id !== id);
        return [
          {
            id,
            label,
            status: "processing" as const,
            progress: 5,
            stage: initialStage,
            startedAt: Date.now(),
            error: null,
          },
          ...filtered,
        ].slice(0, 8);
      });
    },
    []
  );

  const dismissJob = useCallback((id: string) => {
    setJobs((prev) => prev.filter((j) => j.id !== id));
  }, []);

  const clearCompleted = useCallback(() => {
    setJobs((prev) =>
      prev.filter((j) => j.status === "queued" || j.status === "processing")
    );
  }, []);

  // Poll active jobs every 4 seconds
  const activeIdsKey = jobs
    .filter((j) => j.status === "queued" || j.status === "processing")
    .map((j) => j.id)
    .join(",");

  useEffect(() => {
    if (!activeIdsKey) return;
    if (typeof window !== "undefined" && window.location.pathname === "/login") {
      return;
    }
    const activeIds = activeIdsKey.split(",").filter(Boolean);
    let cancelled = false;

    const tick = async () => {
      if (typeof window !== "undefined" && window.location.pathname === "/login") {
        return;
      }
      for (const id of activeIds) {
        if (cancelled) return;
        try {
          const st = await getGenerationStatus(id);
          if (cancelled) return;
          const nextStatus =
            st.status === "completed"
              ? "completed"
              : st.status === "failed"
                ? "failed"
                : st.status === "queued"
                  ? "queued"
                  : "processing";

          setJobs((prev) =>
            prev.map((j) =>
              j.id === id
                ? {
                    ...j,
                    status: nextStatus,
                    progress:
                      nextStatus === "completed"
                        ? 100
                        : Math.max(j.progress, Number(st.progress || 0)),
                    stage: st.current_stage || j.stage,
                    error: st.error || null,
                  }
                : j
            )
          );

          if (
            (nextStatus === "completed" || nextStatus === "failed") &&
            !notifiedRef.current.has(id)
          ) {
            notifiedRef.current.add(id);
            const matched = jobs.find((x) => x.id === id);
            const label = matched?.label || "Background job";
            if (nextStatus === "completed") {
              void swalToast.success(`${label} completed!`);
            } else {
              void swalToast.error(
                `${label} finished with issues. Open project to retry.`
              );
            }
          }
        } catch (err) {
          // If project was deleted (404/410), auto-remove it from the Floating Jobs Dock
          if (err instanceof ApiError && (err.status === 404 || err.status === 410)) {
            notifiedRef.current.add(id);
            setJobs((prev) => prev.filter((j) => j.id !== id));
          } else if (err instanceof ApiError && err.status === 401) {
            // Stop polling when logged out
            cancelled = true;
            return;
          }
        }
      }
    };

    const timer = window.setInterval(() => {
      void tick();
    }, 4000);
    return () => {
      cancelled = true;
      window.clearInterval(timer);
    };
  }, [activeIdsKey, jobs]);

  return (
    <BackgroundJobsContext.Provider
      value={{ jobs, addJob, dismissJob, clearCompleted }}
    >
      {children}
    </BackgroundJobsContext.Provider>
  );
}

export function useBackgroundJobs() {
  const ctx = useContext(BackgroundJobsContext);
  if (!ctx) {
    return {
      jobs: [] as TrackedJob[],
      addJob: () => {},
      dismissJob: () => {},
      clearCompleted: () => {},
    };
  }
  return ctx;
}
