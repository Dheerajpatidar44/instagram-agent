"use client";

import React, { useCallback, useEffect, useState } from "react";
import { Save } from "lucide-react";
import { listMetaSyncRuns, updateMetaAccountTargets } from "@/lib/api/meta-ads";
import type {
  MetaAccountSummary,
  MetaSyncRunRow,
  MetaSyncStatusResponse,
} from "@/types/meta-ads";

export function SettingsTab({
  status,
  selectedAccount,
  onUpdated,
}: {
  status: MetaSyncStatusResponse | null;
  selectedAccount: MetaAccountSummary | null;
  onUpdated: () => void;
}) {
  const [targetCpl, setTargetCpl] = useState(String(selectedAccount?.target_cpl ?? 0));
  const [minSpend, setMinSpend] = useState(String(selectedAccount?.min_sample_spend ?? 500));
  const [saving, setSaving] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);
  const [runs, setRuns] = useState<MetaSyncRunRow[]>([]);

  useEffect(() => {
    setTargetCpl(String(selectedAccount?.target_cpl ?? 0));
    setMinSpend(String(selectedAccount?.min_sample_spend ?? 500));
  }, [selectedAccount]);

  const loadRuns = useCallback(async () => {
    try {
      const res = await listMetaSyncRuns({
        account_id: selectedAccount?.id,
        limit: 15,
      });
      setRuns(res.items);
    } catch {
      setRuns([]);
    }
  }, [selectedAccount?.id]);

  useEffect(() => {
    loadRuns();
  }, [loadRuns]);

  async function handleSaveTargets(e: React.FormEvent) {
    e.preventDefault();
    if (!selectedAccount) return;
    setSaving(true);
    setMsg(null);
    try {
      await updateMetaAccountTargets(selectedAccount.id, {
        target_cpl: Number(targetCpl) || 0,
        min_sample_spend: Number(minSpend) || 0,
      });
      setMsg("Business targets saved.");
      onUpdated();
    } catch (err) {
      setMsg(err instanceof Error ? err.message : "Failed to save targets.");
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="space-y-5">
      <div className="rounded-2xl border border-slate-200 bg-white p-5">
        <h2 className="text-sm font-bold text-slate-900">Connection Status</h2>
        <div className="mt-3 grid gap-3 text-xs sm:grid-cols-3">
          <div className="rounded-xl bg-slate-50 p-3">
            <span className="block text-[10px] text-slate-400">API Version</span>
            <strong className="text-slate-900">{status?.api_version || "v22.0"}</strong>
          </div>
          <div className="rounded-xl bg-slate-50 p-3">
            <span className="block text-[10px] text-slate-400">Token (Masked)</span>
            <strong className="text-slate-900">
              {status?.token_preview || "Not configured"}
            </strong>
          </div>
          <div className="rounded-xl bg-slate-50 p-3">
            <span className="block text-[10px] text-slate-400">Automation Mode</span>
            <strong className="text-indigo-700">
              Level {status?.automation_level ?? 1} (
              {(status?.automation_level ?? 1) === 1
                ? "Monitoring Only"
                : (status?.automation_level ?? 1) === 2
                  ? "Recommendations"
                  : "Controlled Auto"}
              )
            </strong>
          </div>
        </div>
      </div>

      {selectedAccount && (
        <form
          onSubmit={handleSaveTargets}
          className="rounded-2xl border border-slate-200 bg-white p-5"
        >
          <h2 className="text-sm font-bold text-slate-900">
            Business Targets ({selectedAccount.name})
          </h2>
          <div className="mt-3 grid gap-3 sm:grid-cols-2">
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-600">
                Target CPL ({selectedAccount.currency})
              </label>
              <input
                type="number"
                min="0"
                step="0.5"
                value={targetCpl}
                onChange={(e) => setTargetCpl(e.target.value)}
                className="w-full rounded-xl border border-slate-200 px-3 py-2 text-xs text-slate-900 outline-none focus:border-indigo-500"
              />
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-600">
                Min Sample Spend ({selectedAccount.currency})
              </label>
              <input
                type="number"
                min="0"
                step="10"
                value={minSpend}
                onChange={(e) => setMinSpend(e.target.value)}
                className="w-full rounded-xl border border-slate-200 px-3 py-2 text-xs text-slate-900 outline-none focus:border-indigo-500"
              />
            </div>
          </div>
          <div className="mt-4 flex items-center gap-3">
            <button
              type="submit"
              disabled={saving}
              className="inline-flex items-center gap-1.5 rounded-xl bg-indigo-600 px-4 py-2 text-xs font-semibold text-white hover:bg-indigo-700 disabled:opacity-60"
            >
              <Save className="h-3.5 w-3.5" />
              {saving ? "Saving..." : "Save Targets"}
            </button>
            {msg && <span className="text-xs text-slate-600">{msg}</span>}
          </div>
        </form>
      )}

      <div className="overflow-hidden rounded-2xl border border-slate-200 bg-white">
        <div className="border-b border-slate-200 px-5 py-3">
          <h2 className="text-sm font-bold text-slate-900">Recent Sync History</h2>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="border-b border-slate-100 bg-slate-50/70 text-[11px] font-semibold uppercase text-slate-500">
              <tr>
                <th className="px-5 py-2.5">Type</th>
                <th className="px-4 py-2.5">Status</th>
                <th className="px-4 py-2.5">Records</th>
                <th className="px-4 py-2.5">API Usage</th>
                <th className="px-5 py-2.5">Started</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {runs.length === 0 ? (
                <tr>
                  <td colSpan={5} className="px-5 py-8 text-center text-slate-500">
                    No sync runs recorded yet.
                  </td>
                </tr>
              ) : (
                runs.map((r) => (
                  <tr key={r.id}>
                    <td className="px-5 py-2.5 font-medium capitalize text-slate-800">
                      {r.sync_type}
                    </td>
                    <td className="px-4 py-2.5 capitalize text-slate-700">{r.status}</td>
                    <td className="px-4 py-2.5 text-slate-700">{r.records_upserted}</td>
                    <td className="px-4 py-2.5 text-slate-700">{r.api_usage_pct}%</td>
                    <td className="px-5 py-2.5 text-slate-500">
                      {new Date(r.started_at).toLocaleString()}
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
