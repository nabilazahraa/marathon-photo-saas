import "server-only";
import { cookies, headers } from "next/headers";
import { readConfig } from "../lib/config.ts";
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
  const proxySecret = secret && secret.length >= 32 ? secret : undefined;
  const hops = Number(process.env.MARATHON_FORWARDED_HOPS ?? "1");
  const clientSource = proxySecret
    ? clientSourceFrom((await headers()).get("x-forwarded-for"), hops) ?? undefined
    : undefined;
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
