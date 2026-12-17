import Link from "next/link";
import { LinkPending } from "../../../../../../../components/LinkPending.tsx";
import { Flash, type SearchParams } from "../../../../../../../components/Flash.tsx";
import { parseUuid } from "../../../../../../../lib/ids.ts";
import {
  LIBRARY_PAGE_SIZE,
  clockTime,
  count,
  dayAndTime,
  emptyNote,
  formatPixels,
  formatSize,
  libraryHref,
  pageRange,
  parsePageNumber,
  photoTimes,
  standFigures,
  tabNote,
} from "../../../../../../../lib/library-page.ts";
import {
  DELETE_ALL_PHRASE,
  PUBLICATION_STATUSES,
  libraryPath,
  publicationFilter,
  publicationLabel,
  reviewPhotoHref,
  shouldRequestThumbnail,
  thumbnailBatch,
  type LibraryPage,
  type PipelineProgress,
} from "../../../../../../../lib/photo-library.ts";
import { roleAllows } from "../../../../../../../lib/roles.ts";
import { load, requireEvent } from "../../../../../../../server/staff.ts";
import { deleteAllEventPhotos } from "./actions.ts";
import { PhotoLibrary, type LibraryTile } from "./PhotoLibrary.tsx";
import "./library.css";

const UploadIcon = () => (
  <svg className="hm-lib-ico" viewBox="0 0 20 20" aria-hidden="true"><path d="M10 14V4M6 8l4-4 4 4M4 16h12" /></svg>
);

/**
 * P6-026, built from the approved round 22 boards (StaffEventLibrary*), with the owner's
 * 17 December 2026 fee update: no plan line and no plan or allowance warnings. Where the photos
 * stand, the status tabs, then 48 photos a page with one action bar and the opened photo's
 * details beside them. Owners and admins only (the review capability), as before.
 */
