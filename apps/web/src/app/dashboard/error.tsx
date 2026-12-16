"use client";

import Link from "next/link";

/**
 * Shown instead of the framework error page when a dashboard page or form fails, for
 * example a roster file over the 6 MB form limit. Fixed text only: no error details are shown.
 */
export default function DashboardError({ reset }: { error: Error; reset: () => void }) {
  return (
    <main id="main-content" className="hm hm-state-page">
      <section className="hm-state" aria-labelledby="dashboard-error-title">
        <h1 id="dashboard-error-title">Something went wrong</h1>
        <p>
          That did not work. Try again, or go back to the dashboard. If you were uploading a roster file, it must be
          under 5 MB.
        </p>
        <div className="hm-state__actions">
          <button type="button" className="hm-btn hm-btn--primary hm-btn--small" onClick={() => reset()}>Try again</button>
          <Link className="hm-link" href="/dashboard">Back to the dashboard</Link>
        </div>
      </section>
    </main>
  );
}
