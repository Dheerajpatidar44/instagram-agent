"use client";

import React, { createContext, useCallback, useContext } from "react";
import { swalToast } from "@/lib/utils/swal";

type ToastKind = "success" | "error" | "info";

interface ToastContextValue {
  showToast: (message: string, kind?: ToastKind) => void;
}

const ToastContext = createContext<ToastContextValue | null>(null);

export function ToastProvider({ children }: { children: React.ReactNode }) {
  const showToast = useCallback(
    (message: string, kind: ToastKind = "info") => {
      if (kind === "success") {
        void swalToast.success(message);
      } else if (kind === "error") {
        void swalToast.error(message);
      } else {
        void swalToast.info(message);
      }
    },
    []
  );

  return (
    <ToastContext.Provider value={{ showToast }}>
      {children}
    </ToastContext.Provider>
  );
}

export function useToast() {
  const ctx = useContext(ToastContext);
  if (!ctx) {
    return {
      showToast: (message: string, kind: ToastKind = "info") => {
        if (kind === "success") void swalToast.success(message);
        else if (kind === "error") void swalToast.error(message);
        else void swalToast.info(message);
      },
    };
  }
  return ctx;
}
