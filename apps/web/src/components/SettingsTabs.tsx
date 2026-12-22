"use client";

import { usePathname } from "next/navigation";
import type { NavItem } from "../lib/roles.ts";
import { NavLink } from "./NavLink.tsx";

/**
 * Dashboard redesign (22 Dec 2026): the Event settings tabs, drawn under the page heading on each
 * settings page only. One sidebar entry, Event settings, stands for all of them.
 */
export function SettingsTabs({ items }: { items: NavItem[] }) {
  const pathname = usePathname() ?? "";
  const onSettings = items.some((item) => pathname === item.href || pathname.startsWith(`${item.href}/`));
  if (!onSettings || items.length < 2) return null;
  return (
    <nav aria-label="Event settings" className="settings-tabs">
      <ul>
        {items.map((item) => (
          <li key={item.href}><NavLink href={item.href}>{item.label}</NavLink></li>
        ))}
      </ul>
    </nav>
  );
}
