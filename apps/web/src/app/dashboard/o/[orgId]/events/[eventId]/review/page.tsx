import Link from "next/link";
import { Flash, type SearchParams } from "../../../../../../../components/Flash.tsx";
import PhotoLightbox from "../../../../../../../components/PhotoLightbox.tsx";
import { parseUuid } from "../../../../../../../lib/ids.ts";
import type { ApiClient } from "../../../../../../../lib/api-client.ts";
import {
  decisionLabel,
  matchesPath,
  parseBibSearch,
  registrationByBibPath,
  busyRetrier,
  REVIEW_PAGE_SIZE,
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
async function reviewContext(
  client: ApiClient,
  eventId: string,
  matches: ReviewMatch[],
  retryBusy: <T>(call: () => Promise<T>) => Promise<T>,
) {
  const thumbs = new Map<string, string>();
  const bibs = new Map<string, BibDetection>();
  for (const photoId of new Set(matches.map((m) => m.photoId))) {
    try {
      const url = safeImageUrl((await retryBusy(() => client.get<PreviewUrl>(thumbnailPath(eventId, photoId)))).url);
      if (url) thumbs.set(photoId, url);
    } catch {
      // Preview not processed yet.
    }
  }
  for (const id of new Set(matches.map((m) => m.detectedBibId).filter((v): v is string => !!v))) {
    try {
      bibs.set(id, await retryBusy(() => client.get<BibDetection>(`/v1/organizer/events/${eventId}/detected-bibs/${id}`)));
    } catch {
      // Detection unavailable; the row still shows the match.
    }
  }
  return { thumbs, bibs };
}

function ReviewForm({
  match,
  orgId,
  eventId,
  cursor,
  bib,
}: {
  match: ReviewMatch;
  orgId: string;
  eventId: string;
  cursor: string | null;
  bib: string | null;
}) {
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
      <input type="hidden" name="returnMatchId" value={match.id} />
      {cursor ? <input type="hidden" name="cursor" value={cursor} /> : null}
      {bib ? <input type="hidden" name="bib" value={bib} /> : null}
      <input type="hidden" name="expectedDecision" value={match.decision} />
      <input type="hidden" name="reviewToken" value={match.reviewToken} />
      <label>Reason (optional)<input name="reason" maxLength={500} placeholder="Optional" /></label>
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
  // One retry budget for the whole render.
  const retryBusy = busyRetrier();
  const rawBib = typeof query.bib === "string" ? query.bib : "";
  const bib = parseBibSearch(rawBib);
  // Bib search: resolve the exact bib to its registration, then list only that runner's matches.
  const runner = bib
    ? (await load(retryBusy(() => client.get<{ items: { id: string }[] }>(registrationByBibPath(event.id), { bibNumber: bib }))))
        .items[0] ?? null
    : null;
  const empty: MatchPage = { items: [], nextCursor: null };
  const [page, detection] = await Promise.all([
    bib && !runner
      ? Promise.resolve(empty)
      : load(
          retryBusy(() =>
            client.get<MatchPage>(matchesPath(event.id), {
              limit: REVIEW_PAGE_SIZE,
              cursor,
              ...(runner ? { registrationId: runner.id } : {}),
            }),
          ),
        ),
    correctId ? load(retryBusy(() => client.get<BibDetection>(`${api}/detected-bibs/${correctId}`))) : Promise.resolve(null),
  ]);
  // Defence in depth: an API without the registrationId filter would return every match,
  // so a bib search only ever shows that runner's matches.
  if (runner) page.items = page.items.filter((m) => m.registrationId === runner.id);
  const { thumbs, bibs } = await reviewContext(client, event.id, page.items, retryBusy);
  const correctionMatch = detection ? page.items.find((m) => m.detectedBibId === detection.id) : undefined;
  const base = `/dashboard/o/${org.id}/events/${event.id}/review`;
  return (
    <>
      <Flash params={query} />
      <h2>Match review</h2>
      <form method="get" action={base} className="inline">
        <label>
          Search by bib{" "}
          <input name="bib" defaultValue={bib ?? rawBib} maxLength={32} placeholder="e.g. 0042" aria-label="Bib number" />
        </label>{" "}
        <button type="submit" className="secondary">Search</button>
        {bib || rawBib ? <> <Link href={base}>Clear</Link></> : null}
      </form>
      {rawBib && !bib ? <p className="muted">That is not a valid bib number.</p> : null}
      {bib && !runner ? <p className="muted">No runner has bib <code>{bib}</code> in this event.</p> : null}
      {bib && runner ? <p className="muted">Showing matches for bib <code>{bib}</code> only.</p> : null}
      <p className="muted">
        Bib and manual matches are candidates until a reviewer approves them. Every decision is
        recorded in the match history; a reason is optional. Face matching is disabled.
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
              {cursor ? <input type="hidden" name="cursor" value={cursor} /> : null}
              {bib ? <input type="hidden" name="bib" value={bib} /> : null}
              {correctionMatch ? <input type="hidden" name="returnMatchId" value={correctionMatch.id} /> : null}
              <input type="hidden" name="correctionToken" value={detection.correctionToken} />
              <input type="hidden" name="expectedCorrectedBibNumber" value={detection.correctedBibNumber ?? ""} />
              <label>Corrected bib number<input name="correctedBibNumber" required maxLength={32} pattern="[A-Za-z0-9][A-Za-z0-9\-]*" /></label>
              <label>Reason (optional)<input name="reason" maxLength={500} placeholder="Optional" /></label>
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
                <tr key={match.id} id={`match-${match.id}`}>
                  <td>
                    {thumbs.has(match.photoId) ? (
                      <PhotoLightbox
                        thumbUrl={thumbs.get(match.photoId)!}
                        largeHref={reviewPhotoHref(org.id, event.id, match.photoId, "watermarked_preview")}
                      />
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
                    <ReviewForm match={match} orgId={org.id} eventId={event.id} cursor={cursor} bib={bib} />
                    {match.sourceKind === "bib" && match.detectedBibId ? (
                      <Link href={`${base}?${new URLSearchParams({ correct: match.detectedBibId, ...(bib ? { bib } : {}), ...(cursor ? { cursor } : {}) })}`}>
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
        {cursor ? <Link href={bib ? `${base}?${new URLSearchParams({ bib })}` : base}>First page</Link> : null}
        {cursor && page.nextCursor ? " · " : null}
        {page.nextCursor && parseUuid(page.nextCursor) ? (
          <Link href={`${base}?${new URLSearchParams({ ...(bib ? { bib } : {}), cursor: parseUuid(page.nextCursor)! })}`}>Next page</Link>
        ) : null}
      </p>
    </>
  );
}
