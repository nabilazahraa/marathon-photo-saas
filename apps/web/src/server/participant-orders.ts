import "server-only";
import { readConfig } from "../lib/config.ts";
import { createOrdersClient, type OrdersClient } from "../lib/orders.ts";
import { apiBaseUrl } from "./staff.ts";

/**
 * The participant's API session token, held server-side. Returns null until P4-001
 * (email OTP login) defines how the web app stores the participant session; the purchase
 * pages then show the sign-in prompt and make no API call.
 */
export async function participantToken(): Promise<string | null> {
  return null;
}

/** Orders client for the signed-in participant, or null when nobody is signed in. */
export async function participantOrdersClient(): Promise<OrdersClient | null> {
  const token = await participantToken();
  if (!token) return null;
  const origin = readConfig().webOrigin;
  if (!origin) throw new Error("MARATHON_WEB_ORIGIN is not configured");
  return createOrdersClient({ baseUrl: apiBaseUrl(), token, origin });
}
