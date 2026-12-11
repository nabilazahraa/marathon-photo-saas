"use client";

import { useEffect, useRef, type ReactNode } from "react";

/**
 * The selfie panel's open/closed state. The server decides the default (open when the
 * runner has few photos or is part-way through); a runner who hides it keeps it hidden for
 * the rest of the visit in this tab, unless `pinned` (a result or a step in progress).
 */
export function SelfieDisclosure({
  storageKey,
  defaultOpen,
  pinned,
  reveal = false,
  summary,
  children,
}: {
  storageKey: string;
  defaultOpen: boolean;
  pinned: boolean;
  /** Scroll the panel into view on load (a result or message to read): a redirect from a
   * server action called from the client keeps no #selfie fragment. */
  reveal?: boolean;
  summary: ReactNode;
  children: ReactNode;
}) {
  const details = useRef<HTMLDetailsElement>(null);
  const ready = useRef(false);

  useEffect(() => {
    try {
      const saved = window.sessionStorage.getItem(storageKey);
      if (!pinned && saved && details.current) details.current.open = saved === "open";
    } catch { /* Storage is optional. */ }
    ready.current = true;
    if (reveal) details.current?.scrollIntoView({ block: "start" });
  }, [storageKey, pinned, reveal]);

  function remember() {
    if (!ready.current || !details.current) return;
    try {
      window.sessionStorage.setItem(storageKey, details.current.open ? "open" : "hidden");
    } catch { /* Storage is optional. */ }
  }

  return (
    <details ref={details} id="selfie" className="selfie-panel" open={defaultOpen || pinned} onToggle={remember}>
      <summary>{summary}</summary>
      <div className="selfie-panel-body">{children}</div>
    </details>
  );
}
