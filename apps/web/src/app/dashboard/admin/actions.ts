"use server";

import { FormError, oneOf, slug, text } from "../../../lib/forms.ts";
import { parseUuid } from "../../../lib/ids.ts";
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
