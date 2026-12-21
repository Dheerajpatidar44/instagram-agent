"use client";

import React, { useState } from "react";
import {
  AlertTriangle,
  Check,
  ChevronDown,
  ChevronUp,
  Clock,
  Copy,
  Lightbulb,
  OctagonAlert,
  TrendingUp,
} from "lucide-react";
import type { MetaAdSuggestion } from "@/types/meta-ads";

const VERDICT_META: Record<
  MetaAdSuggestion["verdict"],
  { label: string; badge: string; card: string }
> = {
  scale_winner: {
    label: "Scale Winner",
    badge: "bg-emerald-100 text-emerald-800",
    card: "border-emerald-200 bg-emerald-50/40",
  },
  pause_waste: {
    label: "Pause / Waste",
    badge: "bg-red-100 text-red-800",
    card: "border-red-200 bg-red-50/40",
  },
  high_cpl: {
    label: "High CPL",
    badge: "bg-amber-100 text-amber-800",
    card: "border-amber-200 bg-amber-50/40",
  },
  fix_hook: {
    label: "Fix Hook",
    badge: "bg-amber-100 text-amber-800",
    card: "border-amber-200 bg-amber-50/40",
  },
  fix_hold: {
    label: "Fix Hold",
    badge: "bg-amber-100 text-amber-800",
    card: "border-amber-200 bg-amber-50/40",
  },
  good_views_no_leads: {
    label: "Check CTA / Form",
    badge: "bg-sky-100 text-sky-800",
    card: "border-sky-200 bg-sky-50/40",
  },
  learning_wait: {
    label: "Learning",
    badge: "bg-slate-200 text-slate-700",
    card: "border-slate-200 bg-slate-50/60",
  },
  awareness_ok: {
    label: "Awareness Healthy",
    badge: "bg-emerald-100 text-emerald-800",
    card: "border-emerald-200 bg-emerald-50/40",
  },
};

function SuggestionCard({
  s,
  currency,
}: {
  s: MetaAdSuggestion;
  currency: string;
}) {
  const meta = VERDICT_META[s.verdict];
  const Icon =
    s.severity === "danger"
      ? OctagonAlert
      : s.severity === "warning"
        ? AlertTriangle
        : s.severity === "success"
          ? TrendingUp
          : Clock;
  const sym = currency === "INR" ? "₹" : `${currency} `;

  return (
    <div className={`rounded-xl border p-4 ${meta.card}`}>
      <div className="mb-1.5 flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-1.5">
          <Icon className="h-4 w-4 text-slate-700" />
          <span className={`rounded-full px-2 py-0.5 text-[10px] font-bold ${meta.badge}`}>
            {meta.label}
          </span>
          {(s.secondary_verdicts || []).map((sv) => {
            const sm = VERDICT_META[sv];
            return sm ? (
              <span
                key={sv}
                className={`rounded-full px-2 py-0.5 text-[10px] font-bold ${sm.badge}`}
              >
                + {sm.label}
              </span>
            ) : null;
          })}
        </div>
        <span className="text-[10px] font-medium text-slate-500">
          {s.confidence === "high" ? "High Confidence" : "Needs More Data"}
        </span>
      </div>

      <div className="flex flex-wrap items-center gap-1.5">
        <p className="text-xs font-bold text-slate-900">{s.entity_name}</p>
        {s.campaign_name && (
          <span className="rounded-full border border-indigo-100 bg-white/90 px-2 py-0.5 text-[9px] font-semibold text-indigo-700">
            {s.campaign_name}
          </span>
        )}
      </div>

      <p className="mt-1 text-xs font-semibold text-slate-800">{s.headline}</p>
      <p className="mt-1 text-xs leading-relaxed text-slate-600">{s.recommendation}</p>

      {(s.extra_notes || []).length > 0 && (
        <ul className="mt-1.5 space-y-1 border-t border-slate-200/70 pt-1.5 text-[11px] text-amber-900">
          {(s.extra_notes || []).map((note, i) => (
            <li key={i}>• {note}</li>
          ))}
        </ul>
      )}

      <div className="mt-2.5 flex flex-wrap items-center gap-3 text-[10px] font-medium text-slate-600">
        <span>
          Spend Share: <strong className="text-slate-900">{s.spend_share_pct}%</strong>
        </span>
        <span>
          Lead Share: <strong className="text-slate-900">{s.lead_share_pct}%</strong>
        </span>
        <span>
          {sym}
          {s.spend.toLocaleString("en-IN", { maximumFractionDigits: 0 })} · {s.leads} leads
        </span>
      </div>
    </div>
  );
}

