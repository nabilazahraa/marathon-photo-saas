"use server";

import { ApiError } from "../../../../../../../lib/api-client.ts";
import { FormError } from "../../../../../../../lib/forms.ts";
import { parseUuid } from "../../../../../../../lib/ids.ts";
import { runnerReturnPath } from "../../../../../../../lib/match-review.ts";
import { parseCorrectionForm, parseReviewForm, registrationByBibPath } from "../../../../../../../lib/photo-library.ts";
import { act, staffClient } from "../../../../../../../server/staff.ts";

function scope(form: FormData) {
  const orgId = parseUuid(form.get("organizationId"));
  const eventId = parseUuid(form.get("eventId"));
  // Return to the runner's photos (same group pages, scrolled to the one just reviewed), or the list.
  const path =
    orgId && eventId
      ? runnerReturnPath(orgId, eventId, {
          runner: form.get("runner"),
          cursor: form.get("cursor"),
          matchId: form.get("returnMatchId"),
          view: form.get("view"),
          wpage: form.get("wpage"),
          page: form.get("page"),
          opage: form.get("opage"),
        })
      : "/dashboard";
  return { eventId, path };
}

const REVIEWED = { approve: "match_approved", reject: "match_rejected", reset: "match_undone" } as const;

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
      return REVIEWED[review.action];
    },
    // P6-027: every 409 (changed since the page loaded, or the reading is approved for another
    // runner) is one message.
    "review_conflict",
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
      if (active.length !== 1) throw new FormError("no single active runner has that bib", "bib_no_runner");
      try {
        await client.send(
          "POST",
          `/v1/organizer/events/${eventId}/detected-bibs/${correction.detectedBibId}/correction`,
          { body: { ...correction.body, registrationId: active[0]!.id } },
        );
      } catch (error) {
        // The API answers 422 when the bib is outside the event's bib rules.
        if (error instanceof ApiError && error.status === 422) throw new FormError("bib outside the event's rules", "bib_rules");
        throw error;
      }
      return "bib_corrected";
    },
    "review_conflict",
  );
}
