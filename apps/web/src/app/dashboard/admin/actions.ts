"use server";

import { FormError, currency, integer, oneOf, slug, text } from "../../../lib/forms.ts";
import { parseUuid } from "../../../lib/ids.ts";
import type { AdminFeeContractView } from "../../../lib/types.ts";
import { act, staffClient } from "../../../server/staff.ts";

const PATH = "/dashboard/admin";
const INT_MAX = 2_147_483_647;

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

export async function saveFeeContract(form: FormData) {
  await act(
    PATH,
    async () => {
      const organizationId = uuidField(form, "organizationId");
      const eventId = uuidField(form, "eventId");
      const body = {
        participantTierLimit: integer(form, "participantTierLimit", 1, INT_MAX),
        registeredParticipantCount: integer(form, "registeredParticipantCount", 0, INT_MAX),
        fixedFeeMinor: integer(form, "fixedFeeMinor", 0, Number.MAX_SAFE_INTEGER),
        includedUniquePhotoCount: integer(form, "includedUniquePhotoCount", 0, INT_MAX),
        perExtraPhotoMinor: integer(form, "perExtraPhotoMinor", 0, Number.MAX_SAFE_INTEGER),
        currency: currency(form, "currency"),
      };
      const saved = await (await staffClient()).send<AdminFeeContractView>(
        "PUT",
        `/v1/admin/organizations/${organizationId}/events/${eventId}/fee-contract`,
        { body },
      );
      return {
        notice: "saved",
        path: `${PATH}?organizationId=${saved.organizationId}&eventId=${saved.eventId}`,
      };
    },
    "transition",
  );
}
