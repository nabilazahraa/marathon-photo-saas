import Link from "next/link";
import type { ReactNode } from "react";
import { Brand, StrideMark } from "./Brand.tsx";
import { PhoneMenu } from "./PhoneMenu.tsx";
import { CONTACT_EMAIL } from "../lib/contact.ts";
import { SOCIAL_LINKS, type SocialNetwork } from "../lib/social.ts";

/** The header links that can be marked as the current page. */
export type PublicHeaderPage = "organizers" | "about" | "privacy";

/**
 * The public header (P6-015): the Stride lockup left, the main links, one outlined "Staff sign
 * in" right (owner decision: it goes to the staff sign-in, so it says so). `onPhoto` lays it
 * over a hero photo (the homepage, the event page); elsewhere it is an ink bar. Below 60rem only
 * the lockup and "Staff sign in" stay; the footer carries every link. `staffSignIn={false}` leaves
 * the button out, for a runner signed in to their gallery (owner decision, 16 December 2026).
 * `current` marks the page the visitor is on (round 31: Organizers, About, Privacy). Fotosho's
 * Instagram, Facebook and LinkedIn marks sit before the button, in white (P6-043).
 * On phones (40rem and below) a Menu button takes the place of the marks and the button (P6-047).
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
          <SocialLinks />
          {staffSignIn ? <Link className="hm-btn hm-btn--on-ink hm-btn--small" href="/login">Staff sign in</Link> : null}
          <PhoneMenu staffSignIn={staffSignIn} current={current} />
        </nav>
      </header>
    </>
  );
}

/**
 * The social marks (P6-043, owner request 22 December 2026). Until the owner gives the profile
 * addresses (lib/social.ts) they are pictures only, hidden from screen readers, since there is
 * nothing to follow yet; a mark with an address becomes a link that opens in a new tab.
 */
function SocialLinks() {
  const linked = SOCIAL_LINKS.some((link) => link.href);
  return (
    <ul className="hm-nav__social" aria-label={linked ? "Fotosho on social media" : undefined} aria-hidden={linked ? undefined : true}>
      {SOCIAL_LINKS.map(({ name, href }) => (
        <li key={name}>
          {href ? (
            <a href={href} target="_blank" rel="noopener noreferrer" aria-label={`Fotosho on ${name} (opens in a new tab)`}><SocialGlyph name={name} /></a>
          ) : (
            <span title={name} aria-hidden="true"><SocialGlyph name={name} /></span>
          )}
        </li>
      ))}
    </ul>
  );
}

/** One-colour marks drawn in currentColor, so they take the header's white. */
function SocialGlyph({ name }: { name: SocialNetwork }) {
  if (name === "Instagram") {
    return (
      <svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true" focusable="false">
        <rect x="3" y="3" width="18" height="18" rx="5" />
        <circle cx="12" cy="12" r="4.1" />
        <circle cx="17.3" cy="6.7" r="1.15" fill="currentColor" stroke="none" />
      </svg>
    );
  }
  if (name === "Facebook") {
    return (
      <svg viewBox="0 0 24 24" width="20" height="20" fill="currentColor" aria-hidden="true" focusable="false">
        <path d="M13.6 21.5v-8.2h2.8l.4-3.3h-3.2V7.9c0-.9.3-1.6 1.6-1.6h1.7V3.4c-.3 0-1.3-.1-2.5-.1-2.5 0-4.2 1.5-4.2 4.3V10H7.4v3.3h2.8v8.2z" />
      </svg>
    );
  }
  return (
    <svg viewBox="0 0 24 24" width="20" height="20" fill="currentColor" aria-hidden="true" focusable="false">
      <path d="M5.2 3.3a2.1 2.1 0 1 1 0 4.2 2.1 2.1 0 0 1 0-4.2zM3.4 9.2h3.6v11.5H3.4zM9.3 9.2h3.4v1.6h.1c.5-.9 1.7-1.9 3.4-1.9 3.6 0 4.3 2.4 4.3 5.5v6.3h-3.6v-5.6c0-1.3 0-3-1.8-3s-2.1 1.4-2.1 2.9v5.7H9.3z" />
    </svg>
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
