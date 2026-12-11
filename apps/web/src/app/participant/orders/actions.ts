"use server";

import { redirect, unstable_rethrow } from "next/navigation";
import { MAX_SELECTION } from "../../../lib/gallery-shop.ts";
import {
  failureFor,
  newOrderId,
  parseOrderId,
  parseUuidValue,
  safeDownloadUrl,
  safePaymentUrl,
  type OrderFailure,
  type OrderNotice,
  type ProductKind,
} from "../../../lib/orders.ts";
import { participantOrdersClient } from "../../../server/participant-orders.ts";
import { signedInEventId } from "../../../server/participant.ts";

const PAGE = "/participant/orders";

function done(notice: OrderNotice, page: string = PAGE): never {
  redirect(`${page}?n=${notice}`);
}

function failed(failure: OrderFailure, page: string = PAGE): never {
  redirect(`${page}?e=${failure}`);
}

/**
 * P5-011: where a form's result is shown. A form on the runner's gallery says so with
 * from=gallery and its result goes back there; everything else goes to the orders page.
 * The gallery's event comes from the server session, never from the form, so the only
 * thing a form can choose is which of the runner's own two pages it lands on.
 */
async function resultPage(formData: FormData | null): Promise<string> {
  if (formData !== null && formData.get("from") !== "gallery") return PAGE;
  let eventId: string | null = null;
  try {
    eventId = await signedInEventId();
  } catch {
    // The participant service did not answer: fall back to the orders page.
  }
  return eventId ? `/events/${eventId}/me` : PAGE;
}

/** The id rendered into the form, so a double submit replays one order. */
function orderIdFrom(formData: FormData, field = "newOrderId"): string {
  return parseOrderId(formData.get(field)) ?? newOrderId();
}

async function client() {
  const found = await participantOrdersClient();
  if (!found) failed("unauthenticated");
  return found;
}

/** All-event package in paid mode; in free mode the same call grants free access. */
export async function buyPackage(formData: FormData): Promise<void> {
  const orders = await client();
  let notice: OrderNotice = "created";
  try {
    const created = await orders.create(orderIdFrom(formData), [{ productKind: "all_event_photos" }]);
    if (created.accessGranted) notice = "granted";
    else if (created.supersededOrderIds.length > 0) notice = "created_replaced";
    else if (created.ownedPhotoOverlap.length > 0) notice = "created_overlap";
  } catch (error) {
    unstable_rethrow(error);
    failed(failureFor(error), await resultPage(formData));
  }
  // An order (paid mode) is continued from the orders page; free access shows where it was asked for.
  done(notice, notice === "granted" ? await resultPage(formData) : PAGE);
}

/**
 * P5-011: buy from the gallery in one step: place the order, start its checkout and go to
 * payment. The ticked photos (or buy=package for all the runner's photos) are all the form
 * chooses; the API prices the order from the organizer's settings and refuses photos that
 * are not the runner's. A repeat of the same submit replays the same order and checkout.
 */
export async function buyNow(formData: FormData): Promise<void> {
  const wantsPackage = formData.get("buy") === "package";
  let items: Array<{ productKind: ProductKind; photoId?: string }> = [{ productKind: "all_event_photos" }];
  if (!wantsPackage) {
    const ids = formData.getAll("photoId").map(parseUuidValue);
    if (ids.length === 0) failed("nothing_selected", await resultPage(formData));
    const unique = [...new Set(ids)];
    if (unique.includes(null) || unique.length > MAX_SELECTION) failed("invalid", await resultPage(formData));
    items = (unique as string[]).map((photoId) => ({ productKind: "single_photo" as const, photoId }));
  }
  const orders = await client();
  let next: string | null = null;
  let outcome: OrderNotice | "stale" = "granted";
  try {
    const created = await orders.create(orderIdFrom(formData, wantsPackage ? "packageOrderId" : "newOrderId"), items);
    // No order: the organizer made the gallery free in the meantime and access was granted.
    if (created.order) {
      const result = await orders.checkout(created.order.id);
      // A real gateway's payment page, or the test payment page on test stacks.
      if (result.state === "awaiting_payment") next = safePaymentUrl(result) ?? `${PAGE}/${created.order.id}/pay`;
      // A repeated submit of an order that is already settled: say so instead of a dead end.
      else outcome = result.state === "paid" ? "paid" : "stale";
    }
  } catch (error) {
    unstable_rethrow(error);
    failed(failureFor(error), await resultPage(formData));
  }
  if (next) redirect(next);
  if (outcome === "stale") failed("failed", await resultPage(formData));
  done(outcome, await resultPage(formData));
}

export async function startCheckout(formData: FormData): Promise<void> {
  const orderId = parseUuidValue(formData.get("orderId"));
  if (!orderId) failed("invalid", await resultPage(formData));
  const orders = await client();
  let next: string = `${PAGE}/${orderId}/pay`;
  try {
    const result = await orders.checkout(orderId);
    next = safePaymentUrl(result) ?? next;
  } catch (error) {
    unstable_rethrow(error);
    failed(failureFor(error), await resultPage(formData));
  }
  // A real gateway's payment page, or the test payment page on test stacks.
  redirect(next);
}

/** The test payment page's buttons (test and flagged development stacks only; the API
 * answers 404 elsewhere). The order is paid only through the verified webhook path.
 * P5-011: the runner lands back in their gallery, where bought photos show Download. */
export async function payTestOrder(formData: FormData): Promise<void> {
  const page = await resultPage(null);
  const orderId = parseUuidValue(formData.get("orderId"));
  const outcome = formData.get("outcome");
  if (!orderId || (outcome !== "succeeded" && outcome !== "cancelled")) failed("invalid", page);
  const orders = await client();
  let notice: OrderNotice = "payment_not_completed";
  try {
    const result = await orders.testPayment(orderId, outcome);
    // Say "paid" only when the order really is paid after the verified webhook ran.
    if (result.orderState === "paid") notice = "paid";
    else if (outcome === "cancelled") notice = "payment_cancelled";
  } catch (error) {
    unstable_rethrow(error);
    failed(failureFor(error), page);
  }
  done(notice, page);
}

/** P5-003: fetch a fresh short-lived link to the clean original and send the browser there.
 * The link is never stored or shown; each click asks the API again. */
export async function downloadPhoto(formData: FormData): Promise<void> {
  const photoId = parseUuidValue(formData.get("photoId"));
  if (!photoId) failed("invalid", await resultPage(formData));
  const orders = await client();
  let url: string | null = null;
  try {
    url = safeDownloadUrl(await orders.download(photoId));
  } catch (error) {
    unstable_rethrow(error);
    failed(failureFor(error), await resultPage(formData));
  }
  if (!url) failed("failed", await resultPage(formData));
  redirect(url);
}
