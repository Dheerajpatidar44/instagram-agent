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
  mature_scored_count: number;
  sync_warning?: string | null;
  last_synced_at?: string | null;
  domain_rankings: Array<{
    domain: string;
    post_count: number;
    avg_score: number;
    avg_reach: number;
    avg_saves: number;
    avg_shares: number;
  }>;
  top_posts: Array<{
    media_id: string;
    title: string;
    domain: string;
    score: number;
    reach: number;
    views: number;
    saved: number;
    shares: number;
    likes: number;
    comments: number;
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
  images: GeneratedSlide[];
  errors?: string[];
  original_input?: string;
  ig_caption?: string | null;
  ig_publish_status?: string | null;
}
