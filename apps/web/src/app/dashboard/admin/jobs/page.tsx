import Link from "next/link";
import { notFound } from "next/navigation";
import { Flash, type SearchParams } from "../../../../components/Flash.tsx";
import { LinkPending } from "../../../../components/LinkPending.tsx";
import {
  categoryLabel,
  errorLabel,
  failedJobsPath,
  parseCursor,
  retryReasonLabel,
  type AdminFailedJobList,
} from "../../../../lib/failed-jobs.ts";
import { load, requireViewer } from "../../../../server/staff.ts";
import { retryFailedJob } from "./actions.ts";

export default async function FailedJobsPage({ searchParams }: { searchParams: Promise<SearchParams> }) {
  const { client, viewer } = await requireViewer();
  if (!viewer.platformAdmin) notFound();
  const params = await searchParams;
  const cursor = parseCursor(params.cursor);
  const jobs = await load(client.get<AdminFailedJobList>(failedJobsPath(), { limit: 50, cursor }));
  return (
    <main id="main-content">
      <nav aria-label="Breadcrumb"><ol className="crumbs"><li><Link href="/dashboard/admin">Platform admin</Link></li><li aria-current="page">Failed jobs</li></ol></nav>
      <h1>Failed jobs</h1>
      <Flash params={params} />
      <p className="muted">
        Failed and dead-lettered jobs across all organizations. Only job metadata and fixed
        error codes are shown. Only upload-cleanup jobs have a safe retry.
      </p>
      {jobs.items.length === 0 ? (
        <p>No failed or dead-lettered jobs{cursor ? " on this page" : ""}.</p>
      ) : (
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Job</th><th>Status</th><th>Error</th><th>Attempts</th><th>Recorded</th><th>Scope</th><th>Retry</th>
              </tr>
            </thead>
            <tbody>
              {jobs.items.map((job) => (
                <tr key={`${job.category}:${job.jobId}`}>
                  <td>{categoryLabel(job.category)}<br /><small className="muted">{job.jobId}</small></td>
                  <td><span className="badge">{job.status === "dead_letter" ? "Dead letter" : "Failed"}</span></td>
                  <td>{errorLabel(job.errorCode)}</td>
                  <td>{job.attemptCount ?? "–"}{job.maxAttempts ? ` / ${job.maxAttempts}` : ""}</td>
                  <td>{job.recordedAt.slice(0, 16).replace("T", " ")}</td>
                  <td><small className="muted">Org {job.organizationId}<br />Event {job.eventId}</small></td>
                  <td>
                    {job.retryable && job.category === "upload_cleanup" ? (
                      <form className="match-actions" action={retryFailedJob}>
                        <input type="hidden" name="category" value="upload_cleanup" />
                        <input type="hidden" name="jobId" value={job.jobId} />
                        <label className="check"><input type="checkbox" name="confirm" value="yes" required /> Reset attempts and retry</label>
                        <button type="submit" className="secondary">Retry</button>
                      </form>
                    ) : (
                      <small className="muted">{retryReasonLabel(job.retryReason)}</small>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <p>
        {cursor ? <Link href="/dashboard/admin/jobs">First page<LinkPending /></Link> : null}
        {cursor && jobs.nextCursor ? " · " : null}
        {jobs.nextCursor ? (
          <Link href={`/dashboard/admin/jobs?${new URLSearchParams({ cursor: jobs.nextCursor })}`}>Next page<LinkPending /></Link>
        ) : null}
      </p>
    </main>
  );
}
