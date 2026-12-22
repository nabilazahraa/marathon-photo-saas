"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import type { ReactNode } from "react";
import { LinkPending } from "./LinkPending.tsx";

/**
 * A link that marks itself as the current page. `exact` is for section roots (for example an
 * event's Overview), which would otherwise stay highlighted on every page beneath them.
 *
 * P6-013: the default prefetch stays on. For sidebar and top bar targets it fetches only the
 * route tree (no layout, no API call), and a known route tree is what lets Next.js show the
 * target's loading.tsx skeleton the moment the link is clicked; without it the click waits for
 * the server. LinkPending covers the clicks that keep the page on screen, such as the link to
 * the page already open with other filters.
 */
export function NavLink({
  href,
  exact = false,
  also = [],
  className,
  children,
}: {
  href: string;
  exact?: boolean;
  /** Other pages on which this link also counts as current. */
  also?: string[];
  className?: string;
  children: ReactNode;
}) {
  const pathname = usePathname();
  const under = (target: string) => pathname === target || pathname.startsWith(`${target}/`);
  const current = pathname === href || (!exact && pathname.startsWith(`${href}/`)) || also.some(under);
  return (
    <Link href={href} className={className} aria-current={current ? "page" : undefined}>
      {children}
      <LinkPending />
    </Link>
  );
}
