export interface AuthStatus {
  authenticated: boolean;
  username: string | null;
  configured: boolean;
}

export interface DashboardStatus {
  server_time_ist: string;
  daily_news_scheduler: {
    enabled: boolean;
    time_ist: string;
  };
  learning_story_scheduler: {
    enabled: boolean;
    time_ist: string;
  };
  instagram_publisher: {
    state: "configured" | "mock" | "disabled";
    label: string;
  };
  carousel_assets: {
    ready: boolean;
    has_wrong_pose: boolean;
    has_right_pose: boolean;
    slide_count: number;
  };
  telegram_enabled: boolean;
  news_freshness_hours: number;
  counts: {
    scheduled_count: number;
    total_projects: number;
    total_digests: number;
  };
  latest_digest_date: string | null;
  recent_projects: Array<{
    generation_id: string;
    original_input: string;
    content_type: "carousel" | "story";
    status: string;
    ig_publish_status?: string | null;
    trigger_source?: string | null;
    created_at: string | null;
  }>;
}

export interface NewsItemSummary {
  news_item_id: string;
  digest_id: string;
  rank: number;
  category: string;
  title: string;
  source_name: string;
  source_domain: string;
  source_url: string;
  published_at: string;
  verified_facts: string[];
  why_relevant: string;
  status: string;
}

export interface NewsDigestSummary {
  digest_id: string;
  digest_date: string;
  trigger_source: string;
  status: string;
  telegram_message_id?: number | null;
  created_at: string;
  items: NewsItemSummary[];
}

export interface LearningTopicCandidate {
  rank: number;
  domain: string;
  topic_title: string;
  key_takeaway: string;
  suggested_visual_style: string;
}

export interface LearningDigestResponse {
  digest_id: string;
  digest_date: string;
  selected_rank?: number | null;
  selected_ranks?: number[];
  selected_generation_by_rank?: Record<string, string>;
  topics: LearningTopicCandidate[];
}

export interface CarouselSlide {
  slide_number: number;
  concept_title: string;
  wrong_text: string;
  right_text: string;
}

export interface CarouselScript {
  domain: string;
  topic_title: string;
  target_audience_segment: string;
  slides: CarouselSlide[];
  instagram_caption: string;
  hashtags?: string[];
}

export interface CarouselDraftResponse {
  generation_id: string;
  script: CarouselScript;
  formatted_caption?: string;
  summary?: string;
}

export interface IdeaReviewResult {
  verdict: string;
  predicted_score: number;
  recommended_format: string;
  format_reason: string;
  data_backed_reasoning: string;
  duplicate_warning: string;
  upgraded_hooks: string[];
  improvements: string[];
}

export interface IdeaReviewResponse {
  review_id: string;
  idea: string;
  result: IdeaReviewResult;
}

export interface ScheduledItem {
  generation_id: string;
  content_type: string;
  trigger_source?: string | null;
  original_input: string;
  scheduled_publish_at_utc: string | null;
  scheduled_publish_at_ist: string | null;
  ig_publish_status?: string | null;
}

export interface InsightsResponse {
  insights_mode: string;
  total_tracked: number;
  total_synced_metrics?: number;
  mature_scored_count: number;
  followers_count?: number;
  ig_media_count?: number;
  total_reach?: number;
  total_saves?: number;
  total_shares?: number;
  period_deltas?: {
    reach_delta_pct?: number | null;
    saves_delta_pct?: number | null;
    shares_delta_pct?: number | null;
  };
  available_topics?: string[];
  trend_series?: Array<{
    label: string;
    reach: number;
    saves: number;
    shares: number;
    post_count?: number;
    avg_reach?: number;
    avg_saves?: number;
    avg_shares?: number;
    wow_reach_pct?: number | null;
  }>;
  key_insights?: Array<{
    icon: string;
    headline: string;
    detail: string;
  }>;
  sync_warning?: string | null;
  last_synced_at?: string | null;
  domain_rankings: Array<{
    domain: string;
    post_count: number;
    total_reach?: number;
    total_saves?: number;
    total_shares?: number;
    save_rate_pct?: number;
    avg_score: number;
    avg_reach: number;
    median_reach?: number;
    avg_saves: number;
    avg_shares?: number;
  }>;
  sync_state?: {
    sync_status: string;
    backfill_completed: boolean;
    total_discovered: number;
    total_synced?: number;
    followers_count?: number;
    ig_media_count?: number;
    last_api_usage_pct: number;
    last_sync_completed_at?: string | null;
    last_error?: string | null;
  };
  format_comparison?: Record<
    string,
    {
      count: number;
      total_reach?: number;
      reach_share_pct?: number;
      avg_reach: number;
      median_reach: number;
      avg_save_rate_pct: number;
      avg_share_rate_pct: number;
      avg_interaction_rate_pct: number;
    }
  >;
  source_comparison?: Record<
    string,
    {
      count: number;
      total_reach?: number;
      reach_share_pct?: number;
      avg_reach: number;
      median_reach: number;
      avg_save_rate_pct: number;
      avg_share_rate_pct: number;
      avg_interaction_rate_pct: number;
    }
  >;
  top_posts_total?: number;
  top_posts: Array<{
    media_id: string;
    title: string;
    domain: string;
    domain_override?: string | null;
    normalized_format?: string;
    source_origin?: string;
    thumbnail_url?: string | null;
    score: number;
    reach: number;
    views: number;
    saved: number;
    shares: number;
    likes: number;
    comments: number;
    save_rate_pct?: number;
    share_rate_pct?: number;
    permalink?: string | null;
    published_at?: string | null;
  }>;
}

