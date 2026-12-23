import { apiRequest, resolveApiUrl } from "./client";
import type {
  AutoDmActivityResponse,
  AutoDmSettings,
  AutonomousPostPlan,
  CarouselDraftResponse,
  CommentDmActivityResponse,
  CommentDmRuleConfig,
  CreativeConceptProposal,
  DashboardStatus,
  GenerationResults,
  IdeaReviewResponse,
  InsightsResponse,
  AudienceInsightsResponse,
  AudienceTimeframe,
  AudienceType,
  TrendGranularity,
  InstagramPostsPageResponse,
  LearningDigestResponse,
  NewsDigestSummary,
  PollBatchSummary,
  PollOptionMode,
  PreferredMedium,
  ProjectSummary,
  ReferenceMode,
  ScheduledItem,
  UpdateAutoDmSettingsPayload,
  UpsertCommentDmRulePayload,
} from "@/types/dashboard";

export function getDashboardStatus() {
  return apiRequest<DashboardStatus>("/api/dashboard/status");
}

// News Stories (reuses existing automation endpoints)
export function listNewsDigests(limit = 10) {
  return apiRequest<{ items: NewsDigestSummary[]; total: number }>(
    `/api/automation/digests?limit=${limit}`
  );
}

export function triggerNewsDigest(focusHint?: string) {
  const params = new URLSearchParams({ send_to_telegram: "false" });
  if (focusHint && focusHint.trim()) {
    params.set("focus_hint", focusHint.trim());
  }
  return apiRequest<{
    digest_id: string;
    digest_date: string;
    items_count: number;
    items: NewsDigestSummary["items"];
  }>(`/api/automation/news-digest?${params.toString()}`, {
    method: "POST",
  });
}

export function generateStoryFromNews(digestId: string, rank: number) {
  return apiRequest<{ generation_id: string; status: string }>(
    `/api/automation/digests/${encodeURIComponent(digestId)}/items/${rank}/generate?content_type=story&image_count=1`,
    { method: "POST" }
  );
}

// Learning Stories
export function getLatestLearningDigest() {
  return apiRequest<{ digest: LearningDigestResponse | null }>(
    "/api/dashboard/learning/digests/latest"
  );
}

export function createLearningDigest(topicHint?: string) {
  return apiRequest<LearningDigestResponse>("/api/dashboard/learning/digest", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ topic_hint: topicHint?.trim() || null }),
  });
}

export function generateLearningFromDigest(digestId: string, rank: number) {
  return apiRequest<{ generation_id: string; layout_concept: string }>(
    `/api/dashboard/learning/digests/${encodeURIComponent(digestId)}/items/${rank}/generate`,
    { method: "POST" }
  );
}

export function generateLearningCustom(topicHint: string) {
  return apiRequest<{ generation_id: string; layout_concept: string }>(
    "/api/dashboard/learning/custom",
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ topic_hint: topicHint.trim() }),
    }
  );
}

export function editLearningStory(generationId: string, instruction: string) {
  return apiRequest<{ generation_id: string; layout_concept: string }>(
    `/api/dashboard/learning/${encodeURIComponent(generationId)}/edit`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ instruction: instruction.trim() }),
    }
  );
}

export function regenerateLearningStory(generationId: string) {
  return apiRequest<{ generation_id: string }>(
    `/api/dashboard/learning/${encodeURIComponent(generationId)}/regenerate`,
    { method: "POST" }
  );
}

// Carousels
export function createCarouselDraft(topicHint?: string) {
  return apiRequest<CarouselDraftResponse>("/api/dashboard/carousels/draft", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ topic_hint: topicHint?.trim() || null }),
  });
}

export function getCarouselDraft(generationId: string) {
  return apiRequest<CarouselDraftResponse & { status: string; approval_status?: string; ig_caption?: string }>(
    `/api/dashboard/carousels/${encodeURIComponent(generationId)}/draft`
  );
}

