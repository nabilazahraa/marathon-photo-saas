"use server";

import { FormError, integer, oneOf, slug, text } from "../../../lib/forms.ts";
import { parseUuid } from "../../../lib/ids.ts";
import { PHOTO_EMAIL_LIMIT_MAX } from "../../../lib/photo-emails.ts";
import { act, staffClient } from "../../../server/staff.ts";

const PATH = "/dashboard/admin";

function uuidField(form: FormData, name: string): string {
  const value = parseUuid(form.get(name));
  if (!value) throw new FormError(`${name} is invalid`);
  return value;
}

export async function createOrganization(form: FormData) {
  await act(PATH, async () => {
    const body = { id: crypto.randomUUID(), name: text(form, "name"), slug: slug(form, "slug") };
    await (await staffClient()).send("POST", "/v1/admin/organizations", { body });
    return "created";
  });
}

export async function changeOrganizationStatus(form: FormData) {
  await act(
    PATH,
    async () => {
      const id = uuidField(form, "organizationId");
      const status = oneOf(form, "status", ["active", "suspended", "closed"] as const);
      await (await staffClient()).send("POST", `/v1/admin/organizations/${id}/status`, {
        body: { status },
      });
      return "status_changed";
    },
    "transition",
  );
}

export async function inviteOwner(form: FormData) {
  await act(PATH, async () => {
    const id = uuidField(form, "organizationId");
    const email = text(form, "email", 320);
    await (await staffClient()).send("POST", `/v1/admin/organizations/${id}/owner-invitations`, {
      body: { email },
    });
    return "invited";
  });
}

/** P6-069: how many "your photos are ready" emails may go out a day, for all organizers. 0 is off. */
export async function setPhotoEmailLimit(form: FormData) {
  await act(PATH, async () => {
    const dailyLimit = integer(form, "dailyLimit", 0, PHOTO_EMAIL_LIMIT_MAX);
    await (await staffClient()).send("PUT", "/v1/admin/photo-emails", { body: { dailyLimit } });
    return dailyLimit === 0 ? "photo_emails_off" : "photo_emails_on";
  });
}
