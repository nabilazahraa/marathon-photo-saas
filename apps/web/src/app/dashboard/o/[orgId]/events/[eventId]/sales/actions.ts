"use server";

import { FormError } from "../../../../../../../lib/forms.ts";
import { parseUuid } from "../../../../../../../lib/ids.ts";
import { act, staffClient } from "../../../../../../../server/staff.ts";

/** P5-003: request a full or partial refund. The order changes only once the payment
 * provider confirms the refund. */
export async function requestRefund(form: FormData) {
  const orgId = parseUuid(form.get("organizationId"));
  const eventId = parseUuid(form.get("eventId"));
  const orderId = parseUuid(form.get("orderId"));
  const base = orgId && eventId ? `/dashboard/o/${orgId}/events/${eventId}/sales` : "/dashboard";
  await act(base, async () => {
    if (!orgId || !eventId || !orderId) throw new FormError("order is invalid");
    const scope = form.get("scope");
    const items = form.getAll("orderItemId").map(parseUuid);
    if (items.some((id) => id === null) || items.length > 100) throw new FormError("lines are invalid");
    let body: { orderItemIds?: (string | null)[] };
    if (scope === "all") body = {};
    else if (scope === "selected" && items.length > 0) body = { orderItemIds: items };
    else throw new FormError("tick at least one line to refund");
    await (await staffClient()).send("POST", `/v1/organizer/events/${eventId}/orders/${orderId}/refunds`, { body });
    return "saved";
  });
}
