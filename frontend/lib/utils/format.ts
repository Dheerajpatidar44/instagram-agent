export function formatRelativeTime(isoDate?: string | null): string {
  if (!isoDate) return "";
  const date = new Date(isoDate);
  if (Number.isNaN(date.getTime())) return "";
  const diffMs = Date.now() - date.getTime();
  const mins = Math.max(1, Math.floor(diffMs / 60000));
  if (mins < 60) return `${mins}m ago`;
  const hours = Math.floor(mins / 60);
  if (hours < 24) return `${hours}h ago`;
  const days = Math.floor(hours / 24);
  if (days < 7) return `${days}d ago`;
  return date.toLocaleDateString("en-IN", { day: "numeric", month: "short" });
}

export function formatStatusLabel(raw?: string | null): {
  label: string;
  tone: "emerald" | "indigo" | "amber" | "red" | "slate";
} {
  const val = (raw || "").toLowerCase();
  if (val === "published") return { label: "Published", tone: "emerald" };
  if (val === "scheduled") return { label: "Scheduled", tone: "indigo" };
  if (val === "completed") return { label: "Ready", tone: "emerald" };
  if (val === "failed") return { label: "Failed", tone: "red" };
  if (val === "awaiting_content_approval")
    return { label: "Draft Review", tone: "amber" };
  if (val === "processing" || val === "running" || val === "queued")
    return { label: "Generating", tone: "indigo" };
  if (val === "pending_review") return { label: "Needs Review", tone: "amber" };
  if (!val) return { label: "Unknown", tone: "slate" };
  return {
    label: val.replace(/_/g, " ").replace(/\b\w/g, (c) => c.toUpperCase()),
    tone: "slate",
  };
}

export function badgeClass(
  tone: "emerald" | "indigo" | "amber" | "red" | "slate"
): string {
  switch (tone) {
    case "emerald":
      return "bg-emerald-50 text-emerald-700 border-emerald-200/70";
    case "indigo":
      return "bg-indigo-50 text-indigo-700 border-indigo-200/70";
    case "amber":
      return "bg-amber-50 text-amber-700 border-amber-200/70";
    case "red":
      return "bg-red-50 text-red-700 border-red-200/70";
    default:
      return "bg-slate-100 text-slate-700 border-slate-200/70";
  }
}

export function categoryBadgeClass(category?: string): string {
  const c = (category || "").toLowerCase();
  if (c.includes("ai")) return "bg-indigo-50 text-indigo-700 border-indigo-200/70";
  if (c.includes("data")) return "bg-emerald-50 text-emerald-700 border-emerald-200/70";
  if (c.includes("tech") || c.includes("it"))
    return "bg-sky-50 text-sky-700 border-sky-200/70";
  return "bg-slate-100 text-slate-700 border-slate-200/70";
}
