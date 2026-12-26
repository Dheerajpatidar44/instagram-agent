"use client";

import React, { Suspense, useEffect, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { AlertCircle, Eye, EyeOff, Loader2, LogIn } from "lucide-react";
import { getMe, login } from "@/lib/api/auth";
import { ApiError } from "@/lib/api/client";
import { swalToast } from "@/lib/utils/swal";

function getSafeNextPath(raw: string | null): string {
  if (!raw) return "/";
  const trimmed = raw.trim();
  if (!trimmed.startsWith("/") || trimmed.startsWith("//") || trimmed.includes(":")) {
    return "/";
  }
  return trimmed;
}

function LoginForm() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const safeNext = getSafeNextPath(searchParams.get("next"));
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [fieldErrors, setFieldErrors] = useState<{
    username?: string;
    password?: string;
  }>({});
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    getMe()
      .then(() => {
        router.replace(safeNext);
      })
      .catch(() => {
        // user is not logged in; stay on login form
      });
  }, [router, safeNext]);

  function validate(): boolean {
    const nextErrors: { username?: string; password?: string } = {};
    if (!username.trim()) {
      nextErrors.username = "Username is required.";
    } else if (username.trim().length < 3) {
      nextErrors.username = "Username must be at least 3 characters.";
    }
    if (!password) {
      nextErrors.password = "Password is required.";
    } else if (password.length < 4) {
      nextErrors.password = "Password must be at least 4 characters.";
    }
    setFieldErrors(nextErrors);
    return Object.keys(nextErrors).length === 0;
  }

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    if (!validate()) {
      return;
    }
    setLoading(true);
    try {
      await login(username.trim(), password);
      void swalToast.success("Welcome back! Signed in successfully.");
      router.replace(safeNext);
    } catch (err) {
      let message = "Login failed. Please try again.";
      if (err instanceof ApiError) {
        if (err.status === 401) {
          message = "Invalid username or password. Please try again.";
        } else if (err.status === 429) {
          message = err.message || "Too many failed attempts. Please wait a few minutes.";
        } else if (err.status === 503) {
          message = "Admin credentials are not configured on the server.";
        } else if (err.status === 0) {
          message = "Unable to reach the server. Please check your connection.";
        } else {
          message = err.message;
        }
      }
      setError(message);
      void swalToast.error(message);
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="flex min-h-screen items-center justify-center bg-slate-50 px-4">
      <div className="w-full max-w-sm rounded-2xl border border-slate-200 bg-white p-8 shadow-sm">
        <div className="mb-6 flex flex-col items-center text-center">
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img
            src="/iota-logo.webp"
            alt="IOTA Academy"
            className="mb-3 h-14 w-14 rounded-full object-cover shadow-xs"
          />
          <h1 className="text-xl font-semibold tracking-tight text-slate-900">
            Admin Login
          </h1>
          <p className="mt-1 text-sm text-slate-500">
            Sign in to manage Instagram automation
          </p>
        </div>

        <form onSubmit={handleSubmit} noValidate className="space-y-4">
          <div>
            <label
              htmlFor="username"
              className="mb-1.5 block text-sm font-medium text-slate-700"
            >
              Username
            </label>
            <input
              id="username"
              type="text"
              autoComplete="username"
              disabled={loading}
              value={username}
              onChange={(e) => {
                setUsername(e.target.value);
                if (fieldErrors.username) {
                  setFieldErrors((prev) => ({ ...prev, username: undefined }));
                }
                if (error) setError(null);
              }}
              placeholder="Enter username"
              className={`w-full rounded-lg border bg-white px-3.5 py-2 text-sm text-slate-900 outline-none transition disabled:cursor-not-allowed disabled:opacity-60 ${
                fieldErrors.username
                  ? "border-red-400 focus:border-red-500 focus:ring-2 focus:ring-red-500/15"
                  : "border-slate-300 focus:border-slate-900 focus:ring-2 focus:ring-slate-900/10"
              }`}
            />
            {fieldErrors.username && (
              <p className="mt-1 flex items-center gap-1 text-xs font-medium text-red-600">
                <AlertCircle className="h-3.5 w-3.5 shrink-0" />
                {fieldErrors.username}
              </p>
            )}
          </div>

          <div>
            <label
              htmlFor="password"
              className="mb-1.5 block text-sm font-medium text-slate-700"
            >
              Password
            </label>
            <div className="relative">
              <input
                id="password"
                type={showPassword ? "text" : "password"}
                autoComplete="current-password"
                disabled={loading}
                value={password}
                onChange={(e) => {
                  setPassword(e.target.value);
                  if (fieldErrors.password) {
                    setFieldErrors((prev) => ({ ...prev, password: undefined }));
                  }
                  if (error) setError(null);
                }}
                placeholder="Enter password"
                className={`w-full rounded-lg border bg-white px-3.5 py-2 pr-10 text-sm text-slate-900 outline-none transition disabled:cursor-not-allowed disabled:opacity-60 ${
                  fieldErrors.password
                    ? "border-red-400 focus:border-red-500 focus:ring-2 focus:ring-red-500/15"
                    : "border-slate-300 focus:border-slate-900 focus:ring-2 focus:ring-slate-900/10"
                }`}
              />
              <button
                type="button"
                disabled={loading}
                onClick={() => setShowPassword((prev) => !prev)}
                aria-label={showPassword ? "Hide password" : "Show password"}
                className="absolute inset-y-0 right-0 flex items-center px-3 text-slate-400 hover:text-slate-600 disabled:opacity-50"
              >
                {showPassword ? (
                  <EyeOff className="h-4 w-4" />
                ) : (
                  <Eye className="h-4 w-4" />
                )}
              </button>
            </div>
            {fieldErrors.password && (
              <p className="mt-1 flex items-center gap-1 text-xs font-medium text-red-600">
                <AlertCircle className="h-3.5 w-3.5 shrink-0" />
                {fieldErrors.password}
              </p>
            )}
          </div>

          {error && (
            <div
              role="alert"
              className="flex items-start gap-2 rounded-lg border border-red-200 bg-red-50 px-3 py-2.5 text-xs font-medium text-red-700"
            >
              <AlertCircle className="mt-0.5 h-3.5 w-3.5 shrink-0" />
              <span>{error}</span>
            </div>
          )}

          <button
            type="submit"
            disabled={loading}
            className="flex w-full items-center justify-center gap-2 rounded-lg bg-slate-900 px-4 py-2.5 text-sm font-medium text-white transition hover:bg-slate-800 disabled:cursor-not-allowed disabled:opacity-70"
          >
            {loading ? (
              <Loader2 className="h-4 w-4 animate-spin" />
            ) : (
              <LogIn className="h-4 w-4" />
            )}
            {loading ? "Signing in..." : "Login"}
          </button>
        </form>
      </div>
    </div>
  );
}

export default function LoginPage() {
  return (
    <Suspense
      fallback={
        <div className="flex min-h-screen items-center justify-center bg-slate-50">
          <div className="h-10 w-10 animate-spin rounded-full border-4 border-indigo-200 border-t-indigo-600" />
        </div>
      }
    >
      <LoginForm />
    </Suspense>
  );
}