export type PollOptionMode = "auto_mix" | "two" | "three" | "four";

export interface PollItem {
  index: number;
  domain: string;
  question: string;
  options: string[];
  correct_option: string;
  explanation: string;
  is_posted: boolean;
}

export interface PollBatchSummary {
  batch_id: string;
  batch_date: string;
  topic_hint?: string | null;
  option_mode: PollOptionMode;
  polls: PollItem[];
  created_at: string;
}

export type PreferredMedium = "auto" | "single_post" | "carousel";
export type ReferenceMode = "auto" | "person" | "template";

export interface AlgorithmForecast {
  calibration_status: "calibrated" | "insufficient_history";
  mature_posts_used: number;
  audience_segment: string;
  city_tier: string;
  reach_potential: number;
  save_potential: number;
  share_potential: number;
  follow_potential: number;
  optimization_tip: string;
}

export interface CreativeConceptProposal {
  rank: number;
  domain: string;
  topic_title: string;
  recommended_medium: "single_post" | "carousel";
  suggested_slides: number;
  creative_angle: string;
  why_it_will_perform: string;
  hook_options: string[];
  forecast?: AlgorithmForecast | null;
}

export interface AutonomousSlidePlan {
  slide_number: number;
  purpose: string;
  visual_direction: string;
  on_image_copy: string[];
  image_generation_prompt: string;
}

export interface AutonomousPostPlan {
  domain: string;
  title: string;
  medium: "single_post" | "carousel";
  overall_aesthetic: string;
  slides: AutonomousSlidePlan[];
  instagram_caption: string;
  hashtags?: string[];
  self_critique_note: string;
  forecast?: AlgorithmForecast | null;
}

export interface ProjectSummary {
  generation_id: string;
  title?: string;
  prompt_preview?: string;
  content_type: "carousel" | "story";
  status: string;
  requested_images?: number;
  completed_images: number;
  failed_images?: number;
  thumbnail_url?: string | null;
  approval_status?: string | null;
  ig_publish_status?: string | null;
  ig_media_id?: string | null;
  created_at: string;
  updated_at?: string;
}

export interface GeneratedSlide {
  image_id: string;
  slide_number: number;
  image_url: string;
  version?: number;
  width?: number;
  height?: number;
  quality_score?: number | null;
}

export interface GenerationResults {
  generation_id: string;
  content_type: "carousel" | "story";
  status: string;
  progress: number;
  image_count?: number;
  images: GeneratedSlide[];
  errors?: string[];
  original_input?: string;
  ig_caption?: string | null;
  ig_publish_status?: string | null;
}

export interface AutoDmButton {
  title: string;
  url: string;
}

export interface AutoDmSettings {
  instagram_account_id: string;
  is_enabled: boolean;
  welcome_message: string;
  welcome_buttons: AutoDmButton[];
  reminder_enabled: boolean;
  reminder_delay_minutes: number;
  reminder_message: string;
  reminder_buttons: AutoDmButton[];
  instagram_configured: boolean;
  webhook_configured: boolean;
  updated_at: string;
}

export interface UpdateAutoDmSettingsPayload {
  is_enabled: boolean;
  welcome_message: string;
  welcome_buttons: AutoDmButton[];
  reminder_enabled: boolean;
  reminder_delay_minutes: number;
  reminder_message: string;
  reminder_buttons: AutoDmButton[];
}

