import "server-only";
import { createHash } from "node:crypto";
import { refresh } from "next/cache";
import { notFound, redirect, unstable_rethrow } from "next/navigation";
import { cache } from "react";
import { decideAccess } from "../lib/access.ts";
import { ApiError, createApiClient, type ApiClient } from "../lib/api-client.ts";
import { readConfig } from "../lib/config.ts";
import { errorCodeFor, withFlash, type ErrorCode, type NoticeCode } from "../lib/notices.ts";
import type { Capability } from "../lib/roles.ts";
import type { OrganizerEvent } from "../lib/types.ts";
import { canUseDashboard, loadViewer, type Viewer, type ViewerOrganization } from "../lib/viewer.ts";
import { currentSession } from "./session.ts";

export function apiBaseUrl(): string {
  const base = readConfig().apiBaseUrl;
  if (!base) throw new Error("MARATHON_API_BASE_URL is not configured");
  return base;
}

/** Calls the API as the signed-in staff member, or sends the browser to sign in. */
export const staffClient = cache(async (): Promise<ApiClient> => {
  const current = await currentSession();
  if (!current) redirect("/login");
  return createApiClient({ baseUrl: apiBaseUrl(), token: current.session.accessToken });
});

/**
 * Opaque per-user key for browser upload-recovery data: a one-way hash of the verified
 * Cognito subject, so the raw subject never reaches the browser and two staff members
 * sharing a browser cannot read each other's saved filenames, hashes or batch IDs.
 */
export async function uploadOwnerScope(): Promise<string> {
  const current = await currentSession();
  // A session without a verified subject must not share one "undefined" scope.
  if (!current || !current.session.subject) redirect("/login");
  return createHash("sha256").update(`mp-upload-owner-v1:${current.session.subject}`).digest("hex");
}

/** Maps API failures while rendering: 401 ends the session, 403/404 hide the page. */
export function renderFailure(error: unknown): never {
  if (error instanceof ApiError) {
    if (error.status === 401) redirect("/auth/expired");
    if (error.status === 403 || error.status === 404) notFound();
  }
  throw error;
}

export async function load<T>(promise: Promise<T>): Promise<T> {
  try {
    return await promise;
  } catch (error) {
    unstable_rethrow(error);
    renderFailure(error);
  }
}

export const requireViewer = cache(async (): Promise<{ client: ApiClient; viewer: Viewer }> => {
  const client = await staffClient();
  const viewer = await load(loadViewer(client));
  if (!canUseDashboard(viewer)) redirect("/invitations");
  return { client, viewer };
});

export interface OrgScope {
  client: ApiClient;
  viewer: Viewer;
  org: ViewerOrganization;
}

export async function requireOrg(orgParam: string, capability: Capability = "metadata"): Promise<OrgScope> {
  const { client, viewer } = await requireViewer();
  const decision = decideAccess(viewer, orgParam, undefined, capability);
  if (!decision.ok) notFound();
  return { client, viewer, org: decision.org };
}

export interface EventScope extends OrgScope {
  event: OrganizerEvent;
}

/**
 * P6-013: one read of an event per server render. The event layout and its page both call
 * requireEvent; without this a full page load asked the API for the same event twice. Callers
 * check the role (decideAccess) before calling it, and the API authorizes the read itself.
 */
const readEvent = cache(async (eventId: string): Promise<OrganizerEvent> => {
  const client = await staffClient();
  return client.get<OrganizerEvent>(`/v1/organizer/events/${eventId}`);
});

export async function requireEvent(
  orgParam: string,
  eventParam: string,
  capability: Capability = "metadata",
): Promise<EventScope> {
  const { client, viewer } = await requireViewer();
  // Role check happens before the event (or anything else) is requested.
  const decision = decideAccess(viewer, orgParam, eventParam, capability);
  if (!decision.ok || !decision.eventId) notFound();
  const event = await load(readEvent(decision.eventId));
  if (event.organizationId !== decision.org.id) notFound();
  return { client, viewer, org: decision.org, event };
}

/**
 * Runs a mutation from a server action and redirects with a fixed flash code. Redirects
 * are issued outside the try block so Next.js control flow is never swallowed.
 */
export async function act(
  path: string,
  run: () => Promise<NoticeCode | { notice: NoticeCode; path: string }>,
  conflict: ErrorCode = "conflict",
): Promise<never> {
  let target: string;
  try {
    const result = await run();
    // Redirects reuse shared layouts. Refresh after success so their event metadata
    // is rendered again from the API's no-store response in the same navigation.
    refresh();
    target =
      typeof result === "string"
        ? withFlash(path, { notice: result })
        : withFlash(result.path, { notice: result.notice });
  } catch (error) {
    unstable_rethrow(error);
    if (error instanceof ApiError && error.status === 401) redirect("/auth/expired");
    target = withFlash(path, { error: errorCodeFor(error, conflict) });
  }
  redirect(target);
}
