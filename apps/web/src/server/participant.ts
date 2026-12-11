import "server-only";
import { cookies, headers } from "next/headers";
import { readConfig } from "../lib/config.ts";
import { parseUuid } from "../lib/ids.ts";
import {
  clientSourceFrom,
  loadParticipant,
  participantCookiePolicy,
  type ParticipantApi,
  type ParticipantContext,
} from "../lib/participant-auth.ts";

/**
 * API settings for participant calls, or null when the deployment is not configured.
 * MARATHON_PARTICIPANT_PROXY_SECRET (same value as the API's) and MARATHON_FORWARDED_HOPS
 * (proxies in front of this server that append to X-Forwarded-For; default 1) let the API
 * rate-limit each runner's address instead of this server's.
 */
export async function participantApi(): Promise<ParticipantApi | null> {
  const { apiBaseUrl, webOrigin } = readConfig();
  if (!apiBaseUrl || !webOrigin) return null;
  const secret = process.env.MARATHON_PARTICIPANT_PROXY_SECRET;
  // Same rule as the API: at least 32 bytes.
  const proxySecret = secret && Buffer.byteLength(secret, "utf8") >= 32 ? secret : undefined;
  if (secret && !proxySecret) console.warn("MARATHON_PARTICIPANT_PROXY_SECRET is shorter than 32 bytes; it is ignored");
  const hops = Number(process.env.MARATHON_FORWARDED_HOPS ?? "1");
  const clientSource = proxySecret
    ? clientSourceFrom((await headers()).get("x-forwarded-for"), hops) ?? undefined
    : undefined;
  // Never log the address itself; the API will refuse this call with 503.
  if (proxySecret && !clientSource) console.warn("participant sign-in: no usable X-Forwarded-For entry for MARATHON_FORWARDED_HOPS");
  return { baseUrl: apiBaseUrl, webOrigin, proxySecret, clientSource };
}

/** The participant signed in for this event, or null (not signed in, or another event). */
export async function currentParticipant(eventId: string): Promise<ParticipantContext | null> {
  const api = await participantApi();
  if (!api) return null;
  const jar = await cookies();
  const participant = await loadParticipant(api, jar.get(participantCookiePolicy().sessionName)?.value);
  return participant && participant.eventId === eventId ? participant : null;
}

/**
 * P5-011: the event of the signed-in participant's session, or null when nobody is signed
 * in. Used to send a runner back to their own gallery; the event always comes from the
 * server session, never from a form or URL.
 */
export async function signedInEventId(): Promise<string | null> {
  const api = await participantApi();
  if (!api) return null;
  const jar = await cookies();
  const participant = await loadParticipant(api, jar.get(participantCookiePolicy().sessionName)?.value);
  return participant ? parseUuid(participant.eventId) : null;
}
