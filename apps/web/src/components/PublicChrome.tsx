import Link from "next/link";
import { Brand } from "./Brand.tsx";
import { CONTACT_EMAIL } from "../lib/contact.ts";
import { Icon } from "./Icon.tsx";

export function PublicHeader() {
  return (
    <>
      {/* Every page that uses this header gives its <main> id="main-content". */}
      <a className="skip-link" href="#main-content">Skip to content</a>
      <header className="public-header">
        <div className="public-header-inner">
          <Brand />
          <nav aria-label="Main navigation">
            <Link className="explore-link" href="/#events">Explore events</Link>
            <Link className="explore-link header-extra" href="/organizers">For organizers</Link>
            <Link className="explore-link header-extra" href="/about">About</Link>
            <Link className="button button-outline" href="/login">Staff workspace <Icon name="arrow" size={16} /></Link>
          </nav>
        </div>
      </header>
    </>
  );
}

export function PublicFooter() {
  return (
    <footer className="public-footer">
      <Brand />
      <p>For the miles. For the memories.</p>
      <nav aria-label="Policies and help" className="footer-links">
        <Link href="/about">About</Link>
        <Link href="/organizers">For organizers</Link>
        <Link href="/photo-discovery">Photo discovery</Link>
        <Link href="/privacy">Privacy</Link>
        <Link href="/terms">Terms</Link>
        <Link href="/contact">Contact</Link>
        <a href={`mailto:${CONTACT_EMAIL}`}>{CONTACT_EMAIL}</a>
      </nav>
      <span className="footer-caption">Made for race day.</span>
    </footer>
  );
}
