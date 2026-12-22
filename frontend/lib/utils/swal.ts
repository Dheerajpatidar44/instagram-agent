"use client";

import Swal from "sweetalert2";

const baseToast = Swal.mixin({
  toast: true,
  position: "top-end",
  showConfirmButton: false,
  timer: 3200,
  timerProgressBar: true,
  didOpen: (toast) => {
    toast.onmouseenter = Swal.stopTimer;
    toast.onmouseleave = Swal.resumeTimer;
  },
});

export const swalToast = {
  success: (title: string) =>
    baseToast.fire({
      icon: "success",
      title,
    }),
  error: (title: string) =>
    baseToast.fire({
      icon: "error",
      title,
      timer: 4200,
    }),
  info: (title: string) =>
    baseToast.fire({
      icon: "info",
      title,
    }),
};

export async function swalConfirm(options: {
  title: string;
  text?: string;
  confirmText?: string;
  cancelText?: string;
  variant?: "danger" | "primary";
}): Promise<boolean> {
  const isDanger = (options.variant ?? "danger") === "danger";
  const result = await Swal.fire({
    title: options.title,
    text: options.text,
    icon: isDanger ? "warning" : "question",
    showCancelButton: true,
    confirmButtonText: options.confirmText ?? (isDanger ? "Yes, delete" : "Confirm"),
    cancelButtonText: options.cancelText ?? "Cancel",
    confirmButtonColor: isDanger ? "#dc2626" : "#4f46e5",
    cancelButtonColor: "#64748b",
    reverseButtons: true,
    focusCancel: isDanger,
  });
  return result.isConfirmed;
}