export interface AutoDmActivityItem {
  id: string;
  instagram_scoped_user_id: string;
  sender_name?: string | null;
  event_type: string;
  message_type?: string | null;
  message_id?: string | null;
  status: string;
  error_message?: string | null;
  sent_at?: string | null;
  created_at: string;
}

export interface AutoDmSummaryCounts {
  total_users: number;
  welcomes_sent: number;
  reminders_pending: number;
  reminders_sent: number;
}

export interface AutoDmActivityResponse {
  summary: AutoDmSummaryCounts;
  total_items: number;
  items: AutoDmActivityItem[];
}

export type CommentTriggerMode = "any_comment" | "keywords";
export type CommentMatchType = "contains" | "exact";

export interface CommentDmRuleConfig {
  id?: string | null;
  instagram_account_id: string;
  media_id: string;
  media_caption_preview?: string | null;
  media_thumbnail_url?: string | null;
  media_permalink?: string | null;
  media_published_at?: string | null;
  is_enabled: boolean;
  trigger_mode: CommentTriggerMode;
  match_type: CommentMatchType;
  keywords: string[];
  include_replies: boolean;
  dm_message: string;
  resources: AutoDmButton[];
  public_reply_enabled: boolean;
  public_reply_messages: string[];
  dms_sent_count: number;
  created_at?: string | null;
  updated_at?: string | null;
}

export interface UpsertCommentDmRulePayload {
  is_enabled: boolean;
  trigger_mode: CommentTriggerMode;
  match_type: CommentMatchType;
  keywords: string[];
  include_replies: boolean;
  dm_message: string;
  resources: AutoDmButton[];
  public_reply_enabled: boolean;
  public_reply_messages: string[];
  media_caption_preview?: string | null;
  media_thumbnail_url?: string | null;
  media_permalink?: string | null;
  media_published_at?: string | null;
}

export interface InstagramPostItem {
  media_id: string;
  caption: string;
  media_type: string;
  media_product_type?: string | null;
  thumbnail_url?: string | null;
  permalink?: string | null;
  published_at?: string | null;
  comments_count?: number | null;
  likes_count?: number | null;
  rule?: CommentDmRuleConfig | null;
}

export interface InstagramPostsPageResponse {
  items: InstagramPostItem[];
  rules: CommentDmRuleConfig[];
  next_cursor?: string | null;
}

export interface CommentDmDeliveryItem {
  id: string;
  media_id: string;
  media_caption_preview?: string | null;
  comment_id: string;
  commenter_igsid: string;
  commenter_username?: string | null;
  comment_text?: string | null;
  matched_keyword?: string | null;
  resources_sent: AutoDmButton[];
  status: string;
  meta_message_id?: string | null;
  public_reply_status: string;
  public_reply_id?: string | null;
  public_reply_error?: string | null;
  error_code?: string | null;
  error_message?: string | null;
  received_at: string;
  sent_at?: string | null;
}

export interface CommentDmSummaryCounts {
  active_rules: number;
  total_deliveries: number;
  dms_sent: number;
  failed_or_uncertain: number;
}

export interface CommentDmActivityResponse {
  summary: CommentDmSummaryCounts;
  total_items: number;
  items: CommentDmDeliveryItem[];
}

export type CreativeQCStatus = "passed" | "needs_review" | "qc_skipped";

export interface ExactRecreateResponse {
  generation_id: string;
  image_uri: string;
  qc_status: CreativeQCStatus;
  qc_issues: string[];
}

export interface SlideEditResponse {
  generation_id: string;
  slide_number: number;
  image_uri: string;
  qc_status: CreativeQCStatus;
  qc_issues: string[];
}

export type TrendGranularity = "daily" | "weekly" | "monthly";
export type AudienceType = "follower" | "reached" | "engaged";
export type AudienceTimeframe =
  | "lifetime"
  | "this_week"
  | "last_14_days"
  | "this_month"
  | "last_90_days";

export interface DemographicBucket {
  label: string;
  count: number;
  pct: number;
}

export interface AudienceInsightsResponse {
  audience_type: AudienceType;
  timeframe: AudienceTimeframe;
  age: DemographicBucket[];
  gender: DemographicBucket[];
  city: DemographicBucket[];
  country: DemographicBucket[];
  total_count: number;
  fetched_at: string | null;
  summary_insights: string[];
  followers_delta_7d: number | null;
  followers_delta_30d: number | null;
}
