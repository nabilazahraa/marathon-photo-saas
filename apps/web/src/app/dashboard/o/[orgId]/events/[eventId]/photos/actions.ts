"use server";

import { FormError } from "../../../../../../../lib/forms.ts";
import { parseUuid } from "../../../../../../../lib/ids.ts";
import { libraryHref, publishableIds } from "../../../../../../../lib/library-page.ts";
import {
  deleteAllPhotos,
  parseDeleteAllForm,
  parseDeletionForm,
  parsePublicationForm,
  photoDeletionPath,
} from "../../../../../../../lib/photo-library.ts";
import { act, staffClient } from "../../../../../../../server/staff.ts";

/** The library address to return to: the same tab and page when the form names them (checked values only). */
function returnPath(form: FormData, orgId: string | null, eventId: string | null): string {
  if (!orgId || !eventId) return "/dashboard";
  return libraryHref(`/dashboard/o/${orgId}/events/${eventId}/photos`, {
    status: form.get("viewStatus"),
    after: form.get("viewAfter"),
    page: form.get("viewPage"),
  });
}

/**
 * P6-026: Publish sends only the ticked photos the page showed as ready (a thumbnail came back);
 * the others are left out. The API still checks every photo's previews and refuses the whole
 * request (409) if one is not ready.
 */
export async function changePublication(form: FormData) {
  const orgId = parseUuid(form.get("organizationId"));
  const eventId = parseUuid(form.get("eventId"));
  const publishing = form.get("publicationStatus") === "published";
  await act(
    returnPath(form, orgId, eventId),
    async () => {
      if (!orgId || !eventId) throw new FormError("event is invalid");
      const { status, photoIds } = parsePublicationForm(form);
      const ids = status === "published" ? publishableIds(form, photoIds) : photoIds;
      await (await staffClient()).send("PATCH", `/v1/organizer/events/${eventId}/photos/publication`, {
        body: { publicationStatus: status, photoIds: ids },
      });
      return status === "published" ? "photos_published" : status === "hidden" ? "photos_hidden" : "photos_in_review";
    },
    publishing ? "publish_refused" : "stale",
  );
}

/** Irreversible organizer deletion (owners/admins; the API re-checks the review capability). */
export async function deletePhotos(form: FormData) {
  const orgId = parseUuid(form.get("organizationId"));
  const eventId = parseUuid(form.get("eventId"));
  await act(
    returnPath(form, orgId, eventId),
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
