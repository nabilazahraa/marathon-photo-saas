"use client";

import { usePathname } from "next/navigation";
import type { NavItem } from "../lib/roles.ts";

/** P6-008: the event page heading, named after the sidebar entry that matches the current page. */
export function PageTitle({ items, fallback }: { items: NavItem[]; fallback: string }) {
  const pathname = usePathname();
  let best: NavItem | null = null;
  for (const [index, item] of items.entries()) {
    // The first item (Overview) is the section root: exact match only, as in the sidebar.
    const under = (target: string) => pathname === target || pathname.startsWith(`${target}/`);
    const match = pathname === item.href || (index > 0 && pathname.startsWith(`${item.href}/`)) || (item.also ?? []).some(under);
    if (match && (!best || item.href.length > best.href.length)) best = item;
  }
  return <h1>{best?.label ?? fallback}</h1>;
}
