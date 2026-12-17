import Link from "next/link";
import type { ReactNode } from "react";
import { Brand, StrideMark } from "./Brand.tsx";
import { CONTACT_EMAIL } from "../lib/contact.ts";

/** The header links that can be marked as the current page. */
export type PublicHeaderPage = "organizers" | "about" | "privacy";

/**
 * The public header (P6-015): the Stride lockup left, the main links, one outlined "Staff sign
 * in" right (owner decision: it goes to the staff sign-in, so it says so). `onPhoto` lays it
 * over a hero photo (the homepage, the event page); elsewhere it is an ink bar. Below 60rem only
 * the lockup and "Staff sign in" stay; the footer carries every link. `staffSignIn={false}` leaves
 * the button out, for a runner signed in to their gallery (owner decision, 16 December 2026).
 * `current` marks the page the visitor is on (round 31: Organizers, About, Privacy).
 */
export function PublicHeader({ onPhoto = false, staffSignIn = true, current }: { onPhoto?: boolean; staffSignIn?: boolean; current?: PublicHeaderPage }) {
  const here = (page: PublicHeaderPage) => (current === page ? "page" : undefined);
  return (
    <>
      {/* Every page that uses this header gives its <main> id="main-content". */}
      <a className="skip-link" href="#main-content">Skip to content</a>
      <header className={onPhoto ? "hm-nav hm-nav--photo" : "hm-nav"}>
        <nav className="hm-container hm-nav__bar" aria-label="Main navigation">
          <Brand />
          <ul className="hm-nav__links">
            <li><Link href="/#events">Events</Link></li>
            <li><Link href="/organizers" aria-current={here("organizers")}>Organizers</Link></li>
            <li><Link href="/about" aria-current={here("about")}>About</Link></li>
            <li><Link href="/privacy" aria-current={here("privacy")}>Privacy</Link></li>
          </ul>
          {staffSignIn ? <Link className="hm-btn hm-btn--on-ink hm-btn--small" href="/login">Staff sign in</Link> : null}
        </nav>
      </header>
    </>
  );
}

/** The footer links that can be marked as the current page (round 32). */
export type PublicFooterPage = "about" | "organizers" | "photo-discovery" | "privacy" | "terms" | "contact";

/**
 * The public footer (P6-015): one compact ink band with the lockup and the information links,
 * then the copyright and contact address under a hairline. A page that shows photographs passes
 * their credits. `current` marks the footer link of the page the visitor is on (round 32: Photo
 * discovery, Terms, Contact).
 */
export function PublicFooter({ credits, current }: { credits?: ReactNode; current?: PublicFooterPage }) {
  const here = (page: PublicFooterPage) => (current === page ? "page" : undefined);
  return (
    <footer className="hm-mast">
      <div className="hm-container">
        <div className="hm-mast__top">
          <Brand />
          <nav aria-label="Policies and help">
            <ul className="hm-mast__nav">
              <li><Link href="/about" aria-current={here("about")}>About</Link></li>
              <li><Link href="/organizers" aria-current={here("organizers")}>For organizers</Link></li>
              <li><Link href="/photo-discovery" aria-current={here("photo-discovery")}>Photo discovery</Link></li>
              <li><Link href="/privacy" aria-current={here("privacy")}>Privacy</Link></li>
              <li><Link href="/terms" aria-current={here("terms")}>Terms</Link></li>
              <li><Link href="/contact" aria-current={here("contact")}>Contact</Link></li>
            </ul>
          </nav>
        </div>
        <div className="hm-mast__legal">
          <span>© {new Date().getFullYear()} fotosho · <a href={`mailto:${CONTACT_EMAIL}`}>{CONTACT_EMAIL}</a></span>
          {credits ? <p>{credits}</p> : null}
        </div>
      </div>
    </footer>
  );
}

/**
 * The quiet footer for single-task pages such as staff sign-in (P6-016, round 12 board): one
 * line on paper with the lockup tile, the copyright, the same six links as the public footer
 * and, when the page shows a photograph, its credit on the right.
 */
export function QuietFooter({ credits }: { credits?: ReactNode }) {
  return (
    <footer className="hm-foot">
      <div className="hm-foot__row">
        <Link className="hm-foot__lockup" href="/" aria-label="Fotosho home">
          <span className="hm-foot__tile"><StrideMark size={20} /></span>
          <span className="hm-foot__word">fotosho<span className="hm-foot__dot">.</span></span>
        </Link>
        <span className="hm-foot__small">© {new Date().getFullYear()} fotosho</span>
        <nav aria-label="Policies and help">
          <ul className="hm-foot__nav">
            <li><Link href="/about">About</Link></li>
            <li><Link href="/organizers">For organizers</Link></li>
            <li><Link href="/photo-discovery">Photo discovery</Link></li>
            <li><Link href="/privacy">Privacy</Link></li>
            <li><Link href="/terms">Terms</Link></li>
            <li><Link href="/contact">Contact</Link></li>
          </ul>
        </nav>
        {credits ? <p className="hm-foot__small hm-foot__credit">{credits}</p> : null}
      </div>
    </footer>
  );
}
