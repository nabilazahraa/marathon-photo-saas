"use client";

import { useLinkStatus } from "next/link";

/**
 * P6-013: marks a <Link> while the page it opens is loading. It is always rendered and hidden, so
 * it never shifts the layout; the stylesheet reads it (.link-pending in globals.css): after a short
 * delay the link dims and a thin bar runs along the top of the window, and a sidebar link shows a
 * spinner. Put it in dashboard links that keep the page on screen while the next one loads: tabs,
 * filters and pagers only change the query string, so Next.js shows no loading.tsx skeleton.
 */
export function LinkPending() {
  const { pending } = useLinkStatus();
  return <span aria-hidden="true" className={pending ? "link-pending is-pending" : "link-pending"} />;
}
