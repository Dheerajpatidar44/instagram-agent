import { apiRequest, resolveApiUrl } from "@/lib/api/client";
import type {
  ContentType,
  CreateGenerationResponse,
  DeleteGenerationResponse,
  GenerationResultsResponse,
  GenerationStatusResponse,
  HealthResponse,
  ProjectListResponse,
  RegenerateSlideResponse,
} from "@/types/generation";

export async function fetchHealth(): Promise<HealthResponse> {
  return apiRequest<HealthResponse>("/api/health");
}

export interface CreateGenerationInput {
  content: string;
  contentType: ContentType;
  imageCount: number;
  referenceFiles: File[];
}

export async function createGeneration(
  input: CreateGenerationInput
): Promise<CreateGenerationResponse> {
  const formData = new FormData();
  formData.append("content", input.content);
  formData.append("content_type", input.contentType);
  formData.append("image_count", String(input.imageCount));

  for (const file of input.referenceFiles) {
    formData.append("reference_images", file);
  }

  return apiRequest<CreateGenerationResponse>("/api/generations", {
    method: "POST",
    body: formData,
  });
}

export async function fetchGenerationStatus(
  generationId: string
): Promise<GenerationStatusResponse> {
  return apiRequest<GenerationStatusResponse>(
    `/api/generations/${encodeURIComponent(generationId)}`
  );
}

export async function fetchGenerationResults(
  generationId: string
): Promise<GenerationResultsResponse> {
  return apiRequest<GenerationResultsResponse>(
    `/api/generations/${encodeURIComponent(generationId)}/results`
  );
}

export async function regenerateSlide(
  generationId: string,
  slideNumber: number,
  correctionInstructions?: string,
  editCurrentImage: boolean = true
): Promise<RegenerateSlideResponse> {
  return apiRequest<RegenerateSlideResponse>(
    `/api/generations/${encodeURIComponent(generationId)}/slides/${slideNumber}/regenerate`,
    {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
      },
      body: JSON.stringify({
        correction_instructions: correctionInstructions?.trim() || null,
        edit_current_image: editCurrentImage,
      }),
    }
  );
}

export function getImageAssetUrl(path: string | null): string {
  return path ? resolveApiUrl(path) : "";
}

export function getDownloadAllZipUrl(generationId: string): string {
  return resolveApiUrl(`/api/generations/${encodeURIComponent(generationId)}/download`);
}

export async function fetchProjects(
  contentType?: ContentType | "all"
): Promise<ProjectListResponse> {
  const params = new URLSearchParams();
  if (contentType && contentType !== "all") {
    params.set("content_type", contentType);
  }
  const query = params.toString();
  return apiRequest<ProjectListResponse>(
    `/api/generations${query ? `?${query}` : ""}`
  );
}

export async function deleteProject(
  generationId: string
): Promise<DeleteGenerationResponse> {
  return apiRequest<DeleteGenerationResponse>(
    `/api/generations/${encodeURIComponent(generationId)}`,
    { method: "DELETE" }
  );
}
