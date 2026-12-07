import Link from "next/link";
import { Brand } from "./Brand.tsx";
import { Icon } from "./Icon.tsx";

export function PublicHeader() {
  return (
    <header className="public-header">
      <div className="public-header-inner">
        <Brand />
        <nav aria-label="Main navigation">
          <Link className="explore-link" href="/#events">Explore events</Link>
          <Link className="button button-outline" href="/login">Staff workspace <Icon name="arrow" size={16} /></Link>
        </nav>
      </div>
    </header>
  );
}

export function PublicFooter() {
  return (
    <footer className="public-footer">
      <Brand />
      <p>For the miles. For the memories.</p>
      <span className="footer-caption">Made for race day.</span>
    </footer>
  );
}
