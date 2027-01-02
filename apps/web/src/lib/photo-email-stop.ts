import { postToApi, type ParticipantApi } from "./participant-auth.ts";
import { stopTokenFrom } from "./photo-emails.ts";

/** P6-069: `bad_link` is not a link from our emails, or not all of it. */
export type StopOutcome = "stopped" | "bad_link" | "unavailable";

/** Stops the "photos ready" emails to the address behind a link. Runs only in the Next.js server. */
export async function stopPhotoEmails(api: ParticipantApi | null, value: unknown): Promise<StopOutcome> {
  const token = stopTokenFrom(value);
  if (!token) return "bad_link";
  if (!api) return "unavailable";
  try {
    const response = await postToApi(api, "/v1/photo-emails/stop", { body: { token } });
    if (response.status === 204) return "stopped";
    return response.status === 404 || response.status === 422 ? "bad_link" : "unavailable";
  } catch {
    return "unavailable";
  }
}

const STATUS: Record<StopOutcome, number> = { stopped: 200, bad_link: 404, unavailable: 503 };

/**
 * The mail app's own "Unsubscribe" button (RFC 8058): a POST from the mail provider's server, with
 * no Origin and no cookies. The signed token is all it needs and all it can use.
 */
export async function oneClickStop(request: Request, api: ParticipantApi | null): Promise<Response> {
  const outcome = await stopPhotoEmails(api, new URL(request.url).searchParams.get("t"));
  return new Response(null, { status: STATUS[outcome], headers: { "cache-control": "no-store" } });
}

/** A person, or a program that follows links, opened that address: show the page with the button.
 * Nothing changes before the button is pressed. */
export function stopPageFor(request: Request): Response {
  const token = stopTokenFrom(new URL(request.url).searchParams.get("t"));
  return new Response(null, {
    status: 307,
    headers: { location: `/emails/stop${token ? `?t=${token}` : ""}`, "cache-control": "no-store" },
  });
}
