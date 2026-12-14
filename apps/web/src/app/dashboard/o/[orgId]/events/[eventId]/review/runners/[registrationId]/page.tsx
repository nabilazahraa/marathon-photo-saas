import Link from "next/link";
import { LinkPending } from "../../../../../../../../../components/LinkPending.tsx";
import { notFound } from "next/navigation";
import { Flash, type SearchParams } from "../../../../../../../../../components/Flash.tsx";
import PhotoLightbox from "../../../../../../../../../components/PhotoLightbox.tsx";
import { parseUuid } from "../../../../../../../../../lib/ids.ts";
import {
  MAX_RUNNER_PHOTO_PAGE,
  RUNNER_MATCH_BATCH,
  RUNNER_PHOTO_PAGE_SIZE,
  foundByLabel,
  matchRunnersPath,
  matchState,
  parsePage,
  parseRunnerView,
  plural,
  registrationNote,
  runnerHref,
  runnerListHref,
  runnerName,
  waitingFirst,
  type MatchRunnerPage,
  type MatchState,
  type RunnerView,
} from "../../../../../../../../../lib/match-review.ts";
import {
  busyRetrier,
  matchesPath,
  reviewPhotoHref,
  type BibDetection,
  type MatchPage,
  type ReviewMatch,
} from "../../../../../../../../../lib/photo-library.ts";
import { reviewThumbnails } from "../../../../../../../../../server/review-thumbs.ts";
import { load, requireEvent } from "../../../../../../../../../server/staff.ts";
import { correctBib, reviewMatch } from "../../actions.ts";

function Hidden({ name, value }: { name: string; value: string | null | undefined }) {
  return value ? <input type="hidden" name={name} value={value} /> : null;
}

interface Place {
  orgId: string;
  eventId: string;
  runnerId: string;
  cursor: string | null;
  page: number;
  view: RunnerView;
}

/** Where a review action returns: this runner, the same photos and page. */
function PlaceFields({ place }: { place: Place }) {
  return (
    <>
      <Hidden name="organizationId" value={place.orgId} />
      <Hidden name="eventId" value={place.eventId} />
      <Hidden name="runner" value={place.runnerId} />
      <Hidden name="cursor" value={place.cursor} />
      <Hidden name="page" value={place.page > 1 ? String(place.page) : null} />
      <Hidden name="view" value={place.view === "all" ? "all" : null} />
    </>
  );
}

function ReviewButtons({
  match,
  state,
  place,
  runnerActive,
  correctHref,
}: {
  match: ReviewMatch;
  state: MatchState;
  place: Place;
  runnerActive: boolean;
  correctHref: string | null;
}) {
  // Staff never override the runner's own "This isn't me", nor an automatic removal (consent
  // withdrawn, runner no longer active), from here.
  if (state.key === "hidden" || state.key === "removed") return null;
  const actions: { action: string; label: string; primary?: boolean }[] =
    match.decision === "candidate"
      ? state.key === "waiting" && match.sourceKind !== "face" && runnerActive
        ? [
            { action: "approve", label: "Approve", primary: true },
            { action: "reject", label: "Reject" },
          ]
        : [{ action: "reject", label: "Reject" }]
      : [{ action: "reset", label: "Undo" }];
  return (
    <form className="tile-actions" action={reviewMatch}>
      <PlaceFields place={place} />
      <Hidden name="matchId" value={match.id} />
      <Hidden name="returnMatchId" value={match.id} />
      <Hidden name="expectedDecision" value={match.decision} />
      <Hidden name="reviewToken" value={match.reviewToken} />
      <div className="tile-buttons">
        {actions.map((a) => (
          <button key={a.action} type="submit" name="action" value={a.action} className={a.primary ? "" : "secondary"}>
            {a.label}
          </button>
        ))}
        {correctHref ? (
          <Link className="button button-outline" href={correctHref}>
            Fix bib
            <LinkPending />
          </Link>
        ) : null}
      </div>
      <details className="inline-more">
        <summary>Add a note</summary>
        <input name="reason" maxLength={500} placeholder="Why? (optional)" aria-label="Note for the match history" />
      </details>
    </form>
  );
}

/**
 * P4-013: one runner's matched photos as a grid, waiting ones first, each with its state in
 * plain words and the review buttons (approve, reject, undo, fix a misread bib). The runner's
 * matches load up to 100 at a time so waiting photos always come first; the grid shows 12 per
 * page. Owner and admin only, like the rest of match review.
 */
