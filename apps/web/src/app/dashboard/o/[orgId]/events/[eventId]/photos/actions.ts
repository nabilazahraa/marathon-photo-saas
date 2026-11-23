"use server";

import { FormError } from "../../../../../../../lib/forms.ts";
import { parseUuid } from "../../../../../../../lib/ids.ts";
import { parsePublicationForm } from "../../../../../../../lib/photo-library.ts";
import { act, staffClient } from "../../../../../../../server/staff.ts";

export async function changePublication(form: FormData) {
  const orgId = parseUuid(form.get("organizationId"));
  const eventId = parseUuid(form.get("eventId"));
  const path = orgId && eventId ? `/dashboard/o/${orgId}/events/${eventId}/photos` : "/dashboard";
  await act(
    path,
    async () => {
      if (!orgId || !eventId) throw new FormError("event is invalid");
      const { status, photoIds } = parsePublicationForm(form);
      await (await staffClient()).send("PATCH", `/v1/organizer/events/${eventId}/photos/publication`, {
        body: { publicationStatus: status, photoIds },
      });
      return "publication_saved";
    },
    "stale",
  );
}
