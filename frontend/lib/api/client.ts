const RAW_API_URL =
  process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";

export const API_BASE_URL = RAW_API_URL.replace(/\/+$/, "");

export class ApiError extends Error {
  status: number;
  category?: string;

  constructor(message: string, status: number, category?: string) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.category = category;
  }
}

export function resolveApiUrl(path: string): string {
  if (!path) return "";
  if (path.startsWith("http://") || path.startsWith("https://")) {
    return path;
  }
  return `${API_BASE_URL}${path.startsWith("/") ? path : `/${path}`}`;
}

export async function apiRequest<T>(
  path: string,
  options: RequestInit & { timeoutMs?: number } = {}
): Promise<T> {
  const { timeoutMs, ...fetchOptions } = options;
  const url = resolveApiUrl(path);
  const controller = timeoutMs ? new AbortController() : null;
  const timer =
    controller && timeoutMs
      ? setTimeout(() => controller.abort(), timeoutMs)
      : null;

  let response: Response;
  try {
    response = await fetch(url, {
      ...fetchOptions,
      credentials: "include",
      cache: "no-store",
      signal: controller?.signal ?? fetchOptions.signal,
    });
  } catch (err) {
    if (err instanceof DOMException && err.name === "AbortError") {
      throw new ApiError(
        "Request timed out. Please check Library or retry.",
        408,
        "timeout"
      );
    }
    throw new ApiError(
      "Unable to reach the backend server. Ensure the FastAPI backend is running on port 8000.",
      0,
      "network_error"
    );
  } finally {
    if (timer) clearTimeout(timer);
  }

  if (!response.ok) {
    let errorMessage = `Request failed (${response.status})`;
    let category: string | undefined;
    try {
      const data = await response.json();
      if (typeof data?.error === "string") {
        errorMessage = data.error;
      } else if (typeof data?.detail === "string") {
        errorMessage = data.detail;
      }
      category = data?.category;
    } catch {
      // ignore non-JSON error body
    }
    throw new ApiError(errorMessage, response.status, category);
  }

  return (await response.json()) as T;
}
