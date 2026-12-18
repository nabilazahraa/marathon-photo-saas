import Link from "next/link";
import { notFound } from "next/navigation";
import { Flash, type SearchParams } from "../../../../components/Flash.tsx";
import { LinkPending } from "../../../../components/LinkPending.tsx";
import { attemptsLabel, canRetry, jobSummary } from "../../../../lib/admin-portal.ts";
import {
  categoryLabel,
  errorLabel,
  failedJobsPath,
  parseCursor,
  retryReasonLabel,
  type AdminFailedJobList,
} from "../../../../lib/failed-jobs.ts";
import { load, requireViewer } from "../../../../server/staff.ts";
import { AdminHead } from "../AdminParts.tsx";
import { retryFailedJob } from "./actions.ts";

/**
 * P6-040 (round 35f): failed and dead-lettered jobs, in the API's order (by job type). Only
 * processing jobs can be Failed; every other kind is listed as Dead letter. Retry shows only on
 * an upload cleanup the API marks retryable, behind the "Reset attempts and retry" box.
 */
export default async function FailedJobsPage({ searchParams }: { searchParams: Promise<SearchParams> }) {
  const { client, viewer } = await requireViewer();
  if (!viewer.platformAdmin) notFound();
  const params = await searchParams;
  const cursor = parseCursor(params.cursor);
  const jobs = await load(client.get<AdminFailedJobList>(failedJobsPath(), { limit: 50, cursor }));
  const sum = jobSummary(jobs.items);
  return (
    <main id="main-content" className="app-main hm hm-ad">
      <AdminHead crumb="Platform admin" title="Failed jobs"
        lede="Failed and dead-lettered jobs across all organizations. Only job metadata and fixed error codes are shown. Only upload-cleanup jobs have a safe retry. Listed by job type, as the app sorts them." />
      <Flash params={params} />
      {jobs.items.length === 0 ? (
        <p className="hm-ad-empty">No failed or dead-lettered jobs{cursor ? " on this page" : ""}.</p>
      ) : (
        <>
          <section aria-labelledby="hm-ad-jobsum">
            <h2 id="hm-ad-jobsum" className="visually-hidden">On this page</h2>
            <ul className="hm-ad-stand hm-ad-stand--3">
              <li className="is-key">
                <span className="hm-ad-stand__n">{sum.retry}</span>
                <span className="hm-ad-stand__what">Can be retried</span>
                <span className="hm-ad-stand__then">An upload cleanup; tick the box, then Retry</span>
              </li>
              <li>
                <span className="hm-ad-stand__n">{sum.failed}</span>
                <span className="hm-ad-stand__what">Failed</span>
                <span className="hm-ad-stand__then">A processing job that stopped with an error (processing only)</span>
              </li>
              <li>
                <span className="hm-ad-stand__n">{sum.deadLetter}</span>
                <span className="hm-ad-stand__what">Dead letter</span>
                <span className="hm-ad-stand__then">Stopped retrying: its attempts ran out or the queue could not deliver it</span>
              </li>
            </ul>
          </section>
          <section className="hm-ad-sec" aria-label="Failed jobs">
            <div className="hm-ad-wrap">
              <table className="hm-ad-tbl hm-ad-tbl--jobs">
                <caption className="visually-hidden">Failed and dead-lettered jobs</caption>
                <thead>
                  <tr>
                    <th scope="col">Job</th><th scope="col">Status</th><th scope="col">Error</th><th scope="col" className="hm-ad-num">Attempts</th>
                    <th scope="col">Recorded</th><th scope="col">Scope</th><th scope="col">Retry</th>
                  </tr>
                </thead>
                <tbody>
                  {jobs.items.map((job) => (
                    <tr key={`${job.category}:${job.jobId}`}>
                      <td><strong className="hm-ad-who">{categoryLabel(job.category)}</strong><span className="hm-ad-meta hm-ad-id">{job.jobId}</span></td>
                      <td>{job.status === "dead_letter"
                        ? <span className="hm-ad-tag hm-ad-tag--bad">Dead letter</span>
                        : <span className="hm-ad-tag hm-ad-tag--wait">Failed</span>}</td>
                      <td>{errorLabel(job.errorCode)}</td>
                      <td className="hm-ad-num">{attemptsLabel(job)}</td>
                      <td className="hm-ad-nowrap">{job.recordedAt.slice(0, 16).replace("T", " ")}</td>
                      <td><span className="hm-ad-meta hm-ad-id">Org {job.organizationId}</span><span className="hm-ad-meta hm-ad-id">Event {job.eventId}</span></td>
                      <td>
                        {canRetry(job) ? (
                          <form className="hm-ad-retry" action={retryFailedJob}>
                            <input type="hidden" name="category" value="upload_cleanup" />
                            <input type="hidden" name="jobId" value={job.jobId} />
                            <label className="hm-ad-check"><input type="checkbox" name="confirm" value="yes" required /> Reset attempts and retry</label>
                            <button type="submit" className="hm-btn hm-btn--secondary hm-btn--small">Retry</button>
                          </form>
                        ) : (
                          <span className="hm-ad-meta">{retryReasonLabel(job.retryReason)}</span>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>
        </>
      )}
      <nav className="hm-ad-pager" aria-label="Failed job pages">
        {cursor ? <Link className="hm-link" href="/dashboard/admin/jobs">First page<LinkPending /></Link> : null}
        {jobs.nextCursor ? (
          <Link className="hm-link" href={`/dashboard/admin/jobs?${new URLSearchParams({ cursor: jobs.nextCursor })}`}>Next page<LinkPending /></Link>
        ) : null}
      </nav>
    </main>
  );
}
