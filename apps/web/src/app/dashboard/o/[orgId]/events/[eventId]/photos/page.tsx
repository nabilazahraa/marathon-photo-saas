import Link from "next/link";
import { Flash, type SearchParams } from "../../../../../../../components/Flash.tsx";
import { statusTone } from "../../../../../../../components/format.ts";
import SelectAll from "../../../../../../../components/SelectAll.tsx";
import type { ApiClient } from "../../../../../../../lib/api-client.ts";
import { parseUuid } from "../../../../../../../lib/ids.ts";
import {
  DELETE_ALL_PHRASE,
  PUBLICATION_STATUSES,
  allowanceLabel,
  libraryPath,
  processingLabel,
  publicationFilter,
  publicationLabel,
  safeImageUrl,
  shouldRequestThumbnail,
  thumbnailPath,
  type LibraryPage,
  type LibraryPhoto,
  type PipelineProgress,
  type PreviewUrl,
} from "../../../../../../../lib/photo-library.ts";
import type { Usage } from "../../../../../../../lib/types.ts";
import { load, requireEvent } from "../../../../../../../server/staff.ts";
import { changePublication, deleteAllEventPhotos, deletePhotos } from "./actions.ts";

/**
 * Thumbnail URLs are minted one at a time: the preview-URL route holds a staff write
 * admission slot, so parallel minting could crowd out other staff writes. A missing or
 * not-yet-processed preview simply shows a placeholder.
 */
