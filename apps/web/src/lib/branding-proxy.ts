import { ApiError } from "./api-client.ts";
import { parseUuid } from "./ids.ts";

const TYPES = new Set(["image/png", "image/jpeg", "image/webp"]);
const VERSION = /^[0-9a-f]{16}$/;
/**
 * As the API: a versioned address never changes content, so a browser keeps it a year; shared
 * caches keep it a day at most, so a removed image leaves a CDN within a day. An unversioned
 * address may change at any upload.
 */
export const IMMUTABLE = "public, max-age=31536000, s-maxage=86400, immutable";
export const SHORT = "public, max-age=300";
/** A missing image may appear when the event is published: cache the 404 only briefly. */
export const MISSING = "public, max-age=60";

export type FetchImage = (path: string, v: string | undefined) => Promise<Response>;

/**
 * A published event's logo or cover for runner pages, from the public API. No sign-in;
 * drafts, archived events, a missing image and an unknown kind are all the same 404. A
 * storage outage (503) or other server failure (502) is never cached.
 */
export async function proxyBranding(
  fetchImage: FetchImage,
  rawId: string,
  kind: string,
  rawVersion: string | null,
): Promise<Response> {
  const eventId = parseUuid(rawId);
  if (!eventId || (kind !== "logo" && kind !== "cover")) return missing();
  const version = rawVersion !== null && VERSION.test(rawVersion) ? rawVersion : undefined;
  let upstream: Response;
  try {
    upstream = await fetchImage(`/v1/events/${eventId}/branding/${kind}`, version);
  } catch (error) {
    if (!(error instanceof ApiError)) throw error;
    // A server-side failure is never cached: 503 stays 503, any other 5xx is a bare 502.
    if (error.status >= 500) {
      return new Response(null, { status: error.status === 503 ? 503 : 502, headers: { "Cache-Control": "no-store" } });
    }
    return missing();
  }
  const type = (upstream.headers.get("content-type") ?? "").split(";")[0]?.trim() ?? "";
  if (!TYPES.has(type)) return new Response(null, { status: 502, headers: { "Cache-Control": "no-store" } });
  const immutable = version !== undefined && upstream.headers.get("cache-control") === IMMUTABLE;
  return new Response(upstream.body, {
    headers: {
      "Content-Type": type,
      "Cache-Control": immutable ? IMMUTABLE : SHORT,
      "X-Content-Type-Options": "nosniff",
    },
  });
}

function missing(): Response {
  return new Response(null, { status: 404, headers: { "Cache-Control": MISSING } });
}
