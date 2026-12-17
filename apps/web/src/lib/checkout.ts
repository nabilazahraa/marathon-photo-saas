/**
 * P6-037 (round 33): display helpers for the runner checkout pages: the payment hand-off,
 * the payment return and "Your photo orders". Display only: nothing here creates, prices,
 * pays or grants anything, and nothing here reads the payment provider's address.
 */
import type { OrderNotice, OrderState } from "./orders.ts";

/** The trip rail's steps, from checking the order to the finish flag. */
export const TRIP_STEPS = [
  { title: "Check your order", detail: "Here, on fotosho." },
  { title: "Pay", detail: "On the payment provider’s page." },
  { title: "Come back", detail: "We wait for the provider to confirm." },
] as const;

/** The finish flag: the rail's last line. It is never a current step: photos are ready only
 * when the API says the order is paid, and then the runner is sent on to their photos. */
export const TRIP_FINISH = { title: "Your photos are ready", detail: "Once the payment is confirmed." } as const;

export type TripStepStatus = "done" | "now" | "todo";

/** Where the runner is: 1 on the payment page, 3 when back from the provider. */
export type TripCurrent = 1 | 3;

export function tripStatuses(current: TripCurrent): TripStepStatus[] {
  return TRIP_STEPS.map((_, index) => (index + 1 < current ? "done" : index + 1 === current ? "now" : "todo"));
}

/** How a notice on the orders page is drawn: the finish flag when the photos are ready, the
 * error style when the payment did not complete, otherwise the plain notice. Only the fixed
 * notice codes count; anything else in the address is ignored. */
export type NoticeTone = "finish" | "error" | "plain";

const FINISH: ReadonlySet<OrderNotice> = new Set<OrderNotice>(["paid", "coupon_paid"]);

export function noticeTone(params: Record<string, string | string[] | undefined>): NoticeTone {
  const n = params.n;
  if (typeof n !== "string") return "plain";
  if (FINISH.has(n as OrderNotice)) return "finish";
  if (n === "payment_not_completed") return "error";
  return "plain";
}

/** The way back from a checkout page: the runner's gallery, or their orders when the session
 * names no event. */
export function backLink(galleryHref: string | null): { href: string; label: string } {
  return galleryHref ? { href: galleryHref, label: "Back to your photos" } : { href: "/participant/orders", label: "Your orders" };
}

/** Only a paid order gets the filled status chip. */
export function stateTone(state: OrderState): "ok" | "plain" {
  return state === "paid" ? "ok" : "plain";
}
