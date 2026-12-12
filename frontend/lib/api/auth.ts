import { apiRequest } from "./client";
import type { AuthStatus } from "@/types/dashboard";

export async function login(username: string, password: string): Promise<AuthStatus> {
  return apiRequest<AuthStatus>("/api/auth/login", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ username, password }),
  });
}

export async function logout(): Promise<AuthStatus> {
  return apiRequest<AuthStatus>("/api/auth/logout", {
    method: "POST",
  });
}

export async function getMe(): Promise<AuthStatus> {
  return apiRequest<AuthStatus>("/api/auth/me");
}
