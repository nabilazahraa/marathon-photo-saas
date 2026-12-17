import Link from "next/link";
import { LinkPending } from "../../../../../../../components/LinkPending.tsx";
import { redirect } from "next/navigation";
import type { SearchParams } from "../../../../../../../components/Flash.tsx";
import {
  MAX_RUNNER_PAGE,
  RUNNER_PAGE_SIZE,
  matchRunnersPath,
  parsePage,
  parseRunnerView,
  plural,
  registrationNote,
  reviewFlash,
  runnerHref,
  runnerListHref,
  runnerListQuery,
  runnerName,
  watchFailures,
  type MatchRunnerPage,
} from "../../../../../../../lib/match-review.ts";
import { parseUuid } from "../../../../../../../lib/ids.ts";
import { busyRetrier, parseBibSearch, registrationByBibPath, thumbnailUrls } from "../../../../../../../lib/photo-library.ts";
import { load, requireEvent } from "../../../../../../../server/staff.ts";
import { BibFind, ICONS, RunnerCounts } from "./ReviewParts.tsx";
import "./review.css";

/**
 * P4-013, redrawn for P6-027 (round 23): match review grouped by runner. Where matching stands,
 * then the runners with photo matches in bib number order, each with a few thumbnails and what
 * is waiting for the organizer. "Waiting for you" (numbers read off a person, such as on a
 * banner) is the default view. Each runner opens on their own page with every matched photo and
 * the review buttons. A bib search goes straight to that runner's page. Owners and admins only.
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
  const watched = watchFailures(client);
  const samples = list.items.flatMap((runner) => runner.samplePhotoIds);
  const thumbs = await thumbnailUrls(watched.client, event.id, samples, retryBusy);
  const previewsFailed = samples.length > 0 && watched.failed();
  const first = list.total === 0 ? 0 : list.offset + 1;
  const last = list.offset + list.items.length;
  const hasNext = list.offset + RUNNER_PAGE_SIZE < list.total && page < MAX_RUNNER_PAGE;
  const flash = reviewFlash(query, null);
  const count = (n: number) => n.toLocaleString("en-GB");

  const pager =
    list.items.length > 0 && (page > 1 || hasNext) ? (
      <nav className="hm-rv-pager" aria-label="Runner pages">
        <span>Runners {first.toLocaleString("en-GB")} to {last.toLocaleString("en-GB")} of {list.total.toLocaleString("en-GB")}</span>
        <span className="hm-rv-pager__btns">
          {page > 1 ? <Link className="hm-rv-plain" href={runnerListHref(base, view, page - 1)}>Previous<LinkPending /></Link> : null}
          {hasNext ? <Link className="hm-rv-plain" href={runnerListHref(base, view, page + 1)}>Next<LinkPending /></Link> : null}
        </span>
      </nav>
    ) : null;

  return (
    <div className="hm hm-rv">
      <div className="hm-rv-head">
        <p className="hm-rv-lede">Photos matched to each runner. Most reach runners straight away; a number read off a person waits for you.</p>
        <BibFind action={base} view={view} value={bib ?? rawBib} />
      </div>
      {flash.notice ? <p className="flash notice" role="status">{flash.notice}</p> : null}
      {flash.error ? <p className="flash error" role="alert">{flash.error}</p> : null}
      {rawBib && !bib ? (
        <p className="flash error" role="alert">That isn’t a bib number. Use letters, numbers and dashes, as on the roster.</p>
      ) : null}
      {bib ? <p className="flash error" role="status">No runner has bib {bib} in this event.</p> : null}

      <section aria-labelledby="rv-stand-title">
        <h2 id="rv-stand-title" className="visually-hidden">Where matching stands</h2>
        <ul className="hm-rv-stand">
          <li className="is-key">
            <span className="hm-rv-stand__n">{count(list.waitingMatches)}</span>
            <span className="hm-rv-stand__what">Photos waiting for you</span>
            <span className="hm-rv-stand__then">For {plural(list.waitingRunners, "runner")}. Runners don’t see them until you approve.</span>
          </li>
          <li>
            <span className="hm-rv-stand__n">{count(list.runnersWithMatches)}</span>
            <span className="hm-rv-stand__what">Runners with matches</span>
            <span className="hm-rv-stand__then">By bib, face or staff, whatever has happened to them since.</span>
          </li>
          <li className="hm-rv-stand__proc">
            {list.outdatedMatches > 0 ? (
              <p>
                <strong>{count(list.outdatedMatches)}</strong> {list.outdatedMatches === 1 ? "match is" : "matches are"} being re-checked after a roster or bib
                change. Runners don’t see them until then; refresh in a few minutes.
              </p>
            ) : (
              <p>Nothing is being re-checked. After a roster or bib change, matches are re-checked and show as out of date for a few minutes.</p>
            )}
          </li>
        </ul>
      </section>

      <div className="hm-rv-cols">
        <section className="hm-rv-main" aria-labelledby="rv-runners-title">
          <h2 id="rv-runners-title" className="visually-hidden">Runners</h2>
          <nav aria-label="Which runners">
            <ul className="hm-rv-tabs">
              <li>
                <Link href={runnerListHref(base, "waiting")} aria-current={view === "waiting" ? "page" : undefined}>
                  Waiting for you
                  <span className={`hm-rv-tabs__n${list.waitingRunners > 0 ? " is-hot" : ""}`}>
                    {count(list.waitingRunners)}
                    <span className="visually-hidden"> {list.waitingRunners === 1 ? "runner" : "runners"}</span>
                  </span>
                  <LinkPending />
                </Link>
              </li>
              <li>
                <Link href={runnerListHref(base, "all")} aria-current={view === "all" ? "page" : undefined}>
                  All runners
                  <span className="hm-rv-tabs__n">
                    {count(list.runnersWithMatches)}
                    <span className="visually-hidden"> {list.runnersWithMatches === 1 ? "runner" : "runners"}</span>
                  </span>
                  <LinkPending />
                </Link>
              </li>
            </ul>
          </nav>

          {list.items.length === 0 ? (
            list.total > 0 ? (
              <div className="hm-rv-empty">
                <h3>No more runners</h3>
                <p>This page is past the end of the list.</p>
                <Link className="hm-rv-plain" href={runnerListHref(base, view)}>Back to the first page<LinkPending /></Link>
              </div>
            ) : view === "waiting" && list.runnersWithMatches > 0 && list.outdatedMatches > 0 ? (
              <div className="hm-rv-empty">
                <h3>Re-checking matches</h3>
                <p>Nothing is waiting for you right now, but some matches are still being re-checked. Refresh in a few minutes.</p>
                <Link className="hm-rv-plain" href={runnerListHref(base, "all")}>Browse all runners<LinkPending /></Link>
              </div>
            ) : view === "waiting" && list.runnersWithMatches > 0 ? (
              <div className="hm-rv-empty">
                <h3>You’re all caught up</h3>
                <p>Nothing is waiting for you. Runners already see the photos matched to them.</p>
                <Link className="hm-rv-plain" href={runnerListHref(base, "all")}>Browse all runners<LinkPending /></Link>
              </div>
            ) : (
              <div className="hm-rv-empty">
                <h3>No matches yet</h3>
                <p>Photos are matched to runners once they are uploaded and processed. Check back after uploading.</p>
                <Link className="hm-btn hm-btn--secondary hm-btn--small" href={`/dashboard/o/${org.id}/events/${event.id}/upload`}>Upload photos<LinkPending /></Link>
              </div>
            )
          ) : (
            <>
              <div className="hm-rv-lhead">
                <p className="hm-rv-note">
                  {view === "waiting"
                    ? `${plural(list.waitingMatches, "photo")} for ${plural(list.waitingRunners, "runner")}, in bib order. Open a runner to approve or reject their waiting photos.`
                    : `${plural(list.runnersWithMatches, "runner")} with matched photos, in bib order.`}
                </p>
                {pager}
              </div>
              {previewsFailed ? (
                <p className="flash error" role="status">Previews couldn’t load just now. Refresh to see the photos before you decide.</p>
              ) : null}
              {/* Its own scroll pane, so the page line above stays put; focusable so a keyboard can scroll it. */}
              <div className="hm-rv-pane" role="region" aria-label="Runners on this page; scroll to see them all" tabIndex={0}>
                <ul className="hm-rv-list">
                  {list.items.map((runner) => {
                    const note = registrationNote(runner.registrationStatus);
                    const more = runner.photos - runner.samplePhotoIds.length;
                    return (
                      <li key={runner.registrationId}>
                        <Link className={runner.waiting ? "hm-rv-runner is-wait" : "hm-rv-runner"} href={runnerHref(base, runner.registrationId, { view })}>
                          <span className="hm-rv-bib">
                            <small>Bib</small>
                            <span className="visually-hidden"> </span>
                            {runner.bibNumber}
                          </span>
                          <span className="hm-rv-runner__main">
                            <span className="hm-rv-runner__name">
                              {runnerName(runner)}
                              {note ? <span className="hm-rv-tag hm-rv-tag--off">{note}</span> : null}
                            </span>
                            <span className="hm-rv-counts">
                              <RunnerCounts runner={runner} />
                            </span>
                          </span>
                          <span className="hm-rv-ths" aria-hidden="true">
                            {runner.samplePhotoIds.map((photoId) => (
                              <span key={photoId} className="hm-rv-th">
                                {thumbs.has(photoId) ? (
                                  // eslint-disable-next-line @next/next/no-img-element
                                  <img src={thumbs.get(photoId)!} alt="" loading="eager" referrerPolicy="no-referrer" />
                                ) : null}
                              </span>
                            ))}
                            {more > 0 ? <span className="hm-rv-more">+{more.toLocaleString("en-GB")}</span> : null}
                          </span>
                          <span className="hm-rv-go">
                            {runner.waiting > 0 ? `Review ${runner.waiting.toLocaleString("en-GB")}` : "Open"}
                            {ICONS.next}
                          </span>
                          <LinkPending />
                        </Link>
                      </li>
                    );
                  })}
                </ul>
              </div>
            </>
          )}
        </section>

        <div className="hm-rv-side">
          <section className="hm-rv-aside" aria-labelledby="rv-how-title">
            <h2 id="rv-how-title">How photos reach runners</h2>
            <ul className="hm-rv-how">
              <li>{ICONS.bib}<div><strong>A bib read on the runner</strong><span>Shown to them straight away.</span></div></li>
              <li>{ICONS.face}<div><strong>Found by face</strong><span>Shown straight away, once face search is on for the event.</span></div></li>
              <li>{ICONS.warn}<div><strong>A number read off a person</strong><span>On a banner, sign or someone else. Waits for you.</span></div></li>
              <li>{ICONS.hand}<div><strong>The runner says “This isn’t me”</strong><span>Hidden from them. You can’t undo their choice.</span></div></li>
            </ul>
            <p className="hm-rv-aside__foot">A runner sees a matched photo only once it is published in the photo library.</p>
          </section>
        </div>
      </div>
    </div>
  );
}
