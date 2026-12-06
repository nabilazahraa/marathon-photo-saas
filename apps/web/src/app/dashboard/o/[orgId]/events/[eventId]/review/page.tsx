import Link from "next/link";
import { Flash, type SearchParams } from "../../../../../../../components/Flash.tsx";
import { parseUuid } from "../../../../../../../lib/ids.ts";
import type { ApiClient } from "../../../../../../../lib/api-client.ts";
import {
  decisionLabel,
  matchesPath,
  reviewPhotoHref,
  safeImageUrl,
  sourceLabel,
  thumbnailPath,
  type BibDetection,
  type MatchPage,
  type PreviewUrl,
  type ReviewMatch,
} from "../../../../../../../lib/photo-library.ts";
import { load, requireEvent } from "../../../../../../../server/staff.ts";

import { correctBib, reviewMatch } from "./actions.ts";

/**
 * Thumbnails and detected bib text for the matches on this page, fetched one at a time like
 * the photo library: the preview-URL route holds a staff write admission slot. Thumbnails are
 * loaded eagerly because their signed URLs expire two minutes after this render. Anything not
 * ready or not available is simply left out; the API remains the authority.
 */
async function reviewContext(client: ApiClient, eventId: string, matches: ReviewMatch[]) {
  const thumbs = new Map<string, string>();
  const bibs = new Map<string, BibDetection>();
  for (const photoId of new Set(matches.map((m) => m.photoId))) {
    try {
      const url = safeImageUrl((await client.get<PreviewUrl>(thumbnailPath(eventId, photoId))).url);
      if (url) thumbs.set(photoId, url);
    } catch {
      // Preview not processed yet.
    }
  }
  for (const id of new Set(matches.map((m) => m.detectedBibId).filter((v): v is string => !!v))) {
    try {
      bibs.set(id, await client.get<BibDetection>(`/v1/organizer/events/${eventId}/detected-bibs/${id}`));
    } catch {
      // Detection unavailable; the row still shows the match.
    }
  }
  return { thumbs, bibs };
}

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
  const { thumbs, bibs } = await reviewContext(client, event.id, page.items);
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
              <tr><th>Photo</th><th>Match</th><th>Decision</th><th>State</th><th>Review</th></tr>
            </thead>
            <tbody>
              {page.items.map((match) => (
                <tr key={match.id}>
                  <td>
                    {thumbs.has(match.photoId) ? (
                      <details>
                        <summary title="Click to enlarge">
                          <img src={thumbs.get(match.photoId)} alt="Photo preview" width={240} referrerPolicy="no-referrer" />
                          <br />
                          <small>Click to enlarge</small>
                        </summary>
                        {/* Closed <details> content is not rendered, so these lazy images (and the
                            fresh signed URL each one mints) load only when the reviewer opens it. */}
                        <img
                          src={reviewPhotoHref(org.id, event.id, match.photoId, "watermarked_preview")}
                          alt="Large photo preview (watermarked)"
                          loading="lazy"
                          referrerPolicy="no-referrer"
                          style={{ maxWidth: "min(960px, 90vw)", width: "100%", height: "auto", display: "block", marginTop: 8 }}
                        />
                        <small className="muted">Large preview is watermarked. Unwatermarked version:</small>
                        <img
                          src={reviewPhotoHref(org.id, event.id, match.photoId, "thumbnail")}
                          alt="Photo preview without watermark"
                          loading="lazy"
                          referrerPolicy="no-referrer"
                          style={{ maxWidth: "min(500px, 90vw)", width: "100%", height: "auto", display: "block" }}
                        />
                      </details>
                    ) : (
                      <small className="muted">No preview yet</small>
                    )}
                  </td>
                  <td>
                    {sourceLabel(match.sourceKind)}
                    {match.detectedBibId && bibs.has(match.detectedBibId) ? (
                      <>
                        {" · bib "}<strong><code>{bibs.get(match.detectedBibId)!.correctedBibNumber ?? bibs.get(match.detectedBibId)!.bibCandidate}</code></strong>
                        {bibs.get(match.detectedBibId)!.correctedBibNumber ? <small className="muted"> (read as {bibs.get(match.detectedBibId)!.bibCandidate})</small> : null}
                      </>
                    ) : null}
                    <br />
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