export function regenerateCarouselDraft(generationId: string, topicHint?: string) {
  return apiRequest<CarouselDraftResponse>(
    `/api/dashboard/carousels/${encodeURIComponent(generationId)}/regenerate-draft`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ topic_hint: topicHint?.trim() || null }),
    }
  );
}

export function editCarouselScript(
  generationId: string,
  instruction: string,
  targetSlideNumber?: number | null
) {
  return apiRequest<CarouselDraftResponse>(
    `/api/dashboard/carousels/${encodeURIComponent(generationId)}/edit-script`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        instruction: instruction.trim(),
        target_slide_number: targetSlideNumber ?? null,
      }),
    }
  );
}

export function rewriteCarouselCaption(generationId: string, instruction: string) {
  return apiRequest<{ generation_id: string; caption: string }>(
    `/api/dashboard/carousels/${encodeURIComponent(generationId)}/rewrite-caption`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ instruction: instruction.trim() }),
    }
  );
}

export function renderCarouselSlides(generationId: string) {
  return apiRequest<{ generation_id: string; rendered_count: number }>(
    `/api/dashboard/carousels/${encodeURIComponent(generationId)}/render`,
    { method: "POST" }
  );
}

// Idea Review
export function reviewIdea(idea: string) {
  return apiRequest<IdeaReviewResponse>("/api/dashboard/idea-review", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ idea: idea.trim() }),
  });
}

// Scheduled Queue
export function listScheduledStories() {
  return apiRequest<{ items: ScheduledItem[]; total: number }>("/api/dashboard/scheduled");
}

export function scheduleStory(generationId: string, scheduledAtIso: string) {
  return apiRequest<{ generation_id: string; scheduled_publish_at_ist: string }>(
    `/api/dashboard/generations/${encodeURIComponent(generationId)}/schedule`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ scheduled_at_iso: scheduledAtIso }),
    }
  );
}

export function cancelScheduledStory(generationId: string) {
  return apiRequest<{ generation_id: string; cancelled: boolean }>(
    `/api/dashboard/generations/${encodeURIComponent(generationId)}/schedule`,
    { method: "DELETE" }
  );
}

// Insights
export function getInsights(
  params:
    | boolean
    | {
        forceSync?: boolean;
        media_format?: string;
        source_origin?: string;
        domain?: string;
        days?: number;
        sort_by?: string;
        posts_limit?: number;
        posts_offset?: number;
        trend_granularity?: TrendGranularity;
      } = false
) {
  const opts = typeof params === "boolean" ? { forceSync: params } : params;
  const qs = new URLSearchParams();
  qs.set("force_sync", opts.forceSync ? "true" : "false");
  if (opts.media_format && opts.media_format !== "all") {
    qs.set("media_format", opts.media_format);
  }
  if (opts.source_origin && opts.source_origin !== "all") {
    qs.set("source_origin", opts.source_origin);
  }
  if (opts.domain && opts.domain !== "all") {
    qs.set("domain", opts.domain);
  }
  if (opts.days) {
    qs.set("days", String(opts.days));
  }
  if (opts.sort_by) {
    qs.set("sort_by", opts.sort_by);
  }
  if (opts.posts_limit) {
    qs.set("posts_limit", String(opts.posts_limit));
  }
  if (typeof opts.posts_offset === "number") {
    qs.set("posts_offset", String(opts.posts_offset));
  }
  if (opts.trend_granularity) {
    qs.set("trend_granularity", opts.trend_granularity);
  }
  return apiRequest<InsightsResponse>(`/api/dashboard/insights?${qs.toString()}`);
}

export function getAudienceInsights(params: {
  audience_type?: AudienceType;
  timeframe?: AudienceTimeframe;
  force_sync?: boolean;
}) {
  const qs = new URLSearchParams();
  qs.set("audience_type", params.audience_type || "follower");
  qs.set("timeframe", params.timeframe || "this_month");
  if (params.force_sync) qs.set("force_sync", "true");
  return apiRequest<AudienceInsightsResponse>(
    `/api/dashboard/insights/audience?${qs.toString()}`
  );
}

