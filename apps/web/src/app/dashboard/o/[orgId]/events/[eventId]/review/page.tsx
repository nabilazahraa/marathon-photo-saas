import Link from "next/link";
import { Flash, type SearchParams } from "../../../../../../../components/Flash.tsx";
import { parseUuid } from "../../../../../../../lib/ids.ts";
import {
  decisionLabel,
  matchesPath,
  sourceLabel,
  type BibDetection,
  type MatchPage,
  type ReviewMatch,
} from "../../../../../../../lib/photo-library.ts";
import { load, requireEvent } from "../../../../../../../server/staff.ts";
import { correctBib, reviewMatch } from "./actions.ts";

function ReviewForm({ match, orgId, eventId }: { match: ReviewMatch; orgId: string; eventId: string }) {
  const actions: { action: string; label: string }[] = [];
  if (match.decision === "candidate") {
    if (match.sourceKind !== "face") actions.push({ action: "approve", label: "Approve" });
    actions.push({ action: "reject", label: "Reject" });
  } else {
    actions.push({ action: "reset", label: "Reset to candidate" });
  }
  return (
    <form className="stack" action={reviewMatch}>
      <input type="hidden" name="organizationId" value={orgId} />
      <input type="hidden" name="eventId" value={eventId} />
      <input type="hidden" name="matchId" value={match.id} />
      <input type="hidden" name="expectedDecision" value={match.decision} />
      <input type="hidden" name="reviewToken" value={match.reviewToken} />
      <label>Reason<input name="reason" required maxLength={500} /></label>
      <span>
        {actions.map((a) => (
          <button key={a.action} type="submit" name="action" value={a.action} className={a.action === "approve" ? "" : "secondary"}>
            {a.label}
          </button>
        ))}
      </span>
    </form>
  );
}

export default async function ReviewPage({
  params,
  searchParams,
}: {
  params: Promise<{ orgId: string; eventId: string }>;
  searchParams: Promise<SearchParams>;
}) {
  const { orgId, eventId } = await params;
  const { client, org, event } = await requireEvent(orgId, eventId, "review");
  const query = await searchParams;
  const cursor = parseUuid(query.cursor);
  const correctId = parseUuid(query.correct);
  const api = `/v1/organizer/events/${event.id}`;
  const [page, detection] = await Promise.all([
    load(client.get<MatchPage>(matchesPath(event.id), { limit: 50, cursor })),
    correctId ? load(client.get<BibDetection>(`${api}/detected-bibs/${correctId}`)) : Promise.resolve(null),
  ]);
  const correctionMatch = detection ? page.items.find((m) => m.detectedBibId === detection.id) : undefined;
  const base = `/dashboard/o/${org.id}/events/${event.id}/review`;
  return (
    <>
      <Flash params={query} />
      <h2>Match review</h2>
      <p className="muted">
        Bib and manual matches are candidates until a reviewer approves them. Every decision needs a
        reason and is recorded in the match history. Face matching is disabled.
      </p>

      {detection ? (
        <section className="card">
          <h3>Correct bib</h3>
          <p>
            Detected text: <code>{detection.bibCandidate}</code>
            {detection.correctedBibNumber ? <> · current correction <code>{detection.correctedBibNumber}</code></> : null}
          </p>
          {correctionMatch ? (
            <form className="stack" action={correctBib}>
              <input type="hidden" name="organizationId" value={org.id} />
              <input type="hidden" name="eventId" value={event.id} />
              <input type="hidden" name="detectedBibId" value={detection.id} />
              <input type="hidden" name="correctionToken" value={detection.correctionToken} />
              <input type="hidden" name="expectedCorrectedBibNumber" value={detection.correctedBibNumber ?? ""} />
              <label>Corrected bib number<input name="correctedBibNumber" required maxLength={32} pattern="[A-Za-z0-9][A-Za-z0-9\-]*" /></label>
              <label>Reason<input name="reason" required maxLength={500} /></label>
              <button type="submit">Save correction</button>
            </form>
          ) : (
            <p className="muted">Open the correction from a match on the current page.</p>
          )}
          <p><Link href={base}>Cancel</Link></p>
        </section>
      ) : null}

      {page.items.length === 0 ? (
        <p>No matches to review{cursor ? " on this page" : ""}.</p>
      ) : (
        <div className="table-wrap">
          <table>
            <thead>
              <tr><th>Match</th><th>Decision</th><th>State</th><th>Review</th></tr>
            </thead>
            <tbody>
              {page.items.map((match) => (
                <tr key={match.id}>
                  <td>
                    {sourceLabel(match.sourceKind)}<br />
                    <small className="muted">Photo {match.photoId}<br />Registration {match.registrationId}</small>
                  </td>
                  <td><span className="badge">{decisionLabel(match.decision)}</span></td>
                  <td>
                    <small>
                      {match.currentEligibility ? "Eligible for buyers" : "Not eligible"}
                      {match.outdated ? " · outdated" : ""}
                      {match.revalidationRequired ? " · needs revalidation" : ""}
                    </small>
                  </td>
                  <td>
                    <ReviewForm match={match} orgId={org.id} eventId={event.id} />
                    {match.sourceKind === "bib" && match.detectedBibId ? (
                      <Link href={`${base}?${new URLSearchParams({ correct: match.detectedBibId, ...(cursor ? { cursor } : {}) })}`}>
                        Correct bib
                      </Link>
                    ) : null}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <p>
        {cursor ? <Link href={base}>First page</Link> : null}
        {cursor && page.nextCursor ? " · " : null}
        {page.nextCursor && parseUuid(page.nextCursor) ? (
          <Link href={`${base}?${new URLSearchParams({ cursor: parseUuid(page.nextCursor)! })}`}>Next page</Link>
        ) : null}
      </p>
    </>
  );
}
