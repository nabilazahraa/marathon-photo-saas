import "server-only";
import { cookies } from "next/headers";
import { createOrdersClient, type OrdersClient } from "../lib/orders.ts";
import { isOpaque, participantCookiePolicy } from "../lib/participant-auth.ts";
import { participantApi } from "./participant.ts";

/**
 * The participant's API session token from P4-001's server-side HttpOnly cookie, or null
 * when nobody is signed in. The API binds the session to its event and registration and
 * rechecks it on every call; a malformed value is never placed in a Cookie header.
 */
export async function participantToken(): Promise<string | null> {
  const value = (await cookies()).get(participantCookiePolicy().sessionName)?.value;
  return isOpaque(value) ? value : null;
}

/** Orders client for the signed-in participant, or null when nobody is signed in or the
 * deployment has no API or web origin configured. */
export async function participantOrdersClient(): Promise<OrdersClient | null> {
  const token = await participantToken();
  if (!token) return null;
  const api = await participantApi();
  if (!api) return null;
  return createOrdersClient({ baseUrl: api.baseUrl, token, origin: api.webOrigin });
}
