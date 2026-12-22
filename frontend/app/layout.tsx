import type { Metadata } from "next";
import { Inter } from "next/font/google";
import { BackgroundJobsProvider } from "@/components/providers/background-jobs-provider";
import { ToastProvider } from "@/components/ui/toast";
import "./globals.css";

const inter = Inter({
  variable: "--font-inter",
  subsets: ["latin"],
});

export const metadata: Metadata = {
  title: "Instagram Automation Dashboard",
  description: "Simple control panel for Instagram AI Stories, Carousels, Scheduling & Insights.",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html
      lang="en"
      className={`${inter.variable} h-full antialiased`}
      suppressHydrationWarning
    >
      <body
        className="min-h-full bg-slate-50 font-sans text-slate-900"
        suppressHydrationWarning
      >
        <ToastProvider>
          <BackgroundJobsProvider>{children}</BackgroundJobsProvider>
        </ToastProvider>
      </body>
    </html>
  );
}