export function AiSuggestionsPanel({
  suggestions,
  currency = "INR",
}: {
  suggestions: MetaAdSuggestion[];
  currency?: string;
}) {
  const [copied, setCopied] = useState(false);
  const [showLearning, setShowLearning] = useState(false);

  const actionable = suggestions.filter((s) => s.verdict !== "learning_wait");
  const learning = suggestions.filter((s) => s.verdict === "learning_wait");

  function handleCopy() {
    const text = actionable
      .map(
        (s, i) =>
          `${i + 1}. [${VERDICT_META[s.verdict].label}] ${s.entity_name}${s.campaign_name ? ` (${s.campaign_name})` : ""} — ${s.headline}. ${s.recommendation}`
      )
      .join("\n");
    navigator.clipboard.writeText(text).then(() => {
      setCopied(true);
      setTimeout(() => setCopied(false), 1800);
    });
  }

  return (
    <div className="rounded-2xl border border-indigo-100 bg-indigo-50/30 p-5">
      <div className="mb-3.5 flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2">
          <Lightbulb className="h-4 w-4 text-indigo-600" />
          <h2 className="text-sm font-bold text-slate-900">AI Agent Suggestions</h2>
          <span className="rounded-full border border-slate-200 bg-white px-2.5 py-0.5 text-[11px] font-semibold text-slate-700">
            {actionable.length} actionable
          </span>
          {learning.length > 0 && (
            <span className="text-[11px] text-slate-500">
              · {learning.length} still learning
            </span>
          )}
        </div>
        {actionable.length > 0 && (
          <button
            type="button"
            onClick={handleCopy}
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-[11px] font-semibold text-slate-700 hover:bg-slate-50"
          >
            {copied ? (
              <>
                <Check className="h-3.5 w-3.5 text-emerald-600" />
                Copied
              </>
            ) : (
              <>
                <Copy className="h-3.5 w-3.5" />
                Copy Summary
              </>
            )}
          </button>
        )}
      </div>

      {suggestions.length === 0 ? (
        <p className="rounded-xl border border-dashed border-slate-300 bg-white p-6 text-center text-xs text-slate-500">
          Sync active campaigns to get AI verdicts on winners, wasted spend, hook rate, and hold rate.
        </p>
      ) : (
        <div className="space-y-4">
          {actionable.length > 0 && (
            <div className="grid gap-3 md:grid-cols-2">
              {actionable.map((s) => (
                <SuggestionCard key={s.entity_id} s={s} currency={currency} />
              ))}
            </div>
          )}

          {learning.length > 0 && (
            <div>
              <button
                type="button"
                onClick={() => setShowLearning((v) => !v)}
                className="inline-flex items-center gap-1.5 rounded-xl border border-slate-200 bg-white px-3.5 py-2 text-xs font-semibold text-slate-700 transition hover:bg-slate-50"
              >
                {showLearning ? (
                  <ChevronUp className="h-3.5 w-3.5" />
                ) : (
                  <ChevronDown className="h-3.5 w-3.5" />
                )}
                {showLearning
                  ? `Hide ${learning.length} ads still learning`
                  : `Show ${learning.length} ads still learning`}
              </button>

              {showLearning && (
                <div className="mt-3 grid gap-3 md:grid-cols-2">
                  {learning.map((s) => (
                    <SuggestionCard key={s.entity_id} s={s} currency={currency} />
                  ))}
                </div>
              )}
            </div>
          )}
        </div>
      )}
    </div>
  );
}
