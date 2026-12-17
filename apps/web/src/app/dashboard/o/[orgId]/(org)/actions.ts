"use server";

import { FormError, localDateTime, oneOf, optionalText, slug, text } from "../../../../../lib/forms.ts";
import { parseUuid } from "../../../../../lib/ids.ts";
import { GRANTABLE_ROLES } from "../../../../../lib/roles.ts";
import type { OrganizerEvent } from "../../../../../lib/types.ts";
import { act, staffClient } from "../../../../../server/staff.ts";

function orgFrom(form: FormData): string {
  const id = parseUuid(form.get("organizationId"));
  if (!id) throw new FormError("organization is invalid");
  return id;
}

export async function createEvent(form: FormData) {
  const orgId = parseUuid(form.get("organizationId")) ?? "";
  await act(`/dashboard/o/${orgId}/events/new`, async () => {
    const organizationId = orgFrom(form);
    const timezoneName = text(form, "timezoneName", 64);
    const body = {
      id: crypto.randomUUID(),
      organizationId,
      name: text(form, "name"),
      slug: slug(form, "slug"),
      timezoneName,
      startsAt: localDateTime(form, "startsAt", timezoneName),
      locationLabel: optionalText(form, "locationLabel"),
      galleryMode: oneOf(form, "galleryMode", ["paid", "free"] as const),
    };
    const event = await (await staffClient()).send<OrganizerEvent>("POST", "/v1/organizer/events", { body });
    return { notice: "created", path: `/dashboard/o/${organizationId}/events/${event.id}` };
  });
}

export async function inviteStaff(form: FormData) {
  const orgId = parseUuid(form.get("organizationId")) ?? "";
  // P6-033: a refusal comes back to the form (?on=invite) with the page's own wording.
  await act(`/dashboard/o/${orgId}/members?on=invite#invite`, async () => {
    const organizationId = orgFrom(form);
    const body = { email: text(form, "email", 320), role: oneOf(form, "role", GRANTABLE_ROLES) };
    await (await staffClient()).send("POST", `/v1/organizer/organizations/${organizationId}/invitations`, { body });
    return { notice: "invited", path: `/dashboard/o/${organizationId}/members` };
  });
}

export async function updateMember(form: FormData) {
  const orgId = parseUuid(form.get("organizationId")) ?? "";
  await act(`/dashboard/o/${orgId}/members?on=member`, async () => {
    const organizationId = orgFrom(form);
    const membershipId = parseUuid(form.get("membershipId"));
    if (!membershipId) throw new FormError("member is invalid");
    const body =
      form.get("intent") === "revoke"
        ? { status: "revoked" }
        : { role: oneOf(form, "role", GRANTABLE_ROLES) };
    await (await staffClient()).send(
      "PATCH",
      `/v1/organizer/organizations/${organizationId}/members/${membershipId}`,
      { body },
    );
    return { notice: "saved", path: `/dashboard/o/${organizationId}/members` };
  });
}
