"use server";

import { FormError, integer, localDateTime, oneOf, optionalInteger, optionalText, text } from "../../../../../../../lib/forms.ts";
import { parseUuid } from "../../../../../../../lib/ids.ts";
import { act, requireEvent, staffClient } from "../../../../../../../server/staff.ts";

const PERCENTS = ["10", "20", "30", "40", "50", "60", "70", "80", "90", "100"] as const;

function base(form: FormData): { orgId: string | null; eventId: string | null; path: string } {
  const orgId = parseUuid(form.get("organizationId"));
  const eventId = parseUuid(form.get("eventId"));
  return { orgId, eventId, path: orgId && eventId ? `/dashboard/o/${orgId}/events/${eventId}/coupons` : "/dashboard" };
}

/** P5-013: create a shared coupon (one code, typed or generated) or a batch of single-use
 * codes. The API checks every value again; codes are never put in the page address.
 * P6-031: a refusal comes back to the New coupon form (?form=new#new); the new coupon's id
 * (a UUID, never the code) marks its row in the list. */
export async function createCoupon(form: FormData) {
  const { orgId, eventId, path } = base(form);
  await act(
    orgId && eventId ? `${path}?form=new#new` : path,
    async () => {
      if (!orgId || !eventId) throw new FormError("event is invalid");
      const { event } = await requireEvent(orgId, eventId, "billing");
      const kind = oneOf(form, "kind", ["shared", "single_use"] as const);
      const body: Record<string, unknown> = {
        name: text(form, "name", 80),
        percentOff: Number(oneOf(form, "percentOff", PERCENTS)),
        appliesTo: oneOf(form, "appliesTo", ["any", "single_photo", "all_event_photos"] as const),
        kind,
      };
      const expiresAt = localDateTime(form, "expiresAt", event.timezoneName);
      if (expiresAt) body.expiresAt = expiresAt;
      if (kind === "shared") {
        const code = optionalText(form, "code", 64);
        if (code) body.code = code;
        const maxUses = optionalInteger(form, "maxUses", 1, 100000);
        if (maxUses !== null) body.maxUses = maxUses;
      } else {
        body.count = integer(form, "count", 1, 1000);
      }
      const created = await (await staffClient()).send<{ id?: unknown }>("POST", `/v1/organizer/events/${eventId}/coupons`, { body });
      const id = parseUuid(created?.id);
      return { notice: "coupon_created", path: id ? `${path}?added=${id}` : path };
    },
    "coupon_code_taken",
  );
}

/** P5-013: turn a coupon on or off. Orders already placed keep their discount. */
export async function setCouponActive(form: FormData) {
  const { orgId, eventId, path } = base(form);
  const couponId = parseUuid(form.get("couponId"));
  await act(path, async () => {
    if (!orgId || !eventId || !couponId) throw new FormError("coupon is invalid");
    const active = oneOf(form, "active", ["true", "false"] as const) === "true";
    await (await staffClient()).send("PUT", `/v1/organizer/events/${eventId}/coupons/${couponId}`, { body: { active } });
    return active ? "coupon_on" : "coupon_off";
  });
}
