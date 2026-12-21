"use client";

import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  AlertCircle,
  Bookmark,
  ChevronLeft,
  ChevronRight,
  ExternalLink,
  Heart,
  History,
  Image as ImageIcon,
  Info,
  Loader2,
  MessageCircle,
  Pause,
  Play,
  Plus,
  RefreshCw,
  Save,
  Send,
  Settings2,
  Trash2,
  UserCheck,
  X,
} from "lucide-react";
import { AppShell } from "@/components/layout/app-shell";
import { useToast } from "@/components/ui/toast";
import {
  getCommentDmActivity,
  listCommentDmPosts,
  toggleCommentDmRule,
  upsertCommentDmRule,
} from "@/lib/api/dashboard";
import type {
  AutoDmButton,
  CommentDmActivityResponse,
  CommentDmRuleConfig,
  CommentMatchType,
  CommentTriggerMode,
  InstagramPostItem,
} from "@/types/dashboard";

const DEFAULT_COMMENT_DM_MSG =
  "Hi <Username>! Thanks for commenting on our post 🙌\n\n" +
  "Here is the resource you requested. Click below to access it:";

const STATUS_FILTERS = [
  { id: "all", label: "All" },
  { id: "sent", label: "Sent" },
  { id: "queued", label: "Queued" },
  { id: "failed", label: "Failed" },
  { id: "uncertain", label: "Uncertain" },
  { id: "cancelled", label: "Cancelled" },
  { id: "expired", label: "Expired" },
];

const PAGE_SIZE = 20;
const BUTTON_MAX_CHARS = 640;

function formatRelativeDate(iso?: string | null): string {
  if (!iso) return "";
  const dt = new Date(iso);
  const diffDays = Math.floor((Date.now() - dt.getTime()) / (1000 * 60 * 60 * 24));
  if (diffDays <= 0) return "TODAY";
  if (diffDays === 1) return "YESTERDAY";
  if (diffDays < 7) return `${diffDays} DAYS AGO`;
  return dt.toLocaleDateString();
}

function statusBadgeClass(status: string): string {
  switch (status) {
    case "sent":
      return "border-emerald-200 bg-emerald-50 text-emerald-700";
    case "queued":
    case "processing":
      return "border-indigo-200 bg-indigo-50 text-indigo-700";
    case "uncertain":
    case "cancelled":
      return "border-amber-200 bg-amber-50 text-amber-700";
    case "expired":
      return "border-slate-200 bg-slate-100 text-slate-700";
    case "failed":
      return "border-red-200 bg-red-50 text-red-700";
    default:
      return "border-slate-200 bg-slate-50 text-slate-600";
  }
}

