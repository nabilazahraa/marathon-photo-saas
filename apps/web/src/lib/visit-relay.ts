import { parseUuid } from "./ids.ts";
import { postToApi, type ParticipantApi } from "./participant-auth.ts";
import { VISIT_SOURCES, type CountMessage } from "./visit-count.ts";

/**
 * P6-065: hands a count from the browser to the API. Only the three known messages pass, rebuilt
 * here field by field; no cookie, browser name or page address goes with them. The answer is
 * always 204 for this site's own pages, so it says nothing about what was counted.
 */
const MAX_BODY = 300;
// Programs that read pages. "Cubot" is a phone.
const ROBOT = /(?<!cu)bot\b|crawl|spider|slurp|headless|lighthouse|facebookexternalhit/i;

export function countMessage(text: string): CountMessage | null {
  if (text.length > MAX_BODY) return null;
  let body: Record<string, unknown>;
  try { body = JSON.parse(text) as Record<string, unknown>; } catch { return null; }
  if (!body || typeof body !== "object") return null;
  const source = VISIT_SOURCES.find((known) => known === body.source);
  const eventId = typeof body.eventId === "string" ? parseUuid(body.eventId) : null;
  if (body.kind === "visit" && source) return { kind: "visit", source };
  if (body.kind === "event_page" && source && eventId) return { kind: "event_page", eventId, source };
  if (body.kind === "gallery" && eventId) return { kind: "gallery", eventId };
  return null;
}

export async function relayCount(
  request: Request,
  { api, staff }: { api: ParticipantApi | null; staff: boolean },
): Promise<Response> {
  const headers = { "cache-control": "no-store" };
  if (!api || request.headers.get("origin") !== api.webOrigin) return new Response(null, { status: 403, headers });
  const declared = Number(request.headers.get("content-length") ?? "0");
  const message = declared <= MAX_BODY ? countMessage(await request.text()) : null;
  if (message && !staff && !ROBOT.test(request.headers.get("user-agent") ?? "")) {
    try { await postToApi({ ...api, timeoutMs: 3_000 }, "/v1/statistics/counts", { body: message }); }
    catch { /* a lost count is not worth an error */ }
  }
  return new Response(null, { status: 204, headers });
}
