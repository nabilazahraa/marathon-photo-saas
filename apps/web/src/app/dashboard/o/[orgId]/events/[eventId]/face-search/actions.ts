"use server";

import { FormError, oneOf } from "../../../../../../../lib/forms.ts";
import { faceSettingsBody } from "../../../../../../../lib/face-attestation.ts";
import { parseUuid } from "../../../../../../../lib/ids.ts";
import { act, staffClient } from "../../../../../../../server/staff.ts";

const INTENTS = ["on", "search-on", "search-off", "off"] as const;

/** P4-004 part 2: owners and admins turn face search on or off; the API decides. */
export async function changeFaceSettings(form: FormData) {
  const orgId = parseUuid(form.get("organizationId"));
  const eventId = parseUuid(form.get("eventId"));
  const base = orgId && eventId ? `/dashboard/o/${orgId}/events/${eventId}/face-search` : "/dashboard";
  await act(
    base,
    async () => {
      if (!orgId || !eventId) throw new FormError("event is invalid");
      const intent = oneOf(form, "intent", INTENTS);
      const attested = form.get("attest") === "yes";
      if (intent === "on" && !attested) throw new FormError("attestation is required");
      const body = faceSettingsBody(intent, attested);
      await (await staffClient()).send("PUT", `/v1/organizer/events/${eventId}/face-settings`, { body });
      return intent === "off" ? "face_search_off" : "saved";
    },
    "transition",
  );
}
