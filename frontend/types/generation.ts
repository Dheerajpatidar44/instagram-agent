export type ContentType = "carousel" | "story";

export type GenerationStatus =
  | "queued"
  | "processing"
  | "completed"
  | "partially_completed"
  | "failed";

export type ImageItemStatus =
  | "pending"
  | "generating"
  | "generated"
  | "composing"
  | "reviewing"
  | "completed"
  | "failed";

export interface HealthResponse {
  status: string;
  app: string;
  dev_mock_mode: boolean;
  api_key_configured: boolean;
  cloudinary_configured?: boolean;
  telegram_configured?: boolean;
  instagram_configured?: boolean;
  daily_news_scheduler_enabled?: boolean;
  auth_mode?: string;
  text_model: string;
  image_model: string;
  quality_review_model: string;
}

export interface CreateGenerationResponse {
  generation_id: string;
  status: string;
}

export interface GenerationStatusResponse {
  generation_id: string;
  status: GenerationStatus;
  current_stage: string;
  progress: number;
  content_type: ContentType;
  requested_images: number;
  completed_images: number;
  pending_images: number;
  failed_images: number;
  errors: string[];
  created_at: string;
  updated_at: string;
}

export interface SlideReview {
  slide_number: number;
  status: "pass" | "needs_correction" | "warning";
  score: number;
  issues: string[];
  severity: "low" | "medium" | "high";
  correction_action: string;
  correction_instructions?: string;
}

export interface QualityReview {
  overall_status: "pass" | "needs_correction" | "warning";
  overall_score: number;
  summary: string;
  issues: string[];
  slides: SlideReview[];
}

export interface SlideResultItem {
  image_id: string;
  slide_number: number;
  status: ImageItemStatus;
  image_url: string | null;
  download_url: string | null;
  quality_status: "pass" | "needs_correction" | "warning" | null;
  quality_score: number | null;
  quality_issues: string[];
  headline: string | null;
  supporting_text: string | null;
  layout_type: string | null;
  error: string | null;
}

export interface NewsSourceSnapshot {
  news_item_id?: string | null;
  rank?: number | null;
  category: "ai" | "it" | "tech" | "data";
  title: string;
  source_name: string;
  source_url: string;
  published_at: string;
  verified_facts: string[];
  why_relevant?: string;
}

export interface GenerationResultsResponse {
  generation_id: string;
  status: GenerationStatus;
  current_stage: string;
  content_type: ContentType;
  requested_images: number;
  completed_images: number;
  failed_images: number;
  images: SlideResultItem[];
  image_statuses: Record<number, string>;
  quality_results: QualityReview | null;
  content_plan: {
    title?: string;
    topic?: string;
    tone?: string;
  } | null;
  design_system: {
    design_theme?: string;
    color_palette?: {
      primary?: string;
      accent?: string;
      background?: string;
    };
  } | null;
  errors: string[];
  download_all_url: string | null;
  news_source?: NewsSourceSnapshot | null;
  ig_caption?: string | null;
  approval_status?: string | null;
  ig_publish_status?: string | null;
  ig_media_id?: string | null;
}

export interface RegenerateSlideResponse {
  generation_id: string;
  slide_number: number;
  status: string;
  message: string;
}

export interface LocalReferenceFile {
  id: string;
  file: File;
  previewUrl: string;
}

export interface ProjectSummaryItem {
  generation_id: string;
  title: string;
  prompt_preview: string;
  content_type: ContentType;
  status: GenerationStatus;
  current_stage: string;
  requested_images: number;
  completed_images: number;
  failed_images: number;
  thumbnail_url: string | null;
  approval_status?: string | null;
  ig_publish_status?: string | null;
  ig_media_id?: string | null;
  created_at: string;
  updated_at: string;
}

export interface ProjectListResponse {
  items: ProjectSummaryItem[];
  total: number;
}

export interface DeleteGenerationResponse {
  generation_id: string;
  deleted: boolean;
}
