"use client";

import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  AlertCircle,
  Bell,
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  Clock,
  ExternalLink,
  History,
  Loader2,
  MessageCircle,
  Plus,
  RefreshCw,
  RotateCcw,
  Save,
  Send,
  Settings2,
  ShieldCheck,
  Sparkles,
  Trash2,
  UserCheck,
} from "lucide-react";
import { AppShell } from "@/components/layout/app-shell";
import { useToast } from "@/components/ui/toast";
import {
  getAutoDmActivity,
  getAutoDmSettings,
  updateAutoDmSettings,
} from "@/lib/api/dashboard";
import type {
  AutoDmActivityResponse,
  AutoDmButton,
  AutoDmSettings,
} from "@/types/dashboard";

const DELAY_PRESETS = [
  { label: "1 hour", minutes: 60 },
  { label: "6 hours", minutes: 360 },
  { label: "12 hours", minutes: 720 },
  { label: "20 hours", minutes: 1200 },
  { label: "23 hours (Max)", minutes: 1380 },
];

const STATUS_FILTERS = [
  { id: "all", label: "All" },
  { id: "sent", label: "Sent" },
  { id: "scheduled", label: "Scheduled" },
  { id: "cancelled", label: "Cancelled" },
  { id: "failed", label: "Failed" },
  { id: "expired", label: "Expired" },
  { id: "skipped", label: "Skipped" },
];

const MAX_DELAY_MINUTES = 1380;
const MIN_DELAY_MINUTES = 5;
const MAX_BUTTONS = 3;
const BUTTON_TEMPLATE_MAX_CHARS = 640;
const PAGE_SIZE = 20;

const DEFAULT_WELCOME_TEMPLATE =
  "👋 Hi <Name> ! Welcome to IOTA Academy\n\n" +
  "📞 Share your contact number to get complete course details and guidance from our counsellor.\n" +
  "🎯 Book a Free Demo to experience our practical training.\n\n" +
  "💬 You can also connect with our team directly on WhatsApp at +91 8962545150\n\n" +
  "We look forward to helping you build your career! 😊";

const DEFAULT_REMINDER_TEMPLATE =
  "👋 Hi <Name> !\n" +
  "Are you still interested in exploring career opportunities with IOTA Academy?\n\n" +
  "We'd be happy to help you choose the right course and guide you through the next steps.\n\n" +
  "📞 Share your contact number and our counsellor will get in touch with you.\n\n" +
  "🎯 Book your Free Demo to experience our practical learning approach.\n\n" +
  "💬 Or WhatsApp us directly at +918962545150\n\n" +
  "Let's take the first step towards your career! 😊";

const DEFAULT_WELCOME_BTNS: AutoDmButton[] = [
  { title: "Chat with us", url: "https://wa.me/918962545150" },
  { title: "Book Demo", url: "https://www.iotaacademy.in/enquire-now" },
  { title: "View Courses", url: "https://www.iotaacademy.in/our-courses" },
];

const DEFAULT_REMINDER_BTNS: AutoDmButton[] = [
  { title: "Chat with us", url: "https://wa.me/918962545150" },
];

function formatDelayLabel(minutes: number): string {
  const h = Math.floor(minutes / 60);
  const m = minutes % 60;
  if (h === 0) return `${m}m`;
  if (m === 0) return `${h}h`;
  return `${h}h ${m}m`;
}

function maskIgsid(id: string): string {
  if (id.length <= 8) return id;
  return `${id.slice(0, 4)}••••${id.slice(-4)}`;
}

function formatPreviewText(text: string): string {
  return text.replace(/<\s*name\s*>|\{\{\s*name\s*\}\}/gi, "Rahul");
}

function eventBadgeStyle(status: string): string {
  switch (status) {
    case "sent":
      return "border-emerald-200 bg-emerald-50 text-emerald-700";
    case "scheduled":
      return "border-indigo-200 bg-indigo-50 text-indigo-700";
    case "cancelled":
      return "border-amber-200 bg-amber-50 text-amber-700";
    case "expired":
    case "skipped":
      return "border-slate-200 bg-slate-100 text-slate-700";
    case "failed":
      return "border-red-200 bg-red-50 text-red-700";
    default:
      return "border-slate-200 bg-slate-50 text-slate-600";
  }
}

