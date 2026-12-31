/**
 * P6-065: what this browser reports for the admin's Statistics page. It sends only one of the
 * words below, never an address, a page history or anything about the visitor, and it saves
 * nothing: the notes here live as long as the open page. Daily totals are all that is kept.
 */
export const VISIT_SOURCES = ["unknown", "instagram", "google", "facebook", "other"] as const;
export type VisitSource = (typeof VISIT_SOURCES)[number];
export type CountMessage =
  | { kind: "visit"; source: VisitSource }
  | { kind: "event_page"; eventId: string; source: VisitSource }
  | { kind: "gallery"; eventId: string };

export const COUNT_PATH = "/api/visits";

const SITES: [VisitSource, RegExp][] = [
  ["instagram", /(^|\.)instagram\.com$/],
  ["facebook", /(^|\.)(facebook\.com|fb\.com|fb\.me|messenger\.com)$/],
  ["google", /(^|\.)google\.(com|co)?(\.?[a-z]{2})?$|^com\.google\.android\.(googlequicksearchbox|gm)$/],
];

/** Which site a visitor came from, in one of five words. The address itself is not sent. */
export function visitSource(referrer: string): VisitSource {
  let host: string;
  try { host = new URL(referrer).hostname.toLowerCase(); } catch { return "unknown"; }
  if (!host) return "unknown";
  return SITES.find(([, pattern]) => pattern.test(host))?.[0] ?? "other";
}

/** Staff pages, and the runner pages a payment provider sends people back to, start no visit. */
export function startsVisit(pathname: string): boolean {
  return !/^\/(dashboard|auth|login|invitations|participant)(\/|$)/.test(pathname);
}

export interface PageStart { navigation: string; referrer: string; origin: string; pathname: string; automated: boolean }

/** One counter per page load. A reload or the Back button is not a new visit. */
export function createCounter(start: PageStart, send: (message: CountMessage) => void) {
  let own = false;
  try { own = new URL(start.referrer).origin === start.origin; } catch { /* no referrer */ }
  const visit = !start.automated && start.navigation === "navigate" && !own && startsVisit(start.pathname);
  const source = visitSource(start.referrer);
  const sent = new Set<string>();
  const signingIn = new Set<string>();
  const once = (message: CountMessage) => {
    const key = `${message.kind}:${"eventId" in message ? message.eventId : ""}`;
    if (sent.has(key)) return;
    sent.add(key);
    send(message);
  };
  return {
    visit() { if (visit) once({ kind: "visit", source }); },
    event(eventId: string, signedIn: boolean) {
      if (start.automated) return;
      if (visit) once({ kind: "event_page", eventId, source });
      if (!signedIn) signingIn.add(eventId);
      // After signing in here, or on arriving still signed in; a reload shows it again uncounted.
      else if (visit || signingIn.has(eventId)) once({ kind: "gallery", eventId });
    },
  };
}
