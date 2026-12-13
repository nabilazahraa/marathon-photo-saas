import type { ApiClient } from "../lib/api-client.ts";
import { safeImageUrl, thumbnailPath, type PreviewUrl } from "../lib/photo-library.ts";

/**
 * Signed thumbnail URLs for match review, fetched one at a time like the photo library: the
 * preview-URL route holds a staff admission slot. A photo whose preview is not ready, or any
 * failure, is simply left out (the page shows a placeholder). URLs expire two minutes after
 * this render, so the page loads them eagerly.
 */
export async function reviewThumbnails(
  client: ApiClient,
  eventId: string,
  photoIds: Iterable<string>,
  retryBusy: <T>(call: () => Promise<T>) => Promise<T>,
): Promise<Map<string, string>> {
  const thumbs = new Map<string, string>();
  for (const photoId of new Set(photoIds)) {
    try {
      const url = safeImageUrl((await retryBusy(() => client.get<PreviewUrl>(thumbnailPath(eventId, photoId)))).url);
      if (url) thumbs.set(photoId, url);
    } catch {
      // Preview not processed yet, or the API is busy: leave a placeholder.
    }
  }
  return thumbs;
}
