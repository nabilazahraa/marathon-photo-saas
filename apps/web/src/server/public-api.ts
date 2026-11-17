import "server-only";
import { createApiClient, type ApiClient } from "../lib/api-client.ts";
import { apiBaseUrl } from "./staff.ts";

/** Unauthenticated client for the public directory; never carries a token or cookie. */
export function publicClient(): ApiClient {
  return createApiClient({ baseUrl: apiBaseUrl() });
}
