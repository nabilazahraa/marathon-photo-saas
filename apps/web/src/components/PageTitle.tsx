"use client";

import { usePathname } from "next/navigation";
import type { NavItem } from "../lib/roles.ts";

/** P6-008: the event page heading, named after the sidebar entry that matches the current page. */
export function PageTitle({ items, fallback }: { items: NavItem[]; fallback: string }) {
  const pathname = usePathname();
  let best: NavItem | null = null;
  for (const item of items) {
    const match = pathname === item.href || pathname.startsWith(`${item.href}/`);
    if (match && (!best || item.href.length > best.href.length)) best = item;
  }
  return <h1>{best?.label ?? fallback}</h1>;
}