export default async function RunnerReviewPage({
  params,
  searchParams,
}: {
  params: Promise<{ orgId: string; eventId: string; registrationId: string }>;
  searchParams: Promise<SearchParams>;
}) {
  const { orgId, eventId, registrationId } = await params;
  const runnerId = parseUuid(registrationId);
  if (!runnerId) notFound();
  const { client, org, event } = await requireEvent(orgId, eventId, "review");
  const query = await searchParams;
  const view = parseRunnerView(query);
  const cursor = parseUuid(query.cursor);
  const page = parsePage(query, MAX_RUNNER_PHOTO_PAGE);
  const correctId = parseUuid(query.correct);
  const base = `/dashboard/o/${org.id}/events/${event.id}/review`;
  const back = runnerListHref(base, view);
  const retryBusy = busyRetrier();

  const [summary, batch] = await Promise.all([
    load(retryBusy(() => client.get<MatchRunnerPage>(matchRunnersPath(event.id), { registrationId: runnerId, limit: "1" }))),
    load(
      retryBusy(() => client.get<MatchPage>(matchesPath(event.id), { registrationId: runnerId, limit: RUNNER_MATCH_BATCH, cursor })),
    ),
  ]);
  // A correction link can outlive its detection: show the page without the form then.
  let detection: BibDetection | null = null;
  if (correctId) {
    try {
      detection = await retryBusy(() => client.get<BibDetection>(`/v1/organizer/events/${event.id}/detected-bibs/${correctId}`));
    } catch {
      detection = null;
    }
  }
  const runner = summary.items[0];
  // Defence in depth: only this runner's matches, whatever the API returned.
  const all = waitingFirst(batch.items.filter((m) => m.registrationId === runnerId));
  if (!runner && all.length === 0 && !cursor) {
    return (
      <>
        <Link className="back-link" href={back}>← All runners</Link>
        <div className="empty-state compact">
          <h3>No photos for this runner</h3>
          <p>No photos are matched to this runner yet.</p>
        </div>
      </>
    );
  }
  const pages = Math.max(1, Math.ceil(all.length / RUNNER_PHOTO_PAGE_SIZE));
  const matches = all.slice((page - 1) * RUNNER_PHOTO_PAGE_SIZE, page * RUNNER_PHOTO_PAGE_SIZE);
  const thumbs = await reviewThumbnails(client, event.id, matches.map((m) => m.photoId), retryBusy);
  // What was read in the photo, for the photos waiting for you (the reading is what to check).
  const reads = new Map<string, BibDetection>();
  for (const detectionId of new Set(
    matches.flatMap((m) => {
      const id = matchState(m).key === "waiting" ? parseUuid(m.detectedBibId) : null;
      return id ? [id] : [];
    }),
  )) {
    try {
      reads.set(
        detectionId,
        await retryBusy(() => client.get<BibDetection>(`/v1/organizer/events/${event.id}/detected-bibs/${detectionId}`)),
      );
    } catch {
      // Reading unavailable; the tile still shows the match.
    }
  }
  const correction = detection;
  if (correction) reads.set(correction.id, correction);
  const correctionMatch = correction ? matches.find((m) => m.detectedBibId === correction.id) : undefined;
  const place: Place = { orgId: org.id, eventId: event.id, runnerId, cursor, page, view };
  const here = (extra: { correct?: string | null; anchor?: string | null; page?: number } = {}) =>
    runnerHref(base, runnerId, { view, cursor, page, ...extra });
  const nextCursor = parseUuid(batch.nextCursor);
  const note = runner ? registrationNote(runner.registrationStatus) : null;
  const runnerActive = !runner || runner.registrationStatus === "active";

  return (
    <>
      <Flash params={query} />
      <Link className="back-link" href={back}>← {view === "all" ? "All runners" : "Waiting for you"}</Link>
      <header className="runner-header">
        <span className="runner-bib large">
          <small>Bib</small>
          <span className="visually-hidden"> </span>
          {runner?.bibNumber ?? "?"}
        </span>
        <div>
          <h2 style={{ margin: 0 }}>
            {runner ? runnerName(runner) : "Runner"} {note ? <span className="badge off">{note}</span> : null}
          </h2>
          {runner ? (
            <p className="runner-counts" style={{ marginTop: 6 }}>
              <span>{plural(runner.photos, "photo")}</span>
              {runner.waiting > 0 ? <span className="badge warn">{runner.waiting} waiting for you</span> : null}
              {runner.shown > 0 ? <span className="count-quiet">{runner.shown} shown</span> : null}
              {runner.rejected > 0 ? <span className="count-quiet">{runner.rejected} rejected</span> : null}
              {runner.hiddenByRunner > 0 ? <span className="count-quiet">{runner.hiddenByRunner} hidden by runner</span> : null}
              {runner.outdated > 0 ? <span className="count-quiet">{runner.outdated} out of date</span> : null}
              {runner.noLongerMatching > 0 ? (
                <span className="count-quiet">{runner.noLongerMatching} no longer {runner.noLongerMatching === 1 ? "matches" : "match"}</span>
              ) : null}
            </p>
          ) : null}
        </div>
      </header>
      {note ? (
        <p className="flash warning" role="status">
          This runner is {note.toLowerCase()} on the roster, so their photos can&apos;t be approved.
        </p>
      ) : null}

      {correctId && !correctionMatch ? (
        <p className="flash warning" role="status">
          That photo is not on this page any more. <Link href={here({ correct: null })}>Close<LinkPending /></Link>
        </p>
      ) : null}

      {matches.length === 0 ? (
        <div className="empty-state compact">
          <h3>No more photos</h3>
          <p>
            You have reached the end of this runner&apos;s photos. <Link href={runnerHref(base, runnerId, { view })}>Back to the first photos<LinkPending /></Link>
          </p>
        </div>
      ) : (
        <ul className="photo-grid">
          {matches.map((match) => {
            const state = matchState(match);
            const read = match.detectedBibId ? reads.get(match.detectedBibId) : undefined;
            const editing = correctionMatch?.id === match.id ? correction : null;
            return (
              <li key={match.id} id={`match-${match.id}`} className={`photo-tile ${state.key}`}>
                <div className="tile-photo">
                  {thumbs.has(match.photoId) ? (
                    <PhotoLightbox
                      thumbUrl={thumbs.get(match.photoId)!}
                      largeHref={reviewPhotoHref(org.id, event.id, match.photoId, "watermarked_preview")}
                    />
                  ) : (
                    <span className="muted">No preview to show</span>
                  )}
                </div>
                <div className="tile-body">
                  <div className="tile-state">
                    <span className={`badge ${state.tone}`}>{state.label}</span>
                    <span className="tile-found">{foundByLabel(match.sourceKind)}</span>
                  </div>
                  <p className="tile-hint">{state.hint}</p>
                  {read ? (
                    <p className="tile-read">
                      Read as <code>{read.correctedBibNumber ?? read.bibCandidate}</code>
                      {read.correctedBibNumber ? <span className="muted"> (fixed, first read as {read.bibCandidate})</span> : null}
                    </p>
                  ) : null}
                  {(state.key === "shown" || state.key === "approved") && !match.currentEligibility ? (
                    <p className="tile-hint">The runner can&apos;t see this photo right now (for example, it isn&apos;t published yet).</p>
                  ) : null}
                  {editing ? (
                    <form className="tile-actions" action={correctBib}>
                      <PlaceFields place={place} />
                      <Hidden name="detectedBibId" value={editing.id} />
                      <Hidden name="returnMatchId" value={match.id} />
                      <Hidden name="correctionToken" value={editing.correctionToken} />
                      <input type="hidden" name="expectedCorrectedBibNumber" value={editing.correctedBibNumber ?? ""} />
                      <p className="tile-hint" style={{ margin: 0 }}>
                        Read from the photo as <code>{editing.bibCandidate}</code>. Type the bib the photo really shows; the
                        photo moves to that runner.
                      </p>
                      <label>
                        Correct bib
                        <input name="correctedBibNumber" required maxLength={32} pattern="[A-Za-z0-9][A-Za-z0-9\-]*" autoFocus />
                      </label>
                      <input name="reason" maxLength={500} placeholder="Note (optional)" aria-label="Note for the match history" />
                      <div className="tile-buttons">
                        <button type="submit">Save</button>
                        <Link className="button button-outline" href={here({ correct: null, anchor: `match-${match.id}` })}>Cancel<LinkPending /></Link>
                      </div>
                    </form>
                  ) : (
                    <ReviewButtons
                      match={match}
                      state={state}
                      place={place}
                      runnerActive={runnerActive}
                      correctHref={
                        match.sourceKind === "bib" && match.detectedBibId && state.key !== "hidden" && state.key !== "removed"
                          ? here({ correct: match.detectedBibId, anchor: `match-${match.id}` })
                          : null
                      }
                    />
                  )}
                  <details className="tile-details">
                    <summary>Details</summary>
                    <p>
                      Photo <code>{match.photoId}</code>
                      <br />
                      Match <code>{match.id}</code>
                    </p>
                  </details>
                </div>
              </li>
            );
          })}
        </ul>
      )}

      {pages > 1 || cursor || nextCursor ? (
        <nav className="pager" aria-label="Photo pages">
          {all.length > 0 ? (
            <span className="muted">
              Photos {(page - 1) * RUNNER_PHOTO_PAGE_SIZE + 1}–{Math.min(page * RUNNER_PHOTO_PAGE_SIZE, all.length)} of {all.length}
              {nextCursor || cursor ? " in this batch" : ""}
            </span>
          ) : null}
          <span style={{ display: "flex", gap: 10, flexWrap: "wrap" }}>
            {page > 1 ? <Link className="button button-outline" href={here({ page: page - 1 })}>Previous<LinkPending /></Link> : null}
            {page < pages ? <Link className="button button-outline" href={here({ page: page + 1 })}>Next<LinkPending /></Link> : null}
            {cursor ? <Link className="button button-outline" href={runnerHref(base, runnerId, { view })}>First batch<LinkPending /></Link> : null}
            {nextCursor && page >= pages ? (
              <Link className="button button-outline" href={runnerHref(base, runnerId, { view, cursor: nextCursor })}>
                Next {RUNNER_MATCH_BATCH} matches
                <LinkPending />
              </Link>
            ) : null}
          </span>
        </nav>
      ) : null}
    </>
  );
}