async function thumbnails(client: ApiClient, eventId: string, photos: LibraryPhoto[]) {
  const urls = new Map<string, string>();
  for (const photo of photos) {
    if (!shouldRequestThumbnail(photo)) continue;
    try {
      const preview = await client.get<PreviewUrl>(thumbnailPath(eventId, photo.id));
      const url = safeImageUrl(preview.url);
      if (url) urls.set(photo.id, url);
    } catch {
      // Not ready, or not available to this actor; the API remains the authority.
    }
  }
  return urls;
}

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
  const api = `/v1/organizer/events/${event.id}`;
  const [page, progress, usage] = await Promise.all([
    load(client.get<LibraryPage>(libraryPath(event.id), { limit: 24, publicationStatus: filter, after })),
    load(client.get<PipelineProgress>(`${api}/pipeline-progress`)),
    load(client.get<Usage>(`${api}/usage`)),
  ]);
  const urls = await thumbnails(client, event.id, page.items);
  const base = `/dashboard/o/${org.id}/events/${event.id}/photos`;
  const warning = allowanceLabel(usage.allowanceWarning);
  const filterHref = (status: string | null, cursor?: string) => {
    const q = new URLSearchParams();
    if (status) q.set("status", status);
    if (cursor) q.set("after", cursor);
    const text = q.toString();
    return text ? `${base}?${text}` : base;
  };
  const stats: [string, number, boolean?][] = [
    ["Uploaded", progress.uploadedCount],
    ["Accepted", progress.acceptedPhotoCount],
    ["Validating", progress.validationPendingCount],
    ["Processing", progress.processingCount],
    ["Published", progress.publishedCount],
    ["Rejected", progress.rejectedCount],
    ["Duplicates", progress.duplicateCount],
    ["Failed", progress.failedCount, progress.failedCount > 0],
  ];
  const nextCursor = parseUuid(page.nextCursor);
  return (
    <>
      <Flash params={query} />
      <h2 style={{ marginTop: 0 }}>Upload and processing progress</h2>
      {warning ? <p className="flash warning" role="status">{warning}</p> : null}
      <ul className="stats">
        {stats.map(([label, value, alert]) => (
          <li key={label} className={alert ? "alert" : undefined}>{label} <strong>{value}</strong></li>
        ))}
      </ul>
      <p className="section-note" style={{ marginTop: 0 }}>Counts update when you reload this page.</p>

      <h2>Photos</h2>
      <nav aria-label="Filter photos by status">
        <ul className="pills">
          <li><Link href={filterHref(null)} aria-current={filter === null ? "page" : undefined}>All</Link></li>
          {PUBLICATION_STATUSES.map((status) => (
            <li key={status}>
              <Link href={filterHref(status)} aria-current={filter === status ? "page" : undefined}>
                {publicationLabel(status)}
              </Link>
            </li>
          ))}
        </ul>
      </nav>
      {page.items.length === 0 ? (
        <div className="empty-state compact">
          <h3>{after ? "No more photos" : filter ? `No ${publicationLabel(filter).toLowerCase()} photos` : "No photos yet"}</h3>
          <p>
            {after
              ? "You have reached the end of the list."
              : filter
                ? "Try another status above."
                : "Photos appear here after an assigned photographer uploads them and they pass validation."}
          </p>
        </div>
      ) : (
        <form action={changePublication}>
          <input type="hidden" name="organizationId" value={org.id} />
          <input type="hidden" name="eventId" value={event.id} />
          <div className="action-bar">
            <SelectAll key={page.items.map((photo) => photo.id).join()} name="photoId" noun="photos" />
            <div className="actions">
              <button type="submit" name="publicationStatus" value="published">Publish</button>
              <button type="submit" name="publicationStatus" value="review" className="secondary">Move to review</button>
              <button type="submit" name="publicationStatus" value="hidden" className="secondary">Hide</button>
            </div>
          </div>
          <ul className="photo-grid">
            {page.items.map((photo) => {
              const url = urls.get(photo.id);
              return (
                <li className="photo-card" key={photo.id}>
                  <label>
                    <input type="checkbox" name="photoId" value={photo.id} aria-label={`Select photo ${photo.id}`} />
                    <span className="photo-thumb">
                      {url ? (
                        // eslint-disable-next-line @next/next/no-img-element
                        <img src={url} alt="Photo thumbnail" loading="lazy" referrerPolicy="no-referrer" />
                      ) : (
                        "No preview yet"
                      )}
                    </span>
                  </label>
                  <div className="photo-meta">
                    <div className="badges">
                      <span className={`badge ${statusTone(photo.publicationStatus)}`}>{publicationLabel(photo.publicationStatus)}</span>
                      <span className="badge off">{processingLabel(photo.processingStatus)}</span>
                    </div>
                    <dl>
                      <dt>Captured</dt>
                      <dd>{photo.capturedAt ? photo.capturedAt.slice(0, 16).replace("T", " ") : "Unknown"}</dd>
                      <dt>Photographer</dt>
                      <dd><code title={photo.photographerMembershipId}>{photo.photographerMembershipId.slice(0, 8)}…</code></dd>
                      <dt>Checksum</dt>
                      <dd><code title={`SHA-256 ${photo.checksumSha256}`}>{photo.checksumSha256.slice(0, 12)}…</code></dd>
                    </dl>
                  </div>
                </li>
              );
            })}
          </ul>
          <p className="section-note" style={{ marginTop: 0 }}>
            Tick photos, then choose an action above. A photo can only be published once its thumbnail and watermarked
            preview have been processed; otherwise the change is refused.
          </p>
          <details className="disclosure danger-zone">
            <summary>Delete selected photos</summary>
            <div className="disclosure-body">
              <p className="muted" style={{ margin: 0 }}>
                Deletion is permanent and cannot be undone. Deleted photos disappear from the library, review and
                participant galleries, and their files are removed by the cleanup job (within 24 hours while its schedule is
                enabled). Usage already counted is kept.
              </p>
              <label className="check">
                <input type="checkbox" name="confirmDelete" value="yes" /> I understand the selected photos will be
                permanently deleted
              </label>
              <div><button type="submit" formAction={deletePhotos} className="danger">Delete selected</button></div>
            </div>
          </details>
        </form>
      )}
      {after || nextCursor ? (
        <p className="pager">
          {after ? <Link className="button button-outline" href={filterHref(filter)}>First page</Link> : null}
          {nextCursor ? <Link className="button button-outline" href={filterHref(filter, nextCursor)}>Next page</Link> : null}
        </p>
      ) : null}
      {page.items.length > 0 || filter || after ? (
        <details className="disclosure danger-zone">
          <summary>Delete all photos in this event</summary>
          <form action={deleteAllEventPhotos} className="disclosure-body">
            <input type="hidden" name="organizationId" value={org.id} />
            <input type="hidden" name="eventId" value={event.id} />
            <p className="muted" style={{ margin: 0 }}>
              Permanently deletes every photo in this event, whatever its status or page. This cannot be undone. Large
              events are deleted in batches; if some remain, run it again.
            </p>
            <label style={{ maxWidth: 360 }}>
              <span>Type <code>{DELETE_ALL_PHRASE}</code> to confirm</span>
              <input name="confirmDeleteAll" autoComplete="off" required pattern={DELETE_ALL_PHRASE} />
            </label>
            <div><button type="submit" className="danger">Delete all photos</button></div>
          </form>
        </details>
      ) : null}
    </>
  );
}
