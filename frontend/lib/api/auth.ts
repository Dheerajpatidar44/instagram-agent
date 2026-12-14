import { apiRequest } from "./client";
import type { AuthStatus } from "@/types/dashboard";

let cachedAuthUser: string | null = null;
let hasVerifiedAuth = false;

export function getCachedAuth(): { verified: boolean; username: string | null } {
  return { verified: hasVerifiedAuth, username: cachedAuthUser };
}

export function clearCachedAuth() {
  cachedAuthUser = null;
  hasVerifiedAuth = false;
}

export async function login(username: string, password: string): Promise<AuthStatus> {
  const res = await apiRequest<AuthStatus>("/api/auth/login", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ username, password }),
  });
  if (res.authenticated) {
    cachedAuthUser = res.username;
    hasVerifiedAuth = true;
  }
  return res;
}

export async function logout(): Promise<AuthStatus> {
  clearCachedAuth();
  return apiRequest<AuthStatus>("/api/auth/logout", {
    method: "POST",
  });
}

export async function getMe(): Promise<AuthStatus> {
  try {
    const res = await apiRequest<AuthStatus>("/api/auth/me");
    cachedAuthUser = res.username;
    hasVerifiedAuth = true;
    return res;
  } catch (err) {
    clearCachedAuth();
    throw err;
  }
}
