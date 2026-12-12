"use server";

import { FormError, oneOf } from "../../../../../../../lib/forms.ts";
import { parseUuid } from "../../../../../../../lib/ids.ts";
import { act, staffClient } from "../../../../../../../server/staff.ts";

const INTENTS = ["open", "close"] as const;

/** P4-009: owners and admins open or close an event's upload window; the API decides. */
export async function changeUploadWindow(form: FormData) {
  const orgId = parseUuid(form.get("organizationId"));
  const eventId = parseUuid(form.get("eventId"));
  const base = orgId && eventId ? `/dashboard/o/${orgId}/events/${eventId}/upload` : "/dashboard";
  await act(
    base,
    async () => {
      if (!orgId || !eventId) throw new FormError("event is invalid");
      const intent = oneOf(form, "intent", INTENTS);
      await (await staffClient()).send("PUT", `/v1/organizer/events/${eventId}/upload-window`, {
        body: { isOpen: intent === "open" },
      });
      return intent === "open" ? "upload_window_opened" : "upload_window_closed";
    },
    "transition",
  );
}
