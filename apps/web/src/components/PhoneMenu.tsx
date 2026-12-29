"use client";

import Link from "next/link";
import { useRef, type KeyboardEvent } from "react";
import { SocialGlyph } from "./SocialGlyph.tsx";
import { SOCIAL_LINKS } from "../lib/social.ts";

/**
 * The public header's menu on phones (P6-047, owner request 22 December 2026). At 40rem and
 * below the header shows the lockup and this Menu button in place of the social marks and Staff
 * sign in; it opens the main links, Contact, Staff sign in where the header has it, and fotosho's
 * Instagram and Facebook (P6-058). Above 40rem it is display: none, so wider screens keep the header exactly as it was.
 *
 * A native <details>, so it opens and closes without script; the script only closes it after a
 * link is followed (a link to /#events stays on the page) and on Escape, returning focus to the
 * button.
 */
export function PhoneMenu({ staffSignIn, current }: { staffSignIn: boolean; current?: "organizers" | "about" | "privacy" }) {
  const menu = useRef<HTMLDetailsElement>(null);
  const here = (page: "organizers" | "about" | "privacy") => (current === page ? "page" : undefined);
  const close = () => {
    if (menu.current) menu.current.open = false;
  };
  const onKeyDown = (event: KeyboardEvent<HTMLDetailsElement>) => {
    if (event.key !== "Escape" || !menu.current?.open) return;
    close();
    menu.current.querySelector("summary")?.focus();
  };
  return (
    <details ref={menu} className="hm-menu" onKeyDown={onKeyDown}>
      <summary className="hm-btn hm-btn--on-ink hm-btn--small">
        <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round" aria-hidden="true" focusable="false">
          <path className="hm-menu__open" d="M4 7h16M4 12h16M4 17h16" />
          <path className="hm-menu__close" d="M6 6l12 12M18 6 6 18" />
        </svg>
        <span className="hm-menu__open">Menu</span>
        <span className="hm-menu__close">Close</span>
      </summary>
      <div className="hm-menu__panel">
        <ul>
          <li><Link onClick={close} href="/#events">Events</Link></li>
          <li><Link onClick={close} href="/organizers" aria-current={here("organizers")}>Organizers</Link></li>
          <li><Link onClick={close} href="/about" aria-current={here("about")}>About</Link></li>
          <li><Link onClick={close} href="/privacy" aria-current={here("privacy")}>Privacy</Link></li>
          <li><Link onClick={close} href="/contact">Contact</Link></li>
        </ul>
        {staffSignIn ? <Link className="hm-btn hm-btn--on-ink" onClick={close} href="/login">Staff sign in</Link> : null}
        <div className="hm-menu__social">
          {SOCIAL_LINKS.map(({ name, href }) => href ? (
            <a key={name} href={href} target="_blank" rel="noopener noreferrer" onClick={close} aria-label={`Fotosho on ${name} (opens in a new tab)`}>
              <SocialGlyph name={name} />
              {name}
            </a>
          ) : null)}
        </div>
      </div>
    </details>
  );
}
