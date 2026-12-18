"use client";

import Link from "next/link";
import "../../../errors.css";

/**
 * Shown when the gallery cannot be loaded (API down or busy). No details are displayed.
 * P6-041 (round 36b): the message under the broken course bar, with a line that purchases are kept.
 */
export default function GalleryError({ reset }: { error: Error; reset: () => void }) {
  return (
    <div className="hm hm-err-page">
      <main id="main-content">
        <div className="hm-container hm-err">
          <div className="hm-err-brk" aria-hidden="true"><span className="hm-err-brk__a" /><span /><span className="hm-err-brk__b" /></div>
          <section className="hm-err__body" aria-labelledby="gallery-error-title">
            <h1 id="gallery-error-title" className="hm-err__h">Your photos could not be loaded</h1>
            <p className="hm-err__p">The gallery is not available right now. Try again in a moment.</p>
            <div className="hm-err__acts">
              <button type="button" className="hm-btn hm-btn--primary" onClick={() => reset()}>Try again</button>
              <Link className="hm-link" href="/contact">Contact support</Link>
            </div>
          </section>
          <p className="hm-err__note">Nothing you bought is lost. Your orders and downloads are kept.</p>
        </div>
      </main>
    </div>
  );
}
