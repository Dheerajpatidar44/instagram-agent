import { Suspense } from "react";
import { ProjectDetailView } from "@/components/projects/project-detail-view";

export default function ProjectDetailPage() {
  return (
    <Suspense
      fallback={
        <div className="min-h-screen bg-[#09090B] p-8 text-center text-sm text-zinc-400">
          Loading project...
        </div>
      }
    >
      <ProjectDetailView />
    </Suspense>
  );
}
