"use server";

import { FormError } from "../../../../../../../lib/forms.ts";
import { parseUuid } from "../../../../../../../lib/ids.ts";
import {
  deleteAllPhotos,
  parseDeleteAllForm,
  parseDeletionForm,
  parsePublicationForm,
  photoDeletionPath,
} from "../../../../../../../lib/photo-library.ts";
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

/** Irreversible organizer deletion (owners/admins; the API re-checks the review capability). */
export async function deletePhotos(form: FormData) {
  const orgId = parseUuid(form.get("organizationId"));
  const eventId = parseUuid(form.get("eventId"));
  const path = orgId && eventId ? `/dashboard/o/${orgId}/events/${eventId}/photos` : "/dashboard";
  await act(
    path,
    async () => {
      if (!orgId || !eventId) throw new FormError("event is invalid");
      const { photoIds } = parseDeletionForm(form);
      await (await staffClient()).send("POST", photoDeletionPath(eventId), { body: { photoIds } });
      return "photos_deleted";
    },
    "stale",
  );
}

/** Irreversible deletion of every photo in the event, after a typed confirmation. */
export async function deleteAllEventPhotos(form: FormData) {
  const orgId = parseUuid(form.get("organizationId"));
  const eventId = parseUuid(form.get("eventId"));
  const path = orgId && eventId ? `/dashboard/o/${orgId}/events/${eventId}/photos` : "/dashboard";
  await act(
    path,
    async () => {
      if (!orgId || !eventId) throw new FormError("event is invalid");
      parseDeleteAllForm(form);
      const { remaining } = await deleteAllPhotos(await staffClient(), eventId);
      return remaining ? "photos_deleted_more_remain" : "photos_deleted";
    },
    "stale",
  );
}