export default async function PhotosPage({
  params,
  searchParams,
}: {
  params: Promise<{ orgId: string; eventId: string }>;
  searchParams: Promise<SearchParams>;
}) {
  const { orgId, eventId } = await params;
  const { client, org, event } = await requireEvent(orgId, eventId, "review");
  const query = await searchParams;
  const filter = publicationFilter(query.status);
  const after = parseUuid(query.after);
  const pageNumber = parsePageNumber(query.page, after !== null);
  const api = `/v1/organizer/events/${event.id}`;
  const [page, progress] = await Promise.all([
    load(client.get<LibraryPage>(libraryPath(event.id), { limit: LIBRARY_PAGE_SIZE, publicationStatus: filter, after })),
    load(client.get<PipelineProgress>(`${api}/pipeline-progress`)),
  ]);
  const readAt = new Date();
  // P6-014: one batch request for the page's thumbnails; failed photos are not requested.
  // A request that fails (busy or unreachable) means the page can't tell which photos are ready.
  const thumbs = await thumbnailBatch(client, event.id, page.items.filter(shouldRequestThumbnail).map((photo) => photo.id));
  const previewsFailed = thumbs.failed;
  const base = `/dashboard/o/${org.id}/events/${event.id}/photos`;
  const tz = event.timezoneName;
  const filterHref = (status: string | null, cursor?: string, number?: number) =>
    libraryHref(base, { status, after: cursor, page: number });
  const nextCursor = parseUuid(page.nextCursor);
  const stand = standFigures(progress);
  const note = tabNote(filter);
  const canUpload = roleAllows(org.role, "upload");

  const tiles: LibraryTile[] = page.items.map((photo) => {
    const times = photoTimes(photo.capturedAt, tz);
    const thumb = thumbs.urls.get(photo.id) ?? null;
    return {
      id: photo.id,
      status: photo.publicationStatus,
      thumb,
      ready: thumb !== null,
      time: times.tile,
      label: times.label,
      alt: times.alt,
      taken: times.taken,
      uploaded: dayAndTime(photo.uploadedAt, tz) ?? "Unknown",
      since: dayAndTime(photo.publishedAt, tz),
      size: formatSize(photo.byteSize),
      pixels: formatPixels(photo.widthPx, photo.heightPx),
      largeHref: reviewPhotoHref(org.id, event.id, photo.id, "watermarked_preview"),
    };
  });

  const range = pageRange(pageNumber, page.items.length);
  const pager =
    after || nextCursor ? (
      <div className="hm-lib-pager">
        <span>{range ?? `${count(page.items.length)} photos on this page`}</span>
        <span className="hm-lib-pager__btns">
          {after ? <Link className="hm-lib-btn" href={filterHref(filter)}>First page<LinkPending /></Link> : null}
          {nextCursor ? (
            <Link className="hm-lib-btn" href={filterHref(filter, nextCursor, pageNumber ? pageNumber + 1 : undefined)}>
              Next page<LinkPending />
            </Link>
          ) : null}
        </span>
      </div>
    ) : range ? (
      <div className="hm-lib-pager"><span>{range}</span></div>
    ) : null;

  const key = (
    <section className="hm-lib-key" aria-labelledby="hm-lib-key-title">
      <h2 id="hm-lib-key-title">What the statuses mean</h2>
      <dl>
        <div><dt>Hidden</dt><dd>Where new photos arrive. Runners don’t see it.</dd></div>
        <div><dt>In review</dt><dd>Set aside for a second look. Runners don’t see it either.</dd></div>
        <div>
          <dt>Published</dt>
          <dd>A runner matched to it, by bib or face, can see it, and buy or download it as the gallery mode allows. Only photos with a preview can be published.</dd>
        </div>
        <div>
          <dt>Taking one back</dt>
          <dd>Hiding a published photo, or moving it to review, also stops runners who already have it, bought or free, from downloading it until it is published again.</dd>
        </div>
      </dl>
    </section>
  );

  const deleteAll =
    page.items.length > 0 || filter || after ? (
      <details className="hm-lib-fold">
        <summary>
          <svg className="hm-lib-ico hm-lib-ico--closed" viewBox="0 0 20 20" aria-hidden="true"><path d="M10 4v12M4 10h12" /></svg>
          <svg className="hm-lib-ico hm-lib-ico--open" viewBox="0 0 20 20" aria-hidden="true"><path d="M4 10h12" /></svg>
          Delete every photo in this event
        </summary>
        <form action={deleteAllEventPhotos} className="hm-lib-fold__body">
          <input type="hidden" name="organizationId" value={org.id} />
          <input type="hidden" name="eventId" value={event.id} />
          <p>
            Deletes every photo in {event.name}, whatever its status or page, for good. Runners who had photos lose them.
            Large events are deleted in rounds; if some remain, run it again.
          </p>
          <label className="hm-lib-field">
            <span>Type <code>{DELETE_ALL_PHRASE}</code> to confirm</span>
            <input name="confirmDeleteAll" autoComplete="off" required pattern={DELETE_ALL_PHRASE} />
          </label>
          <div><button type="submit" className="hm-lib-btn hm-lib-btn--danger">Delete every photo</button></div>
        </form>
      </details>
    ) : null;

  const empty = page.items.length === 0 ? emptyNote(filter, after !== null) : null;

  return (
    <div className="hm hm-lib">
      <div className="hm-lib-head">
        <p className="hm-lib-head__lede">
          Every photo accepted for {event.name}. Runners see a photo only once it is published and matched to them.
        </p>
        {canUpload ? (
          <Link className="hm-btn hm-btn--secondary hm-btn--small hm-lib-head__upload" href={`/dashboard/o/${org.id}/events/${event.id}/upload`}>
            <UploadIcon />Upload photos<LinkPending />
          </Link>
        ) : null}
      </div>

      <section className="hm-lib-stand" aria-labelledby="hm-lib-stand-title">
        <h2 id="hm-lib-stand-title" className="visually-hidden">Where the photos stand</h2>
        <ul className="hm-lib-stand__row">
          <li>
            <span className="hm-lib-stand__n">{count(stand.live)}</span>
            <span className="hm-lib-stand__what">Live for runners</span>
            <span className="hm-lib-stand__then">Runners matched to them can see them.</span>
          </li>
          <li className="hm-lib-stand__key">
            <span className="hm-lib-stand__n">{count(stand.notPublished)}</span>
            <span className="hm-lib-stand__what">Not published</span>
            <span className="hm-lib-stand__then">Hidden or in review. Nothing goes live by itself.</span>
          </li>
          <li className="hm-lib-stand__proc">
            <p>
              {stand.processing > 0 ? (
                <><strong>{count(stand.processing)}</strong> still processing: previews, bib reading or face search.</>
              ) : (
                "Nothing is still processing."
              )}
              {stand.failed > 0 ? <> A processing step failed on <strong className="hm-lib-bad">{count(stand.failed)}</strong>.</> : null}
            </p>
            <p>A photo can be published once its preview is ready, even while the rest runs.</p>
          </li>
        </ul>
        <p className="hm-lib-stand__foot">
          {count(stand.accepted)} {stand.accepted === 1 ? "photo" : "photos"} accepted in all. Counts are from {clockTime(readAt, tz)} and update when you reload.
        </p>
      </section>

      <section className="hm-lib-photos" aria-labelledby="hm-lib-photos-title">
        <h2 id="hm-lib-photos-title" className="visually-hidden">Photos</h2>
        <nav aria-label="Show photos by status">
          <ul className="hm-lib-tabs">
            <li><Link href={filterHref(null)} aria-current={filter === null ? "page" : undefined}>All<LinkPending /></Link></li>
            {PUBLICATION_STATUSES.map((status) => (
              <li key={status}>
                <Link href={filterHref(status)} aria-current={filter === status ? "page" : undefined}>
                  {publicationLabel(status)}
                  {status === "published" ? <span className="hm-lib-tabs__n">{count(stand.live)}</span> : null}
                  <LinkPending />
                </Link>
              </li>
            ))}
          </ul>
        </nav>
        {note ? <p className="hm-lib-tabs__note">{note}</p> : null}
        <Flash params={query} />
        {previewsFailed && page.items.length > 0 ? (
          <p className="flash error" role="status">Previews couldn’t load just now. Refresh the page to try again.</p>
        ) : null}
        {empty ? (
          <div className="hm-lib-lib">
            <div className="hm-lib-main">
              <div className="hm-lib-note">
                <h3>{empty.title}</h3>
                <p>{empty.body}</p>
                {empty.upload && canUpload ? (
                  <div>
                    <Link className="hm-btn hm-btn--secondary hm-btn--small" href={`/dashboard/o/${org.id}/events/${event.id}/upload`}>
                      <UploadIcon />Upload photos<LinkPending />
                    </Link>
                  </div>
                ) : null}
                {empty.first ? (
                  <div><Link className="hm-lib-btn" href={filterHref(filter)}>First page<LinkPending /></Link></div>
                ) : null}
              </div>
            </div>
            <div className="hm-lib-side">
              {key}
              {deleteAll}
            </div>
          </div>
        ) : (
          <PhotoLibrary
            // A fresh selection whenever the page's photos or their statuses change (after an action).
            key={tiles.map((tile) => `${tile.id}:${tile.status}`).join()}
            tiles={tiles}
            previewsFailed={previewsFailed}
            view={{ organizationId: org.id, eventId: event.id, status: filter, after, page: after ? pageNumber : null }}
            pager={pager}
            side={<>{key}{deleteAll}</>}
          />
        )}
      </section>
    </div>
  );
}
