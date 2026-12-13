import Link from "next/link";
import { notFound } from "next/navigation";
import { Flash, type SearchParams } from "../../../../../../../../../components/Flash.tsx";
import PhotoLightbox from "../../../../../../../../../components/PhotoLightbox.tsx";
import { parseUuid } from "../../../../../../../../../lib/ids.ts";
import {
  RUNNER_PHOTO_PAGE_SIZE,
  foundByLabel,
  matchRunnersPath,
  matchState,
  parseRunnerView,
  plural,
  registrationNote,
  runnerHref,
  runnerListHref,
  runnerName,
  waitingFirst,
  type MatchRunnerPage,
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

function ReviewButtons({
  match,
  state,
  orgId,
  eventId,
  runnerId,
  cursor,
  view,
  correctHref,
}: {
  match: ReviewMatch;
  state: ReturnType<typeof matchState>;
  orgId: string;
  eventId: string;
  runnerId: string;
  cursor: string | null;
  view: RunnerView;
  correctHref: string | null;
}) {
  const actions: { action: string; label: string; primary?: boolean }[] =
    match.decision === "candidate"
      ? state.key === "waiting" && match.sourceKind !== "face"
        ? [
            { action: "approve", label: "Approve", primary: true },
            { action: "reject", label: "Reject" },
          ]
        : [{ action: "reject", label: "Reject" }]
      : [{ action: "reset", label: "Undo" }];
  return (
    <form className="tile-actions" action={reviewMatch}>
      <Hidden name="organizationId" value={orgId} />
      <Hidden name="eventId" value={eventId} />
      <Hidden name="matchId" value={match.id} />
      <Hidden name="returnMatchId" value={match.id} />
      <Hidden name="runner" value={runnerId} />
      <Hidden name="cursor" value={cursor} />
      <Hidden name="view" value={view === "all" ? "all" : null} />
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
 * plain words and the review buttons (approve, reject, undo, fix a misread bib). Owner and admin
 * only, like the rest of match review.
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
  const correctId = parseUuid(query.correct);
  const base = `/dashboard/o/${org.id}/events/${event.id}/review`;
  const back = runnerListHref(base, view);
  const retryBusy = busyRetrier();

  const [summary, page, detection] = await Promise.all([
    load(retryBusy(() => client.get<MatchRunnerPage>(matchRunnersPath(event.id), { registrationId: runnerId, limit: "1" }))),
    load(
      retryBusy(() =>
        client.get<MatchPage>(matchesPath(event.id), { registrationId: runnerId, limit: RUNNER_PHOTO_PAGE_SIZE, cursor }),
      ),
    ),
    correctId ? load(retryBusy(() => client.get<BibDetection>(`/v1/organizer/events/${event.id}/detected-bibs/${correctId}`))) : null,
  ]);
  const runner = summary.items[0];
  // Defence in depth: only this runner's matches, whatever the API returned.
  const matches = waitingFirst(page.items.filter((m) => m.registrationId === runnerId));
  if (!runner && matches.length === 0 && !cursor) {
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
  const thumbs = await reviewThumbnails(client, event.id, matches.map((m) => m.photoId), retryBusy);
  // What was read in the photo, for the photos waiting for you (the reading is what to check).
  const reads = new Map<string, BibDetection>();
  for (const detectionId of new Set(
    matches.filter((m) => m.detectedBibId && matchState(m).key === "waiting").map((m) => m.detectedBibId!),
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
  if (detection) reads.set(detection.id, detection);
  const correctionMatch = detection ? matches.find((m) => m.detectedBibId === detection.id) : undefined;
  const here = (extra: { correct?: string | null; anchor?: string | null } = {}) =>
    runnerHref(base, runnerId, { view, cursor, ...extra });
  const nextCursor = parseUuid(page.nextCursor);
  const note = runner ? registrationNote(runner.registrationStatus) : null;

  return (
    <>
      <Flash params={query} />
      <Link className="back-link" href={back}>← {view === "all" ? "All runners" : "Waiting for you"}</Link>
      <header className="runner-header">
        <span className="runner-bib large" aria-label={`Bib ${runner?.bibNumber ?? ""}`}>
          <small>Bib</small>
          {runner?.bibNumber ?? "—"}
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
            </p>
          ) : null}
        </div>
      </header>

      {detection && !correctionMatch ? (
        <p className="flash warning" role="status">
          That photo is not on this page. <Link href={here()}>Close</Link>
        </p>
      ) : null}

      {matches.length === 0 ? (
        <div className="empty-state compact">
          <h3>No more photos</h3>
          <p>
            You have reached the end of this runner&apos;s photos. <Link href={runnerHref(base, runnerId, { view })}>Back to the first photos</Link>
          </p>
        </div>
      ) : (
        <ul className="photo-grid">
          {matches.map((match) => {
            const state = matchState(match);
            const read = match.detectedBibId ? reads.get(match.detectedBibId) : undefined;
            const correcting = detection && correctionMatch?.id === match.id;
            return (
              <li key={match.id} id={`match-${match.id}`} className={`photo-tile ${state.key}`}>
                <div className="tile-photo">
                  {thumbs.has(match.photoId) ? (
                    <PhotoLightbox
                      thumbUrl={thumbs.get(match.photoId)!}
                      largeHref={reviewPhotoHref(org.id, event.id, match.photoId, "watermarked_preview")}
                    />
                  ) : (
                    <span className="muted">Preview not ready</span>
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
                    <p className="tile-hint">The runner can&apos;t see it yet: the photo isn&apos;t published.</p>
                  ) : null}
                  {correcting ? (
                    <form className="tile-actions" action={correctBib}>
                      <Hidden name="organizationId" value={org.id} />
                      <Hidden name="eventId" value={event.id} />
                      <Hidden name="detectedBibId" value={detection.id} />
                      <Hidden name="runner" value={runnerId} />
                      <Hidden name="cursor" value={cursor} />
                      <Hidden name="view" value={view === "all" ? "all" : null} />
                      <Hidden name="returnMatchId" value={match.id} />
                      <Hidden name="correctionToken" value={detection.correctionToken} />
                      <input type="hidden" name="expectedCorrectedBibNumber" value={detection.correctedBibNumber ?? ""} />
                      <p className="tile-hint" style={{ margin: 0 }}>
                        Read from the photo as <code>{detection.bibCandidate}</code>. Type the bib the photo really shows; the
                        photo moves to that runner.
                      </p>
                      <label>
                        Correct bib
                        <input name="correctedBibNumber" required maxLength={32} pattern="[A-Za-z0-9][A-Za-z0-9\-]*" autoFocus />
                      </label>
                      <input name="reason" maxLength={500} placeholder="Note (optional)" aria-label="Note for the match history" />
                      <div className="tile-buttons">
                        <button type="submit">Save</button>
                        <Link className="button button-outline" href={here({ anchor: `match-${match.id}` })}>Cancel</Link>
                      </div>
                    </form>
                  ) : (
                    <ReviewButtons
                      match={match}
                      state={state}
                      orgId={org.id}
                      eventId={event.id}
                      runnerId={runnerId}
                      cursor={cursor}
                      view={view}
                      correctHref={
                        match.sourceKind === "bib" && match.detectedBibId && state.key !== "hidden"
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

      {cursor || nextCursor ? (
        <nav className="pager" aria-label="Photo pages">
          {cursor ? <Link className="button button-outline" href={runnerHref(base, runnerId, { view })}>First photos</Link> : null}
          {nextCursor ? (
            <Link className="button button-outline" href={runnerHref(base, runnerId, { view, cursor: nextCursor })}>More photos</Link>
          ) : null}
        </nav>
      ) : null}
    </>
  );
}
