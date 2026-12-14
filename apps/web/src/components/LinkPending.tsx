"use client";

import { useLinkStatus } from "next/link";

/**
 * P6-013: marks a <Link> while the page it opens is loading. It is always rendered and hidden, so
 * it never shifts the layout; the stylesheet reads it (.link-pending in globals.css): after a short
 * delay the link dims and a thin bar runs along the top of the window (on wide screens a sidebar
 * link shows a spinner instead of dimming). Put it in dashboard links whose page cannot show a
 * loading.tsx skeleton at once: tabs, filters and pagers only change the query string, and a link
 * without prefetch waits for the server before its skeleton can show.
 */
export function LinkPending() {
  const { pending } = useLinkStatus();
  return <span aria-hidden="true" className={pending ? "link-pending is-pending" : "link-pending"} />;
}
