import Link from "next/link";
import { Flash, type SearchParams } from "../../../../../../../components/Flash.tsx";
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
  return (
    <>
      <Flash params={query} />
      <h2>Pipeline</h2>
      {warning ? <p className="notice" role="status">{warning}</p> : null}
      <ul className="stats">
        <li>Uploaded <strong>{progress.uploadedCount}</strong></li>
        <li>Accepted <strong>{progress.acceptedPhotoCount}</strong></li>
        <li>Validating <strong>{progress.validationPendingCount}</strong></li>
        <li>Processing <strong>{progress.processingCount}</strong></li>
        <li>Published <strong>{progress.publishedCount}</strong></li>
        <li>Rejected <strong>{progress.rejectedCount}</strong></li>
        <li>Duplicates <strong>{progress.duplicateCount}</strong></li>
        <li>Failed <strong>{progress.failedCount}</strong></li>
      </ul>

      <h2>Photos</h2>
      <p>
        <Link href={filterHref(null)} aria-current={filter === null ? "page" : undefined}>All</Link>
        {PUBLICATION_STATUSES.map((status) => (
          <span key={status}>
            {" · "}
            <Link href={filterHref(status)} aria-current={filter === status ? "page" : undefined}>
              {publicationLabel(status)}
            </Link>
          </span>
        ))}
      </p>
      {page.items.length === 0 ? (
        <p>No photos{filter ? " with this status" : ""} yet.</p>
      ) : (
        <form action={changePublication}>
          <input type="hidden" name="organizationId" value={org.id} />
          <input type="hidden" name="eventId" value={event.id} />
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Select</th><th>Preview</th><th>Status</th><th>Photographer</th><th>Captured</th><th>Checksum (SHA-256)</th>
                </tr>
              </thead>
              <tbody>
                {page.items.map((photo) => {
                  const url = urls.get(photo.id);
                  return (
                    <tr key={photo.id}>
                      <td>
                        <input type="checkbox" name="photoId" value={photo.id} aria-label={`Select photo ${photo.id}`} />
                      </td>
                      <td>
                        {url ? (
                          // eslint-disable-next-line @next/next/no-img-element
                          <img src={url} alt="Photo thumbnail" width={120} loading="lazy" referrerPolicy="no-referrer" />
                        ) : (
                          <small className="muted">No preview yet</small>
                        )}
                      </td>
                      <td>
                        <span className="badge">{publicationLabel(photo.publicationStatus)}</span>{" "}
                        <small className="muted">{processingLabel(photo.processingStatus)}</small>
                      </td>
                      <td><code title={photo.photographerMembershipId}>{photo.photographerMembershipId.slice(0, 8)}…</code></td>
                      <td>{photo.capturedAt ? photo.capturedAt.slice(0, 16).replace("T", " ") : <small className="muted">Unknown</small>}</td>
                      <td><code title={photo.checksumSha256}>{photo.checksumSha256.slice(0, 12)}…</code></td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
          <p>
            <button type="submit" name="publicationStatus" value="published">Publish selected</button>{" "}
            <button type="submit" name="publicationStatus" value="review" className="secondary">Move to review</button>{" "}
            <button type="submit" name="publicationStatus" value="hidden" className="secondary">Hide selected</button>
          </p>
          <p className="muted">
            Publishing needs processed thumbnail and watermarked previews; otherwise the change is refused.
          </p>
          <fieldset className="card">
            <legend>Delete selected photos</legend>
            <p className="muted">
              Deletion is permanent and cannot be undone. Deleted photos disappear from the library, review and
              participant galleries, and their files are removed by the cleanup job (within 24 hours while its schedule is
              enabled). Usage already counted is kept.
            </p>
            <label>
              <input type="checkbox" name="confirmDelete" value="yes" /> I understand the selected photos will be
              permanently deleted
            </label>
            <p>
              <button type="submit" formAction={deletePhotos} className="danger">Delete selected</button>
            </p>
          </fieldset>
        </form>
      )}
      {page.items.length > 0 || filter || after ? (
        <form action={deleteAllEventPhotos} className="card">
          <input type="hidden" name="organizationId" value={org.id} />
          <input type="hidden" name="eventId" value={event.id} />
          <h3>Delete all photos in this event</h3>
          <p className="muted">
            Permanently deletes every photo in this event, whatever its status or page. This cannot be undone. Large
            events are deleted in batches; if some remain, run it again.
          </p>
          <label>
            Type <code>{DELETE_ALL_PHRASE}</code> to confirm
            <input name="confirmDeleteAll" autoComplete="off" required pattern={DELETE_ALL_PHRASE} />
          </label>
          <p>
            <button type="submit" className="danger">Delete all photos</button>
          </p>
        </form>
      ) : null}
      <p>
        {after ? <Link href={filterHref(filter)}>First page</Link> : null}
        {after && page.nextCursor ? " · " : null}
        {page.nextCursor && parseUuid(page.nextCursor) ? (
          <Link href={filterHref(filter, parseUuid(page.nextCursor)!)}>Next page</Link>
        ) : null}
      </p>
    </>
  );
}
