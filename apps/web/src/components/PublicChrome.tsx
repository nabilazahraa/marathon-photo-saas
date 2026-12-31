import Link from "next/link";
import { Brand, StrideMark } from "./Brand.tsx";
import { PhoneMenu } from "./PhoneMenu.tsx";
import { CONTACT_EMAIL } from "../lib/contact.ts";
import { SocialGlyph } from "./SocialGlyph.tsx";
import { SOCIAL_LINKS } from "../lib/social.ts";

/** The header links that can be marked as the current page. */
export type PublicHeaderPage = "organizers" | "about" | "privacy";

/**
 * The public header (P6-015): the Stride lockup left, the main links, one outlined "Staff sign
 * in" right (owner decision: it goes to the staff sign-in, so it says so). `onPhoto` lays it
 * over a hero photo (the homepage, the event page); elsewhere it is an ink bar. Below 60rem only
 * the lockup and "Staff sign in" stay; the footer carries every link. `staffSignIn={false}` leaves
 * the button out, for a runner signed in to their gallery (owner decision, 16 December 2026).
 * `current` marks the page the visitor is on (round 31: Organizers, About, Privacy). Fotosho's
 * Instagram and Facebook marks sit before the button, in white (P6-043, P6-055).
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
 * The social marks (P6-043), linked to fotosho's profiles since P6-057. A mark without an address
 * in lib/social.ts would be a picture only, hidden from screen readers.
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

/** The footer links that can be marked as the current page (round 32). */
export type PublicFooterPage = "about" | "organizers" | "photo-discovery" | "privacy" | "cookies" | "terms" | "contact";

/**
 * The public footer (P6-015): one compact ink band with the lockup and the information links,
 * then the copyright and contact address under a hairline. Photo credits are on /photo-credits
 * (P6-052). `current` marks the footer link of the page the visitor is on (round 32: Photo
 * discovery, Terms, Contact).
 */
export function PublicFooter({ current }: { current?: PublicFooterPage }) {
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
              <li><Link href="/cookies" aria-current={here("cookies")}>Cookies</Link></li>
              <li><Link href="/terms" aria-current={here("terms")}>Terms</Link></li>
              <li><Link href="/contact" aria-current={here("contact")}>Contact</Link></li>
            </ul>
          </nav>
        </div>
        <div className="hm-mast__legal">
          <span>© {new Date().getFullYear()} fotosho · <a href={`mailto:${CONTACT_EMAIL}`}>{CONTACT_EMAIL}</a></span>
        </div>
      </div>
    </footer>
  );
}

/**
 * The quiet footer for single-task pages such as staff sign-in (P6-016, round 12 board): one
 * line on paper with the lockup tile, the copyright and the same seven links as the public footer.
 */
export function QuietFooter() {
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
            <li><Link href="/cookies">Cookies</Link></li>
            <li><Link href="/terms">Terms</Link></li>
            <li><Link href="/contact">Contact</Link></li>
          </ul>
        </nav>
      </div>
    </footer>
  );
}
