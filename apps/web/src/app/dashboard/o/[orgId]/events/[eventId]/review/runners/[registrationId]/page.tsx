import Link from "next/link";
import { LinkPending } from "../../../../../../../../../components/LinkPending.tsx";
import { notFound } from "next/navigation";
import type { SearchParams } from "../../../../../../../../../components/Flash.tsx";
import { parseUuid } from "../../../../../../../../../lib/ids.ts";
import {
  RUNNER_MATCH_BATCH,
  RUNNER_PHOTO_PAGE_SIZE,
  WAITING_PAGE_SIZE,
  confidenceLine,
  firstName,
  foundByLabel,
  groupMatches,
  historyLine,
  historyNewestFirst,
  historyTime,
  matchRunnersPath,
  matchState,
  parseRunnerPages,
  parseRunnerView,
  registrationNote,
  reviewFlash,
  runnerHref,
  runnerListHref,
  runnerName,
  tileActions,
  tileTag,
  watchFailures,
  type BibReading,
  type MatchHistoryPage,
  type MatchRunnerPage,
  type RunnerPages,
  type RunnerView,
} from "../../../../../../../../../lib/match-review.ts";
import {
  busyRetrier,
  matchesPath,
  reviewPhotoHref,
  thumbnailUrls,
  type MatchPage,
  type ReviewMatch,
} from "../../../../../../../../../lib/photo-library.ts";
import { load, requireEvent } from "../../../../../../../../../server/staff.ts";
import { correctBib, reviewMatch } from "../../actions.ts";
import { BibFind, ICONS, RunnerCounts } from "../../ReviewParts.tsx";
import "../../review.css";

function Hidden({ name, value }: { name: string; value: string | null | undefined }) {
  return value ? <input type="hidden" name={name} value={value} /> : null;
}

interface Place extends RunnerPages {
  orgId: string;
  eventId: string;
  runnerId: string;
  cursor: string | null;
  view: RunnerView;
}

/** Where a review action returns: this runner, the same photos and group pages. */
function PlaceFields({ place }: { place: Place }) {
  const page = (value: number) => (value > 1 ? String(value) : null);
  return (
    <>
      <Hidden name="organizationId" value={place.orgId} />
      <Hidden name="eventId" value={place.eventId} />
      <Hidden name="runner" value={place.runnerId} />
      <Hidden name="cursor" value={place.cursor} />
      <Hidden name="wpage" value={page(place.wpage)} />
      <Hidden name="page" value={page(place.page)} />
      <Hidden name="opage" value={page(place.opage)} />
      <Hidden name="view" value={place.view === "all" ? "all" : null} />
    </>
  );
}

function MatchFields({ match }: { match: ReviewMatch }) {
  return (
    <>
      <Hidden name="matchId" value={match.id} />
      <Hidden name="returnMatchId" value={match.id} />
      <Hidden name="expectedDecision" value={match.decision} />
      <Hidden name="reviewToken" value={match.reviewToken} />
    </>
  );
}

/** Fixing a misread bib, in place of the photo's buttons. */
function FixBib({ place, match, reading, cancelHref }: { place: Place; match: ReviewMatch; reading: BibReading; cancelHref: string }) {
  return (
    <form className="hm-rv-fix" action={correctBib}>
      <PlaceFields place={place} />
      <Hidden name="detectedBibId" value={reading.id} />
      <Hidden name="returnMatchId" value={match.id} />
      <Hidden name="correctionToken" value={reading.correctionToken} />
      <input type="hidden" name="expectedCorrectedBibNumber" value={reading.correctedBibNumber ?? ""} />
      <p>
        Read from the photo as <strong className="hm-rv-bibtxt">{reading.bibCandidate}</strong>. Type the bib the photo really
        shows; the photo moves to that runner and its matches are re-checked.
      </p>
      <label className="hm-rv-field">
        <span>Correct bib</span>
        <input name="correctedBibNumber" required maxLength={32} pattern="[A-Za-z0-9][A-Za-z0-9\-]*" autoComplete="off" autoFocus />
      </label>
      <label className="hm-rv-field">
        <span>Note <span className="hm-rv-opt">(optional)</span></span>
        <input name="reason" maxLength={500} autoComplete="off" />
      </label>
      <div className="hm-rv-acts">
        <button type="submit" className="hm-btn hm-btn--secondary hm-btn--small hm-rv-app">Save the bib</button>
        <Link className="hm-rv-plain" href={cancelHref}>Cancel<LinkPending /></Link>
      </div>
    </form>
  );
}

