"use client";

import Link from "next/link";
import "../errors.css";

/**
 * Shown instead of the framework error page when a dashboard page or form fails, for
 * example a roster file over the 6 MB form limit. Fixed text only: no error details are shown.
 * P6-041 (round 36c): a card on paper under the broken course bar.
 */
export default function DashboardError({ reset }: { error: Error; reset: () => void }) {
  return (
    <main id="main-content" className="hm hm-err-staff">
      <section className="hm-err-card" aria-labelledby="dashboard-error-title">
        <div className="hm-err-brk" aria-hidden="true"><span className="hm-err-brk__a" /><span /><span className="hm-err-brk__b" /></div>
        <h1 id="dashboard-error-title" className="hm-err__h">Something went wrong</h1>
        <p className="hm-err__p">
          That did not work. Try again, or go back to the dashboard. If you were uploading a roster file, it must be
          under 5 MB.
        </p>
        <div className="hm-err__acts">
          <button type="button" className="hm-btn hm-btn--primary" onClick={() => reset()}>Try again</button>
          <Link className="hm-link" href="/dashboard">Back to the dashboard</Link>
        </div>
      </section>
    </main>
  );
}
