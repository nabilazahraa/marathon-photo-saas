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

/** Short limit: the selfie panel is optional and must not hold up the gallery. */
const AVAILABILITY_TIMEOUT_MS = 2_500;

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