function Pager({ label, unit, page, size, total, inBatch, href }: {
  label: string;
  unit: string;
  page: number;
  size: number;
  total: number;
  inBatch: boolean;
  href: (page: number) => string;
}) {
  const pages = Math.ceil(total / size);
  if (pages <= 1 && !inBatch) return null;
  const from = Math.min((page - 1) * size + 1, total);
  const to = Math.min(page * size, total);
  return (
    <nav className="hm-rv-pager" aria-label={label}>
      <span>{unit} {from} to {to} of {total}{inBatch ? " in this batch" : ""}</span>
      {pages > 1 ? (
        <span className="hm-rv-pager__btns">
          {page > 1 ? <Link className="hm-rv-plain" href={href(page - 1)}>Previous<LinkPending /></Link> : null}
          {page < pages ? <Link className="hm-rv-plain" href={href(page + 1)}>Next<LinkPending /></Link> : null}
        </span>
      ) : null}
    </nav>
  );
}

/**
 * P4-013, redrawn for P6-027 (round 23): one runner's matched photos grouped by what the
 * organizer must do. Waiting for you (numbers read off a person, and matches that no longer
 * stand on their own): each photo large with what was read and how sure the reading was, then
 * Approve, Reject, Fix the bib and a note. Matched to the runner (shown straight away or
 * approved) and Not shown to the runner (rejected, hidden by the runner, removed, out of date,
 * no longer matching) as tiles. The runner's matches load up to 100 at a time; each group pages
 * on its own. History opens one match through ?history=. Owner and admin only.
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
  const pages = parseRunnerPages(query);
  const correctId = parseUuid(query.correct);
  const historyId = parseUuid(query.history);
  const base = `/dashboard/o/${org.id}/events/${event.id}/review`;
  const back = runnerListHref(base, view);
  const backLabel = view === "all" ? "All runners" : "Waiting for you";
  const retryBusy = busyRetrier();

  const [summary, batch] = await Promise.all([
    load(retryBusy(() => client.get<MatchRunnerPage>(matchRunnersPath(event.id), { registrationId: runnerId, limit: "1" }))),
    load(
      retryBusy(() => client.get<MatchPage>(matchesPath(event.id), { registrationId: runnerId, limit: RUNNER_MATCH_BATCH, cursor })),
    ),
  ]);
  const runner = summary.items[0];
  // Defence in depth: only this runner's matches, whatever the API returned.
  const all = batch.items.filter((m) => m.registrationId === runnerId);
  if (!runner && all.length === 0 && !cursor) {
    return (
      <div className="hm hm-rv">
        <Link className="hm-rv-back" href={back}>{ICONS.back}{backLabel}<LinkPending /></Link>
        <div className="hm-rv-empty">
          <h3>No photos for this runner</h3>
          <p>No photos are matched to this runner yet.</p>
        </div>
      </div>
    );
  }

  const groups = groupMatches(all);
  const slice = <T,>(items: T[], size: number, page: number) => items.slice((page - 1) * size, page * size);
  const waiting = slice(groups.waiting, WAITING_PAGE_SIZE, pages.wpage);
  const matched = slice(groups.matched, RUNNER_PHOTO_PAGE_SIZE, pages.page);
  const off = slice(groups.off, RUNNER_PHOTO_PAGE_SIZE, pages.opage);
  const onScreen = [...waiting, ...matched, ...off];

  const watched = watchFailures(client);
  const thumbs = await thumbnailUrls(watched.client, event.id, onScreen.map((m) => m.photoId), retryBusy);
  const previewsFailed = onScreen.length > 0 && watched.failed();

  // What was read in each waiting photo (the reading is what to check), and the one being fixed.
  // A correction link can outlive its detection: the page shows without the form then.
  const reads = new Map<string, BibReading>();
  const wanted = new Set(waiting.flatMap((m) => (m.sourceKind === "bib" && parseUuid(m.detectedBibId) ? [m.detectedBibId!] : [])));
  if (correctId) wanted.add(correctId);
  for (const detectionId of wanted) {
    try {
      reads.set(detectionId, await retryBusy(() => client.get<BibReading>(`/v1/organizer/events/${event.id}/detected-bibs/${detectionId}`)));
    } catch {
      // Reading unavailable; the photo still shows.
    }
  }
  const correction = correctId ? reads.get(correctId) ?? null : null;
  const correctionMatch = correction ? onScreen.find((m) => m.detectedBibId === correction.id && tileActions(m, matchState(m), true).fix) : undefined;

  // One match's history, opened through ?history=.
  const historyMatch = historyId ? onScreen.find((m) => m.id === historyId) : undefined;
  let history: MatchHistoryPage | null = null;
  if (historyMatch) {
    try {
      history = await retryBusy(() => client.get<MatchHistoryPage>(`/v1/organizer/events/${event.id}/matches/${historyId}/history`));
    } catch {
      history = null;
    }
  }

  const place: Place = { orgId: org.id, eventId: event.id, runnerId, cursor, view, ...pages };
  const here = (extra: { correct?: string | null; history?: string | null; anchor?: string | null; wpage?: number; page?: number; opage?: number } = {}) =>
    runnerHref(base, runnerId, { view, cursor, ...pages, correct: correctId, history: historyId, ...extra });
  const nextCursor = parseUuid(batch.nextCursor);
  const moreBatches = Boolean(cursor || nextCursor);
  const note = runner ? registrationNote(runner.registrationStatus) : null;
  const runnerActive = !runner || runner.registrationStatus === "active";
  const fullName = runner?.displayName?.trim() || null;
  const first = firstName(runner?.displayName);
  const who = first ?? "this runner";
  const flash = reviewFlash(query, fullName);
  const large = (photoId: string) => reviewPhotoHref(org.id, event.id, photoId, "watermarked_preview");
  const fixHref = (match: ReviewMatch) => here({ correct: match.detectedBibId, history: null, anchor: `match-${match.id}` });
  const closeHref = (match: ReviewMatch) => here({ correct: null, history: null, anchor: `match-${match.id}` });
  let limeUsed = false;

  const tile = (match: ReviewMatch) => {
    const state = matchState(match);
    const tag = tileTag(match, state);
    const actions = tileActions(match, state, runnerActive);
    const editing = correctionMatch?.id === match.id ? correction : null;
    const reviewed = match.decision === "approved" || (match.decision === "rejected" && Boolean(match.reviewedAt));
    const isOff = tag.tone === "off";
    return (
      <li key={match.id} id={`match-${match.id}`} className={`hm-rv-tile${isOff ? " is-off" : ""}`}>
        <a className="hm-rv-tile__img" href={large(match.photoId)} target="_blank" rel="noopener noreferrer">
          {thumbs.has(match.photoId) ? (
            // eslint-disable-next-line @next/next/no-img-element
            <img src={thumbs.get(match.photoId)!} alt="" loading="eager" referrerPolicy="no-referrer" />
          ) : (
            <span className="hm-rv-noimg">No preview yet</span>
          )}
          <span className="visually-hidden">Open the large preview (new tab)</span>
        </a>
        <span className="hm-rv-tile__meta">
          <span className={`hm-rv-tag hm-rv-tag--${tag.tone}`}>{tag.label}</span>
          <span className="hm-rv-tile__how">{match.sourceKind === "face" ? ICONS.face : ICONS.bib}{foundByLabel(match.sourceKind)}</span>
        </span>
        {state.hint ? <p className="hm-rv-tile__hint">{state.hint}</p> : null}
        {tag.unpublished ? <p className="hm-rv-tile__warn">The photo isn’t published, so the runner can’t see it.</p> : null}
        {reviewed ? (
          historyMatch?.id === match.id ? (
            <div className="hm-rv-hist">
              <Link className="hm-rv-link hm-rv-hist__toggle" href={closeHref(match)}>Hide history<LinkPending /></Link>
              {history ? (
                <ol>
                  {historyNewestFirst(history.items).map((entry) => {
                    const line = historyLine(entry);
                    return (
                      <li key={entry.id}>
                        <span>{historyTime(entry.recordedAt, event.timezoneName)}</span> {line.label}
                        {line.note ? `: “${line.note}”` : ""}
                      </li>
                    );
                  })}
                </ol>
              ) : (
                <p className="hm-rv-tile__hint">The history couldn’t load just now. Refresh to try again.</p>
              )}
            </div>
          ) : (
            <Link className="hm-rv-link hm-rv-hist__toggle" href={here({ correct: null, history: match.id, anchor: `match-${match.id}` })}>
              History
              <LinkPending />
            </Link>
          )
        ) : null}
        {editing ? (
          <FixBib place={place} match={match} reading={editing} cancelHref={closeHref(match)} />
        ) : actions.reject || actions.undo || actions.fix ? (
          <form className="hm-rv-review" action={reviewMatch}>
            <PlaceFields place={place} />
            <MatchFields match={match} />
            <div className="hm-rv-acts">
              {actions.reject ? <button type="submit" name="action" value="reject" className="hm-rv-plain hm-rv-row">Reject</button> : null}
              {actions.undo ? <button type="submit" name="action" value="reset" className="hm-rv-plain hm-rv-row">Undo</button> : null}
              {actions.fix ? <Link className="hm-rv-plain hm-rv-row" href={fixHref(match)}>Fix the bib<LinkPending /></Link> : null}
            </div>
          </form>
        ) : null}
      </li>
    );
  };

  const card = (match: ReviewMatch) => {
    const actions = tileActions(match, matchState(match), runnerActive);
    const editing = correctionMatch?.id === match.id ? correction : null;
    const reading = match.detectedBibId ? reads.get(match.detectedBibId) : undefined;
    const lime = actions.approve && !editing && !limeUsed;
    if (lime) limeUsed = true;
    return (
      <li key={match.id} id={`match-${match.id}`} className="hm-rv-card">
        <figure className="hm-rv-card__img">
          {thumbs.has(match.photoId) ? (
            // eslint-disable-next-line @next/next/no-img-element
            <img src={thumbs.get(match.photoId)!} alt="The matched race photo" loading="eager" referrerPolicy="no-referrer" />
          ) : (
            <span className="hm-rv-noimg">No preview yet</span>
          )}
        </figure>
        <div className="hm-rv-card__body">
          <span className="hm-rv-tag hm-rv-tag--wait">Waiting for you</span>
          {match.sourceKind === "face" ? (
            <>
              <p className="hm-rv-card__read">{ICONS.face}<span>Found by face, but the match no longer stands on its own.</span></p>
              <p className="hm-rv-card__why">Reject it if this isn’t {who}. Face matches can’t be approved by hand.</p>
            </>
          ) : match.sourceKind === "manual" ? (
            <>
              <p className="hm-rv-card__read">{ICONS.face}<span>Added by staff.</span></p>
              <p className="hm-rv-card__why">Approve only if this is {who}.</p>
            </>
          ) : (
            <>
              <p className="hm-rv-card__read">
                {ICONS.bib}
                {reading ? (
                  <span>Read as <strong className="hm-rv-bibtxt">{reading.correctedBibNumber ?? reading.bibCandidate}</strong>, not found on a person</span>
                ) : (
                  <span>Found by bib, not found on a person</span>
                )}
              </p>
              {reading ? <p className="hm-rv-card__meta">{confidenceLine(reading)}</p> : null}
              <p className="hm-rv-card__why">The number may be on a banner, a sign or someone else. Approve only if this is {who}.</p>
            </>
          )}
          <a className="hm-rv-link hm-rv-big" href={large(match.photoId)} target="_blank" rel="noopener noreferrer">
            {ICONS.open}Open the large preview<span className="visually-hidden"> (new tab)</span>
          </a>
          {editing ? (
            <FixBib place={place} match={match} reading={editing} cancelHref={closeHref(match)} />
          ) : (
            <form className="hm-rv-review" action={reviewMatch}>
              <PlaceFields place={place} />
              <MatchFields match={match} />
              <div className="hm-rv-acts">
                {actions.approve ? (
                  <button
                    type="submit"
                    name="action"
                    value="approve"
                    className={`hm-btn hm-btn--small hm-rv-app ${lime ? "hm-btn--primary" : "hm-rv-ink"}`}
                  >
                    {ICONS.check}
                    {first ? `Approve, this is ${first}` : "Approve"}
                  </button>
                ) : null}
                <button type="submit" name="action" value="reject" className="hm-rv-plain">Reject</button>
                {actions.fix ? <Link className="hm-rv-plain" href={fixHref(match)}>Fix the bib<LinkPending /></Link> : null}
              </div>
              <details className="hm-rv-fold">
                <summary>
                  <span className="hm-rv-ico--closed">{ICONS.plus}</span>
                  <span className="hm-rv-ico--open">{ICONS.minus}</span>
                  Add a note
                </summary>
                <label className="hm-rv-field">
                  <span className="visually-hidden">Note for the match history</span>
                  <input name="reason" maxLength={500} placeholder="Why? (optional)" autoComplete="off" />
                </label>
              </details>
            </form>
          )}
        </div>
      </li>
    );
  };

  return (
    <div className="hm hm-rv">
      <div>
        <Link className="hm-rv-back" href={back}>{ICONS.back}{backLabel}<LinkPending /></Link>
        <div className="hm-rv-rhead">
          <span className="hm-rv-bib hm-rv-bib--big">
            <small>Bib</small>
            <span className="visually-hidden"> </span>
            {runner?.bibNumber ?? "?"}
          </span>
          <div className="hm-rv-rhead__main">
            <h2>
              {runner ? runnerName(runner) : "Runner"}
              {note ? <span className="hm-rv-tag hm-rv-tag--off">{note}</span> : null}
            </h2>
            {runner ? <p className="hm-rv-counts"><RunnerCounts runner={runner} photos /></p> : null}
          </div>
          <div className="hm-rv-rhead__acts">
            <BibFind action={base} view={view} value="" />
          </div>
        </div>
      </div>

      {flash.notice ? <p className="flash notice" role="status">{flash.notice}</p> : null}
      {flash.error ? <p className="flash error" role="alert">{flash.error}</p> : null}
      {note ? (
        <p className="hm-rv-alert" role="status">
          {ICONS.warn}
          <span>This runner is {note.toLowerCase()} on the roster, so their photos can’t be approved. You can still reject them.</span>
        </p>
      ) : null}
      {correctId && !correctionMatch ? (
        <p className="flash error" role="status">
          That photo is not on this page any more. <Link className="hm-rv-link" href={here({ correct: null })}>Close<LinkPending /></Link>
        </p>
      ) : null}
      {previewsFailed ? (
        <p className="flash error" role="status">Previews couldn’t load just now. Refresh to see the photos before you decide.</p>
      ) : null}

      <div className="hm-rv-cols">
        <div className="hm-rv-main">
          {all.length === 0 ? (
            <div className="hm-rv-empty">
              <h3>No more photos</h3>
              <p>You have reached the end of this runner’s photos.</p>
              <Link className="hm-rv-plain" href={runnerHref(base, runnerId, { view })}>Back to the first photos<LinkPending /></Link>
            </div>
          ) : (
            <>
              {groups.waiting.length === 0 ? (
                <div className="hm-rv-empty">
                  <h3>Nothing waiting for {fullName ?? "this runner"}</h3>
                  <p>Every photo matched to this runner is either shown to them or set aside.</p>
                </div>
              ) : (
                <section className="hm-rv-grp" aria-labelledby="rv-g-wait">
                  <div className="hm-rv-grp__head">
                    <h2 id="rv-g-wait">Waiting for you</h2>
                    <span className="hm-rv-grp__n">{groups.waiting.length}</span>
                  </div>
                  <div className="hm-rv-lhead">
                    <p className="hm-rv-note">{first ?? "The runner"} doesn’t see these until you approve them.</p>
                    <Pager label="Waiting photo pages" unit="Waiting" page={pages.wpage} size={WAITING_PAGE_SIZE} total={groups.waiting.length} inBatch={moreBatches} href={(wpage) => here({ wpage, correct: null, history: null })} />
                  </div>
                  <ul className="hm-rv-cards">{waiting.map(card)}</ul>
                </section>
              )}

              {groups.matched.length > 0 ? (
                <section className="hm-rv-grp" aria-labelledby="rv-g-with">
                  <div className="hm-rv-grp__head">
                    <h2 id="rv-g-with">Matched to {first ?? "this runner"}</h2>
                    <span className="hm-rv-grp__n">{groups.matched.length}</span>
                  </div>
                  <div className="hm-rv-lhead">
                    <p className="hm-rv-note">
                      Shown straight away or approved; the runner sees each once it is published. Reject any that isn’t them, or fix a
                      misread bib.
                    </p>
                    <Pager label="Matched photo pages" unit="Photos" page={pages.page} size={RUNNER_PHOTO_PAGE_SIZE} total={groups.matched.length} inBatch={moreBatches} href={(page) => here({ page, correct: null, history: null })} />
                  </div>
                  <ul className="hm-rv-tiles">{matched.map(tile)}</ul>
                </section>
              ) : null}

              {groups.off.length > 0 ? (
                <section className="hm-rv-grp hm-rv-grp--quiet" aria-labelledby="rv-g-off">
                  <div className="hm-rv-grp__head">
                    <h2 id="rv-g-off">Not shown to {first ?? "this runner"}</h2>
                    <span className="hm-rv-grp__n">{groups.off.length}</span>
                  </div>
                  <div className="hm-rv-lhead">
                    <p className="hm-rv-note">Rejected, hidden by the runner, removed, or being re-checked after a roster or bib change.</p>
                    <Pager label="Photos not shown pages" unit="Photos" page={pages.opage} size={RUNNER_PHOTO_PAGE_SIZE} total={groups.off.length} inBatch={moreBatches} href={(opage) => here({ opage, correct: null, history: null })} />
                  </div>
                  <ul className="hm-rv-tiles">{off.map(tile)}</ul>
                </section>
              ) : null}
            </>
          )}

          {moreBatches ? (
            <nav className="hm-rv-lhead" aria-label="Match batches">
              <p className="hm-rv-note">
                This runner has more than {RUNNER_MATCH_BATCH} matches. The next batch loads after this one; waiting photos always come
                first in a batch.
              </p>
              <span className="hm-rv-pager__btns">
                {cursor ? <Link className="hm-rv-plain" href={runnerHref(base, runnerId, { view })}>First batch<LinkPending /></Link> : null}
                {nextCursor ? (
                  <Link className="hm-rv-plain" href={runnerHref(base, runnerId, { view, cursor: nextCursor })}>
                    Next {RUNNER_MATCH_BATCH} matches
                    <LinkPending />
                  </Link>
                ) : null}
              </span>
            </nav>
          ) : null}
        </div>

        <div className="hm-rv-side">
          <section className="hm-rv-aside" aria-labelledby="rv-key-title">
            <h2 id="rv-key-title">What each choice does</h2>
            <dl className="hm-rv-key">
              <div><dt>Approve</dt><dd>The runner sees the photo, and can buy or download it as the gallery mode allows, once it is published.</dd></div>
              <div><dt>Reject</dt><dd>The runner doesn’t see it. Use it when the photo isn’t them.</dd></div>
              <div><dt>Undo</dt><dd>Puts an approved or rejected photo back to how matching left it.</dd></div>
              <div><dt>Fix the bib</dt><dd>When the number was misread, including on photos already shown. The photo moves to the runner with the bib you type, and its matches are re-checked.</dd></div>
              <div><dt>Notes</dt><dd>A note on Approve, Reject or Undo is kept in the photo’s match history; a note on Fix the bib is kept with the reading.</dd></div>
            </dl>
          </section>
        </div>
      </div>
    </div>
  );
}
