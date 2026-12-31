/**
 * P6-061: the cookie notice at the bottom of the public and runner pages. The site sets only
 * sign-in cookies, so this tells visitors and asks for nothing: there is no choice to record.
 * The daily totals of P6-065 use no cookie and recognise nobody. Analytics that do, ads or an
 * embedded player need a real consent choice instead.
 */
export const COOKIE_NOTICE_TEXT = "We use cookies only to sign you in and keep you signed in. No ads, no tracking.";

/** Set in this browser once the visitor closes the notice. */
export const COOKIE_NOTICE_KEY = "fotosho:cookie-notice";

/** The notice's height, so the page and the gallery's buy bar can make room for it. */
export const COOKIE_NOTICE_HEIGHT = "--cookie-notice-h";

/** Staff see it on the sign-in page; the dashboard's full-height sidebar stays uncovered. */
export function cookieNoticeShows(pathname: string | null, closed: boolean): boolean {
  if (closed) return false;
  return !(pathname === "/dashboard" || pathname?.startsWith("/dashboard/"));
}

/** True when it was closed before. A blocked storage counts as not closed. */
export function readCookieNoticeClosed(storage: () => Pick<Storage, "getItem">): boolean {
  try { return storage().getItem(COOKIE_NOTICE_KEY) === "1"; } catch { return false; }
}

/** Remembers the close. With storage blocked it stays closed only until the next full page load. */
export function writeCookieNoticeClosed(storage: () => Pick<Storage, "setItem">): void {
  try { storage().setItem(COOKIE_NOTICE_KEY, "1"); } catch { /* storage may be blocked */ }
}
