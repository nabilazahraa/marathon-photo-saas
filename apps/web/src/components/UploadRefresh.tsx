"use client";

import { useRouter } from "next/navigation";
import { useEffect } from "react";
import { UPLOAD_REFRESHED } from "../lib/upload-page.ts";

/**
 * P6-025: after Refresh results, reloads the upload page's server parts (This event so far
 * and the window) without touching the upload panel's state or its chosen files.
 */
export function UploadRefresh() {
  const router = useRouter();
  useEffect(() => {
    const refresh = () => router.refresh();
    window.addEventListener(UPLOAD_REFRESHED, refresh);
    return () => window.removeEventListener(UPLOAD_REFRESHED, refresh);
  }, [router]);
  return null;
}
