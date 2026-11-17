import "server-only";
import { createApiClient } from "../api-client.ts";
import { loadViewer } from "../viewer.ts";
import type { StaffTokens } from "./session-store.ts";

/** A Cognito identity alone grants nothing. The API resolves live database rights. */
export async function authorizeStaff(tokens: StaffTokens, apiBaseUrl: string, fetchImpl: typeof fetch = fetch): Promise<boolean> {
  const viewer = await loadViewer(createApiClient({ baseUrl: apiBaseUrl, token: tokens.accessToken, fetchImpl }));
  return viewer.platformAdmin || viewer.organizations.length > 0;
}
