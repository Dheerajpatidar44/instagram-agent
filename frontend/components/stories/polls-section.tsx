"use client";

import React, { useEffect, useState } from "react";
import {
  Check,
  CheckCircle2,
  Copy,
  ListChecks,
  Loader2,
  Send,
  Sparkles,
} from "lucide-react";
import { useToast } from "@/components/ui/toast";
import {
  generatePolls,
  getLatestPolls,
  sendPollsToTelegram,
  togglePollPosted,
} from "@/lib/api/dashboard";
import { categoryBadgeClass } from "@/lib/utils/format";
import type { PollBatchSummary, PollItem, PollOptionMode } from "@/types/dashboard";

const TOPIC_CHIPS = [
  "SQL",
  "Python",
  "Power BI",
  "Excel",
  "AI & LLM",
  "Data Science",
];

const OPTION_MODES: Array<{ id: PollOptionMode; label: string }> = [
  { id: "auto_mix", label: "Auto Mix (2-4)" },
  { id: "two", label: "2 Options" },
  { id: "three", label: "3 Options" },
  { id: "four", label: "4 Options" },
];

export function PollsSection() {
  const { showToast } = useToast();
  const [topicHint, setTopicHint] = useState("");
  const [count, setCount] = useState<number>(5);
  const [optionMode, setOptionMode] = useState<PollOptionMode>("auto_mix");
  const [batch, setBatch] = useState<PollBatchSummary | null>(null);
  const [loading, setLoading] = useState(true);
  const [generating, setGenerating] = useState(false);
  const [sendingTg, setSendingTg] = useState(false);
  const [copiedKey, setCopiedKey] = useState<string | null>(null);

  useEffect(() => {
    getLatestPolls()
      .then((res) => {
        if (res.batch) setBatch(res.batch);
      })
      .catch(() => {})
      .finally(() => setLoading(false));
  }, []);

  async function handleGenerate(e: React.FormEvent) {
    e.preventDefault();
    setGenerating(true);
    try {
      const res = await generatePolls({
        topic_hint: topicHint,
        count,
        option_mode: optionMode,
      });
      setBatch(res.batch);
      showToast(`Generated ${res.batch.polls.length} real poll quizzes!`, "success");
    } catch (err) {
      showToast(
        err instanceof Error ? err.message : "Failed to generate polls.",
        "error"
      );
    } finally {
      setGenerating(false);
    }
  }

  async function handleTogglePosted(poll: PollItem) {
    if (!batch) return;
    try {
      const res = await togglePollPosted(batch.batch_id, poll.index, !poll.is_posted);
      setBatch(res.batch);
      showToast(
        !poll.is_posted ? "Marked as posted." : "Marked as unposted.",
        "info"
      );
    } catch (err) {
      showToast(
        err instanceof Error ? err.message : "Failed to update poll status.",
        "error"
      );
    }
  }

  async function handleSendTelegram() {
    if (!batch) return;
    setSendingTg(true);
    try {
      await sendPollsToTelegram(batch.batch_id);
      showToast("Sent polls to your Telegram chat for quick mobile copy!", "success");
    } catch (err) {
      showToast(
        err instanceof Error ? err.message : "Failed to send to Telegram.",
        "error"
      );
    } finally {
      setSendingTg(false);
    }
  }

  function copyText(text: string, key: string, label = "Copied") {
    navigator.clipboard.writeText(text).catch(() => {});
    setCopiedKey(key);
    showToast(`${label} copied.`, "info");
    setTimeout(() => setCopiedKey(null), 1300);
  }

  function copyAllPoll(poll: PollItem) {
    const formatted = `${poll.question}\n${poll.options.join("\n")}`;
    copyText(formatted, `all-${poll.index}`, "Poll question & options");
  }

  const postedCount = batch?.polls.filter((p) => p.is_posted).length ?? 0;

  return (
    <div className="space-y-5">
      {/* Generator Control Card */}
      <form
        onSubmit={handleGenerate}
        className="rounded-2xl border border-slate-200 bg-white p-5 shadow-xs"
      >
        <div className="flex flex-col gap-3 sm:flex-row">
          <input
            type="text"
            value={topicHint}
            onChange={(e) => setTopicHint(e.target.value)}
            placeholder="Optional topic (e.g. SQL Joins, Python, Power BI — leave blank for smart mix)"
            className="flex-1 rounded-xl border border-slate-300 px-3.5 py-2.5 text-sm text-slate-950 placeholder:text-slate-500 outline-none focus:border-indigo-600 focus:ring-2 focus:ring-indigo-600/15"
          />
          <button
            type="submit"
            disabled={generating}
            className="inline-flex items-center justify-center gap-2 rounded-xl bg-indigo-600 px-5 py-2.5 text-sm font-semibold text-white transition hover:bg-indigo-700 disabled:opacity-60"
          >
            {generating ? (
              <Loader2 className="h-4 w-4 animate-spin" />
            ) : (
              <Sparkles className="h-4 w-4" />
            )}
            {generating ? "Generating..." : "Generate Polls"}
          </button>
        </div>

        <div className="mt-3 flex flex-wrap items-center justify-between gap-3 border-t border-slate-100 pt-3">
          <div className="flex flex-wrap items-center gap-1.5">
            <span className="mr-1 text-[11px] font-semibold text-slate-700">
              Topics:
            </span>
            {TOPIC_CHIPS.map((chip) => (
              <button
                key={chip}
                type="button"
                onClick={() => setTopicHint(chip)}
                className="rounded-full border border-slate-300 bg-slate-50 px-2.5 py-1 text-xs font-medium text-slate-800 transition hover:border-indigo-300 hover:bg-indigo-50 hover:text-indigo-700"
              >
                {chip}
              </button>
            ))}
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <div className="inline-flex rounded-lg border border-slate-200 bg-slate-50 p-0.5 text-xs">
              {[3, 5, 10].map((n) => (
                <button
                  key={n}
                  type="button"
                  onClick={() => setCount(n)}
                  className={`rounded-md px-2.5 py-1 font-semibold transition ${
                    count === n
                      ? "bg-white text-indigo-700 shadow-2xs"
                      : "text-slate-700 hover:text-slate-950"
                  }`}
                >
                  {n} Polls
                </button>
              ))}
            </div>

            <select
              value={optionMode}
              onChange={(e) => setOptionMode(e.target.value as PollOptionMode)}
              aria-label="Option count mode"
              className="rounded-lg border border-slate-300 bg-slate-50 px-2.5 py-1.5 text-xs font-semibold text-slate-800 outline-none focus:border-indigo-600"
            >
              {OPTION_MODES.map((m) => (
                <option key={m.id} value={m.id}>
                  {m.label}
                </option>
              ))}
            </select>
          </div>
        </div>
      </form>

      {/* Polls Grid */}
      {loading ? (
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          {[1, 2, 3, 4].map((n) => (
            <div
              key={n}
              className="h-48 animate-pulse rounded-xl border border-slate-200 bg-white p-3"
            />
          ))}
        </div>
      ) : !batch || batch.polls.length === 0 ? (
        <div className="rounded-2xl border border-dashed border-slate-300 bg-white p-12 text-center">
          <ListChecks className="mx-auto mb-2 h-7 w-7 text-slate-600" />
          <p className="text-sm font-semibold text-slate-900">No polls generated yet</p>
          <p className="mt-1 text-xs text-slate-700">
            Click &quot;Generate Polls&quot; above to create 3–5 ready-to-paste Instagram Story polls.
          </p>
        </div>
      ) : (
        <div className="space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-3 px-1">
            <div className="flex items-center gap-2.5">
              <h2 className="text-sm font-semibold text-slate-950">
                Latest Batch · {batch.batch_date}
              </h2>
              <span className="rounded-full bg-indigo-50 px-2.5 py-0.5 text-xs font-semibold text-indigo-700">
                {postedCount}/{batch.polls.length} Posted
              </span>
            </div>
            <button
              type="button"
              onClick={handleSendTelegram}
              disabled={sendingTg}
              className="inline-flex items-center gap-1.5 rounded-xl border border-slate-200 bg-white px-3.5 py-1.5 text-xs font-semibold text-slate-700 transition hover:border-indigo-300 hover:bg-indigo-50 hover:text-indigo-700 disabled:opacity-50"
            >
              <Send className="h-3.5 w-3.5" />
              {sendingTg ? "Sending..." : "Send to Telegram"}
            </button>
          </div>

          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            {batch.polls.map((poll) => (
              <article
                key={poll.index}
                className={`flex flex-col justify-between rounded-xl border bg-white p-3 shadow-xs transition ${
                  poll.is_posted
                    ? "border-emerald-200 bg-emerald-50/25"
                    : "border-slate-200 hover:border-indigo-300"
                }`}
              >
                <div>
                  {/* Card Top Row */}
                  <div className="mb-2 flex items-center justify-between gap-1.5">
                    <span
                      className={`rounded-full border px-2 py-0.5 text-[10px] font-semibold uppercase ${categoryBadgeClass(
                        poll.domain
                      )}`}
                    >
                      {poll.domain}
                    </span>
                    <div className="flex items-center gap-1">
                      <span className="rounded-full bg-slate-100 px-2 py-0.5 text-[10px] font-semibold text-slate-800">
                        {poll.options.length} Opts
                      </span>
                      {poll.is_posted && (
                        <span className="rounded-full bg-emerald-100 px-2 py-0.5 text-[10px] font-semibold text-emerald-700">
                          Posted
                        </span>
                      )}
                    </div>
                  </div>

                  {/* Question with 1-click copy */}
                  <div className="mb-2 flex items-start justify-between gap-1.5 rounded-lg bg-slate-100/80 p-2.5">
                    <p className="text-[13px] font-bold leading-snug text-slate-950">
                      {poll.question}
                    </p>
                    <button
                      type="button"
                      onClick={() =>
                        copyText(poll.question, `q-${poll.index}`, "Question")
                      }
                      title="Copy question"
                      className="shrink-0 rounded-md p-1 text-slate-600 transition hover:bg-white hover:text-indigo-600"
                    >
                      {copiedKey === `q-${poll.index}` ? (
                        <Check className="h-3.5 w-3.5 text-emerald-600" />
                      ) : (
                        <Copy className="h-3.5 w-3.5" />
                      )}
                    </button>
                  </div>

                  {/* Options with individual 1-click copy */}
                  <div className="space-y-1">
                    {poll.options.map((opt, idx) => {
                      const isCorrect = opt === poll.correct_option;
                      const key = `opt-${poll.index}-${idx}`;
                      return (
                        <button
                          key={idx}
                          type="button"
                          onClick={() => copyText(opt, key, `Option "${opt}"`)}
                          className={`flex w-full items-center justify-between gap-1.5 rounded-lg border px-2.5 py-1.5 text-left text-[13px] font-medium transition ${
                            isCorrect
                              ? "border-emerald-300 bg-emerald-50 text-emerald-950 hover:bg-emerald-100/80"
                              : "border-slate-300 bg-white text-slate-900 hover:border-indigo-300 hover:bg-slate-50"
                          }`}
                        >
                          <span className="flex items-center gap-1.5 truncate">
                            {isCorrect && (
                              <CheckCircle2 className="h-3.5 w-3.5 shrink-0 text-emerald-600" />
                            )}
                            <span className="truncate">{opt}</span>
                          </span>
                          {copiedKey === key ? (
                            <Check className="h-3 w-3 shrink-0 text-emerald-600" />
                          ) : (
                            <Copy className="h-3 w-3 shrink-0 text-slate-600" />
                          )}
                        </button>
                      );
                    })}
                  </div>

                  <p className="mt-2 line-clamp-2 text-xs leading-snug text-slate-800">
                    {poll.explanation}
                  </p>
                </div>

                {/* Footer actions */}
                <div className="mt-2.5 flex items-center justify-between gap-1.5 border-t border-slate-100 pt-2">
                  <button
                    type="button"
                    onClick={() => copyAllPoll(poll)}
                    className="inline-flex items-center gap-1 rounded-lg border border-slate-200 bg-slate-50 px-2 py-1 text-[11px] font-semibold text-slate-700 transition hover:border-indigo-300 hover:bg-indigo-50 hover:text-indigo-700"
                  >
                    {copiedKey === `all-${poll.index}` ? (
                      <Check className="h-3 w-3 text-emerald-600" />
                    ) : (
                      <Copy className="h-3 w-3" />
                    )}
                    Copy All
                  </button>
                  <button
                    type="button"
                    onClick={() => handleTogglePosted(poll)}
                    className={`inline-flex items-center gap-1 rounded-lg px-2.5 py-1 text-[11px] font-semibold transition ${
                      poll.is_posted
                        ? "bg-emerald-600 text-white hover:bg-emerald-700"
                        : "bg-slate-900 text-white hover:bg-indigo-600"
                    }`}
                  >
                    <CheckCircle2 className="h-3 w-3" />
                    {poll.is_posted ? "Posted" : "Mark Posted"}
                  </button>
                </div>
              </article>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
