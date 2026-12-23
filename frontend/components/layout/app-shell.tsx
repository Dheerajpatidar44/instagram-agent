"use client";

import React, { useEffect, useState } from "react";
import { usePathname, useRouter } from "next/navigation";
import { Menu } from "lucide-react";
import {
  clearCachedAuth,
  getCachedAuth,
  getMe,
  logout,
} from "@/lib/api/auth";
import { FloatingJobsDock } from "./floating-jobs-dock";
import { Sidebar } from "./sidebar";

interface AppShellProps {
  title: string;
  subtitle?: string;
  actions?: React.ReactNode;
  children: React.ReactNode;
}

export function AppShell({ title, subtitle, actions, children }: AppShellProps) {
  const router = useRouter();
  const pathname = usePathname();
  const initialAuth = getCachedAuth();
  const [ready, setReady] = useState(initialAuth.verified);
  const [username, setUsername] = useState<string | null>(initialAuth.username);
  const [mobileOpen, setMobileOpen] = useState(false);

  useEffect(() => {
    // Already verified in this SPA session; global 401 interceptor handles expiry.
    if (initialAuth.verified) {
      return;
    }
    let active = true;
    getMe()
      .then((res) => {
        if (!active) return;
        setUsername(res.username);
        setReady(true);
      })
      .catch(() => {
        if (!active) return;
        clearCachedAuth();
        const search =
          typeof window !== "undefined" ? window.location.search : "";
        const target = `${pathname || "/"}${search}`;
        const query =
          target && target !== "/" ? `?next=${encodeURIComponent(target)}` : "";
        router.replace(`/login${query}`);
      });
    return () => {
      active = false;
    };
  }, [initialAuth.verified, pathname, router]);

  async function handleLogout() {
    try {
      await logout();
    } catch {
      clearCachedAuth();
    }
    router.replace("/login");
  }

  if (!ready) {
    return (
      <div className="min-h-screen bg-slate-100/80">
        <aside className="hidden w-60 border-r border-slate-200 bg-white lg:fixed lg:inset-y-0 lg:left-0 lg:block">
          <div className="flex h-16 items-center gap-2.5 border-b border-slate-200 px-5">
            <div className="h-9 w-9 animate-pulse rounded-full bg-slate-200" />
            <div className="space-y-1.5">
              <div className="h-3.5 w-24 animate-pulse rounded bg-slate-200" />
              <div className="h-2.5 w-16 animate-pulse rounded bg-slate-100" />
            </div>
          </div>
          <div className="space-y-2 p-3">
            {[1, 2, 3, 4, 5, 6].map((n) => (
              <div
                key={n}
                className="h-9 animate-pulse rounded-xl bg-slate-100"
              />
            ))}
          </div>
        </aside>
        <div className="flex min-h-screen flex-col lg:pl-60">
          <header className="flex h-16 items-center border-b border-slate-200 bg-white px-6">
            <div className="h-5 w-36 animate-pulse rounded bg-slate-200" />
          </header>
          <main className="mx-auto w-full max-w-6xl flex-1 px-4 py-6 sm:px-6">
            <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
              {[1, 2, 3, 4].map((n) => (
                <div
                  key={n}
                  className="h-24 animate-pulse rounded-2xl border border-slate-200 bg-white"
                />
              ))}
            </div>
          </main>
        </div>
      </div>
    );
  }

  return (
    <div className="min-h-screen bg-slate-100/80">
      <Sidebar
        username={username}
        onLogout={handleLogout}
        mobileOpen={mobileOpen}
        onCloseMobile={() => setMobileOpen(false)}
      />

      <div className="flex min-h-screen flex-col lg:pl-60">
        <header className="sticky top-0 z-20 flex min-h-16 items-center justify-between gap-4 border-b border-slate-200 bg-white/95 px-4 py-3 backdrop-blur sm:px-6">
          <div className="flex items-center gap-3">
            <button
              type="button"
              onClick={() => setMobileOpen(true)}
              aria-label="Open menu"
              className="rounded-lg p-1.5 text-slate-600 hover:bg-slate-100 lg:hidden"
            >
              <Menu className="h-5 w-5" />
            </button>
            <div>
              <h1 className="text-lg font-semibold tracking-tight text-slate-900">
                {title}
              </h1>
              {subtitle && (
                <p className="text-xs text-slate-500">{subtitle}</p>
              )}
            </div>
          </div>
          {actions && <div className="flex items-center gap-2">{actions}</div>}
        </header>

        <main className="page-fade-in mx-auto w-full max-w-6xl flex-1 px-4 py-6 sm:px-6">
          {children}
        </main>
      </div>
      <FloatingJobsDock />
    </div>
  );
}
