import "server-only";
import { cookies } from "next/headers";
import { createFaceClient, type ConsentsView, type EnrollmentStatus, type FaceClient } from "../lib/face.ts";
import { participantCookiePolicy, type ParticipantApi } from "../lib/participant-auth.ts";
import { currentParticipant, participantApi } from "./participant.ts";

/**
 * Face client for the participant signed in to this event, or null when nobody is (or
 * the session belongs to another event). The session token stays server-side.
 */
export async function participantFaceClient(eventId: string): Promise<FaceClient | null> {
  const participant = await currentParticipant(eventId);
  if (!participant) return null;
  const api = await participantApi();
  const token = (await cookies()).get(participantCookiePolicy().sessionName)?.value;
  if (!api || !token) return null;
  return createFaceClient({ baseUrl: api.baseUrl, token, origin: api.webOrigin });
}

/** Short limit: the selfie link is optional and must not hold up the gallery. */
const AVAILABILITY_TIMEOUT_MS = 2_500;

/**
 * Whether selfie search is available to the runner whose session the gallery page has
 * already checked. Reuses that page's API settings and session cookie (no second /me
 * call). Any failure (session ended, face routes unavailable, slow or failed API) reads
 * as unavailable, so the gallery still renders and leaves the selfie link out.
 */
export async function faceSearchAvailable(api: ParticipantApi, token: string | undefined): Promise<boolean> {
  if (!token) return false;
  try {
    const face = createFaceClient({ baseUrl: api.baseUrl, token, origin: api.webOrigin, timeoutMs: AVAILABILITY_TIMEOUT_MS });
    return (await face.consents()).faceSearchAvailable === true;
  } catch {
    return false;
  }
}

/**
 * P4-010: what the selfie panel on the event page needs, for the runner whose session that
 * page has already checked. Null on any failure, so the gallery still renders without the
 * panel.
 */
export async function faceState(
  api: ParticipantApi,
  token: string | undefined,
): Promise<{ view: ConsentsView; enrollment: EnrollmentStatus } | null> {
  if (!token) return null;
  try {
    const face = createFaceClient({ baseUrl: api.baseUrl, token, origin: api.webOrigin, timeoutMs: AVAILABILITY_TIMEOUT_MS });
    const [view, enrollment] = await Promise.all([face.consents(), face.enrollment()]);
    return { view, enrollment };
  } catch {
    return null;
  }
}
