"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import type { ReactNode } from "react";
import { LinkPending } from "./LinkPending.tsx";

/**
 * A link that marks itself as the current page. `exact` is for section roots (for example an
 * event's Overview), which would otherwise stay highlighted on every page beneath them.
 *
 * P6-013: no prefetching. Dashboard pages are dynamic and their loading.tsx boundaries already
 * show the page skeleton the moment a link is clicked (measured on Next.js 16.4: within 25 ms,
 * prefetched or not), so prefetching every visible sidebar link would only add background
 * requests to the website server. LinkPending covers the clicks that keep the page on screen,
 * such as the link to the page already open with other filters.
 */
export function NavLink({
  href,
  exact = false,
  className,
  children,
}: {
  href: string;
  exact?: boolean;
  className?: string;
  children: ReactNode;
}) {
  const pathname = usePathname();
  const current = pathname === href || (!exact && pathname.startsWith(`${href}/`));
  return (
    <Link href={href} prefetch={false} className={className} aria-current={current ? "page" : undefined}>
      {children}
      <LinkPending />
    </Link>
  );
}