export function triggerInsightsSync() {
  return apiRequest<{ started: boolean; message: string }>(
    "/api/dashboard/insights/sync",
    { method: "POST" }
  );
}

export function updateInsightDomain(igMediaId: string, domain: string) {
  return apiRequest<{
    ig_media_id: string;
    domain: string;
    domain_override: string | null;
  }>(`/api/dashboard/insights/${encodeURIComponent(igMediaId)}/domain`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ domain }),
  });
}

// Library / Generations (reuses existing generation endpoints)
export function listGenerations(
  contentType?: "carousel" | "story",
  limit = 60,
  offset = 0
) {
  const qs = new URLSearchParams();
  if (contentType) qs.set("content_type", contentType);
  qs.set("limit", String(limit));
  qs.set("offset", String(offset));
  return apiRequest<{ items: ProjectSummary[]; total: number }>(
    `/api/generations?${qs.toString()}`
  );
}

export function getGenerationStatus(generationId: string) {
  return apiRequest<{
    generation_id: string;
    status: string;
    current_stage?: string;
    progress?: number;
    error?: string | null;
  }>(`/api/generations/${encodeURIComponent(generationId)}`);
}

export function getGenerationResults(generationId: string) {
  return apiRequest<GenerationResults>(
    `/api/generations/${encodeURIComponent(generationId)}/results`
  );
}

export function regenerateSlide(
  generationId: string,
  slideNumber: number,
  correctionInstructions?: string
) {
  return apiRequest<{ generation_id: string; slide_number: number }>(
    `/api/generations/${encodeURIComponent(generationId)}/slides/${slideNumber}/regenerate`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        correction_instructions: correctionInstructions?.trim() || undefined,
        edit_current_image: true,
      }),
    }
  );
}

export function saveGenerationCaption(generationId: string, caption: string) {
  return apiRequest<{ generation_id: string; caption: string }>(
    `/api/dashboard/generations/${encodeURIComponent(generationId)}/caption`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ caption }),
    }
  );
}

export function publishToInstagram(generationId: string) {
  return apiRequest<{ status?: string; media_id?: string; message?: string }>(
    `/api/generations/${encodeURIComponent(generationId)}/publish-instagram`,
    { method: "POST" }
  );
}

export function deleteGeneration(generationId: string) {
  return apiRequest<{ deleted: boolean }>(
    `/api/generations/${encodeURIComponent(generationId)}`,
    { method: "DELETE" }
  );
}

export function getDownloadZipUrl(generationId: string) {
  return resolveApiUrl(`/api/generations/${encodeURIComponent(generationId)}/download`);
}

// Story Polls Content Generator
export function getLatestPolls() {
  return apiRequest<{ batch: PollBatchSummary | null }>(
    "/api/dashboard/polls/latest"
  );
}

export function generatePolls(params: {
  topic_hint?: string;
  count: number;
  option_mode: PollOptionMode;
}) {
  return apiRequest<{ batch: PollBatchSummary }>("/api/dashboard/polls/generate", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      topic_hint: params.topic_hint?.trim() || null,
      count: params.count,
      option_mode: params.option_mode,
    }),
  });
}

export function togglePollPosted(
  batchId: string,
  pollIndex: number,
  isPosted: boolean
) {
  return apiRequest<{ batch: PollBatchSummary }>(
    `/api/dashboard/polls/${encodeURIComponent(batchId)}/items/${pollIndex}/posted`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ is_posted: isPosted }),
    }
  );
}

export function sendPollsToTelegram(batchId: string) {
  return apiRequest<{ batch_id: string; telegram_message_id: number }>(
    `/api/dashboard/polls/${encodeURIComponent(batchId)}/send-telegram`,
    { method: "POST" }
  );
}

