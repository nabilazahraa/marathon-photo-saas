"use server";
import { FormError, oneOf, text } from "../../../../../lib/forms.ts";
import { parseUuid } from "../../../../../lib/ids.ts";
import { ApiError } from "../../../../../lib/api-client.ts";
import { act, staffClient } from "../../../../../server/staff.ts";

/** P6-067: takes one event away from runners, or gives it back. */
export async function setEventHidden(form: FormData) {
  const id = parseUuid(form.get("eventId"));
  if (!id) throw new FormError("Invalid event");
  await act(`/dashboard/admin/events/${id}`, async () => {
    const hidden = oneOf(form, "hidden", ["yes", "no"] as const) === "yes";
    await (await staffClient()).send("PUT", `/v1/admin/events/${id}/visibility`, { body: { hidden } });
    return hidden ? "event_hidden" : "event_shown";
  });
}

export async function saveAdminEvent(form: FormData) {
  const id = parseUuid(form.get("eventId"));
  if (!id) throw new FormError("Invalid event");
  await act(`/dashboard/admin/events/${id}`, async () => {
    const name = text(form, "name", 200);
    const timezoneName = text(form, "timezoneName", 100);
    const expectedVersion = text(form, "expectedVersion", 32);
    const time = String(form.get("startsAt") ?? "").trim();
    if (time && (!/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(?::\d{2}(?:\.\d{1,3})?)?$/.test(time) || !Number.isFinite(Date.parse(time + "Z")))) {
      throw new ApiError(422, "invalid_request");
    }
    const locationLabel = String(form.get("locationLabel") ?? "").trim() || null;
    if (locationLabel && locationLabel.length > 200) throw new ApiError(422, "invalid_request");
    await (await staffClient()).send("PUT", `/v1/admin/events/${id}/details`, { body: {
      name, timezoneName, expectedVersion, locationLabel, startsAt: time ? time + "Z" : null,
    } });
    return "saved";
  }, "admin_event_conflict");
}
