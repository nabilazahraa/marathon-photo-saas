"use server";

import { FormError } from "../../../../../../../lib/forms.ts";
import { parseUuid } from "../../../../../../../lib/ids.ts";
import { runnerReturnPath } from "../../../../../../../lib/match-review.ts";
import { parseCorrectionForm, parseReviewForm, registrationByBibPath } from "../../../../../../../lib/photo-library.ts";
import { act, staffClient } from "../../../../../../../server/staff.ts";

function scope(form: FormData) {
  const orgId = parseUuid(form.get("organizationId"));
  const eventId = parseUuid(form.get("eventId"));
  // Return to the runner's photos (same page, scrolled to the one just reviewed), or the list.
  const path =
    orgId && eventId
      ? runnerReturnPath(orgId, eventId, {
          runner: form.get("runner"),
          cursor: form.get("cursor"),
          matchId: form.get("returnMatchId"),
          view: form.get("view"),
          page: form.get("page"),
        })
      : "/dashboard";
  return { eventId, path };
}

export async function reviewMatch(form: FormData) {
  const { eventId, path } = scope(form);
  await act(
    path,
    async () => {
      if (!eventId) throw new FormError("event is invalid");
      const review = parseReviewForm(form);
      await (await staffClient()).send(
        "POST",
        `/v1/organizer/events/${eventId}/matches/${review.matchId}/${review.action}`,
        { body: review.body },
      );
      return "match_reviewed";
    },
    "stale",
  );
}

export async function correctBib(form: FormData) {
  const { eventId, path } = scope(form);
  await act(
    path,
    async () => {
      if (!eventId) throw new FormError("event is invalid");
      const correction = parseCorrectionForm(form);
      const client = await staffClient();
      // The corrected bib must belong to exactly one active runner; the API rechecks it.
      const found = await client.get<{ items: { id: string; status: string }[] }>(
        registrationByBibPath(eventId),
        { bibNumber: correction.body.correctedBibNumber },
      );
      const active = found.items.filter((r) => r.status === "active");
      if (active.length !== 1) throw new FormError("no single active runner has that bib");
      await client.send(
        "POST",
        `/v1/organizer/events/${eventId}/detected-bibs/${correction.detectedBibId}/correction`,
        { body: { ...correction.body, registrationId: active[0]!.id } },
      );
      return "bib_corrected";
    },
    "stale",
  );
}
