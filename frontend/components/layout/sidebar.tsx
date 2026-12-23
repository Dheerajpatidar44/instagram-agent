"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { apiRequest } from "@/lib/api/client";
import {
  BarChart3,
  CalendarClock,
  FolderKanban,
  LayoutDashboard,
  Layers,
  Lightbulb,
  LogOut,
  Megaphone,
  MessageSquare,
  Send,
  Sparkles,
  X,
} from "lucide-react";
import { cn } from "@/lib/utils/cn";

export const NAV_ITEMS = [
  { href: "/", label: "Dashboard", icon: LayoutDashboard },
  { href: "/stories", label: "Stories", icon: Sparkles },
  { href: "/carousels", label: "Posts & Carousels", icon: Layers },
  { href: "/idea-review", label: "Idea Review", icon: Lightbulb },
  { href: "/scheduled", label: "Scheduled", icon: CalendarClock },
  { href: "/projects", label: "Library", icon: FolderKanban },
  { href: "/insights", label: "Insights", icon: BarChart3 },
  { href: "/dm-automation", label: "DM Automation", icon: Send },
  { href: "/comments", label: "Comment-to-DM", icon: MessageSquare },
  { href: "/meta-ads", label: "Meta Ads", icon: Megaphone },
];

interface SidebarProps {
  username: string | null;
  onLogout: () => void;
  mobileOpen: boolean;
  onCloseMobile: () => void;
}

let cachedHealth: { ok: boolean; telegram: boolean; ts: number } | null = null;
const HEALTH_CACHE_TTL_MS = 60_000;

export function Sidebar({
  username,
  onLogout,
  mobileOpen,
  onCloseMobile,
}: SidebarProps) {
  const pathname = usePathname();
  const [health, setHealth] = useState<{
    ok: boolean;
    telegram: boolean;
  } | null>(
    cachedHealth ? { ok: cachedHealth.ok, telegram: cachedHealth.telegram } : null
  );

  useEffect(() => {
    if (cachedHealth && Date.now() - cachedHealth.ts < HEALTH_CACHE_TTL_MS) {
      return;
    }
    let active = true;
    apiRequest<{ status?: string; telegram_configured?: boolean }>("/api/health")
      .then((res) => {
        const next = {
          ok: res?.status === "ok",
          telegram: Boolean(res?.telegram_configured),
        };
        cachedHealth = { ...next, ts: Date.now() };
        if (!active) return;
        setHealth(next);
      })
      .catch(() => {
        if (!active) return;
        setHealth({ ok: false, telegram: false });
      });
    return () => {
      active = false;
    };
  }, []);

  const content = (
    <div className="flex h-full flex-col border-r border-slate-200 bg-white">
      <div className="flex h-16 items-center justify-between border-b border-slate-200 px-5">
        <Link href="/" className="flex items-center gap-2.5" onClick={onCloseMobile}>
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img
            src="/iota-logo.webp"
            alt="IOTA Academy"
            className="h-9 w-9 shrink-0 rounded-full object-cover shadow-xs"
          />
          <div className="leading-tight">
            <span className="block text-lg font-semibold tracking-tight text-slate-900">
              IOTA IG Agent
            </span>
          </div>
        </Link>
        <button
          type="button"
          onClick={onCloseMobile}
          aria-label="Close sidebar"
          className="rounded-md p-1 text-slate-500 hover:bg-slate-100 lg:hidden"
        >
          <X className="h-5 w-5" />
        </button>
      </div>

      <nav className="flex-1 space-y-1 overflow-y-auto px-3 py-4" aria-label="Sidebar">
        {NAV_ITEMS.map(({ href, label, icon: Icon }) => {
          const isActive =
            href === "/" ? pathname === "/" : pathname?.startsWith(href);
          return (
            <Link
              key={href}
              href={href}
              onClick={onCloseMobile}
              className={cn(
                "flex items-center gap-3 rounded-xl px-3 py-2.5 text-sm font-medium transition-all",
                isActive
                  ? "bg-indigo-600 text-white shadow-xs"
                  : "text-slate-600 hover:bg-slate-100 hover:text-slate-900"
              )}
            >
              <Icon className="h-4 w-4 shrink-0" />
              <span>{label}</span>
            </Link>
          );
        })}
      </nav>

      <div className="border-t border-slate-200 p-3">
        <div
          className={cn(
            "mb-2.5 flex items-center gap-2 rounded-xl border px-3 py-2",
            health && !health.ok
              ? "border-amber-200 bg-amber-50/80"
              : "border-emerald-100 bg-emerald-50/70"
          )}
        >
          <span
            className={cn(
              "h-2 w-2 rounded-full",
              health && !health.ok ? "bg-amber-500" : "bg-emerald-500"
            )}
          />
          <div className="min-w-0 leading-tight">
            <p
              className={cn(
                "text-[11px] font-semibold",
                health && !health.ok ? "text-amber-800" : "text-emerald-800"
              )}
            >
              {health && !health.ok ? "Reconnecting..." : "System Online"}
            </p>
            <p
              className={cn(
                "truncate text-[10px]",
                health && !health.ok
                  ? "text-amber-700/80"
                  : "text-emerald-700/80"
              )}
            >
              {health === null
                ? "Checking services..."
                : !health.ok
                  ? "Backend unreachable"
                  : health.telegram
                    ? "Web, IG & Telegram"
                    : "Web & IG connected"}
            </p>
          </div>
        </div>
        {username && (
          <div className="mb-2 px-3 py-0.5">
            <p className="text-[10px] font-medium uppercase tracking-wider text-slate-400">
              Signed in
            </p>
            <p className="truncate text-sm font-medium text-slate-800">{username}</p>
          </div>
        )}
        <button
          type="button"
          onClick={onLogout}
          className="flex w-full items-center gap-2.5 rounded-lg px-3 py-2 text-sm font-medium text-slate-600 transition-colors hover:bg-red-50 hover:text-red-700"
        >
          <LogOut className="h-4 w-4" />
          <span>Logout</span>
        </button>
      </div>
    </div>
  );

  return (
    <>
      <aside className="hidden w-60 shrink-0 lg:fixed lg:inset-y-0 lg:left-0 lg:block">
        {content}
      </aside>

      {mobileOpen && (
        <div className="fixed inset-0 z-50 flex lg:hidden">
          <div
            className="fixed inset-0 bg-slate-900/40"
            onClick={onCloseMobile}
          />
          <aside className="relative z-10 w-64 max-w-[80vw]">{content}</aside>
        </div>
      )}
    </>
  );
}
