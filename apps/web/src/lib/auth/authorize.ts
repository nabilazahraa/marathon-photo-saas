import "server-only";
import { createApiClient } from "../api-client.ts";
import { loadViewer } from "../viewer.ts";
import { loadInvitations } from "../invitations.ts";
import type { StaffTokens } from "./session-store.ts";

/** A Cognito identity alone grants nothing. The API resolves live database rights. */
export async function authorizeStaff(tokens: StaffTokens, apiBaseUrl: string, fetchImpl: typeof fetch = fetch): Promise<boolean> {
  const client = createApiClient({ baseUrl: apiBaseUrl, token: tokens.accessToken, fetchImpl });
  const viewer = await loadViewer(client);
  if (viewer.platformAdmin || viewer.organizations.length > 0) return true;
  return (await loadInvitations(client)).length > 0;
}
