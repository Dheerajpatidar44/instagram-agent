"use client";

import React, { useEffect, useMemo, useState } from "react";
import Link from "next/link";
import {
  ArrowUpRight,
  Download,
  FolderKanban,
  Layers,
  Loader2,
  Search,
  Smartphone,
  Trash2,
  Wand2,
} from "lucide-react";
import { Header } from "@/components/header";
import { ErrorState } from "@/components/results/error-state";
import { Button } from "@/components/ui/button";
import {
  deleteProject,
  fetchHealth,
  fetchProjects,
  getDownloadAllZipUrl,
  getImageAssetUrl,
} from "@/lib/api/generations";
import { cn } from "@/lib/utils/cn";
import type {
  ContentType,
  HealthResponse,
  ProjectSummaryItem,
} from "@/types/generation";

function formatRelativeDate(iso: string): string {
  try {
    const dt = new Date(iso);
    return dt.toLocaleString(undefined, {
      month: "short",
      day: "numeric",
      hour: "2-digit",
      minute: "2-digit",
    });
  } catch {
    return iso;
  }
}

export function ProjectsLibrary() {
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [projects, setProjects] = useState<ProjectSummaryItem[]>([]);
  const [isLoading, setIsLoading] = useState(true);
  const [filterType, setFilterType] = useState<"all" | ContentType>("all");
  const [searchQuery, setSearchQuery] = useState("");
  const [deletingId, setDeletingId] = useState<string | null>(null);
  const [errorMessages, setErrorMessages] = useState<string[]>([]);

  useEffect(() => {
    fetchHealth().then(setHealth).catch(() => {});
  }, []);

  useEffect(() => {
    let cancelled = false;
    fetchProjects(filterType)
      .then((data) => {
        if (!cancelled) {
          setProjects(data.items);
          setErrorMessages([]);
        }
      })
      .catch((err) => {
        if (!cancelled) {
          const msg =
            err instanceof Error ? err.message : "Failed to load projects.";
          setErrorMessages([msg]);
        }
      })
      .finally(() => {
        if (!cancelled) {
          setIsLoading(false);
        }
      });

    return () => {
      cancelled = true;
    };
  }, [filterType]);

  const handleFilterChange = (tab: "all" | ContentType) => {
    if (tab === filterType) return;
    setIsLoading(true);
    setFilterType(tab);
  };

  const filteredProjects = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    if (!q) return projects;
    return projects.filter(
      (p) =>
        p.title.toLowerCase().includes(q) ||
        p.prompt_preview.toLowerCase().includes(q) ||
        p.generation_id.toLowerCase().includes(q)
    );
  }, [projects, searchQuery]);

  const handleDelete = async (project: ProjectSummaryItem) => {
    const confirmed = window.confirm(
      `Delete project "${project.title}" and remove its stored images?`
    );
    if (!confirmed) return;

    setDeletingId(project.generation_id);
    setErrorMessages([]);
    try {
      await deleteProject(project.generation_id);
      setProjects((prev) =>
        prev.filter((item) => item.generation_id !== project.generation_id)
      );
    } catch (err) {
      const msg =
        err instanceof Error ? err.message : "Could not delete project.";
      setErrorMessages([msg]);
    } finally {
      setDeletingId(null);
    }
  };

  return (
    <div className="min-h-screen bg-[#09090B] text-zinc-100">
      <Header health={health} />

      <main className="mx-auto max-w-[1440px] space-y-6 px-4 py-6 sm:px-6 lg:px-8 lg:py-8">
        {/* Top Controls */}
        <div className="flex flex-col gap-4 rounded-2xl border border-zinc-800/90 bg-[#121318] p-5 shadow-xl sm:flex-row sm:items-center sm:justify-between">
          <div>
            <h1 className="text-lg font-semibold tracking-tight text-zinc-100">
              Saved Projects
            </h1>
            <p className="mt-1 text-xs text-zinc-400">
              Browse all generated Carousels &amp; Stories, preview slides,
              download ZIPs, or regenerate individual frames.
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-3">
            <div className="relative">
              <Search className="pointer-events-none absolute left-3 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-zinc-500" />
              <input
                type="text"
                value={searchQuery}
                onChange={(e) => setSearchQuery(e.target.value)}
                placeholder="Search projects..."
                className="h-9 w-56 rounded-xl border border-zinc-800 bg-zinc-950 pl-8 pr-3 text-xs text-zinc-100 placeholder:text-zinc-500 focus:border-zinc-600 focus:outline-none"
              />
            </div>

            <div className="flex items-center rounded-xl border border-zinc-800 bg-zinc-950 p-1">
              {(["all", "carousel", "story"] as const).map((tab) => (
                <button
                  key={tab}
                  type="button"
                  onClick={() => handleFilterChange(tab)}
                  className={cn(
                    "rounded-lg px-3 py-1 text-xs font-medium capitalize transition-colors cursor-pointer",
                    filterType === tab
                      ? "bg-zinc-100 text-zinc-950"
                      : "text-zinc-400 hover:text-zinc-100"
                  )}
                >
                  {tab}
                </button>
              ))}
            </div>
          </div>
        </div>

        {errorMessages.length > 0 && (
          <ErrorState
            title="Projects error"
            messages={errorMessages}
            onDismiss={() => setErrorMessages([])}
          />
        )}

        {isLoading ? (
          <div className="flex min-h-[380px] flex-col items-center justify-center rounded-2xl border border-zinc-800 bg-[#121318] p-8 text-center">
            <Loader2 className="mb-3 h-6 w-6 animate-spin text-amber-400" />
            <p className="text-sm text-zinc-400">Loading your projects...</p>
          </div>
        ) : filteredProjects.length === 0 ? (
          <div className="flex min-h-[400px] flex-col items-center justify-center rounded-2xl border border-zinc-800 bg-[#121318] p-8 text-center">
            <div className="mb-4 flex h-12 w-12 items-center justify-center rounded-2xl border border-zinc-800 bg-zinc-900 text-amber-400">
              <FolderKanban className="h-5 w-5" />
            </div>
            <h2 className="text-base font-semibold text-zinc-100">
              {projects.length === 0
                ? "No projects generated yet"
                : "No matching projects found"}
            </h2>
            <p className="mt-1.5 max-w-md text-xs leading-relaxed text-zinc-400">
              {projects.length === 0
                ? "Head to the Studio to create your first Instagram Carousel or Story. Completed visuals will automatically appear here."
                : "Try clearing your search or switching the format filter."}
            </p>
            <Link href="/" className="mt-5">
              <Button variant="primary" size="md">
                <Wand2 className="h-4 w-4" />
                <span>Open Studio</span>
              </Button>
            </Link>
          </div>
        ) : (
          <div className="grid grid-cols-1 gap-5 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4">
            {filteredProjects.map((project) => {
              const thumb = getImageAssetUrl(project.thumbnail_url);
              const isActive =
                project.status === "queued" || project.status === "processing";
              const isDeleting = deletingId === project.generation_id;

              return (
                <div
                  key={project.generation_id}
                  className="flex flex-col overflow-hidden rounded-2xl border border-zinc-800/90 bg-[#121318] shadow-lg transition-colors hover:border-zinc-700"
                >
                  {/* Cover Thumbnail */}
                  <Link
                    href={`/projects/${encodeURIComponent(project.generation_id)}`}
                    className="group relative block aspect-[4/5] w-full overflow-hidden bg-zinc-950"
                  >
                    {thumb ? (
                      // eslint-disable-next-line @next/next/no-img-element
                      <img
                        src={thumb}
                        alt={project.title}
                        className="h-full w-full object-cover transition-transform duration-300 group-hover:scale-[1.02]"
                      />
                    ) : (
                      <div className="flex h-full flex-col items-center justify-center p-6 text-center">
                        {isActive ? (
                          <Loader2 className="mb-2 h-6 w-6 animate-spin text-amber-400" />
                        ) : (
                          <Layers className="mb-2 h-6 w-6 text-zinc-600" />
                        )}
                        <span className="text-xs text-zinc-500">
                          {isActive ? project.current_stage : "No preview image"}
                        </span>
                      </div>
                    )}

                    {/* Overlay Format + Status Badges */}
                    <div className="pointer-events-none absolute inset-x-0 top-0 flex items-center justify-between gap-2 bg-gradient-to-b from-black/75 via-black/35 to-transparent p-3">
                      <span className="inline-flex items-center gap-1 rounded-full border border-white/15 bg-black/70 px-2.5 py-0.5 text-[11px] font-medium capitalize text-zinc-100 backdrop-blur-sm">
                        {project.content_type === "carousel" ? (
                          <Layers className="h-3 w-3 text-amber-400" />
                        ) : (
                          <Smartphone className="h-3 w-3 text-sky-400" />
                        )}
                        {project.content_type}
                      </span>

                      <span
                        className={cn(
                          "rounded-full border px-2 py-0.5 text-[11px] font-medium capitalize backdrop-blur-sm",
                          project.status === "completed" &&
                            "border-emerald-500/40 bg-emerald-950/80 text-emerald-300",
                          project.status === "partially_completed" &&
                            "border-amber-500/40 bg-amber-950/80 text-amber-300",
                          project.status === "failed" &&
                            "border-red-500/40 bg-red-950/80 text-red-300",
                          isActive &&
                            "border-zinc-600 bg-zinc-900/90 text-zinc-200"
                        )}
                      >
                        {project.status.replace("_", " ")}
                      </span>
                    </div>
                  </Link>

                  {/* Metadata */}
                  <div className="flex flex-1 flex-col justify-between p-4">
                    <div>
                      <Link
                        href={`/projects/${encodeURIComponent(project.generation_id)}`}
                        className="line-clamp-1 text-sm font-semibold text-zinc-100 hover:text-amber-300"
                      >
                        {project.title}
                      </Link>
                      <p className="mt-1 line-clamp-2 text-xs leading-relaxed text-zinc-400">
                        {project.prompt_preview}
                      </p>
                    </div>

                    <div className="mt-4 flex items-center justify-between text-[11px] text-zinc-500">
                      <span>
                        {project.completed_images} / {project.requested_images}{" "}
                        {project.content_type === "carousel" ? "slides" : "frames"}
                      </span>
                      <span>{formatRelativeDate(project.created_at)}</span>
                    </div>
                  </div>

                  {/* Card Actions */}
                  <div className="flex items-center gap-2 border-t border-zinc-800/80 p-3">
                    <Link
                      href={`/projects/${encodeURIComponent(project.generation_id)}`}
                      className="flex-1"
                    >
                      <Button variant="secondary" size="sm" className="w-full">
                        <span>Open</span>
                        <ArrowUpRight className="h-3.5 w-3.5" />
                      </Button>
                    </Link>

                    {project.completed_images > 0 && (
                      <a
                        href={getDownloadAllZipUrl(project.generation_id)}
                        download={`${project.generation_id}_images.zip`}
                        title="Download all as ZIP"
                      >
                        <Button variant="ghost" size="sm" className="border border-zinc-800 px-2.5">
                          <Download className="h-3.5 w-3.5" />
                        </Button>
                      </a>
                    )}

                    <Button
                      variant="ghost"
                      size="sm"
                      disabled={isActive || isDeleting}
                      onClick={() => handleDelete(project)}
                      title="Delete project"
                      className="border border-zinc-800 px-2.5 text-zinc-400 hover:border-red-500/40 hover:bg-red-950/40 hover:text-red-300"
                    >
                      {isDeleting ? (
                        <Loader2 className="h-3.5 w-3.5 animate-spin" />
                      ) : (
                        <Trash2 className="h-3.5 w-3.5" />
                      )}
                    </Button>
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </main>
    </div>
  );
}
