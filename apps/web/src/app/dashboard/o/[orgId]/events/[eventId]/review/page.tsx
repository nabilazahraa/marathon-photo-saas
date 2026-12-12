import Link from "next/link";
import { Flash, type SearchParams } from "../../../../../../../components/Flash.tsx";
import { statusTone } from "../../../../../../../components/format.ts";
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
  correctHref,
}: {
  match: ReviewMatch;
  orgId: string;
  eventId: string;
  cursor: string | null;
  bib: string | null;
  correctHref: string | null;
}) {
  const actions: { action: string; label: string }[] = [];
  if (match.decision === "candidate") {
    if (match.sourceKind !== "face") actions.push({ action: "approve", label: "Approve" });
    actions.push({ action: "reject", label: "Reject" });
  } else {
    actions.push({ action: "reset", label: "Undo decision" });
  }
  return (
    <form className="match-actions" action={reviewMatch}>
      <input type="hidden" name="organizationId" value={orgId} />
      <input type="hidden" name="eventId" value={eventId} />
      <input type="hidden" name="matchId" value={match.id} />
      <input type="hidden" name="returnMatchId" value={match.id} />
      {cursor ? <input type="hidden" name="cursor" value={cursor} /> : null}
      {bib ? <input type="hidden" name="bib" value={bib} /> : null}
      <input type="hidden" name="expectedDecision" value={match.decision} />
      <input type="hidden" name="reviewToken" value={match.reviewToken} />
      <div className="actions">
        {actions.map((a) => (
          <button key={a.action} type="submit" name="action" value={a.action} className={a.action === "approve" ? "" : "secondary"}>
            {a.label}
          </button>
        ))}
        {correctHref ? <Link className="button button-outline" href={correctHref}>Correct bib</Link> : null}
      </div>
      <details className="inline-more">
        <summary>Add a reason (optional)</summary>
        <input name="reason" maxLength={500} placeholder="Why this decision?" aria-label="Reason" />
      </details>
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
  const here = (extra: Record<string, string> = {}) => {
    const q = new URLSearchParams({ ...(bib ? { bib } : {}), ...(cursor ? { cursor } : {}), ...extra }).toString();
    return q ? `${base}?${q}` : base;
  };
  // The correction form opens inside the first match on this page that uses the detection.
  const correctionAnchor = (detectedBibId: string) =>
    `match-${page.items.find((m) => m.detectedBibId === detectedBibId)!.id}`;
  const nextCursor = parseUuid(page.nextCursor);
  return (
    <>
      <Flash params={query} />
      <h2 style={{ marginTop: 0 }}>Match review</h2>
      <p className="section-note">
        Each card pairs a photo with the runner whose bib was read in it. A bib read on a runner is already shown to
        them; reject it if it is wrong. A number read off a person, such as on a banner or sign, waits for you: approve
        it if the bib is right, reject it if not, or correct a misread bib. Every decision is recorded in the match
        history.
      </p>
      <form method="get" action={base} className="search-bar" role="search">
        <label>
          Find a runner by bib number
          <input name="bib" defaultValue={bib ?? rawBib} maxLength={32} placeholder="e.g. 0042" inputMode="text" />
        </label>
        <button type="submit" className="secondary">Search</button>
        {bib || rawBib ? <Link className="button button-outline" href={base}>Show all matches</Link> : null}
      </form>
      {rawBib && !bib ? <p className="flash error" role="alert">That is not a valid bib number.</p> : null}
      {bib && !runner ? <p className="flash warning" role="status">No runner has bib <code>{bib}</code> in this event.</p> : null}
      {bib && runner ? <p className="flash notice" role="status">Showing matches for bib <code>{bib}</code> only.</p> : null}

      {detection && !correctionMatch ? (
        <section className="card">
          <h3 style={{ marginTop: 0 }}>Correct bib</h3>
          <p className="muted">That match is not on this page. Open the correction from a match on the current page.</p>
          <Link className="button button-outline" href={here()}>Close</Link>
        </section>
      ) : null}

      {page.items.length === 0 ? (
        bib && !runner ? null : (
          <div className="empty-state compact">
            <h3>{cursor ? "No more matches" : "Nothing to review"}</h3>
            <p>{cursor ? "You have reached the end of the list." : "Matches appear here once uploaded photos have been processed and bibs have been read."}</p>
          </div>
        )
      ) : (
        <ul className="match-list">
          {page.items.map((match) => {
            const read = match.detectedBibId ? bibs.get(match.detectedBibId) : undefined;
            const correcting = detection && correctionMatch?.id === match.id;
            return (
              <li className="match-card" key={match.id} id={`match-${match.id}`}>
                <div className="match-photo">
                  {thumbs.has(match.photoId) ? (
                    <PhotoLightbox
                      thumbUrl={thumbs.get(match.photoId)!}
                      largeHref={reviewPhotoHref(org.id, event.id, match.photoId, "watermarked_preview")}
                    />
                  ) : (
                    "No preview yet"
                  )}
                </div>
                <div className="match-body">
                  <div className="match-title">
                    {read ? (
                      <span className="match-bib">
                        <small>Bib </small><code>{read.correctedBibNumber ?? read.bibCandidate}</code>
                        {read.correctedBibNumber ? <small> corrected, read as {read.bibCandidate}</small> : null}
                      </span>
                    ) : null}
                    <span className={`badge ${statusTone(match.decision)}`}>{decisionLabel(match.decision)}</span>
                    {match.decision === "rejected" && !match.reviewedAt ? (
                      // P4-011: a rejection without a staff reviewer is the runner's "This isn't me".
                      <span className="badge off">Runner said not them</span>
                    ) : null}
                    <span className="badge off">{sourceLabel(match.sourceKind)}</span>
                    <span className={`badge ${match.currentEligibility ? "ok" : "off"}`}>
                      {match.currentEligibility ? "Eligible for buyers" : "Not eligible"}
                    </span>
                    {match.outdated ? <span className="badge warn">Outdated</span> : null}
                    {match.revalidationRequired ? <span className="badge warn">Needs revalidation</span> : null}
                  </div>
                  <p className="match-ids">
                    Photo <code title={match.photoId}>{match.photoId.slice(0, 8)}…</code> · Registration{" "}
                    <code title={match.registrationId}>{match.registrationId.slice(0, 8)}…</code>
                  </p>
                  {correcting ? (
                    <form className="match-actions" action={correctBib}>
                      <input type="hidden" name="organizationId" value={org.id} />
                      <input type="hidden" name="eventId" value={event.id} />
                      <input type="hidden" name="detectedBibId" value={detection.id} />
                      {cursor ? <input type="hidden" name="cursor" value={cursor} /> : null}
                      {bib ? <input type="hidden" name="bib" value={bib} /> : null}
                      <input type="hidden" name="returnMatchId" value={match.id} />
                      <input type="hidden" name="correctionToken" value={detection.correctionToken} />
                      <input type="hidden" name="expectedCorrectedBibNumber" value={detection.correctedBibNumber ?? ""} />
                      <p className="muted" style={{ margin: 0 }}>
                        Read from the photo as <code>{detection.bibCandidate}</code>
                        {detection.correctedBibNumber ? <>, currently corrected to <code>{detection.correctedBibNumber}</code></> : null}.
                        Look at the photo and type the bib it really shows.
                      </p>
                      <div className="field-row">
                        <label>
                          Correct bib number
                          <input name="correctedBibNumber" required maxLength={32} pattern="[A-Za-z0-9][A-Za-z0-9\-]*" autoFocus />
                        </label>
                        <label>Reason<input name="reason" maxLength={500} placeholder="Optional" /></label>
                      </div>
                      <div className="actions">
                        <button type="submit">Save correction</button>
                        <Link className="button button-outline" href={`${here()}#match-${match.id}`}>Cancel</Link>
                      </div>
                    </form>
                  ) : (
                    <ReviewForm
                      match={match}
                      orgId={org.id}
                      eventId={event.id}
                      cursor={cursor}
                      bib={bib}
                      correctHref={
                        match.sourceKind === "bib" && match.detectedBibId
                          ? `${here({ correct: match.detectedBibId })}#${correctionAnchor(match.detectedBibId)}`
                          : null
                      }
                    />
                  )}
                </div>
              </li>
            );
          })}
        </ul>
      )}
      {cursor || nextCursor ? (
        <p className="pager">
          {cursor ? <Link className="button button-outline" href={bib ? `${base}?${new URLSearchParams({ bib })}` : base}>First page</Link> : null}
          {nextCursor ? (
            <Link className="button button-outline" href={`${base}?${new URLSearchParams({ ...(bib ? { bib } : {}), cursor: nextCursor })}`}>Next page</Link>
          ) : null}
        </p>
      ) : null}
    </>
  );
}
