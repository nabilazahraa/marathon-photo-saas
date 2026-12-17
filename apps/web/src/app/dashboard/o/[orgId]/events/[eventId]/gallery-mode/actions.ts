"use server";

import { FormError } from "../../../../../../../lib/forms.ts";
import { parseUuid } from "../../../../../../../lib/ids.ts";
import { act, staffClient } from "../../../../../../../server/staff.ts";

const MODES = new Set(["free", "prepaid", "paid"]);

/**
 * P5-001: the organizer chooses how runners get this event's photos (FR-PAY-01). P6-029: the
 * mode comes from the Switch to button the organizer pressed (its name is "mode"); the radio
 * rows are named "pick" and only choose which switch panel shows. The API checks it again.
 */
export async function updateGalleryMode(form: FormData) {
  const orgId = parseUuid(form.get("organizationId"));
  const eventId = parseUuid(form.get("eventId"));
  const base = orgId && eventId ? `/dashboard/o/${orgId}/events/${eventId}/gallery-mode` : "/dashboard";
  await act(base, async () => {
    if (!orgId || !eventId) throw new FormError("event is invalid");
    const mode = form.get("mode");
    // P6-029: the Switch button pressed must match the picked radio row, so an Enter in the radio
    // group (which presses a hidden button) or a stale panel can never switch to a mode the
    // organizer didn't pick.
    if (form.get("pick") !== mode) throw new FormError("pick does not match", "gallery_mode_pick");
    if (typeof mode !== "string" || !MODES.has(mode)) throw new FormError("mode is invalid");
    await (await staffClient()).send("PUT", `/v1/organizer/events/${eventId}/gallery-mode`, { body: { mode } });
    return "saved";
  });
}
