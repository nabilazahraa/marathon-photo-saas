import "server-only";
import { cookies } from "next/headers";
import { readConfig } from "../lib/config.ts";
import {
  loadParticipant,
  participantCookiePolicy,
  type ParticipantApi,
  type ParticipantContext,
} from "../lib/participant-auth.ts";

/** API settings for participant calls, or null when the deployment is not configured. */
export function participantApi(): ParticipantApi | null {
  const { apiBaseUrl, webOrigin } = readConfig();
  return apiBaseUrl && webOrigin ? { baseUrl: apiBaseUrl, webOrigin } : null;
}

/** The participant signed in for this event, or null (not signed in, or another event). */
export async function currentParticipant(eventId: string): Promise<ParticipantContext | null> {
  const api = participantApi();
  if (!api) return null;
  const jar = await cookies();
  const participant = await loadParticipant(api, jar.get(participantCookiePolicy().sessionName)?.value);
  return participant && participant.eventId === eventId ? participant : null;
}
