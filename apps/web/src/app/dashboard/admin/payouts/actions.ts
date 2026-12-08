"use server";

import { FormError, currency, text } from "../../../../lib/forms.ts";
import { parseUuid } from "../../../../lib/ids.ts";
import { majorToMinor } from "../../../../lib/payouts.ts";
import { act, staffClient } from "../../../../server/staff.ts";

/** P5-005: record a bank transfer paid to an organizer. The database refuses non-admins
 * and any amount above the organizer's balance in that currency. */
export async function recordPayout(form: FormData) {
  const organizationId = parseUuid(form.get("organizationId"));
  const base = organizationId
    ? `/dashboard/admin/payouts?organizationId=${organizationId}`
    : "/dashboard/admin/payouts";
  await act(
    base,
    async () => {
      if (!organizationId) throw new FormError("organization is invalid");
      const amountMinor = majorToMinor(form.get("amount"));
      if (!amountMinor) throw new FormError("amount is invalid");
      const paidOn = text(form, "paidOn", 10);
      if (!/^\d{4}-\d{2}-\d{2}$/.test(paidOn)) throw new FormError("paidOn is invalid");
      const body = {
        currency: currency(form, "currency"),
        amountMinor,
        paidOn,
        transferReference: text(form, "transferReference", 120),
      };
      await (await staffClient()).send("POST", `/v1/admin/organizations/${organizationId}/payouts`, { body });
      return "payout_recorded";
    },
    "payout_refused",
  );
}
