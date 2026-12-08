"use server";

import { redirect, unstable_rethrow } from "next/navigation";
import {
  failureFor,
  newOrderId,
  parseOrderId,
  parseUuidValue,
  safeDownloadUrl,
  safePaymentUrl,
  type OrderFailure,
  type OrderNotice,
} from "../../../lib/orders.ts";
import { participantOrdersClient } from "../../../server/participant-orders.ts";

const PAGE = "/participant/orders";

function done(notice: OrderNotice): never {
  redirect(`${PAGE}?n=${notice}`);
}

function failed(failure: OrderFailure): never {
  redirect(`${PAGE}?e=${failure}`);
}

/** The id rendered into the form, so a double submit replays one order. */
function orderIdFrom(formData: FormData): string {
  return parseOrderId(formData.get("newOrderId")) ?? newOrderId();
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
    failed(failureFor(error));
  }
  done(notice);
}

/** Single photos chosen in the participant gallery (P4-002 posts photoId fields here). */
export async function buyPhotos(formData: FormData): Promise<void> {
  const ids = formData.getAll("photoId").map(parseUuidValue);
  if (ids.length === 0 || ids.length > 100 || ids.some((id) => id === null)) failed("invalid");
  const orders = await client();
  let notice: OrderNotice = "created";
  try {
    const created = await orders.create(
      orderIdFrom(formData),
      (ids as string[]).map((photoId) => ({ productKind: "single_photo" as const, photoId })),
    );
    if (created.supersededOrderIds.length > 0) notice = "created_replaced";
  } catch (error) {
    unstable_rethrow(error);
    failed(failureFor(error));
  }
  done(notice);
}

export async function startCheckout(formData: FormData): Promise<void> {
  const orderId = parseUuidValue(formData.get("orderId"));
  if (!orderId) failed("invalid");
  const orders = await client();
  let next: string = `${PAGE}/${orderId}/pay`;
  try {
    const result = await orders.checkout(orderId);
    next = safePaymentUrl(result) ?? next;
  } catch (error) {
    unstable_rethrow(error);
    failed(failureFor(error));
  }
  // A real gateway's payment page, or the test payment page on test stacks.
  redirect(next);
}

/** The test payment page's buttons (test and flagged development stacks only; the API
 * answers 404 elsewhere). The order is paid only through the verified webhook path. */
export async function payTestOrder(formData: FormData): Promise<void> {
  const orderId = parseUuidValue(formData.get("orderId"));
  const outcome = formData.get("outcome");
  if (!orderId || (outcome !== "succeeded" && outcome !== "cancelled")) failed("invalid");
  const orders = await client();
  let notice: OrderNotice = "payment_not_completed";
  try {
    const result = await orders.testPayment(orderId, outcome);
    // Say "paid" only when the order really is paid after the verified webhook ran.
    if (result.orderState === "paid") notice = "paid";
    else if (outcome === "cancelled") notice = "payment_cancelled";
  } catch (error) {
    unstable_rethrow(error);
    failed(failureFor(error));
  }
  done(notice);
}

/** P5-003: fetch a fresh short-lived link to the clean original and send the browser there.
 * The link is never stored or shown; each click asks the API again. */
export async function downloadPhoto(formData: FormData): Promise<void> {
  const photoId = parseUuidValue(formData.get("photoId"));
  if (!photoId) failed("invalid");
  const orders = await client();
  let url: string | null = null;
  try {
    url = safeDownloadUrl(await orders.download(photoId));
  } catch (error) {
    unstable_rethrow(error);
    failed(failureFor(error));
  }
  if (!url) failed("failed");
  redirect(url);
}
