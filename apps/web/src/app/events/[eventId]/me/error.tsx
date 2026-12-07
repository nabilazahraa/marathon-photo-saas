"use client";

import Link from "next/link";

/** Shown when the gallery cannot be loaded (API down or busy). No details are displayed. */
export default function GalleryError({ reset }: { error: Error; reset: () => void }) {
  return (
    <main className="directory-main event-detail" id="main-content">
      <section className="gallery-notice" aria-labelledby="gallery-error-title">
        <div>
          <h1 id="gallery-error-title">Your photos could not be loaded</h1>
          <p>The gallery is not available right now. Try again in a moment.</p>
          <p>
            <button type="button" className="button-primary" onClick={() => reset()}>Try again</button>{" "}
            <Link href="/contact">Contact support</Link>
          </p>
        </div>
      </section>
    </main>
  );
}
