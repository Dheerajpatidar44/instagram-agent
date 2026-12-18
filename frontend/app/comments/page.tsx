"use client";

import React from "react";
import { MessageSquare } from "lucide-react";
import { AppShell } from "@/components/layout/app-shell";

export default function CommentsPage() {
  return (
    <AppShell
      title="Comments"
      subtitle="Instagram comment replies and engagement automation"
    >
      <div className="flex min-h-[320px] flex-col items-center justify-center rounded-2xl border border-dashed border-slate-300 bg-white p-10 text-center">
        <div className="mb-3 flex h-12 w-12 items-center justify-center rounded-xl bg-indigo-50 text-indigo-600">
          <MessageSquare className="h-6 w-6" />
        </div>
        <h2 className="text-base font-semibold text-slate-900">
          Working on this feature
        </h2>
        <p className="mt-1 text-xs text-slate-600">
          This section is currently under development.
        </p>
      </div>
    </AppShell>
  );
}
 