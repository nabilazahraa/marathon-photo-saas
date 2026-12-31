/**
 * Participant sign-in with an emailed 6-digit code (P4-001). Runs only in the Next.js
 * server. The browser never sees the API's challenge handle or session credential: the
 * server keeps both in its own HttpOnly, Secure, SameSite=Strict cookies and forwards the
 * session to the API as its `participant_session` cookie.
 *
 * The API refuses state-changing participant requests without the configured web Origin,
 * so every POST here carries it. Responses are reduced to fixed outcomes; bodies, codes,
 * emails, handles and credentials are never logged or rethrown.
 */
import { isLoopback } from "./auth/cognito-config.ts";
import type { FetchLike } from "./api-client.ts";

export interface ParticipantApi {
  baseUrl: string;
  webOrigin: string;
  /** Shared with the API (MARATHON_PARTICIPANT_PROXY_SECRET); proves the forwarded source. */
  proxySecret?: string;
  /** The runner's address as seen by the hosting edge, for per-source rate limits. */
  clientSource?: string;
  fetchImpl?: FetchLike;
  timeoutMs?: number;
}

export interface ParticipantContext {
  eventId: string;
  registrationId: string;
  bibNumber: string;
  hasFaceEnrollment: boolean;
}

export type RequestOutcome =
  | { ok: true; handle: string }
  | { ok: false; reason: "rate_limited" | "unavailable" | "invalid" };

export type ConsumeOutcome =
  | { ok: true; session: string; maxAgeSeconds: number }
  | { ok: false; reason: "refused" | "rate_limited" | "unavailable" };

export const CHALLENGE_MAX_AGE_SECONDS = 10 * 60;
const API_SESSION_COOKIE = "participant_session";
const CODE = /^[0-9]{6}$/;
// The API's credentials are dot-separated base64url fields; anything else is refused
// rather than placed in a Cookie header.
const OPAQUE = /^[A-Za-z0-9_.-]{16,2048}$/;
const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
const ADDRESS = /^[0-9A-Fa-f:.]{2,45}$/;

/**
 * The runner's address from X-Forwarded-For. Each proxy appends the address it received
 * from, so the trustworthy entry is `hops` from the right (1 = the entry added by the last
 * proxy in front of this server). Entries further left are client-controlled and ignored.
 * Returns null when the header is missing, too short or not an IP address.
 */
export function clientSourceFrom(forwardedFor: string | null | undefined, hops: number): string | null {
  if (!forwardedFor || !Number.isInteger(hops) || hops < 1 || hops > 5) return null;
  const entries = forwardedFor.split(",").map((entry) => entry.trim());
  const entry = entries[entries.length - hops];
  return entry && ADDRESS.test(entry) ? entry : null;
}

/** The challenge cookie value: the handle, bound to the event it was requested for. */
export function packChallenge(eventId: string, handle: string): string {
  return `${eventId.toLowerCase()}.${handle}`;
}

/** The handle when the cookie belongs to this event, otherwise null. */
export function unpackChallenge(value: string | undefined, eventId: string): string | null {
  if (!value) return null;
  const prefix = `${eventId.toLowerCase()}.`;
  if (!value.startsWith(prefix)) return null;
  const handle = value.slice(prefix.length);
  return isOpaque(handle) ? handle : null;
}

/** Cookie names and options; `__Host-` prefixed except on local HTTP development. */
export function participantCookiePolicy(env: Record<string, string | undefined> = process.env) {
  let localHttp = false;
  try {
    const url = new URL(env.MARATHON_WEB_ORIGIN ?? "");
    localHttp = env.MARATHON_ENVIRONMENT === "development" && url.protocol === "http:" && isLoopback(url);
  } catch { /* Missing configuration keeps the secure defaults. */ }
  return {
    sessionName: localHttp ? "mp_participant_local" : "__Host-mp_participant",
    challengeName: localHttp ? "mp_participant_code_local" : "__Host-mp_participant_code",
    options: { httpOnly: true, secure: !localHttp, sameSite: "strict", path: "/" } as const,
  };
}

/** Normalizes a typed code: spaces and dashes are dropped; anything else must be digits. */
export function normalizeCode(value: unknown): string | null {
  if (typeof value !== "string") return null;
  const code = value.replace(/[\s-]/g, "");
  return CODE.test(code) ? code : null;
}

export function isOpaque(value: string | undefined | null): value is string {
  return typeof value === "string" && OPAQUE.test(value);
}

