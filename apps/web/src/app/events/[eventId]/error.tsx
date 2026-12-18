"use client";

import Link from "next/link";
import { PublicFooter, PublicHeader } from "../../../components/PublicChrome.tsx";
import "../../public.css";
import "../../errors.css";

/**
 * P6-041 (round 36b, ErrorEvent-pn0w): shown when the public event page fails (API down or busy),
 * in the public header and footer. Fixed text only: no error details are shown. notFound() still
 * goes to the 404 page, and the gallery keeps its own boundary (me/error.tsx).
 */
export default function EventError({ reset }: { error: Error; reset: () => void }) {
  return (
    <div className="hm hm-pub hm-err-page">
      <PublicHeader />
      <main className="hm-pub-main" id="main-content">
        <div className="hm-container hm-err">
          <div className="hm-err-brk" aria-hidden="true"><span className="hm-err-brk__a" /><span /><span className="hm-err-brk__b" /></div>
          <section className="hm-err__body" aria-labelledby="event-error-title">
            <h1 id="event-error-title" className="hm-err__h">Your photos could not be loaded</h1>
            <p className="hm-err__p">The gallery is not available right now. Try again in a moment.</p>
            <div className="hm-err__acts">
              <button type="button" className="hm-btn hm-btn--primary" onClick={() => reset()}>Try again</button>
              <Link className="hm-link" href="/contact">Contact support</Link>
            </div>
          </section>
          <p className="hm-err__note">Nothing you bought is lost. Your orders and downloads are kept.</p>
        </div>
      </main>
      <PublicFooter />
    </div>
  );
}
