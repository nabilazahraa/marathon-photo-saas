"use client";

import Link from "next/link";

/**
 * Shown instead of the framework error page when a dashboard page or form fails, for
 * example a file over the 6 MB form limit. Fixed text only: no error details are shown.
 */
export default function DashboardError({ reset }: { error: Error; reset: () => void }) {
  return (
    <main id="main-content">
      <section className="card" aria-labelledby="dashboard-error-title">
        <h1 id="dashboard-error-title">Something went wrong</h1>
        <p>
          That did not work. If you were uploading a file, it may be too large: images must be under 2 MB and roster
          files under 5 MB. Try again, or go back to the dashboard.
        </p>
        <p>
          <button type="button" onClick={() => reset()}>Try again</button>{" "}
          <Link href="/dashboard">Back to the dashboard</Link>
        </p>
      </section>
    </main>
  );
}
