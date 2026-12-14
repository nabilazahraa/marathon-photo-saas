import Link from "next/link";
import { LinkPending } from "../../../../../../../components/LinkPending.tsx";
import { redirect } from "next/navigation";
import { Flash, type SearchParams } from "../../../../../../../components/Flash.tsx";
import {
  MAX_RUNNER_PAGE,
  RUNNER_PAGE_SIZE,
  matchRunnersPath,
  parsePage,
  parseRunnerView,
  plural,
  registrationNote,
  runnerHref,
  runnerListHref,
  runnerListQuery,
  runnerName,
  type MatchRunnerPage,
} from "../../../../../../../lib/match-review.ts";
import { parseUuid } from "../../../../../../../lib/ids.ts";
import { busyRetrier, parseBibSearch, registrationByBibPath } from "../../../../../../../lib/photo-library.ts";
import { reviewThumbnails } from "../../../../../../../server/review-thumbs.ts";
import { load, requireEvent } from "../../../../../../../server/staff.ts";

/**
 * P4-013: match review grouped by runner. Runners with photo matches, in bib number order,
 * each with a few thumbnails and what is waiting for the organizer. "Waiting for you" (numbers
 * read off a person, such as on a banner) is the default view. Each runner opens on their own
 * page with every matched photo and the review buttons. A bib search goes straight to that
 * runner's page.
 */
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
  const base = `/dashboard/o/${org.id}/events/${event.id}/review`;
  const view = parseRunnerView(query);
  const page = parsePage(query);
  // One retry budget for the whole render.
  const retryBusy = busyRetrier();

  const rawBib = typeof query.bib === "string" ? query.bib : "";
  const bib = parseBibSearch(rawBib);
  if (bib) {
    const found = await load(
      retryBusy(() =>
        client.get<{ items: { id: string; status: string }[] }>(registrationByBibPath(event.id), { bibNumber: bib }),
      ),
    );
    // Prefer the active registration if a withdrawn one shares the bib.
    const runner = found.items.find((r) => r.status === "active") ?? found.items[0];
    const runnerId = parseUuid(runner?.id);
    if (runnerId) redirect(runnerHref(base, runnerId, { view }));
  }

  const list = await load(retryBusy(() => client.get<MatchRunnerPage>(matchRunnersPath(event.id), runnerListQuery(view, page))));
  const thumbs = await reviewThumbnails(
    client,
    event.id,
    list.items.flatMap((runner) => runner.samplePhotoIds),
    retryBusy,
  );
  const first = list.total === 0 ? 0 : list.offset + 1;
  const last = list.offset + list.items.length;
  const hasNext = list.offset + RUNNER_PAGE_SIZE < list.total && page < MAX_RUNNER_PAGE;

  return (
    <>
      <Flash params={query} />
      <div className="review-head">
        <div>
          <h2 style={{ margin: 0 }}>Match review</h2>
          <p className="section-note" style={{ margin: "6px 0 0" }}>
            Photos matched to each runner, in bib order. Most are shown to runners straight away; the ones waiting for you
            need a quick check.
          </p>
        </div>
        <form method="get" action={base} className="review-search" role="search">
          <label htmlFor="bib-search" className="visually-hidden">Find a runner by bib number</label>
          {view === "all" ? <input type="hidden" name="view" value="all" /> : null}
          <input id="bib-search" name="bib" defaultValue={bib ?? rawBib} maxLength={32} placeholder="Find a bib, e.g. 0042" inputMode="text" />
          <button type="submit" className="secondary">Find</button>
        </form>
      </div>
      {rawBib && !bib ? <p className="flash error" role="alert">That is not a valid bib number.</p> : null}
      {bib ? (
        <p className="flash warning" role="status">
          No runner has bib <code>{bib}</code> in this event.
        </p>
      ) : null}

      <nav className="review-tabs" aria-label="Which runners">
        <Link href={runnerListHref(base, "waiting")} aria-current={view === "waiting" ? "page" : undefined}>
          Waiting for you
          <span className={`tab-count${list.waitingRunners > 0 ? " attention" : ""}`}>
            {list.waitingRunners}
            <span className="visually-hidden"> {list.waitingRunners === 1 ? "runner" : "runners"}</span>
          </span>
          <LinkPending />
        </Link>
        <Link href={runnerListHref(base, "all")} aria-current={view === "all" ? "page" : undefined}>
          All runners
          <span className="tab-count">
            {list.runnersWithMatches}
            <span className="visually-hidden"> {list.runnersWithMatches === 1 ? "runner" : "runners"}</span>
          </span>
          <LinkPending />
        </Link>
      </nav>
      <p className="review-tab-note">
        {view === "waiting"
          ? list.waitingMatches > 0
            ? `${plural(list.waitingMatches, "photo")} for ${plural(list.waitingRunners, "runner")}. Numbers read off a person, such as on a banner, wait for you before the runner sees them.`
            : null
          : `${plural(list.runnersWithMatches, "runner")} with matched photos, in bib order.`}
      </p>

      {list.outdatedMatches > 0 ? (
        <p className="flash notice" role="status">
          Some matches are being re-checked after a roster or bib change, so they show as out of date. Counts update in a few
          minutes; refresh to see them.
        </p>
      ) : null}

      {list.items.length === 0 ? (
        list.total > 0 ? (
          <div className="empty-state compact">
            <h3>No more runners</h3>
            <p>
              This page is past the end of the list. <Link href={runnerListHref(base, view)}>Back to the first page<LinkPending /></Link>
            </p>
          </div>
        ) : view === "waiting" && list.runnersWithMatches > 0 && list.outdatedMatches > 0 ? (
          <div className="empty-state compact">
            <h3>Re-checking matches</h3>
            <p>Nothing is waiting for you right now, but some matches are still being re-checked. Refresh in a few minutes.</p>
            <Link className="button button-outline" href={runnerListHref(base, "all")}>Browse all runners<LinkPending /></Link>
          </div>
        ) : view === "waiting" && list.runnersWithMatches > 0 ? (
          <div className="empty-state compact">
            <h3>You&apos;re all caught up</h3>
            <p>Nothing is waiting for you. Runners already see the photos matched to them.</p>
            <Link className="button button-outline" href={runnerListHref(base, "all")}>Browse all runners<LinkPending /></Link>
          </div>
        ) : (
          <div className="empty-state compact">
            <h3>No matches yet</h3>
            <p>Photos are matched to runners once they are uploaded and processed. Check back after uploading.</p>
          </div>
        )
      ) : (
        <ul className="runner-list">
          {list.items.map((runner) => {
            const note = registrationNote(runner.registrationStatus);
            const more = runner.photos - runner.samplePhotoIds.length;
            return (
              <li key={runner.registrationId}>
                <Link className="runner-row" href={runnerHref(base, runner.registrationId, { view })}>
                  <span className="runner-bib">
                    <small>Bib</small>
                    <span className="visually-hidden"> </span>
                    {runner.bibNumber}
                  </span>
                  <span className="runner-main">
                    <span className="runner-title">
                      {runnerName(runner)}
                      {note ? <span className="badge off">{note}</span> : null}
                    </span>
                    <span className="runner-counts">
                      <span>{plural(runner.photos, "photo")}</span>
                      {runner.waiting > 0 ? <span className="badge warn">{runner.waiting} waiting for you</span> : null}
                      {runner.shown > 0 ? <span className="count-quiet">{runner.shown} shown</span> : null}
                      {runner.rejected > 0 ? <span className="count-quiet">{runner.rejected} rejected</span> : null}
                      {runner.hiddenByRunner > 0 ? <span className="count-quiet">{runner.hiddenByRunner} hidden by runner</span> : null}
                      {runner.outdated > 0 ? <span className="count-quiet">{runner.outdated} out of date</span> : null}
                      {runner.noLongerMatching > 0 ? (
                        <span className="count-quiet">{runner.noLongerMatching} no longer {runner.noLongerMatching === 1 ? "matches" : "match"}</span>
                      ) : null}
                    </span>
                  </span>
                  <span className="thumb-strip" aria-hidden="true">
                    {runner.samplePhotoIds.map((photoId) =>
                      thumbs.has(photoId) ? (
                        <img key={photoId} src={thumbs.get(photoId)!} alt="" loading="eager" referrerPolicy="no-referrer" />
                      ) : (
                        <span key={photoId} className="thumb-placeholder" />
                      ),
                    )}
                    {more > 0 ? <span className="thumb-more">+{more}</span> : null}
                  </span>
                  <span className="runner-go" aria-hidden="true">›</span>
                  <LinkPending />
                </Link>
              </li>
            );
          })}
        </ul>
      )}

      {list.items.length > 0 && (page > 1 || hasNext) ? (
        <nav className="pager" aria-label="Runner pages">
          <span className="muted">
            Showing {first}–{last} of {list.total}
          </span>
          {page > 1 ? <Link className="button button-outline" href={runnerListHref(base, view, page - 1)}>Previous<LinkPending /></Link> : null}
          {hasNext ? <Link className="button button-outline" href={runnerListHref(base, view, page + 1)}>Next<LinkPending /></Link> : null}
        </nav>
      ) : null}
    </>
  );
}
