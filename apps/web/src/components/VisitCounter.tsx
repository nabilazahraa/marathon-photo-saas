"use client";
import { useEffect } from "react";
import { COUNT_PATH, createCounter } from "../lib/visit-count.ts";

let counter: ReturnType<typeof createCounter> | undefined;

/** One per page load, whichever component asks first. */
function pageCounter() {
  const [navigation] = performance.getEntriesByType("navigation") as PerformanceNavigationTiming[];
  return (counter ??= createCounter(
    {
      navigation: navigation?.type ?? "",
      referrer: document.referrer,
      origin: window.location.origin,
      pathname: window.location.pathname,
      automated: navigator.webdriver === true,
    },
    (message) => {
      // Never awaited and never retried: a lost count must not slow or break the page.
      void fetch(COUNT_PATH, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(message),
        keepalive: true,
      }).catch(() => undefined);
    },
  ));
}

/** P6-065: counts one visit when the website is opened (lib/visit-count.ts). Draws nothing. */
export function VisitCounter() {
  useEffect(() => { pageCounter().visit(); }, []);
  return null;
}

/** P6-065: an opened event page and, once signed in, the opened gallery. Draws nothing. */
export function EventCounter({ eventId, signedIn }: { eventId: string; signedIn: boolean }) {
  useEffect(() => { pageCounter().event(eventId, signedIn); }, [eventId, signedIn]);
  return null;
}
