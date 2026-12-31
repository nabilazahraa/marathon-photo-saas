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

/**
 * One counter per page load. A reload, the Back button or a full page load from inside the site is
 * not a new visit. The last one is known by the referrer, which the browser gives this site only
 * under Referrer-Policy: same-origin (next.config.ts, P6-066); with no-referrer every plain link
 * and search form would count as a visit.
 */
export function createCounter(start: PageStart, send: (message: CountMessage) => void) {
  let from: URL | null = null;
  try { from = new URL(start.referrer); } catch { /* no referrer */ }
  const own = from?.origin === start.origin;
  const visit = !start.automated && start.navigation === "navigate" && !own && startsVisit(start.pathname);
  const source = own ? "unknown" : visitSource(start.referrer);
  // Coming back to an event already counted: its page reloaded, or a return from paying.
  const returning = (eventId: string) => {
    const path = `/events/${eventId}`.toLowerCase();
    const inEvent = (pathname: string) => pathname.toLowerCase() === path || pathname.toLowerCase().startsWith(`${path}/`);
    const inOrders = (pathname: string) => /^\/participant(\/|$)/.test(pathname);
    if (inOrders(start.pathname)) return true;
    return inEvent(start.pathname) && (start.navigation !== "navigate" || (own && from !== null && (inEvent(from.pathname) || inOrders(from.pathname))));
  };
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
      const again = returning(eventId);
      if (!again) once({ kind: "event_page", eventId, source });
      if (!signedIn) signingIn.add(eventId);
      // After signing in here, or on arriving still signed in; a reload shows it again uncounted.
      else if (!again || signingIn.has(eventId)) once({ kind: "gallery", eventId });
    },
  };
}
