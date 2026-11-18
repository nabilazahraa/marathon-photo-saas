import type { ApiClient } from "./api-client.ts";
import { FormError, integer, text } from "./forms.ts";
import { parseUuid } from "./ids.ts";
import { isMembershipRole } from "./roles.ts";
import type { OwnInvitation, Page } from "./types.ts";
import { landingPath, loadViewer } from "./viewer.ts";

/** Invitation metadata stays separate from active organization capabilities. */
export async function loadInvitations(client: ApiClient): Promise<OwnInvitation[]> {
  const result = await client.get<Page<OwnInvitation>>("/v1/staff/invitations");
  return result.items.filter((item) =>
    parseUuid(item.membershipId) && parseUuid(item.organizationId) &&
    isMembershipRole(item.role) && Number.isSafeInteger(item.invitationRevision) &&
    item.invitationRevision > 0,
  );
}

export async function acceptOwnInvitation(client: ApiClient, form: FormData): Promise<string> {
  const id = parseUuid(text(form, "membershipId", 36));
  if (!id) throw new FormError("Invalid invitation");
  const invitationRevision = integer(form, "invitationRevision", 1, Number.MAX_SAFE_INTEGER);
  await client.send("POST", `/v1/staff/invitations/${id}/accept`, { body: { invitationRevision } });
  // Read live access after acceptance; never extend a session or manufacture a role.
  return landingPath(await loadViewer(client)) ?? "/invitations";
}
