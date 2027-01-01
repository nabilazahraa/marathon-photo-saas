"use server";
import { FormError } from "../../../../lib/forms.ts";
import { parseUuid } from "../../../../lib/ids.ts";
import { act, staffClient } from "../../../../server/staff.ts";

const PATH = "/dashboard/admin/approvals";
const PARTS = ["event", "cover", "logo"] as const;

function eventIdOf(form: FormData): string {
  const id = parseUuid(form.get("eventId"));
  if (!id) throw new FormError("Invalid event");
  return id;
}

/** Approves everything the page showed as waiting, or nothing if any of it has changed. */
export async function approveEvent(form: FormData) {
  await act(PATH, async () => {
    const id = eventIdOf(form);
    const versions: Record<string, string> = {};
    for (const part of PARTS) {
      const version = form.get(`version-${part}`);
      if (typeof version === "string" && version) versions[part] = version;
    }
    const answer = await (await staffClient()).send<{ ownerEmailed: boolean }>("POST", `/v1/admin/approvals/${id}/decisions`, { body: { versions, approve: true } });
    return answer.ownerEmailed ? "approval_approved" : "approval_approved_no_email";
  }, "approval_changed");
}

/** Refuses one part for one fixed reason; the choice is "part:reason". */
export async function rejectEvent(form: FormData) {
  await act(PATH, async () => {
    const id = eventIdOf(form);
    const [part, reason] = String(form.get("refusal") ?? "").split(":");
    const known = PARTS.find((name) => name === part);
    const version = known ? form.get(`version-${known}`) : null;
    if (!known || !reason || typeof version !== "string" || !version) throw new FormError("Pick a reason", "approval_reason");
    // A form sends a line break as two characters; the box and the limit count one.
    const note = String(form.get("note") ?? "").replace(/\r\n?/g, "\n").trim();
    if (note.length > 500) throw new FormError("Note is too long", "approval_note");
    const answer = await (await staffClient()).send<{ ownerEmailed: boolean }>("POST", `/v1/admin/approvals/${id}/decisions`, {
      body: { versions: { [known]: version }, approve: false, reason, note: note || null },
    });
    return answer.ownerEmailed ? "approval_rejected" : "approval_rejected_no_email";
  }, "approval_changed");
}
