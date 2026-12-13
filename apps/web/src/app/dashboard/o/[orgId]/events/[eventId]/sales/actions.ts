"use server";

import { FormError, currency, oneOf } from "../../../../../../../lib/forms.ts";
import { parseUuid } from "../../../../../../../lib/ids.ts";
import { act, staffClient } from "../../../../../../../server/staff.ts";

/** P5-003: request a full or partial refund. The order changes only once the payment
 * provider confirms the refund. P5-014: sent from the order page's confirmation step, and
 * returns to that order. */
export async function requestRefund(form: FormData) {
  const orgId = parseUuid(form.get("organizationId"));
  const eventId = parseUuid(form.get("eventId"));
  const orderId = parseUuid(form.get("orderId"));
  const sales = orgId && eventId ? `/dashboard/o/${orgId}/events/${eventId}/sales` : "/dashboard";
  const base = orgId && eventId && orderId ? `${sales}/orders/${orderId}` : sales;
  await act(base, async () => {
    if (!orgId || !eventId || !orderId) throw new FormError("order is invalid");
    const scope = form.get("scope");
    const items = form.getAll("orderItemId").map(parseUuid);
    if (items.some((id) => id === null) || items.length > 100) throw new FormError("lines are invalid");
    let body: { orderItemIds?: (string | null)[] };
    // P5-014: the confirmation step sends the lines it showed, for "all" too, so a refund
    // that failed meanwhile cannot widen this one.
    if (scope === "all") body = items.length > 0 ? { orderItemIds: items } : {};
    else if (scope === "selected" && items.length > 0) body = { orderItemIds: items };
    else throw new FormError("tick at least one line to refund");
    await (await staffClient()).send("POST", `/v1/organizer/events/${eventId}/orders/${orderId}/refunds`, { body });
    return "refund_requested";
  }, "refund_refused");
}

/** P5-005: turn selling on or off. Payments are collected in the platform's account and
 * every sale is added to the organizer's balance. */
export async function setSelling(form: FormData) {
  const orgId = parseUuid(form.get("organizationId"));
  const eventId = parseUuid(form.get("eventId"));
  const base = orgId && eventId ? `/dashboard/o/${orgId}/events/${eventId}/sales` : "/dashboard";
  await act(
    base,
    async () => {
      if (!orgId || !eventId) throw new FormError("event is invalid");
      const enabled = oneOf(form, "enabled", ["true", "false"] as const) === "true";
      const body = enabled ? { enabled, currency: currency(form, "currency") } : { enabled };
      await (await staffClient()).send("PUT", `/v1/organizer/events/${eventId}/payments`, { body });
      return enabled ? "selling_on" : "selling_off";
    },
    "selling_refused",
  );
}
