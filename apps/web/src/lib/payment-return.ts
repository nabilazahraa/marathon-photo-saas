import type { Order, OrderNotice } from "./orders.ts";

/**
 * P5-012: what the return page does when the payment gateway sends the runner back.
 *
 * The gateway's address carries its own result (PayFast: err_code, transaction_id,
 * validation_hash). None of it is read or trusted here: an order is paid only when the API
 * says so, after the gateway's own notification passed the verified webhook path. That
 * notification usually arrives a few seconds after the browser does, so the page waits.
 *
 * The first arrival is a cross-site navigation, and the participant session cookie is
 * SameSite=Strict, so the browser does not send it. That first page therefore reads
 * nothing and only moves the browser on to a clean address on this site ("bounce"); the
 * next request is same-site and carries the session.
 */

/** Seconds between two looks at the order while its payment is being confirmed. */
export const RETURN_POLL_SECONDS = 2;
/** Looks before the page stops refreshing and tells the runner it is still confirming. */
export const RETURN_MAX_WAITS = 30;

export type ReturnStep =
  /** First arrival from the gateway: move on to this site's own clean address. */
  | { show: "bounce"; next: string }
  /** Waiting for the gateway's confirmation: look again shortly. */
  | { show: "confirming"; next: string }
  /** Still no confirmation after the waiting time: stop refreshing. */
  | { show: "still_confirming" }
  /** Not signed in, or not this runner's order. */
  | { show: "unavailable" }
  /** Settled: back to the gallery, with a notice when there is something to say. */
  | { go: "gallery"; notice: OrderNotice | null };

export function returnPath(orderId: string, wait: number): string {
  return `/participant/orders/${orderId}/return?wait=${wait}`;
}

/** How many times this page has already waited, or null on the first arrival from the
 * gateway (no wait in the address, or one that is not ours). */
export function waitFrom(query: Record<string, string | string[] | undefined>): number | null {
  const value = query.wait;
  if (typeof value !== "string" || !/^[0-9]{1,3}$/.test(value)) return null;
  return Number(value);
}

/**
 * The next step. `order` is undefined while nothing was read (the first arrival), null when
 * the order is not available to this session, otherwise the order as the API reports it.
 */
export function returnStep(orderId: string, wait: number | null, order: Order | null | undefined): ReturnStep {
  if (wait === null || order === undefined) return { show: "bounce", next: returnPath(orderId, 0) };
  if (order === null) return { show: "unavailable" };
  switch (order.state) {
    case "awaiting_payment":
      return wait < RETURN_MAX_WAITS ? { show: "confirming", next: returnPath(orderId, wait + 1) } : { show: "still_confirming" };
    case "paid":
      return { go: "gallery", notice: "paid" };
    case "failed":
      return { go: "gallery", notice: "payment_not_completed" };
    case "cancelled":
      return { go: "gallery", notice: "payment_cancelled" };
    default:
      // Not started, or refunded since: the gallery shows the order as it stands.
      return { go: "gallery", notice: null };
  }
}

/** P5-012: whether an order that awaits payment cannot be continued from the payment page:
 * checkout gave no usable gateway form on a development stack, where the PayFast simulation
 * runs and the free adapter's test payment does not (a payment the free adapter started
 * before the simulation, or an API address the site cannot post to). The page then says so
 * instead of showing test-payment buttons that cannot work; the order ends by itself. */
export function cannotContinue(awaitingPayment: boolean, hasForm: boolean, environment: string | undefined): boolean {
  return awaitingPayment && !hasForm && environment === "development";
}

/** The key under which this tab remembers that it already sent the runner to the payment
 * page for an order, so the browser's Back button does not send them there again. */
export function leavingKey(orderId: string): string {
  return `marathon-photo:leaving:${orderId}`;
}

/** Whether the hand-off page should post its form by itself: once per tab per order. A
 * storage that cannot be read or written (private mode) never blocks the hand-off. */
export function shouldLeaveNow(storage: Pick<Storage, "getItem" | "setItem"> | null, orderId: string): boolean {
  if (!storage) return true;
  try {
    if (storage.getItem(leavingKey(orderId))) return false;
    storage.setItem(leavingKey(orderId), "1");
  } catch {
    // Fall through: leave now.
  }
  return true;
}
