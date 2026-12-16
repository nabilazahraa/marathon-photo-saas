import Link from "next/link";
import type { ReactNode } from "react";
import { Brand } from "./Brand.tsx";
import { CONTACT_EMAIL } from "../lib/contact.ts";

/**
 * The public header (P6-015): the Stride lockup left, the main links, one outlined "Staff sign
 * in" right (owner decision: it goes to the staff sign-in, so it says so). `onPhoto` lays it
 * over the homepage's hero photo; elsewhere it is an ink bar. Below 60rem only the lockup and
 * "Staff sign in" stay; the footer carries every link.
 */
export function PublicHeader({ onPhoto = false }: { onPhoto?: boolean }) {
  return (
    <>
      {/* Every page that uses this header gives its <main> id="main-content". */}
      <a className="skip-link" href="#main-content">Skip to content</a>
      <header className={onPhoto ? "hm-nav hm-nav--photo" : "hm-nav"}>
        <nav className="hm-container hm-nav__bar" aria-label="Main navigation">
          <Brand />
          <ul className="hm-nav__links">
            <li><Link href="/#events">Events</Link></li>
            <li><Link href="/organizers">Organizers</Link></li>
            <li><Link href="/about">About</Link></li>
            <li><Link href="/privacy">Privacy</Link></li>
          </ul>
          <Link className="hm-btn hm-btn--on-ink hm-btn--small" href="/login">Staff sign in</Link>
        </nav>
      </header>
    </>
  );
}

/**
 * The public footer (P6-015): one compact ink band with the lockup and the information links,
 * then the copyright and contact address under a hairline. A page that shows photographs passes
 * their credits.
 */
export function PublicFooter({ credits }: { credits?: ReactNode }) {
  return (
    <footer className="hm-mast">
      <div className="hm-container">
        <div className="hm-mast__top">
          <Brand />
          <nav aria-label="Policies and help">
            <ul className="hm-mast__nav">
              <li><Link href="/about">About</Link></li>
              <li><Link href="/organizers">For organizers</Link></li>
              <li><Link href="/photo-discovery">Photo discovery</Link></li>
              <li><Link href="/privacy">Privacy</Link></li>
              <li><Link href="/terms">Terms</Link></li>
              <li><Link href="/contact">Contact</Link></li>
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
