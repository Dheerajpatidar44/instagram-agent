  import { apiRequest } from "./client";
import type { AuthStatus } from "@/types/dashboard";

const SESSION_HINT_KEY = "ig_auth_hint";

let cachedAuthUser: string | null = null;
let hasVerifiedAuth = false;

export function getSessionHint(): string | null {
  if (typeof window === "undefined") return null;
  try {
    return window.sessionStorage.getItem(SESSION_HINT_KEY);
  } catch {
    return null;
  }
}

function setSessionHint(username: string | null) {
  if (typeof window === "undefined") return;
  try {
    if (username) {
      window.sessionStorage.setItem(SESSION_HINT_KEY, username);
    } else {
      window.sessionStorage.removeItem(SESSION_HINT_KEY);
    }
  } catch {
    // ignore storage errors
  }
}

export function getCachedAuth(): { verified: boolean; username: string | null } {
  return { verified: hasVerifiedAuth, username: cachedAuthUser };
}

export function clearCachedAuth() {
  cachedAuthUser = null;
  hasVerifiedAuth = false;
  setSessionHint(null);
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
    setSessionHint(res.username);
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
    const res = await apiRequest<AuthStatus>("/api/auth/me", {
      timeoutMs: 8000,
    });
    cachedAuthUser = res.username;
    hasVerifiedAuth = true;
    setSessionHint(res.username);
    return res;
  } catch (err) {
    clearCachedAuth();
    throw err;
  }
}