function InstagramDmPhonePreview({
  title,
  messageText,
  buttons,
  fallbackText,
}: {
  title: string;
  messageText: string;
  buttons: AutoDmButton[];
  fallbackText: string;
}) {
  return (
    <div className="rounded-2xl border border-slate-200 bg-slate-100/80 p-3 lg:col-span-2">
      <p className="mb-2 text-[11px] font-semibold uppercase tracking-wide text-slate-500">
        {title}
      </p>
      <div className="overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-xs">
        {/* IG Chat Top Bar */}
        <div className="flex items-center gap-2 border-b border-slate-100 bg-slate-50 px-3 py-2">
          <div className="flex h-6 w-6 items-center justify-center rounded-full bg-indigo-600 text-[10px] font-bold text-white">
            IA
          </div>
          <div className="min-w-0">
            <p className="truncate text-[11px] font-semibold text-slate-900">
              iotaacademy.in
            </p>
            <p className="text-[10px] text-slate-500">Instagram DM Preview</p>
          </div>
        </div>

        {/* Chat Area */}
        <div className="space-y-2.5 p-3">
          <div className="flex justify-end">
            <span className="rounded-2xl rounded-br-sm bg-indigo-600 px-3 py-1.5 text-[11px] font-medium text-white">
              Hi
            </span>
          </div>

          <div className="max-w-[92%] overflow-hidden rounded-2xl rounded-tl-sm border border-slate-200 bg-slate-50">
            <div className="px-3 py-2.5 text-xs leading-relaxed whitespace-pre-wrap text-slate-800">
              {formatPreviewText(messageText.trim()) || fallbackText}
            </div>
            {buttons.length > 0 && (
              <div className="divide-y divide-slate-200 border-t border-slate-200 bg-white">
                {buttons.map((btn, idx) => (
                  <a
                    key={idx}
                    href={btn.url || "#"}
                    target="_blank"
                    rel="noreferrer"
                    className="flex items-center justify-center gap-1.5 px-3 py-2 text-xs font-semibold text-indigo-700 transition hover:bg-indigo-50/70"
                  >
                    <span>{btn.title.trim() || `Button ${idx + 1}`}</span>
                    <ExternalLink className="h-3 w-3 text-indigo-500" />
                  </a>
                ))}
              </div>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}

function ButtonListEditor({
  buttons,
  onChange,
  label,
}: {
  buttons: AutoDmButton[];
  onChange: (next: AutoDmButton[]) => void;
  label: string;
}) {
  function handleAdd() {
    if (buttons.length >= MAX_BUTTONS) return;
    onChange([...buttons, { title: "", url: "https://" }]);
  }

  function handleUpdate(idx: number, field: keyof AutoDmButton, value: string) {
    onChange(
      buttons.map((b, i) => (i === idx ? { ...b, [field]: value } : b))
    );
  }

  function handleRemove(idx: number) {
    onChange(buttons.filter((_, i) => i !== idx));
  }

  return (
    <div className="mt-4 rounded-xl border border-slate-200 bg-slate-50/70 p-3.5">
      <div className="mb-2.5 flex flex-wrap items-center justify-between gap-2">
        <div>
          <p className="text-xs font-semibold text-slate-800">
            {label} ({buttons.length}/{MAX_BUTTONS})
          </p>
          <p className="text-[11px] text-slate-500">
            Clickable URL buttons shown below the DM (WhatsApp, Demo, Courses, etc.)
          </p>
        </div>
        <button
          type="button"
          onClick={handleAdd}
          disabled={buttons.length >= MAX_BUTTONS}
          className="inline-flex items-center gap-1 rounded-lg border border-indigo-200 bg-white px-2.5 py-1.5 text-xs font-semibold text-indigo-700 transition hover:bg-indigo-50 disabled:cursor-not-allowed disabled:opacity-50"
        >
          <Plus className="h-3.5 w-3.5" />
          Add Button
        </button>
      </div>

      {buttons.length === 0 ? (
        <p className="text-xs text-slate-500">
          No buttons attached (message will be sent as plain text).
        </p>
      ) : (
        <div className="space-y-2">
          {buttons.map((btn, idx) => (
            <div
              key={idx}
              className="flex flex-col gap-2 rounded-lg border border-slate-200 bg-white p-2.5 sm:flex-row sm:items-center"
            >
              <input
                type="text"
                maxLength={20}
                value={btn.title}
                onChange={(e) => handleUpdate(idx, "title", e.target.value)}
                placeholder="Button label (max 20 chars)"
                className="w-full rounded-lg border border-slate-300 px-2.5 py-1.5 text-xs font-medium text-slate-900 focus:border-indigo-500 focus:outline-none sm:w-44"
              />
              <input
                type="url"
                value={btn.url}
                onChange={(e) => handleUpdate(idx, "url", e.target.value)}
                placeholder="https://wa.me/91... or https://..."
                className="min-w-0 flex-1 rounded-lg border border-slate-300 px-2.5 py-1.5 text-xs text-slate-800 focus:border-indigo-500 focus:outline-none"
              />
              <button
                type="button"
                onClick={() => handleRemove(idx)}
                className="inline-flex items-center justify-center rounded-lg p-1.5 text-slate-400 transition hover:bg-red-50 hover:text-red-600"
                aria-label={`Remove button ${idx + 1}`}
              >
                <Trash2 className="h-4 w-4" />
              </button>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

export default function DmAutomationPage() {
  const { showToast } = useToast();

  const [activeTab, setActiveTab] = useState<"setup" | "activity">("setup");
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [toggling, setToggling] = useState(false);
  const [activityLoading, setActivityLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const [savedSnapshot, setSavedSnapshot] = useState<AutoDmSettings | null>(null);
  const [activity, setActivity] = useState<AutoDmActivityResponse | null>(null);
  const [statusFilter, setStatusFilter] = useState("all");
  const [pageOffset, setPageOffset] = useState(0);

  // Form state
  const [isEnabled, setIsEnabled] = useState(false);
  const [welcomeMessage, setWelcomeMessage] = useState("");
  const [welcomeButtons, setWelcomeButtons] = useState<AutoDmButton[]>([]);
  const [reminderEnabled, setReminderEnabled] = useState(true);
  const [reminderDelayMinutes, setReminderDelayMinutes] = useState(1380);
  const [reminderMessage, setReminderMessage] = useState("");
  const [reminderButtons, setReminderButtons] = useState<AutoDmButton[]>([]);

  const applySnapshot = useCallback((s: AutoDmSettings) => {
    setSavedSnapshot(s);
    setIsEnabled(s.is_enabled);
    setWelcomeMessage(s.welcome_message);
    setWelcomeButtons(s.welcome_buttons || []);
    setReminderEnabled(s.reminder_enabled);
    setReminderDelayMinutes(s.reminder_delay_minutes);
    setReminderMessage(s.reminder_message);
    setReminderButtons(s.reminder_buttons || []);
  }, []);

  const loadAll = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [settingsRes, activityRes] = await Promise.all([
        getAutoDmSettings(),
        getAutoDmActivity(PAGE_SIZE, 0, "all"),
      ]);
      applySnapshot(settingsRes);
      setActivity(activityRes);
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Failed to load DM automation settings."
      );
    } finally {
      setLoading(false);
    }
  }, [applySnapshot]);

  useEffect(() => {
    loadAll();
  }, [loadAll]);

  const fetchActivity = useCallback(
    async (nextOffset: number, nextStatus: string) => {
      setActivityLoading(true);
      try {
        const res = await getAutoDmActivity(PAGE_SIZE, nextOffset, nextStatus);
        setActivity(res);
      } catch (err) {
        showToast(
          err instanceof Error ? err.message : "Failed to refresh activity.",
          "error"
        );
      } finally {
        setActivityLoading(false);
      }
    },
    [showToast]
  );

  function handleStatusFilterChange(nextStatus: string) {
    setStatusFilter(nextStatus);
    setPageOffset(0);
    fetchActivity(0, nextStatus);
  }

  function handlePageChange(nextOffset: number) {
    setPageOffset(nextOffset);
    fetchActivity(nextOffset, statusFilter);
  }

  function handleResetToDefault() {
    setWelcomeMessage(DEFAULT_WELCOME_TEMPLATE);
    setWelcomeButtons(DEFAULT_WELCOME_BTNS.map((b) => ({ ...b })));
    setReminderMessage(DEFAULT_REMINDER_TEMPLATE);
    setReminderButtons(DEFAULT_REMINDER_BTNS.map((b) => ({ ...b })));
    setReminderDelayMinutes(1380);
    showToast("IOTA default templates loaded. Click Save Settings to apply.", "info");
  }

  const hasUnsavedChanges = useMemo(() => {
    if (!savedSnapshot) return false;
    return (
      isEnabled !== savedSnapshot.is_enabled ||
      welcomeMessage !== savedSnapshot.welcome_message ||
      JSON.stringify(welcomeButtons) !==
        JSON.stringify(savedSnapshot.welcome_buttons || []) ||
      reminderEnabled !== savedSnapshot.reminder_enabled ||
      reminderDelayMinutes !== savedSnapshot.reminder_delay_minutes ||
      reminderMessage !== savedSnapshot.reminder_message ||
      JSON.stringify(reminderButtons) !==
        JSON.stringify(savedSnapshot.reminder_buttons || [])
    );
  }, [
    savedSnapshot,
    isEnabled,
    welcomeMessage,
    welcomeButtons,
    reminderEnabled,
    reminderDelayMinutes,
    reminderMessage,
    reminderButtons,
  ]);

  const welcomeMaxChars = welcomeButtons.length > 0 ? BUTTON_TEMPLATE_MAX_CHARS : 1000;
  const reminderMaxChars = reminderButtons.length > 0 ? BUTTON_TEMPLATE_MAX_CHARS : 1000;

  const validationError = useMemo(() => {
    if (!welcomeMessage.trim()) return "Welcome message cannot be empty.";
    if (welcomeMessage.length > welcomeMaxChars) {
      return `Welcome message must be ${welcomeMaxChars} characters or fewer${
        welcomeButtons.length > 0 ? " when buttons are attached" : ""
      }.`;
    }
    for (const [idx, btn] of welcomeButtons.entries()) {
      if (!btn.title.trim()) return `Welcome button #${idx + 1} title cannot be empty.`;
      if (btn.title.trim().length > 20)
        return `Welcome button #${idx + 1} title must be 20 characters or fewer.`;
      if (!/^https?:\/\/.+/i.test(btn.url.trim()))
        return `Welcome button #${idx + 1} URL must start with https:// or http://.`;
    }
    if (!reminderMessage.trim()) return "Reminder message cannot be empty.";
    if (reminderMessage.length > reminderMaxChars) {
      return `Reminder message must be ${reminderMaxChars} characters or fewer${
        reminderButtons.length > 0 ? " when buttons are attached" : ""
      }.`;
    }
    for (const [idx, btn] of reminderButtons.entries()) {
      if (!btn.title.trim()) return `Reminder button #${idx + 1} title cannot be empty.`;
      if (btn.title.trim().length > 20)
        return `Reminder button #${idx + 1} title must be 20 characters or fewer.`;
      if (!/^https?:\/\/.+/i.test(btn.url.trim()))
        return `Reminder button #${idx + 1} URL must start with https:// or http://.`;
    }
    if (
      Number.isNaN(reminderDelayMinutes) ||
      reminderDelayMinutes < MIN_DELAY_MINUTES ||
      reminderDelayMinutes > MAX_DELAY_MINUTES
    ) {
      return `Reminder delay must be between ${MIN_DELAY_MINUTES} minutes and 23 hours (${MAX_DELAY_MINUTES} minutes) to comply with Meta's 24-hour messaging window.`;
    }
    return null;
  }, [
    welcomeMessage,
    welcomeButtons,
    welcomeMaxChars,
    reminderMessage,
    reminderButtons,
    reminderMaxChars,
    reminderDelayMinutes,
  ]);

  async function handleToggleMain(nextValue: boolean) {
    if (!savedSnapshot || toggling) return;
    setIsEnabled(nextValue);
    setToggling(true);
    setError(null);
    try {
      const updated = await updateAutoDmSettings({
        is_enabled: nextValue,
        welcome_message: savedSnapshot.welcome_message,
        welcome_buttons: savedSnapshot.welcome_buttons || [],
        reminder_enabled: savedSnapshot.reminder_enabled,
        reminder_delay_minutes: savedSnapshot.reminder_delay_minutes,
        reminder_message: savedSnapshot.reminder_message,
        reminder_buttons: savedSnapshot.reminder_buttons || [],
      });
      setSavedSnapshot((prev) =>
        prev
          ? { ...prev, is_enabled: updated.is_enabled, updated_at: updated.updated_at }
          : updated
      );
      showToast(
        nextValue ? "Auto DM Automation enabled!" : "Auto DM Automation paused.",
        "success"
      );
    } catch (err) {
      setIsEnabled(!nextValue);
      const msg =
        err instanceof Error ? err.message : "Failed to update Auto DM toggle.";
      setError(msg);
      showToast(msg, "error");
    } finally {
      setToggling(false);
    }
  }

  async function handleSave(e: React.FormEvent) {
    e.preventDefault();
    if (validationError) {
      setError(validationError);
      showToast(validationError, "error");
      return;
    }
    setSaving(true);
    setError(null);
    try {
      const updated = await updateAutoDmSettings({
        is_enabled: isEnabled,
        welcome_message: welcomeMessage.trim(),
        welcome_buttons: welcomeButtons.map((b) => ({
          title: b.title.trim(),
          url: b.url.trim(),
        })),
        reminder_enabled: reminderEnabled,
        reminder_delay_minutes: reminderDelayMinutes,
        reminder_message: reminderMessage.trim(),
        reminder_buttons: reminderButtons.map((b) => ({
          title: b.title.trim(),
          url: b.url.trim(),
        })),
      });
      applySnapshot(updated);
      showToast("DM Automation settings & buttons saved!", "success");
    } catch (err) {
      const msg =
        err instanceof Error ? err.message : "Failed to save DM Automation settings.";
      setError(msg);
      showToast(msg, "error");
    } finally {
      setSaving(false);
    }
  }

  const totalItems = activity?.total_items ?? 0;
  const currentPage = Math.floor(pageOffset / PAGE_SIZE) + 1;
  const totalPages = Math.max(1, Math.ceil(totalItems / PAGE_SIZE));

  return (
    <AppShell
      title="DM Automation"
      subtitle="One-time personalized welcome DM, interactive URL buttons & 24h-compliant reminder"
    >
      {loading ? (
        <div className="flex min-h-[320px] items-center justify-center rounded-2xl border border-slate-200 bg-white">
          <div className="flex items-center gap-2.5 text-sm font-medium text-slate-600">
            <Loader2 className="h-5 w-5 animate-spin text-indigo-600" />
            Loading DM Automation settings...
          </div>
        </div>
      ) : (
        <div className="space-y-5">
          {error && (
            <div className="flex items-start gap-2.5 rounded-2xl border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700 transition-all">
              <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" />
              <span>{error}</span>
            </div>
          )}

          {savedSnapshot &&
            (!savedSnapshot.instagram_configured || !savedSnapshot.webhook_configured) && (
              <div className="flex items-start gap-2.5 rounded-2xl border border-amber-200 bg-amber-50 px-4 py-3 text-xs text-amber-800">
                <ShieldCheck className="mt-0.5 h-4 w-4 shrink-0 text-amber-600" />
                <div>
                  <p className="font-semibold">Meta Webhook / Token Setup Checklist</p>
                  <p className="mt-0.5 text-amber-700">
                    {!savedSnapshot.instagram_configured &&
                      "Instagram access token / IG user ID is not configured in backend .env. "}
                    {!savedSnapshot.webhook_configured &&
                      "Set INSTAGRAM_WEBHOOK_VERIFY_TOKEN and INSTAGRAM_APP_SECRET in backend .env and subscribe to Instagram 'messages' webhooks."}
                  </p>
                </div>
              </div>
            )}

          {/* Section A: Always-Visible Automation Status & Summary */}
          <section className="rounded-2xl border border-slate-200 bg-white p-5 shadow-xs transition-all">
            <div className="flex flex-wrap items-center justify-between gap-4">
              <div className="flex items-start gap-3">
                <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-indigo-50 text-indigo-600">
                  <Send className="h-5 w-5" />
                </div>
                <div>
                  <div className="flex items-center gap-2.5">
                    <h2 className="text-base font-semibold text-slate-900">
                      Auto DM Automation
                    </h2>
                    <span
                      className={`inline-flex items-center gap-1 rounded-full border px-2.5 py-0.5 text-[11px] font-semibold transition-colors ${
                        isEnabled
                          ? "border-emerald-200 bg-emerald-50 text-emerald-700"
                          : "border-slate-200 bg-slate-100 text-slate-600"
                      }`}
                    >
                      <span
                        className={`h-1.5 w-1.5 rounded-full ${
                          isEnabled ? "bg-emerald-500" : "bg-slate-400"
                        }`}
                      />
                      {isEnabled ? "Active" : "Paused"}
                    </span>
                  </div>
                  <p className="mt-1 text-xs text-slate-600">
                    Sends one personalized welcome DM with clickable buttons on a user&apos;s first DM, and cancels any pending reminder if they reply.
                  </p>
                </div>
              </div>

              <button
                type="button"
                role="switch"
                aria-checked={isEnabled}
                disabled={toggling}
                onClick={() => handleToggleMain(!isEnabled)}
                className={`relative inline-flex h-7 w-12 shrink-0 cursor-pointer items-center rounded-full border-2 border-transparent transition-colors duration-200 focus:outline-none focus:ring-2 focus:ring-indigo-500 focus:ring-offset-2 disabled:opacity-60 ${
                  isEnabled ? "bg-indigo-600" : "bg-slate-300"
                }`}
              >
                <span
                  className={`inline-block h-5 w-5 transform rounded-full bg-white shadow-sm transition-transform duration-200 ${
                    isEnabled ? "translate-x-5" : "translate-x-0.5"
                  }`}
                />
              </button>
            </div>

            {activity && (
              <div className="mt-4 grid grid-cols-2 gap-3 border-t border-slate-100 pt-4 sm:grid-cols-4">
                <div className="rounded-xl bg-slate-50 px-3 py-2">
                  <p className="text-[11px] font-medium text-slate-500">New Users Tracked</p>
                  <p className="mt-0.5 text-lg font-bold text-slate-900">
                    {activity.summary.total_users}
                  </p>
                </div>
                <div className="rounded-xl bg-slate-50 px-3 py-2">
                  <p className="text-[11px] font-medium text-slate-500">Welcomes Sent</p>
                  <p className="mt-0.5 text-lg font-bold text-emerald-700">
                    {activity.summary.welcomes_sent}
                  </p>
                </div>
                <div className="rounded-xl bg-slate-50 px-3 py-2">
                  <p className="text-[11px] font-medium text-slate-500">Reminders Pending</p>
                  <p className="mt-0.5 text-lg font-bold text-indigo-700">
                    {activity.summary.reminders_pending}
                  </p>
                </div>
                <div className="rounded-xl bg-slate-50 px-3 py-2">
                  <p className="text-[11px] font-medium text-slate-500">Reminders Sent</p>
                  <p className="mt-0.5 text-lg font-bold text-slate-900">
                    {activity.summary.reminders_sent}
                  </p>
                </div>
              </div>
            )}
          </section>

          {/* 2-Tab Navigation */}
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="inline-flex rounded-xl border border-slate-200 bg-white p-1 shadow-xs">
              <button
                type="button"
                onClick={() => setActiveTab("setup")}
                className={`inline-flex items-center gap-1.5 rounded-lg px-3.5 py-2 text-xs font-semibold transition ${
                  activeTab === "setup"
                    ? "bg-indigo-600 text-white shadow-xs"
                    : "text-slate-600 hover:text-slate-900"
                }`}
              >
                <Settings2 className="h-3.5 w-3.5" />
                Setup &amp; Messages
              </button>
              <button
                type="button"
                onClick={() => setActiveTab("activity")}
                className={`inline-flex items-center gap-1.5 rounded-lg px-3.5 py-2 text-xs font-semibold transition ${
                  activeTab === "activity"
                    ? "bg-indigo-600 text-white shadow-xs"
                    : "text-slate-600 hover:text-slate-900"
                }`}
              >
                <History className="h-3.5 w-3.5" />
                Activity Logs
                {totalItems > 0 && (
                  <span
                    className={`rounded-full px-1.5 py-0.5 text-[10px] ${
                      activeTab === "activity"
                        ? "bg-white/20 text-white"
                        : "bg-slate-100 text-slate-700"
                    }`}
                  >
                    {totalItems}
                  </span>
                )}
              </button>
            </div>

            {activeTab === "setup" && (
              <button
                type="button"
                onClick={handleResetToDefault}
                className="inline-flex items-center gap-1.5 rounded-xl border border-slate-200 bg-white px-3 py-2 text-xs font-semibold text-slate-700 transition hover:bg-slate-50"
              >
                <RotateCcw className="h-3.5 w-3.5" />
                Reset to IOTA Default
              </button>
            )}
          </div>

          {activeTab === "setup" ? (
            <form onSubmit={handleSave} className="space-y-6 pb-16">
              {/* Welcome Message + Dynamic Buttons */}
              <section className="rounded-2xl border border-slate-200 bg-white p-5 shadow-xs">
                <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
                  <div className="flex items-center gap-2">
                    <MessageCircle className="h-4 w-4 text-indigo-600" />
                    <h2 className="text-sm font-semibold text-slate-900">
                      First-Time Welcome Message
                    </h2>
                  </div>
                  <div className="flex items-center gap-2">
                    <button
                      type="button"
                      onClick={() => setWelcomeMessage((prev) => `${prev} <Name>`)}
                      className="inline-flex items-center gap-1 rounded-md border border-indigo-200 bg-indigo-50 px-2 py-0.5 text-[11px] font-semibold text-indigo-700 hover:bg-indigo-100"
                    >
                      <UserCheck className="h-3 w-3" />
                      + Insert &lt;Name&gt;
                    </button>
                    <span
                      className={`text-xs font-medium ${
                        welcomeMessage.length > welcomeMaxChars
                          ? "text-red-600"
                          : "text-slate-500"
                      }`}
                    >
                      {welcomeMessage.length} / {welcomeMaxChars}
                    </span>
                  </div>
                </div>

                <div className="grid gap-4 lg:grid-cols-5">
                  <div className="lg:col-span-3">
                    <textarea
                      rows={8}
                      value={welcomeMessage}
                      onChange={(e) => setWelcomeMessage(e.target.value)}
                      placeholder="Write your one-time welcome message (use <Name> for user's name)..."
                      className="w-full rounded-xl border border-slate-300 bg-white px-3.5 py-2.5 text-sm text-slate-900 placeholder:text-slate-400 focus:border-indigo-500 focus:outline-none focus:ring-2 focus:ring-indigo-100 transition"
                    />
                    <ButtonListEditor
                      label="Welcome Message Buttons"
                      buttons={welcomeButtons}
                      onChange={setWelcomeButtons}
                    />
                  </div>

                  <InstagramDmPhonePreview
                    title="Welcome Preview (User: Rahul)"
                    messageText={welcomeMessage}
                    buttons={welcomeButtons}
                    fallbackText="Your welcome message preview..."
                  />
                </div>
              </section>

              {/* Reminder Settings + Dynamic Buttons */}
              <section className="rounded-2xl border border-slate-200 bg-white p-5 shadow-xs transition-all">
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <div className="flex items-start gap-2.5">
                    <Bell className="mt-0.5 h-4 w-4 text-indigo-600" />
                    <div>
                      <h2 className="text-sm font-semibold text-slate-900">
                        Follow-Up Reminder (If User Doesn&apos;t Reply)
                      </h2>
                      <p className="text-xs text-slate-600">
                        Sends one reminder only if the user hasn&apos;t replied and Meta&apos;s 24-hour window is still open.
                      </p>
                    </div>
                  </div>

                  <button
                    type="button"
                    role="switch"
                    aria-checked={reminderEnabled}
                    onClick={() => setReminderEnabled((prev) => !prev)}
                    className={`relative inline-flex h-6 w-11 shrink-0 cursor-pointer items-center rounded-full border-2 border-transparent transition-colors duration-200 focus:outline-none focus:ring-2 focus:ring-indigo-500 focus:ring-offset-2 ${
                      reminderEnabled ? "bg-indigo-600" : "bg-slate-300"
                    }`}
                  >
                    <span
                      className={`inline-block h-4 w-4 transform rounded-full bg-white shadow-sm transition-transform duration-200 ${
                        reminderEnabled ? "translate-x-5" : "translate-x-0.5"
                      }`}
                    />
                  </button>
                </div>

                <div
                  className={`mt-4 space-y-4 border-t border-slate-100 pt-4 transition-opacity duration-200 ${
                    reminderEnabled ? "opacity-100" : "pointer-events-none opacity-50"
                  }`}
                >
                  <div>
                    <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
                      <label className="flex items-center gap-1.5 text-xs font-semibold text-slate-700">
                        <Clock className="h-3.5 w-3.5 text-indigo-600" />
                        Reminder Delay (Current: {formatDelayLabel(reminderDelayMinutes)})
                      </label>
                      <span className="text-[11px] font-medium text-slate-500">
                        Max 23 hours (Meta 24h window compliance)
                      </span>
                    </div>

                    <div className="flex flex-wrap items-center gap-2">
                      {DELAY_PRESETS.map((preset) => (
                        <button
                          key={preset.minutes}
                          type="button"
                          onClick={() => setReminderDelayMinutes(preset.minutes)}
                          className={`rounded-lg px-3 py-1.5 text-xs font-semibold transition ${
                            reminderDelayMinutes === preset.minutes
                              ? "bg-indigo-600 text-white shadow-xs"
                              : "border border-slate-200 bg-slate-50 text-slate-700 hover:bg-slate-100"
                          }`}
                        >
                          {preset.label}
                        </button>
                      ))}

                      <div className="flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-2.5 py-1">
                        <span className="text-[11px] font-medium text-slate-500">
                          Custom (min):
                        </span>
                        <input
                          type="number"
                          min={MIN_DELAY_MINUTES}
                          max={MAX_DELAY_MINUTES}
                          value={reminderDelayMinutes}
                          onChange={(e) =>
                            setReminderDelayMinutes(
                              Math.max(0, parseInt(e.target.value || "0", 10))
                            )
                          }
                          className="w-16 text-xs font-semibold text-slate-900 focus:outline-none"
                        />
                      </div>
                    </div>
                  </div>

                  <div className="grid gap-4 lg:grid-cols-5">
                    <div className="lg:col-span-3">
                      <div className="mb-1.5 flex flex-wrap items-center justify-between gap-2">
                        <label className="text-xs font-semibold text-slate-700">
                          Reminder Message
                        </label>
                        <div className="flex items-center gap-2">
                          <button
                            type="button"
                            onClick={() => setReminderMessage((prev) => `${prev} <Name>`)}
                            className="inline-flex items-center gap-1 rounded-md border border-indigo-200 bg-indigo-50 px-2 py-0.5 text-[11px] font-semibold text-indigo-700 hover:bg-indigo-100"
                          >
                            <UserCheck className="h-3 w-3" />
                            + Insert &lt;Name&gt;
                          </button>
                          <span
                            className={`text-xs font-medium ${
                              reminderMessage.length > reminderMaxChars
                                ? "text-red-600"
                                : "text-slate-500"
                            }`}
                          >
                            {reminderMessage.length} / {reminderMaxChars}
                          </span>
                        </div>
                      </div>
                      <textarea
                        rows={8}
                        value={reminderMessage}
                        onChange={(e) => setReminderMessage(e.target.value)}
                        placeholder="Write your follow-up reminder (use <Name> for user's name)..."
                        className="w-full rounded-xl border border-slate-300 bg-white px-3.5 py-2.5 text-sm text-slate-900 placeholder:text-slate-400 focus:border-indigo-500 focus:outline-none focus:ring-2 focus:ring-indigo-100 transition"
                      />
                      <ButtonListEditor
                        label="Reminder Message Buttons"
                        buttons={reminderButtons}
                        onChange={setReminderButtons}
                      />
                    </div>

                    <InstagramDmPhonePreview
                      title="Reminder Preview (User: Rahul)"
                      messageText={reminderMessage}
                      buttons={reminderButtons}
                      fallbackText="Your reminder preview..."
                    />
                  </div>
                </div>
              </section>

              {/* Sticky Save Bar */}
              <div
                className={`sticky bottom-4 z-10 flex flex-wrap items-center justify-between gap-3 rounded-2xl border px-5 py-3.5 shadow-md transition-all ${
                  hasUnsavedChanges
                    ? "border-indigo-200 bg-white/95 backdrop-blur-xs"
                    : "border-slate-200 bg-white"
                }`}
              >
                <div className="flex items-center gap-2 text-xs">
                  {hasUnsavedChanges ? (
                    <span className="inline-flex items-center gap-1.5 rounded-full border border-amber-200 bg-amber-50 px-2.5 py-1 font-semibold text-amber-800">
                      <Sparkles className="h-3.5 w-3.5" />
                      Unsaved changes
                    </span>
                  ) : (
                    <span className="inline-flex items-center gap-1.5 text-slate-500">
                      <CheckCircle2 className="h-3.5 w-3.5 text-emerald-600" />
                      All changes saved in PostgreSQL
                    </span>
                  )}
                </div>

                <button
                  type="submit"
                  disabled={saving || Boolean(validationError)}
                  className="inline-flex items-center gap-2 rounded-xl bg-indigo-600 px-5 py-2.5 text-sm font-semibold text-white shadow-xs transition hover:bg-indigo-700 disabled:cursor-not-allowed disabled:opacity-60"
                >
                  {saving ? (
                    <Loader2 className="h-4 w-4 animate-spin" />
                  ) : (
                    <Save className="h-4 w-4" />
                  )}
                  {saving ? "Saving..." : "Save Settings"}
                </button>
              </div>
            </form>
          ) : (
            /* Activity Logs Tab */
            <section className="rounded-2xl border border-slate-200 bg-white p-5 shadow-xs">
              <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
                <div>
                  <h2 className="text-sm font-semibold text-slate-900">
                    DM Activity Logs (30-Day Audit History)
                  </h2>
                  <p className="text-xs text-slate-500">
                    Audit logs auto-clean after 30 days; user onboarding state stays permanent forever.
                  </p>
                </div>
                <button
                  type="button"
                  onClick={() => fetchActivity(pageOffset, statusFilter)}
                  disabled={activityLoading}
                  className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-slate-50 px-3 py-1.5 text-xs font-semibold text-slate-700 transition hover:bg-slate-100 disabled:opacity-60"
                >
                  <RefreshCw
                    className={`h-3.5 w-3.5 ${activityLoading ? "animate-spin" : ""}`}
                  />
                  Refresh
                </button>
              </div>

              {/* Status Filter Pills */}
              <div className="mb-4 flex flex-wrap gap-1.5">
                {STATUS_FILTERS.map((f) => (
                  <button
                    key={f.id}
                    type="button"
                    onClick={() => handleStatusFilterChange(f.id)}
                    className={`rounded-lg px-2.5 py-1 text-xs font-semibold transition ${
                      statusFilter === f.id
                        ? "bg-indigo-600 text-white"
                        : "border border-slate-200 bg-slate-50 text-slate-600 hover:bg-slate-100"
                    }`}
                  >
                    {f.label}
                  </button>
                ))}
              </div>

              {!activity || activity.items.length === 0 ? (
                <div className="rounded-xl border border-dashed border-slate-200 bg-slate-50 p-8 text-center text-xs text-slate-500">
                  No DM events match this filter yet.
                </div>
              ) : (
                <>
                  <div className="max-h-[420px] overflow-auto rounded-xl border border-slate-100">
                    <table className="w-full text-left text-xs">
                      <thead className="sticky top-0 bg-slate-50">
                        <tr className="border-b border-slate-200 text-[11px] uppercase text-slate-500">
                          <th className="px-3 py-2.5 font-semibold">User</th>
                          <th className="px-3 py-2.5 font-semibold">Event</th>
                          <th className="px-3 py-2.5 font-semibold">Status</th>
                          <th className="px-3 py-2.5 font-semibold">Details</th>
                          <th className="px-3 py-2.5 font-semibold">Time</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-slate-100 bg-white">
                        {activity.items.map((item) => (
                          <tr key={item.id} className="hover:bg-slate-50/70">
                            <td className="px-3 py-2.5">
                              {item.sender_name ? (
                                <div>
                                  <p className="font-semibold text-slate-900">
                                    {item.sender_name}
                                  </p>
                                  <p className="font-mono text-[10px] text-slate-500">
                                    {maskIgsid(item.instagram_scoped_user_id)}
                                  </p>
                                </div>
                              ) : (
                                <span className="font-mono text-[11px] text-slate-700">
                                  {maskIgsid(item.instagram_scoped_user_id)}
                                </span>
                              )}
                            </td>
                            <td className="px-3 py-2.5 font-medium text-slate-800">
                              {item.event_type.replaceAll("_", " ")}
                            </td>
                            <td className="px-3 py-2.5">
                              <span
                                className={`inline-block rounded-full border px-2 py-0.5 text-[10px] font-semibold ${eventBadgeStyle(
                                  item.status
                                )}`}
                              >
                                {item.status}
                              </span>
                            </td>
                            <td className="max-w-xs truncate px-3 py-2.5 text-slate-600">
                              {item.error_message || item.message_id || "—"}
                            </td>
                            <td className="whitespace-nowrap px-3 py-2.5 text-slate-500">
                              {new Date(item.created_at).toLocaleString()}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>

                  {/* Pagination Footer */}
                  <div className="mt-3 flex flex-wrap items-center justify-between gap-2 text-xs text-slate-600">
                    <span>
                      Page {currentPage} of {totalPages} ({totalItems} total events)
                    </span>
                    <div className="flex items-center gap-2">
                      <button
                        type="button"
                        disabled={pageOffset === 0 || activityLoading}
                        onClick={() =>
                          handlePageChange(Math.max(0, pageOffset - PAGE_SIZE))
                        }
                        className="inline-flex items-center gap-1 rounded-lg border border-slate-200 bg-white px-2.5 py-1 font-semibold text-slate-700 hover:bg-slate-50 disabled:opacity-50"
                      >
                        <ChevronLeft className="h-3.5 w-3.5" />
                        Prev
                      </button>
                      <button
                        type="button"
                        disabled={
                          pageOffset + PAGE_SIZE >= totalItems || activityLoading
                        }
                        onClick={() => handlePageChange(pageOffset + PAGE_SIZE)}
                        className="inline-flex items-center gap-1 rounded-lg border border-slate-200 bg-white px-2.5 py-1 font-semibold text-slate-700 hover:bg-slate-50 disabled:opacity-50"
                      >
                        Next
                        <ChevronRight className="h-3.5 w-3.5" />
                      </button>
                    </div>
                  </div>
                </>
              )}
            </section>
          )}
        </div>
      )}
    </AppShell>
  );
}
