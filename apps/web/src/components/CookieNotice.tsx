"use client";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { COOKIE_NOTICE_HEIGHT, COOKIE_NOTICE_TEXT, cookieNoticeShows, readCookieNoticeClosed, writeCookieNoticeClosed } from "../lib/cookie-notice.ts";

/** A bitten cookie in fotosho blue (an emoji would keep each device's own brown). */
function CookieMark() {
  return (
    <svg className="hm-cookie__mark" viewBox="0 0 24 24" width={28} height={28} aria-hidden="true">
      <path fill="currentColor" fillRule="evenodd" d="M12 1.5A10.5 10.5 0 1 0 22.5 12a4 4 0 0 1-4.3-3.2A4 4 0 0 1 13.2 5 4 4 0 0 1 12 1.5ZM8.6 6.6a1.6 1.6 0 1 1 0 3.2 1.6 1.6 0 0 1 0-3.2ZM12.6 11.2a1.4 1.4 0 1 1 0 2.8 1.4 1.4 0 0 1 0-2.8ZM7.2 13.6a1.5 1.5 0 1 1 0 3 1.5 1.5 0 0 1 0-3ZM16.4 14.4a1.6 1.6 0 1 1 0 3.2 1.6 1.6 0 0 1 0-3.2ZM11.6 17.2a1.2 1.2 0 1 1 0 2.4 1.2 1.2 0 0 1 0-2.4Z" />
    </svg>
  );
}

/**
 * P6-061: a one-line notice with one button (lib/cookie-notice.ts). It is drawn only after the
 * browser says it was not closed before, so returning visitors never see it flash.
 */
export function CookieNotice() {
  const pathname = usePathname();
  const box = useRef<HTMLElement>(null);
  const [closed, setClosed] = useState(true);
  useEffect(() => { setClosed(readCookieNoticeClosed(() => window.localStorage)); }, []);
  const shows = cookieNoticeShows(pathname, closed);

  // The text wraps differently on every screen, so the room it needs is measured.
  useEffect(() => {
    const element = box.current;
    if (!shows || !element) return;
    const root = document.documentElement.style;
    const observer = new ResizeObserver(() => root.setProperty(COOKIE_NOTICE_HEIGHT, `${element.offsetHeight}px`));
    observer.observe(element);
    return () => { observer.disconnect(); root.removeProperty(COOKIE_NOTICE_HEIGHT); };
  }, [shows]);

  if (!shows) return null;
  return (
    <section className="hm-cookie" aria-label="Cookie notice" ref={box}>
      <div className="hm-container hm-cookie__row">
        <p><CookieMark /><span>{COOKIE_NOTICE_TEXT} <Link href="/cookies">Read more</Link></span></p>
        <button
          type="button"
          className="hm-btn hm-btn--secondary hm-btn--small"
          onClick={() => { writeCookieNoticeClosed(() => window.localStorage); setClosed(true); }}
        >
          Got it
        </button>
      </div>
    </section>
  );
}