export default function CommentsPage() {
  const { showToast } = useToast();

  const [activeTab, setActiveTab] = useState<"posts" | "activity">("posts");
  const [loading, setLoading] = useState(true);
  const [loadingMore, setLoadingMore] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const [posts, setPosts] = useState<InstagramPostItem[]>([]);
  const [rules, setRules] = useState<CommentDmRuleConfig[]>([]);
  const [nextCursor, setNextCursor] = useState<string | null>(null);

  // Activity tab state
  const [activity, setActivity] = useState<CommentDmActivityResponse | null>(null);
  const [activityLoading, setActivityLoading] = useState(false);
  const [statusFilter, setStatusFilter] = useState("all");
  const [pageOffset, setPageOffset] = useState(0);

  // Setup modal state
  const [editingPost, setEditingPost] = useState<InstagramPostItem | null>(null);
  const [ruleEnabled, setRuleEnabled] = useState(true);
  const [triggerMode, setTriggerMode] = useState<CommentTriggerMode>("keywords");
  const [matchType, setMatchType] = useState<CommentMatchType>("contains");
  const [keywords, setKeywords] = useState<string[]>(["NOTES"]);
  const [keywordDraft, setKeywordDraft] = useState("");
  const [includeReplies, setIncludeReplies] = useState(false);
  const [dmMessage, setDmMessage] = useState(DEFAULT_COMMENT_DM_MSG);
  const [resources, setResources] = useState<AutoDmButton[]>([
    { title: "Download Resource", url: "https://" },
  ]);
  const [publicReplyEnabled, setPublicReplyEnabled] = useState(true);
  const [publicReplyMessages, setPublicReplyMessages] = useState<string[]>([
    "Check your DM! 📩",
    "Sent you the details in DM! ✨",
  ]);
  const [savingRule, setSavingRule] = useState(false);

  const loadPostsAndActivity = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [postsRes, actRes] = await Promise.all([
        listCommentDmPosts(null, 12),
        getCommentDmActivity(PAGE_SIZE, 0, "all"),
      ]);
      setPosts(postsRes.items);
      setRules(postsRes.rules);
      setNextCursor(postsRes.next_cursor ?? null);
      setActivity(actRes);
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Failed to load Instagram posts."
      );
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadPostsAndActivity();
  }, [loadPostsAndActivity]);

  async function handleLoadMorePosts() {
    if (!nextCursor || loadingMore) return;
    setLoadingMore(true);
    try {
      const res = await listCommentDmPosts(nextCursor, 12);
      setPosts((prev) => [...prev, ...res.items]);
      setRules(res.rules);
      setNextCursor(res.next_cursor ?? null);
    } catch (err) {
      showToast(
        err instanceof Error ? err.message : "Failed to load more posts.",
        "error"
      );
    } finally {
      setLoadingMore(false);
    }
  }

  const fetchActivity = useCallback(
    async (offset: number, status: string) => {
      setActivityLoading(true);
      try {
        const res = await getCommentDmActivity(PAGE_SIZE, offset, status);
        setActivity(res);
      } catch (err) {
        showToast(
          err instanceof Error ? err.message : "Failed to load activity.",
          "error"
        );
      } finally {
        setActivityLoading(false);
      }
    },
    [showToast]
  );

  function openConfigForPost(post: InstagramPostItem) {
    const existing = post.rule || rules.find((r) => r.media_id === post.media_id);
    setEditingPost(post);
    if (existing) {
      setRuleEnabled(existing.is_enabled);
      setTriggerMode(existing.trigger_mode);
      setMatchType(existing.match_type);
      setKeywords(existing.keywords.length > 0 ? existing.keywords : []);
      setIncludeReplies(existing.include_replies);
      setDmMessage(existing.dm_message);
      setResources(existing.resources.length > 0 ? existing.resources : []);
      setPublicReplyEnabled(existing.public_reply_enabled);
      setPublicReplyMessages(
        existing.public_reply_messages.length > 0
          ? existing.public_reply_messages
          : ["Check your DM! 📩"]
      );
    } else {
      setRuleEnabled(true);
      setTriggerMode("keywords");
      setMatchType("contains");
      setKeywords(["NOTES"]);
      setIncludeReplies(false);
      setDmMessage(DEFAULT_COMMENT_DM_MSG);
      setResources([{ title: "Download Notes PDF", url: "https://" }]);
      setPublicReplyEnabled(true);
      setPublicReplyMessages([
        "Check your DM! 📩",
        "Sent you the details in DM! ✨",
      ]);
    }
    setKeywordDraft("");
  }

  function openConfigFromRule(rule: CommentDmRuleConfig) {
    const matchedPost = posts.find((p) => p.media_id === rule.media_id);
    openConfigForPost(
      matchedPost ?? {
        media_id: rule.media_id,
        caption: rule.media_caption_preview || "",
        media_type: "IMAGE",
        thumbnail_url: rule.media_thumbnail_url,
        permalink: rule.media_permalink,
        published_at: rule.media_published_at,
        rule,
      }
    );
  }

  function addKeyword() {
    const clean = keywordDraft.trim();
    if (!clean) return;
    if (keywords.some((k) => k.toLowerCase() === clean.toLowerCase())) {
      setKeywordDraft("");
      return;
    }
    setKeywords((prev) => [...prev, clean]);
    setKeywordDraft("");
  }

  const maxChars = resources.length > 0 ? BUTTON_MAX_CHARS : 1000;

  const modalValidationError = useMemo(() => {
    if (triggerMode === "keywords" && keywords.length === 0) {
      return "Add at least one keyword (or switch to Any Comment).";
    }
    if (!dmMessage.trim()) return "DM message cannot be empty.";
    if (dmMessage.length > maxChars) {
      return `DM message must be ${maxChars} characters or fewer${
        resources.length > 0 ? " when resource buttons are attached" : ""
      }.`;
    }
    for (const [idx, res] of resources.entries()) {
      if (!res.title.trim()) return `Button #${idx + 1} label cannot be empty.`;
      if (res.title.trim().length > 20)
        return `Button #${idx + 1} label must be 20 chars or fewer.`;
      if (!/^https?:\/\/.+/i.test(res.url.trim()))
        return `Button #${idx + 1} URL must start with https:// or http://.`;
    }
    if (
      publicReplyEnabled &&
      publicReplyMessages.filter((m) => m.trim()).length === 0
    ) {
      return "Add at least one public comment reply message (or turn off Public Reply).";
    }
    return null;
  }, [
    triggerMode,
    keywords,
    dmMessage,
    maxChars,
    resources,
    publicReplyEnabled,
    publicReplyMessages,
  ]);

  async function handleSaveRule(e: React.FormEvent) {
    e.preventDefault();
    if (!editingPost) return;
    if (modalValidationError) {
      showToast(modalValidationError, "error");
      return;
    }
    setSavingRule(true);
    try {
      const saved = await upsertCommentDmRule(editingPost.media_id, {
        is_enabled: ruleEnabled,
        trigger_mode: triggerMode,
        match_type: matchType,
        keywords,
        include_replies: includeReplies,
        dm_message: dmMessage.trim(),
        resources: resources.map((r) => ({
          title: r.title.trim(),
          url: r.url.trim(),
        })),
        public_reply_enabled: publicReplyEnabled,
        public_reply_messages: publicReplyMessages
          .map((m) => m.trim())
          .filter(Boolean),
        media_caption_preview: editingPost.caption.slice(0, 280),
        media_thumbnail_url: editingPost.thumbnail_url,
        media_permalink: editingPost.permalink,
        media_published_at: editingPost.published_at,
      });

      setPosts((prev) =>
        prev.map((p) =>
          p.media_id === editingPost.media_id ? { ...p, rule: saved } : p
        )
      );
      setRules((prev) => {
        const exists = prev.some((r) => r.media_id === saved.media_id);
        return exists
          ? prev.map((r) => (r.media_id === saved.media_id ? saved : r))
          : [saved, ...prev];
      });
      setEditingPost(null);
      showToast(
        saved.is_enabled
          ? "Post Comment-to-DM automation activated!"
          : "Post automation saved (paused).",
        "success"
      );
    } catch (err) {
      showToast(
        err instanceof Error ? err.message : "Failed to save rule.",
        "error"
      );
    } finally {
      setSavingRule(false);
    }
  }

  async function handleQuickToggle(rule: CommentDmRuleConfig) {
    try {
      const updated = await toggleCommentDmRule(rule.media_id, !rule.is_enabled);
      setRules((prev) =>
        prev.map((r) => (r.media_id === updated.media_id ? updated : r))
      );
      setPosts((prev) =>
        prev.map((p) =>
          p.media_id === updated.media_id ? { ...p, rule: updated } : p
        )
      );
      showToast(
        updated.is_enabled ? "Automation resumed (Live)." : "Automation paused.",
        "success"
      );
    } catch (err) {
      showToast(
        err instanceof Error ? err.message : "Failed to toggle automation.",
        "error"
      );
    }
  }

  const totalItems = activity?.total_items ?? 0;
  const currentPage = Math.floor(pageOffset / PAGE_SIZE) + 1;
  const totalPages = Math.max(1, Math.ceil(totalItems / PAGE_SIZE));

  return (
    <AppShell
      title="Comment-to-DM Automation"
      subtitle="Select individual posts and send private DM resources when followers comment"
    >
      {loading ? (
        <div className="flex min-h-[340px] items-center justify-center rounded-2xl border border-slate-200 bg-white">
          <div className="flex items-center gap-2.5 text-sm font-medium text-slate-600">
            <Loader2 className="h-5 w-5 animate-spin text-indigo-600" />
            Loading your Instagram posts...
          </div>
        </div>
      ) : (
        <div className="space-y-6">
          {error && (
            <div className="flex items-start gap-2.5 rounded-2xl border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700">
              <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" />
              <span>{error}</span>
            </div>
          )}

          {/* Top Navigation Tabs */}
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="inline-flex rounded-xl border border-slate-200 bg-white p-1 shadow-xs">
              <button
                type="button"
                onClick={() => setActiveTab("posts")}
                className={`inline-flex items-center gap-1.5 rounded-lg px-3.5 py-2 text-xs font-semibold transition ${
                  activeTab === "posts"
                    ? "bg-indigo-600 text-white shadow-xs"
                    : "text-slate-600 hover:text-slate-900"
                }`}
              >
                <Settings2 className="h-3.5 w-3.5" />
                Posts &amp; Automations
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

            <button
              type="button"
              onClick={loadPostsAndActivity}
              className="inline-flex items-center gap-1.5 rounded-xl border border-slate-200 bg-white px-3 py-2 text-xs font-semibold text-slate-700 transition hover:bg-slate-50"
            >
              <RefreshCw className="h-3.5 w-3.5" />
              Refresh Posts
            </button>
          </div>

          {activeTab === "posts" ? (
            <>
              {/* Section 1: Published Posts Horizontal Strip */}
              <section className="rounded-2xl border border-slate-200 bg-white p-5 shadow-xs">
                <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <h2 className="text-base font-semibold text-slate-900">
                      Select a Post to Automate
                    </h2>
                    <p className="text-xs text-slate-500">
                      Only posts where automation is enabled will reply to comments. Unselected posts are never touched.
                    </p>
                  </div>
                  {nextCursor && (
                    <button
                      type="button"
                      onClick={handleLoadMorePosts}
                      disabled={loadingMore}
                      className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-slate-50 px-3 py-1.5 text-xs font-semibold text-slate-700 hover:bg-slate-100 disabled:opacity-50"
                    >
                      {loadingMore && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
                      Load More Posts
                    </button>
                  )}
                </div>

                {posts.length === 0 ? (
                  <div className="rounded-xl border border-dashed border-slate-200 bg-slate-50 p-8 text-center text-xs text-slate-500">
                    No published Instagram posts found for this account.
                  </div>
                ) : (
                  <div className="flex gap-4 overflow-x-auto pb-2">
                    {posts.map((post) => {
                      const rule =
                        post.rule || rules.find((r) => r.media_id === post.media_id);
                      return (
                        <div
                          key={post.media_id}
                          className="flex w-56 shrink-0 flex-col justify-between overflow-hidden rounded-2xl border border-slate-800 bg-slate-950 text-white shadow-sm"
                        >
                          <div>
                            {/* IG Mini Header */}
                            <div className="flex items-center justify-between px-3 py-2.5">
                              <div className="flex items-center gap-2">
                                <span className="flex h-5 w-5 items-center justify-center rounded-full bg-indigo-500 text-[9px] font-bold">
                                  IA
                                </span>
                                <span className="text-[11px] font-semibold">
                                  iotaacademy.in
                                </span>
                              </div>
                              {rule && (
                                <span
                                  className={`rounded-full px-2 py-0.5 text-[9px] font-bold ${
                                    rule.is_enabled
                                      ? "bg-emerald-500/20 text-emerald-300"
                                      : "bg-slate-700 text-slate-300"
                                  }`}
                                >
                                  {rule.is_enabled ? "Live" : "Paused"}
                                </span>
                              )}
                            </div>

                            {/* Post Thumbnail */}
                            <div className="relative mx-2.5 h-48 overflow-hidden rounded-lg bg-slate-900">
                              {post.thumbnail_url ? (
                                // eslint-disable-next-line @next/next/no-img-element
                                <img
                                  src={post.thumbnail_url}
                                  alt="Post thumbnail"
                                  className="h-full w-full object-cover"
                                />
                              ) : (
                                <div className="flex h-full w-full items-center justify-center text-slate-600">
                                  <ImageIcon className="h-8 w-8" />
                                </div>
                              )}
                            </div>

                            {/* IG Actions + Caption */}
                            <div className="px-3 pt-2.5">
                              <div className="mb-1.5 flex items-center justify-between text-slate-300">
                                <div className="flex items-center gap-2.5 text-[11px]">
                                  <span className="inline-flex items-center gap-1">
                                    <Heart className="h-3.5 w-3.5" />
                                    {post.likes_count ?? 0}
                                  </span>
                                  <span className="inline-flex items-center gap-1">
                                    <MessageCircle className="h-3.5 w-3.5" />
                                    {post.comments_count ?? 0}
                                  </span>
                                </div>
                                <Bookmark className="h-3.5 w-3.5" />
                              </div>
                              <p className="line-clamp-2 text-[11px] leading-snug text-slate-200">
                                {post.caption || "No caption"}
                              </p>
                              <p className="mt-1 text-[10px] font-medium text-slate-400">
                                {formatRelativeDate(post.published_at)}
                              </p>
                            </div>
                          </div>

                          <div className="p-2.5">
                            <button
                              type="button"
                              onClick={() => openConfigForPost(post)}
                              className={`w-full rounded-xl py-2 text-xs font-semibold transition ${
                                rule
                                  ? "bg-indigo-600 text-white hover:bg-indigo-500"
                                  : "bg-white text-slate-900 hover:bg-slate-100"
                              }`}
                            >
                              {rule ? "Edit Automation" : "Set up Automation"}
                            </button>
                          </div>
                        </div>
                      );
                    })}
                  </div>
                )}
              </section>

              {/* Section 2: Active / Configured Automations Table */}
              <section className="rounded-2xl border border-slate-200 bg-white p-5 shadow-xs">
                <div className="mb-4 flex items-center justify-between">
                  <div>
                    <h2 className="text-base font-semibold text-slate-900">
                      Configured Post Automations ({rules.length})
                    </h2>
                    <p className="text-xs text-slate-500">
                      Running 24/7 for enabled posts only
                    </p>
                  </div>
                </div>

                {rules.length === 0 ? (
                  <div className="rounded-xl border border-dashed border-slate-200 bg-slate-50 p-8 text-center text-xs text-slate-500">
                    No post automations configured yet. Click{" "}
                    <strong>Set up Automation</strong> on any post above to get started.
                  </div>
                ) : (
                  <div className="overflow-x-auto">
                    <table className="w-full text-left text-xs">
                      <thead>
                        <tr className="border-b border-slate-100 text-[11px] uppercase text-slate-500">
                          <th className="py-2.5 pr-3 font-semibold">Post &amp; Trigger</th>
                          <th className="py-2.5 pr-3 font-semibold">DMs Sent</th>
                          <th className="py-2.5 pr-3 font-semibold">Status</th>
                          <th className="py-2.5 text-right font-semibold">Actions</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-slate-100">
                        {rules.map((rule) => (
                          <tr key={rule.media_id} className="hover:bg-slate-50/70">
                            <td className="py-3 pr-3">
                              <div className="flex items-center gap-3">
                                {rule.media_thumbnail_url ? (
                                  // eslint-disable-next-line @next/next/no-img-element
                                  <img
                                    src={rule.media_thumbnail_url}
                                    alt="Rule post"
                                    className="h-11 w-11 shrink-0 rounded-lg border border-slate-200 object-cover"
                                  />
                                ) : (
                                  <div className="flex h-11 w-11 shrink-0 items-center justify-center rounded-lg bg-slate-100 text-slate-400">
                                    <ImageIcon className="h-5 w-5" />
                                  </div>
                                )}
                                <div className="min-w-0">
                                  <p className="max-w-md truncate font-semibold text-slate-900">
                                    {rule.media_caption_preview || `Post ${rule.media_id}`}
                                  </p>
                                  <p className="mt-0.5 text-[11px] text-slate-500">
                                    {rule.trigger_mode === "any_comment"
                                      ? "Trigger: Any Comment"
                                      : `Keywords (${rule.match_type}): ${rule.keywords.join(", ")}`}
                                    {rule.resources.length > 0 &&
                                      ` · ${rule.resources.length} resource link(s)`}
                                  </p>
                                </div>
                              </div>
                            </td>
                            <td className="py-3 pr-3 font-bold text-slate-900">
                              {rule.dms_sent_count}
                            </td>
                            <td className="py-3 pr-3">
                              <span
                                className={`inline-flex items-center gap-1 rounded-full border px-2.5 py-0.5 text-[11px] font-semibold ${
                                  rule.is_enabled
                                    ? "border-emerald-200 bg-emerald-50 text-emerald-700"
                                    : "border-slate-200 bg-slate-100 text-slate-600"
                                }`}
                              >
                                {rule.is_enabled ? "Live" : "Paused"}
                              </span>
                            </td>
                            <td className="py-3 text-right">
                              <div className="inline-flex items-center gap-2">
                                <button
                                  type="button"
                                  onClick={() => handleQuickToggle(rule)}
                                  className="inline-flex items-center gap-1 rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-xs font-semibold text-slate-700 hover:bg-slate-50"
                                >
                                  {rule.is_enabled ? (
                                    <>
                                      <Pause className="h-3.5 w-3.5" />
                                      Pause
                                    </>
                                  ) : (
                                    <>
                                      <Play className="h-3.5 w-3.5" />
                                      Resume
                                    </>
                                  )}
                                </button>
                                <button
                                  type="button"
                                  onClick={() => openConfigFromRule(rule)}
                                  className="rounded-lg bg-indigo-50 px-3 py-1.5 text-xs font-semibold text-indigo-700 hover:bg-indigo-100"
                                >
                                  Edit
                                </button>
                              </div>
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </section>
            </>
          ) : (
            /* Tab 2: Activity Logs + 4 Overview Cards */
            <div className="space-y-5">
              {activity && (
                <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
                  <div className="rounded-2xl border border-slate-200 bg-white p-4">
                    <p className="text-[11px] font-medium text-slate-500">
                      Active Posts
                    </p>
                    <p className="mt-1 text-xl font-bold text-slate-900">
                      {activity.summary.active_rules}
                    </p>
                  </div>
                  <div className="rounded-2xl border border-slate-200 bg-white p-4">
                    <p className="text-[11px] font-medium text-slate-500">
                      Eligible Comments
                    </p>
                    <p className="mt-1 text-xl font-bold text-indigo-700">
                      {activity.summary.total_deliveries}
                    </p>
                  </div>
                  <div className="rounded-2xl border border-slate-200 bg-white p-4">
                    <p className="text-[11px] font-medium text-slate-500">DMs Sent</p>
                    <p className="mt-1 text-xl font-bold text-emerald-700">
                      {activity.summary.dms_sent}
                    </p>
                  </div>
                  <div className="rounded-2xl border border-slate-200 bg-white p-4">
                    <p className="text-[11px] font-medium text-slate-500">
                      Failed / Uncertain
                    </p>
                    <p className="mt-1 text-xl font-bold text-red-600">
                      {activity.summary.failed_or_uncertain}
                    </p>
                  </div>
                </div>
              )}

              <section className="rounded-2xl border border-slate-200 bg-white p-5 shadow-xs">
                <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <h2 className="text-sm font-semibold text-slate-900">
                      Comment-to-DM Delivery Logs (30-Day Retention)
                    </h2>
                    <p className="text-xs text-slate-500">
                      Every private reply queued and sent by the background worker
                    </p>
                  </div>
                  <button
                    type="button"
                    onClick={() => fetchActivity(pageOffset, statusFilter)}
                    disabled={activityLoading}
                    className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-slate-50 px-3 py-1.5 text-xs font-semibold text-slate-700 hover:bg-slate-100"
                  >
                    <RefreshCw
                      className={`h-3.5 w-3.5 ${activityLoading ? "animate-spin" : ""}`}
                    />
                    Refresh
                  </button>
                </div>

                <div className="mb-4 flex flex-wrap gap-1.5">
                  {STATUS_FILTERS.map((f) => (
                    <button
                      key={f.id}
                      type="button"
                      onClick={() => {
                        setStatusFilter(f.id);
                        setPageOffset(0);
                        fetchActivity(0, f.id);
                      }}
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
                    No comment deliveries recorded for this filter yet.
                  </div>
                ) : (
                  <>
                    <div className="max-h-[420px] overflow-auto rounded-xl border border-slate-100">
                      <table className="w-full text-left text-xs">
                        <thead className="sticky top-0 bg-slate-50">
                          <tr className="border-b border-slate-200 text-[11px] uppercase text-slate-500">
                            <th className="px-3 py-2.5 font-semibold">Commenter</th>
                            <th className="px-3 py-2.5 font-semibold">Comment</th>
                            <th className="px-3 py-2.5 font-semibold">Trigger</th>
                            <th className="px-3 py-2.5 font-semibold">Status</th>
                            <th className="px-3 py-2.5 font-semibold">Details</th>
                            <th className="px-3 py-2.5 font-semibold">Time</th>
                          </tr>
                        </thead>
                        <tbody className="divide-y divide-slate-100 bg-white">
                          {activity.items.map((item) => (
                            <tr key={item.id} className="hover:bg-slate-50/70">
                              <td className="px-3 py-2.5 font-semibold text-slate-900">
                                {item.commenter_username
                                  ? `@${item.commenter_username}`
                                  : item.commenter_igsid}
                              </td>
                              <td className="max-w-[200px] truncate px-3 py-2.5 text-slate-700">
                                {item.comment_text || "—"}
                              </td>
                              <td className="px-3 py-2.5 text-slate-600">
                                {item.matched_keyword || "—"}
                              </td>
                              <td className="px-3 py-2.5">
                                <span
                                  className={`inline-block rounded-full border px-2 py-0.5 text-[10px] font-semibold ${statusBadgeClass(
                                    item.status
                                  )}`}
                                >
                                  {item.status}
                                </span>
                              </td>
                              <td className="max-w-xs truncate px-3 py-2.5 text-slate-600">
                                {item.error_message ||
                                  (item.resources_sent.length > 0
                                    ? `${item.resources_sent.length} link(s) sent`
                                    : item.meta_message_id || "—")}
                              </td>
                              <td className="whitespace-nowrap px-3 py-2.5 text-slate-500">
                                {new Date(item.received_at).toLocaleString()}
                              </td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>

                    <div className="mt-3 flex items-center justify-between text-xs text-slate-600">
                      <span>
                        Page {currentPage} of {totalPages} ({totalItems} total)
                      </span>
                      <div className="flex items-center gap-2">
                        <button
                          type="button"
                          disabled={pageOffset === 0 || activityLoading}
                          onClick={() => {
                            const next = Math.max(0, pageOffset - PAGE_SIZE);
                            setPageOffset(next);
                            fetchActivity(next, statusFilter);
                          }}
                          className="inline-flex items-center gap-1 rounded-lg border border-slate-200 bg-white px-2.5 py-1 font-semibold hover:bg-slate-50 disabled:opacity-50"
                        >
                          <ChevronLeft className="h-3.5 w-3.5" />
                          Prev
                        </button>
                        <button
                          type="button"
                          disabled={pageOffset + PAGE_SIZE >= totalItems || activityLoading}
                          onClick={() => {
                            const next = pageOffset + PAGE_SIZE;
                            setPageOffset(next);
                            fetchActivity(next, statusFilter);
                          }}
                          className="inline-flex items-center gap-1 rounded-lg border border-slate-200 bg-white px-2.5 py-1 font-semibold hover:bg-slate-50 disabled:opacity-50"
                        >
                          Next
                          <ChevronRight className="h-3.5 w-3.5" />
                        </button>
                      </div>
                    </div>
                  </>
                )}
              </section>
            </div>
          )}
        </div>
      )}

      {/* Setup / Edit Post Automation Modal */}
      {editingPost && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/50 p-4 backdrop-blur-xs">
          <div className="max-h-[92vh] w-full max-w-3xl overflow-y-auto rounded-2xl border border-slate-200 bg-white shadow-xl">
            <div className="sticky top-0 z-10 flex items-center justify-between border-b border-slate-100 bg-white px-6 py-4">
              <div className="flex items-center gap-3 min-w-0">
                {editingPost.thumbnail_url && (
                  // eslint-disable-next-line @next/next/no-img-element
                  <img
                    src={editingPost.thumbnail_url}
                    alt="Selected post"
                    className="h-10 w-10 shrink-0 rounded-lg border border-slate-200 object-cover"
                  />
                )}
                <div className="min-w-0">
                  <h3 className="text-sm font-semibold text-slate-900">
                    Configure Post Comment-to-DM
                  </h3>
                  <p className="truncate text-xs text-slate-500">
                    {editingPost.caption || `Media ${editingPost.media_id}`}
                  </p>
                </div>
              </div>
              <button
                type="button"
                onClick={() => setEditingPost(null)}
                className="rounded-lg p-1.5 text-slate-400 hover:bg-slate-100 hover:text-slate-700"
              >
                <X className="h-5 w-5" />
              </button>
            </div>

            <form onSubmit={handleSaveRule} className="space-y-5 p-6">
              {/* Enable Toggle */}
              <div className="flex items-center justify-between rounded-xl border border-slate-200 bg-slate-50 px-4 py-3">
                <div>
                  <p className="text-xs font-semibold text-slate-900">
                    Enable Automation for This Post
                  </p>
                  <p className="text-[11px] text-slate-500">
                    Turning OFF immediately stops new comments on this post from sending DMs.
                  </p>
                </div>
                <button
                  type="button"
                  role="switch"
                  aria-checked={ruleEnabled}
                  onClick={() => setRuleEnabled((v) => !v)}
                  className={`relative inline-flex h-6 w-11 shrink-0 cursor-pointer items-center rounded-full border-2 border-transparent transition-colors ${
                    ruleEnabled ? "bg-indigo-600" : "bg-slate-300"
                  }`}
                >
                  <span
                    className={`inline-block h-4 w-4 transform rounded-full bg-white transition-transform ${
                      ruleEnabled ? "translate-x-5" : "translate-x-0.5"
                    }`}
                  />
                </button>
              </div>

              {/* Trigger Mode & Keywords */}
              <div className="space-y-3 rounded-xl border border-slate-200 p-4">
                <p className="text-xs font-semibold text-slate-900">
                  1. Comment Trigger
                </p>
                <div className="grid gap-2 sm:grid-cols-2">
                  <button
                    type="button"
                    onClick={() => setTriggerMode("keywords")}
                    className={`rounded-xl border p-3 text-left transition ${
                      triggerMode === "keywords"
                        ? "border-indigo-500 bg-indigo-50/50"
                        : "border-slate-200 hover:bg-slate-50"
                    }`}
                  >
                    <p className="text-xs font-semibold text-slate-900">
                      Specific Keywords (Recommended)
                    </p>
                    <p className="mt-0.5 text-[11px] text-slate-500">
                      Only send DM when comment matches keywords like NOTES, SQL, PDF.
                    </p>
                  </button>
                  <button
                    type="button"
                    onClick={() => setTriggerMode("any_comment")}
                    className={`rounded-xl border p-3 text-left transition ${
                      triggerMode === "any_comment"
                        ? "border-indigo-500 bg-indigo-50/50"
                        : "border-slate-200 hover:bg-slate-50"
                    }`}
                  >
                    <p className="text-xs font-semibold text-slate-900">
                      Any Comment
                    </p>
                    <p className="mt-0.5 text-[11px] text-slate-500">
                      Send DM to every top-level commenter on this post.
                    </p>
                  </button>
                </div>

                {triggerMode === "keywords" && (
                  <div className="space-y-2.5 pt-2">
                    <div className="flex flex-wrap items-center gap-2">
                      <input
                        type="text"
                        value={keywordDraft}
                        onChange={(e) => setKeywordDraft(e.target.value)}
                        onKeyDown={(e) => {
                          if (e.key === "Enter") {
                            e.preventDefault();
                            addKeyword();
                          }
                        }}
                        placeholder="Type keyword (e.g. NOTES) and press Enter"
                        className="min-w-[200px] flex-1 rounded-lg border border-slate-300 px-3 py-1.5 text-xs text-slate-900 focus:border-indigo-500 focus:outline-none"
                      />
                      <button
                        type="button"
                        onClick={addKeyword}
                        className="inline-flex items-center gap-1 rounded-lg bg-slate-900 px-3 py-1.5 text-xs font-semibold text-white hover:bg-slate-800"
                      >
                        <Plus className="h-3.5 w-3.5" />
                        Add
                      </button>
                      <select
                        value={matchType}
                        onChange={(e) =>
                          setMatchType(e.target.value as CommentMatchType)
                        }
                        className="rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs font-medium text-slate-800"
                      >
                        <option value="contains">Contains (Word Match)</option>
                        <option value="exact">Exact Match</option>
                      </select>
                    </div>

                    <div className="flex flex-wrap gap-1.5">
                      {keywords.map((kw) => (
                        <span
                          key={kw}
                          className="inline-flex items-center gap-1 rounded-full border border-indigo-200 bg-indigo-50 px-2.5 py-0.5 text-xs font-semibold text-indigo-700"
                        >
                          {kw}
                          <button
                            type="button"
                            onClick={() =>
                              setKeywords((prev) => prev.filter((k) => k !== kw))
                            }
                            className="hover:text-indigo-950"
                          >
                            <X className="h-3 w-3" />
                          </button>
                        </span>
                      ))}
                    </div>
                  </div>
                )}

                <label className="flex items-center gap-2 pt-1 text-xs text-slate-600">
                  <input
                    type="checkbox"
                    checked={includeReplies}
                    onChange={(e) => setIncludeReplies(e.target.checked)}
                    className="rounded border-slate-300 text-indigo-600"
                  />
                  Also trigger on nested replies to existing comments (off by default)
                </label>
              </div>

              {/* DM Message + Resource Links */}
              <div className="grid gap-4 lg:grid-cols-5">
                <div className="space-y-3 lg:col-span-3">
                  <div className="flex items-center justify-between">
                    <p className="text-xs font-semibold text-slate-900">
                      2. Private Reply DM &amp; Resource Links
                    </p>
                    <div className="flex items-center gap-2">
                      <button
                        type="button"
                        onClick={() => setDmMessage((p) => `${p} <Username>`)}
                        className="inline-flex items-center gap-1 rounded-md border border-indigo-200 bg-indigo-50 px-2 py-0.5 text-[11px] font-semibold text-indigo-700"
                      >
                        <UserCheck className="h-3 w-3" />
                        + &lt;Username&gt;
                      </button>
                      <span
                        className={`text-xs font-medium ${
                          dmMessage.length > maxChars
                            ? "text-red-600"
                            : "text-slate-500"
                        }`}
                      >
                        {dmMessage.length}/{maxChars}
                      </span>
                    </div>
                  </div>

                  <textarea
                    rows={5}
                    value={dmMessage}
                    onChange={(e) => setDmMessage(e.target.value)}
                    className="w-full rounded-xl border border-slate-300 px-3 py-2 text-xs text-slate-900 focus:border-indigo-500 focus:outline-none"
                  />

                  <div className="rounded-xl border border-slate-200 bg-slate-50 p-3 space-y-2">
                    <div className="flex items-center justify-between">
                      <p className="text-xs font-semibold text-slate-800">
                        Resource Buttons ({resources.length}/3)
                      </p>
                      <button
                        type="button"
                        disabled={resources.length >= 3}
                        onClick={() =>
                          setResources((prev) => [
                            ...prev,
                            { title: "", url: "https://" },
                          ])
                        }
                        className="inline-flex items-center gap-1 rounded-lg border border-indigo-200 bg-white px-2 py-1 text-[11px] font-semibold text-indigo-700 disabled:opacity-50"
                      >
                        <Plus className="h-3 w-3" />
                        Add Link
                      </button>
                    </div>
                    {resources.map((res, idx) => (
                      <div key={idx} className="flex flex-col gap-1.5 sm:flex-row">
                        <input
                          type="text"
                          maxLength={20}
                          value={res.title}
                          onChange={(e) =>
                            setResources((prev) =>
                              prev.map((r, i) =>
                                i === idx ? { ...r, title: e.target.value } : r
                              )
                            )
                          }
                          placeholder="Button title (e.g. Download PDF)"
                          className="rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs text-slate-900 sm:w-40"
                        />
                        <input
                          type="url"
                          value={res.url}
                          onChange={(e) =>
                            setResources((prev) =>
                              prev.map((r, i) =>
                                i === idx ? { ...r, url: e.target.value } : r
                              )
                            )
                          }
                          placeholder="https://drive.google.com/..."
                          className="flex-1 rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs text-slate-800"
                        />
                        <button
                          type="button"
                          onClick={() =>
                            setResources((prev) => prev.filter((_, i) => i !== idx))
                          }
                          className="rounded-lg p-1.5 text-slate-400 hover:bg-red-50 hover:text-red-600"
                        >
                          <Trash2 className="h-4 w-4" />
                        </button>
                      </div>
                    ))}
                    <p className="flex items-start gap-1.5 text-[11px] text-slate-500">
                      <Info className="mt-0.5 h-3.5 w-3.5 shrink-0 text-indigo-500" />
                      For Google Drive PDFs, set sharing to &ldquo;Anyone with the link → Viewer&rdquo;.
                    </p>
                  </div>
                </div>

                {/* Live DM Preview */}
                <div className="rounded-xl border border-slate-200 bg-slate-50 p-3 lg:col-span-2">
                  <p className="mb-2 text-[11px] font-semibold uppercase text-slate-500">
                    DM Preview (@rahul)
                  </p>
                  <div className="overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-xs">
                    <div className="px-3 py-2.5 text-xs leading-relaxed whitespace-pre-wrap text-slate-800">
                      {dmMessage.replace(
                        /<\s*(?:username|name)\s*>|\{\{\s*(?:username|name)\s*\}\}/gi,
                        "rahul"
                      )}
                    </div>
                    {resources.length > 0 && (
                      <div className="divide-y divide-slate-200 border-t border-slate-200 bg-slate-50">
                        {resources.map((r, i) => (
                          <div
                            key={i}
                            className="flex items-center justify-center gap-1.5 px-3 py-2 text-xs font-semibold text-indigo-700"
                          >
                            <span>{r.title.trim() || `Resource ${i + 1}`}</span>
                            <ExternalLink className="h-3 w-3" />
                          </div>
                        ))}
                      </div>
                    )}
                  </div>
                </div>
              </div>

              {/* Section 3: Public Comment Reply (Optional) */}
              <div className="space-y-3 rounded-xl border border-slate-200 p-4">
                <div className="flex items-center justify-between gap-3">
                  <div>
                    <p className="text-xs font-semibold text-slate-900">
                      3. Public Comment Reply (Optional)
                    </p>
                    <p className="text-[11px] text-slate-500">
                      Reply under their public comment (e.g. &ldquo;Check your DM! 📩&rdquo;) right after the private DM is sent. Add multiple variations to rotate naturally.
                    </p>
                  </div>
                  <button
                    type="button"
                    role="switch"
                    aria-checked={publicReplyEnabled}
                    onClick={() => setPublicReplyEnabled((v) => !v)}
                    className={`relative inline-flex h-6 w-11 shrink-0 cursor-pointer items-center rounded-full border-2 border-transparent transition-colors ${
                      publicReplyEnabled ? "bg-indigo-600" : "bg-slate-300"
                    }`}
                  >
                    <span
                      className={`inline-block h-4 w-4 transform rounded-full bg-white transition-transform ${
                        publicReplyEnabled ? "translate-x-5" : "translate-x-0.5"
                      }`}
                    />
                  </button>
                </div>

                {publicReplyEnabled && (
                  <div className="space-y-2 border-t border-slate-100 pt-3">
                    <div className="flex items-center justify-between">
                      <span className="text-[11px] font-semibold text-slate-700">
                        Reply Variations ({publicReplyMessages.length}/5) — supports &lt;Username&gt;
                      </span>
                      <button
                        type="button"
                        disabled={publicReplyMessages.length >= 5}
                        onClick={() =>
                          setPublicReplyMessages((prev) => [...prev, ""])
                        }
                        className="inline-flex items-center gap-1 rounded-lg border border-indigo-200 bg-indigo-50 px-2 py-1 text-[11px] font-semibold text-indigo-700 disabled:opacity-50"
                      >
                        <Plus className="h-3 w-3" />
                        Add Variation
                      </button>
                    </div>
                    {publicReplyMessages.map((msg, idx) => (
                      <div key={idx} className="flex items-center gap-2">
                        <input
                          type="text"
                          maxLength={300}
                          value={msg}
                          onChange={(e) =>
                            setPublicReplyMessages((prev) =>
                              prev.map((m, i) => (i === idx ? e.target.value : m))
                            )
                          }
                          placeholder="e.g. Check your DM! 📩"
                          className="flex-1 rounded-lg border border-slate-300 px-3 py-1.5 text-xs text-slate-900 focus:border-indigo-500 focus:outline-none"
                        />
                        {publicReplyMessages.length > 1 && (
                          <button
                            type="button"
                            onClick={() =>
                              setPublicReplyMessages((prev) =>
                                prev.filter((_, i) => i !== idx)
                              )
                            }
                            className="rounded-lg p-1.5 text-slate-400 hover:bg-red-50 hover:text-red-600"
                          >
                            <Trash2 className="h-4 w-4" />
                          </button>
                        )}
                      </div>
                    ))}
                  </div>
                )}
              </div>

              <div className="flex items-center justify-end gap-2 border-t border-slate-100 pt-4">
                <button
                  type="button"
                  onClick={() => setEditingPost(null)}
                  className="rounded-xl border border-slate-200 px-4 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={savingRule || Boolean(modalValidationError)}
                  className="inline-flex items-center gap-1.5 rounded-xl bg-indigo-600 px-5 py-2 text-xs font-semibold text-white hover:bg-indigo-700 disabled:opacity-50"
                >
                  {savingRule ? (
                    <Loader2 className="h-4 w-4 animate-spin" />
                  ) : (
                    <Save className="h-4 w-4" />
                  )}
                  {savingRule ? "Saving..." : "Save & Activate"}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </AppShell>
  );
}