// Autonomous AI Content Creator
export function proposeAutonomousIdeas(count = 3, focusHint?: string) {
  return apiRequest<{ ideas: CreativeConceptProposal[] }>(
    "/api/dashboard/creator/ideas",
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        count,
        focus_hint: focusHint?.trim() || null,
      }),
    }
  );
}

export function createAutonomousDraft(params: {
  topic?: string;
  preferred_medium?: PreferredMedium;
  reference_mode?: ReferenceMode;
  reference_roles?: ReferenceMode[];
  reference_images?: File[];
  reference_image?: File | null;
}) {
  const formData = new FormData();
  if (params.topic?.trim()) {
    formData.append("topic", params.topic.trim());
  }
  formData.append("preferred_medium", params.preferred_medium || "auto");
  formData.append("reference_mode", params.reference_mode || "auto");
  if (params.reference_roles && params.reference_roles.length > 0) {
    formData.append("reference_roles", JSON.stringify(params.reference_roles));
  }
  if (params.reference_images && params.reference_images.length > 0) {
    for (const file of params.reference_images) {
      formData.append("reference_images", file);
    }
  } else if (params.reference_image) {
    formData.append("reference_image", params.reference_image);
  }
  return apiRequest<{
    generation_id: string;
    plan: AutonomousPostPlan;
    formatted_caption: string;
    has_reference_image: boolean;
  }>("/api/dashboard/creator/draft", {
    method: "POST",
    body: formData,
  });
}

export function refineAutonomousDraft(generationId: string, instruction: string) {
  return apiRequest<{
    generation_id: string;
    plan: AutonomousPostPlan;
    formatted_caption: string;
  }>(`/api/dashboard/creator/${encodeURIComponent(generationId)}/refine`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ instruction }),
  });
}

export function renderAutonomousPost(generationId: string) {
  return apiRequest<{
    generation_id: string;
    rendered_count: number;
    image_uris: string[];
  }>(`/api/dashboard/creator/${encodeURIComponent(generationId)}/render`, {
    method: "POST",
  });
}

export function exactRecreateSingleImage(params: {
  reference_image: File;
  instruction?: string;
  caption?: string;
}) {
  const formData = new FormData();
  formData.append("reference_image", params.reference_image);
  if (params.instruction?.trim()) {
    formData.append("instruction", params.instruction.trim());
  }
  if (params.caption?.trim()) {
    formData.append("caption", params.caption.trim());
  }
  return apiRequest<{
    generation_id: string;
    image_uri: string;
    qc_status: "passed" | "needs_review" | "qc_skipped";
    qc_issues: string[];
  }>("/api/dashboard/creator/exact-recreate", {
    method: "POST",
    body: formData,
  });
}

export function editOrRegenerateSlide(
  generationId: string,
  slideNumber: number,
  instruction?: string
) {
  return apiRequest<{
    generation_id: string;
    slide_number: number;
    image_uri: string;
    qc_status: "passed" | "needs_review" | "qc_skipped";
    qc_issues: string[];
  }>(
    `/api/dashboard/creator/${encodeURIComponent(generationId)}/slides/${slideNumber}/edit`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        instruction: instruction?.trim() || undefined,
      }),
    }
  );
}

export function recreateCarousel(params: {
  slides: File[];
  person_image?: File | null;
  apply_person_to?: "cover" | "all" | "none";
  global_branding_rule?: string;
  slide_instructions?: string[];
  caption?: string;
}) {
  const formData = new FormData();
  for (const file of params.slides) {
    formData.append("slides", file);
  }
  if (params.person_image) {
    formData.append("person_image", params.person_image);
  }
  formData.append("apply_person_to", params.apply_person_to || "cover");
  if (params.global_branding_rule?.trim()) {
    formData.append("global_branding_rule", params.global_branding_rule.trim());
  }
  if (params.slide_instructions && params.slide_instructions.length > 0) {
    formData.append(
      "slide_instructions",
      JSON.stringify(params.slide_instructions)
    );
  }
  if (params.caption?.trim()) {
    formData.append("caption", params.caption.trim());
  }
  return apiRequest<{
    generation_id: string;
    total_slides?: number;
    rendered_count: number;
    status?: string;
    failed_count?: number;
    caption?: string;
    image_uris: string[];
  }>("/api/dashboard/creator/recreate-carousel", {
    method: "POST",
    body: formData,
  });
}

