/**
 * The signed-in runner's gallery (P4-002). Runs only in the Next.js server. The API picks
 * the photos from its own session (event and registration); this module sends nothing
 * that identifies the runner except the session cookie, and accepts back only short-lived
 * https links to watermarked derivatives.
 */
import type { ParticipantApi } from "./participant-auth.ts";
import { isOpaque } from "./participant-auth.ts";

export interface GalleryPhoto {
  photoId: string;
  previewUrl: string;
  previewExpiresAt: string;
  capturedAt?: string | null;
  thumbnailUrl: string;
  thumbnailExpiresAt: string;
  /** P4-010: shown because the runner's face found it, so "This isn't me" applies. */
  foundByFace?: boolean;
}

export interface GalleryPage {
  items: GalleryPhoto[];
  nextCursor: string | null;
  totalCount: number;
}

export const API_SESSION_COOKIE = "participant_session";
const CURSOR = /^[A-Za-z0-9_-]{1,200}$/;
const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

/** A cursor from the page's query string, or undefined when absent or malformed. */
export function galleryCursor(value: unknown): string | undefined {
  return typeof value === "string" && CURSOR.test(value) ? value : undefined;
}

function httpsUrl(value: unknown): value is string {
  if (typeof value !== "string" || value.length > 4096) return false;
  try {
    return new URL(value).protocol === "https:";
  } catch {
    return false;
  }
}

/** Keeps only well-formed items: unknown fields are dropped and non-https links refused. */
export function cleanPage(body: unknown): GalleryPage {
  const raw = (body ?? {}) as Record<string, unknown>;
  const items = Array.isArray(raw.items) ? raw.items : [];
  const photos: GalleryPhoto[] = [];
  for (const entry of items) {
    const item = (entry ?? {}) as Record<string, unknown>;
    if (
      typeof item.photoId === "string" && UUID.test(item.photoId) &&
      httpsUrl(item.previewUrl) && httpsUrl(item.thumbnailUrl) &&
      typeof item.previewExpiresAt === "string" && typeof item.thumbnailExpiresAt === "string"
    ) {
      photos.push({
        photoId: item.photoId,
        previewUrl: item.previewUrl,
        previewExpiresAt: item.previewExpiresAt,
        capturedAt: typeof item.capturedAt === "string" ? item.capturedAt : null,
        thumbnailUrl: item.thumbnailUrl,
        thumbnailExpiresAt: item.thumbnailExpiresAt,
        foundByFace: item.foundByFace === true,
      });
    }
  }
  const total = typeof raw.totalCount === "number" && Number.isInteger(raw.totalCount) && raw.totalCount >= 0 ? raw.totalCount : photos.length;
  return { items: photos, nextCursor: galleryCursor(raw.nextCursor) ?? null, totalCount: total };
}

/** One page of the runner's photos, or null when the session is gone (401). */
export async function loadGallery(
  api: ParticipantApi,
  session: string | undefined,
  cursor?: string,
  limit?: number,
): Promise<GalleryPage | null> {
  if (!isOpaque(session)) return null;
  const url = new URL(`${api.baseUrl.replace(/\/+$/, "")}/v1/participant/photos`);
  const safeCursor = galleryCursor(cursor);
  if (safeCursor) url.searchParams.set("cursor", safeCursor);
  if (limit !== undefined && Number.isInteger(limit) && limit >= 1 && limit <= GALLERY_MAX_PAGE_SIZE) {
    url.searchParams.set("limit", String(limit));
  }
  let response: Response;
  try {
    response = await (api.fetchImpl ?? fetch)(url.toString(), {
      method: "GET",
      headers: { Accept: "application/json", Cookie: `${API_SESSION_COOKIE}=${session}` },
      cache: "no-store",
      redirect: "error",
      signal: AbortSignal.timeout(api.timeoutMs ?? 10_000),
    });
  } catch {
    throw new Error("Participant service unreachable");
  }
  if (response.status === 401) return null;
  // A stale or tampered cursor: start again from the first page.
  if (response.status === 422 && safeCursor) return loadGallery(api, session, undefined, limit);
  if (!response.ok) throw new Error(`Gallery lookup failed with status ${response.status}`);
  return cleanPage(await response.json());
}

/** The API's largest gallery page (participant_gallery.MAX_PAGE_SIZE). */
export const GALLERY_MAX_PAGE_SIZE = 48;

export interface AllGalleryPhotos {
  photos: GalleryPhoto[];
  /** False when a page failed or the page cap was reached, so the list may be short. */
  complete: boolean;
}

/**
 * P5-008: every photo in the runner's gallery, following cursors up to maxPages pages of the
 * largest size, for the download list. Null when the session is gone before the first page;
 * a later failure keeps the pages already loaded and reports the list as incomplete.
 */
export async function loadAllGalleryPhotos(
  api: ParticipantApi,
  session: string | undefined,
  maxPages = 20,
): Promise<AllGalleryPhotos | null> {
  const photos: GalleryPhoto[] = [];
  let cursor: string | undefined;
  for (let page = 0; page < maxPages; page += 1) {
    let result: GalleryPage | null;
    try {
      result = await loadGallery(api, session, cursor, GALLERY_MAX_PAGE_SIZE);
    } catch (error) {
      if (page === 0) throw error;
      return { photos, complete: false };
    }
    if (!result) return page === 0 ? null : { photos, complete: false };
    photos.push(...result.items);
    if (!result.nextCursor) return { photos, complete: true };
    cursor = result.nextCursor;
  }
  return { photos, complete: false };
}

export interface GalleryLink {
  href: string;
  label: string;
}

/**
 * Links from the runner's gallery to their other signed-in pages: their orders always, and
 * selfie search only when the API reports face search available for this event (organizer
 * attestation recorded and search on). Anything but a literal true hides the selfie link.
 */
export function galleryLinks(eventId: string, faceSearchAvailable: unknown): GalleryLink[] {
  if (!UUID.test(eventId)) return [];
  const links: GalleryLink[] = [{ href: "/participant/orders", label: "Your orders" }];
  if (faceSearchAvailable === true) {
    links.push({ href: `/events/${eventId}/me/face`, label: "Find more photos with a selfie" });
  }
  return links;
}
