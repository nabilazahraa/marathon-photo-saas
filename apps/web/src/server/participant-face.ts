import "server-only";
import { cookies } from "next/headers";
import { createFaceClient, type FaceClient } from "../lib/face.ts";
import { participantCookiePolicy } from "../lib/participant-auth.ts";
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