export function retryMissingCreatorSlides(generationId: string) {
  return apiRequest<{
    generation_id: string;
    missing_count: number;
    status: string;
    message?: string;
  }>(`/api/dashboard/creator/${encodeURIComponent(generationId)}/retry-missing`, {
    method: "POST",
  });
}

export function generateCreatorCaption(generationId: string) {
  return apiRequest<{
    generation_id: string;
    caption: string;
  }>(`/api/dashboard/creator/${encodeURIComponent(generationId)}/caption/generate`, {
    method: "POST",
  });
}

export function editAllCreatorSlides(generationId: string, instruction: string) {
  return apiRequest<{
    generation_id: string;
    updated_count: number;
    slides: Array<{
      generation_id: string;
      slide_number: number;
      image_uri: string;
      qc_status: string;
      qc_issues: string[];
    }>;
  }>(
    `/api/dashboard/creator/${encodeURIComponent(generationId)}/slides/edit-all`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ instruction: instruction.trim() }),
    }
  );
}

export function repurposeGeneration(generationId: string, instruction?: string) {
  return apiRequest<{
    generation_id: string;
    plan: AutonomousPostPlan;
    formatted_caption: string;
    has_reference_image: boolean;
  }>(`/api/dashboard/generations/${encodeURIComponent(generationId)}/repurpose`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ instruction: instruction?.trim() || null }),
  });
}

// Instagram Auto DM & Reminder Automation
export function getAutoDmSettings() {
  return apiRequest<AutoDmSettings>("/api/dashboard/dm-automation/settings");
}

export function updateAutoDmSettings(payload: UpdateAutoDmSettingsPayload) {
  return apiRequest<AutoDmSettings>("/api/dashboard/dm-automation/settings", {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
}

export function getAutoDmActivity(limit = 20, offset = 0, status?: string) {
  const params = new URLSearchParams({
    limit: String(limit),
    offset: String(offset),
  });
  if (status && status !== "all") {
    params.set("status", status);
  }
  return apiRequest<AutoDmActivityResponse>(
    `/api/dashboard/dm-automation/activity?${params.toString()}`
  );
}

// Instagram Per-Post Comment-to-DM Automation
export function listCommentDmPosts(after?: string | null, limit = 12) {
  const params = new URLSearchParams({ limit: String(limit) });
  if (after) params.set("after", after);
  return apiRequest<InstagramPostsPageResponse>(
    `/api/dashboard/comment-dm/posts?${params.toString()}`
  );
}

export function upsertCommentDmRule(
  mediaId: string,
  payload: UpsertCommentDmRulePayload
) {
  return apiRequest<CommentDmRuleConfig>(
    `/api/dashboard/comment-dm/rules/${encodeURIComponent(mediaId)}`,
    {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }
  );
}

export function toggleCommentDmRule(mediaId: string, isEnabled: boolean) {
  return apiRequest<CommentDmRuleConfig>(
    `/api/dashboard/comment-dm/rules/${encodeURIComponent(mediaId)}/toggle`,
    {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ is_enabled: isEnabled }),
    }
  );
}

export function getCommentDmActivity(limit = 20, offset = 0, status?: string) {
  const params = new URLSearchParams({
    limit: String(limit),
    offset: String(offset),
  });
  if (status && status !== "all") {
    params.set("status", status);
  }
  return apiRequest<CommentDmActivityResponse>(
    `/api/dashboard/comment-dm/activity?${params.toString()}`
  );
}
