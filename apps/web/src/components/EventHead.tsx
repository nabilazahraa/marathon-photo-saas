"use client";

import { usePathname } from "next/navigation";
import type { ReactNode } from "react";

/**
 * P6-020: the event layout's breadcrumb and heading. The overview draws its own event head
 * (round 16: cover, name, facts and status actions), so the layout's heading is left out there.
 */
export function EventHead({ overviewHref, children }: { overviewHref: string; children: ReactNode }) {
  // Event and organization ids are UUIDs, which the app accepts in either case.
  const pathname = (usePathname() ?? "").toLowerCase().replace(/\/$/, "");
  if (pathname === overviewHref.toLowerCase()) return null;
  return <>{children}</>;
}