/** A POST to the API as this site: its Origin and, when configured, the proven client source. */
export async function postToApi(api: ParticipantApi, path: string, init: { body?: unknown; session?: string }) {
  const headers: Record<string, string> = { Accept: "application/json", Origin: api.webOrigin };
  // With a configured secret it is always sent: if no usable address is known the API
  // refuses the call (503) instead of counting it against this server's shared address.
  if (api.proxySecret) {
    headers["X-Marathon-Proxy-Secret"] = api.proxySecret;
    if (api.clientSource && ADDRESS.test(api.clientSource)) headers["X-Marathon-Client-Source"] = api.clientSource;
  }
  if (init.body !== undefined) headers["Content-Type"] = "application/json";
  if (init.session) headers.Cookie = `${API_SESSION_COOKIE}=${init.session}`;
  return (api.fetchImpl ?? fetch)(`${api.baseUrl.replace(/\/+$/, "")}${path}`, {
    method: "POST",
    headers,
    body: init.body === undefined ? undefined : JSON.stringify(init.body),
    cache: "no-store",
    redirect: "error",
    signal: AbortSignal.timeout(api.timeoutMs ?? 10_000),
  });
}

export async function requestSignInCode(
  api: ParticipantApi,
  input: { eventId: string; email: string },
): Promise<RequestOutcome> {
  if (!UUID.test(input.eventId)) return { ok: false, reason: "invalid" };
  let response: Response;
  try {
    response = await postToApi(api, "/v1/participant/auth/challenges", {
      body: { eventId: input.eventId, registeredEmail: input.email },
    });
  } catch {
    return { ok: false, reason: "unavailable" };
  }
  if (response.status === 429) return { ok: false, reason: "rate_limited" };
  if (response.status === 400 || response.status === 422) return { ok: false, reason: "invalid" };
  if (response.status !== 202) return { ok: false, reason: "unavailable" };
  try {
    const body: unknown = await response.json();
    const handle = body && typeof body === "object" ? (body as { challenge?: unknown }).challenge : null;
    if (typeof handle === "string" && isOpaque(handle)) return { ok: true, handle };
  } catch { /* Fall through to the generic outcome. */ }
  return { ok: false, reason: "unavailable" };
}

/** The API session credential and lifetime from its Set-Cookie headers, if present. */
export function sessionFromSetCookie(headers: Headers): { session: string; maxAgeSeconds: number } | null {
  for (const line of headers.getSetCookie()) {
    const [pair, ...attributes] = line.split(";");
    const at = pair?.indexOf("=") ?? -1;
    if (!pair || at < 0 || pair.slice(0, at).trim() !== API_SESSION_COOKIE) continue;
    const session = pair.slice(at + 1).trim();
    if (!isOpaque(session)) return null;
    let maxAgeSeconds = 3600;
    for (const attribute of attributes) {
      const [name, value] = attribute.split("=");
      if (name?.trim().toLowerCase() === "max-age" && value && /^\d{1,6}$/.test(value.trim())) {
        maxAgeSeconds = Number(value.trim());
      }
    }
    return maxAgeSeconds > 0 ? { session, maxAgeSeconds } : null;
  }
  return null;
}

export async function consumeSignInCode(api: ParticipantApi, handle: string, code: string): Promise<ConsumeOutcome> {
  if (!isOpaque(handle) || !CODE.test(code)) return { ok: false, reason: "refused" };
  let response: Response;
  try {
    response = await postToApi(api, "/v1/participant/auth/consume", { body: { challenge: handle, code } });
  } catch {
    return { ok: false, reason: "unavailable" };
  }
  if (response.status === 429) return { ok: false, reason: "rate_limited" };
  if (response.status === 401 || response.status === 422) return { ok: false, reason: "refused" };
  if (response.status !== 204) return { ok: false, reason: "unavailable" };
  const found = sessionFromSetCookie(response.headers);
  return found ? { ok: true, ...found } : { ok: false, reason: "unavailable" };
}

/** The signed-in participant, or null when the session is missing, expired or revoked. */
export async function loadParticipant(api: ParticipantApi, session: string | undefined): Promise<ParticipantContext | null> {
  if (!isOpaque(session)) return null;
  let response: Response;
  try {
    response = await (api.fetchImpl ?? fetch)(`${api.baseUrl.replace(/\/+$/, "")}/v1/participant/me`, {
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
  if (!response.ok) throw new Error(`Participant lookup failed with status ${response.status}`);
  return (await response.json()) as ParticipantContext;
}

/** Revokes the session on the server. Failures are ignored: the cookie is cleared anyway. */
export async function signOutParticipant(api: ParticipantApi, session: string | undefined): Promise<void> {
  if (!isOpaque(session)) return;
  try {
    await postToApi(api, "/v1/participant/auth/logout", { session });
  } catch { /* The local cookie is still removed. */ }
}
