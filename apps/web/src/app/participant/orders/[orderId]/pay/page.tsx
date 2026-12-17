import { cookies } from "next/headers";
import { formatMinor } from "../../../../../components/format.ts";
import { PublicFooter, PublicHeader } from "../../../../../components/PublicChrome.tsx";
import { readConfig } from "../../../../../lib/config.ts";
import { orderLabel } from "../../../../../lib/gallery-shop.ts";
import { OrderApiError, parseUuidValue, paymentForm, type Order, type PaymentForm } from "../../../../../lib/orders.ts";
import { participantCookiePolicy } from "../../../../../lib/participant-auth.ts";
import { backLink } from "../../../../../lib/checkout.ts";
import { cannotContinue } from "../../../../../lib/payment-return.ts";
import { loadAllGalleryPhotos } from "../../../../../lib/participant-gallery.ts";
import { participantApi, signedInEventId } from "../../../../../server/participant.ts";
import { participantOrdersClient } from "../../../../../server/participant-orders.ts";
import { payTestOrder } from "../../actions.ts";
import { TripRail } from "../../TripRail.tsx";
import "../../checkout.css";
import { LeavingView } from "./LeavingView.tsx";
import { PaymentView } from "./PaymentView.tsx";

export const dynamic = "force-dynamic";
export const metadata = { title: "Payment · Fotosho", robots: { index: false } };

/** Watermarked thumbnails for the order's photos; none when the gallery cannot be read
 * (the page then lists the photos by number). */
async function thumbnailsFor(order: Order | null): Promise<Record<string, string>> {
  const wanted = new Set(order?.items.flatMap((item) => (item.photoId ? [item.photoId] : [])) ?? []);
  if (wanted.size === 0 || order?.state !== "awaiting_payment") return {};
  try {
    const api = await participantApi();
    if (!api) return {};
    const session = (await cookies()).get(participantCookiePolicy().sessionName)?.value;
    const gallery = await loadAllGalleryPhotos(api, session);
    return Object.fromEntries(
      (gallery?.photos ?? []).filter((photo) => wanted.has(photo.photoId)).map((photo) => [photo.photoId, photo.thumbnailUrl]),
    );
  } catch {
    return {};
  }
}

/** The payment step of an order that awaits payment.
 *
 * P5-012: when the gateway's payment page is opened by a form post (PayFast, and its
 * simulation on development stacks), this page hands the runner over to it. Asking the API
 * for the checkout of an order that already awaits payment starts nothing: it returns the
 * same payment's form again, which is also how "Finish paying" reopens it.
 *
 * Otherwise this is the P5-005 test payment page of the free test adapter (automated tests
 * only since P5-012); no money moves there. Either way the order is paid only when the
 * API's verified webhook path confirms it. */
export default async function PaymentPage({ params }: { params: Promise<{ orderId: string }> }) {
  const orderId = parseUuidValue((await params).orderId);
  const orders = await participantOrdersClient();
  let order: Order | null = null;
  let form: PaymentForm | null = null;
  if (orders && orderId) {
    try {
      order = await orders.get(orderId);
      if (order.state === "awaiting_payment") {
        const checkout = await orders.checkout(order.id);
        form = paymentForm(checkout, readConfig().apiBaseUrl);
        // The payment may have ended meanwhile (confirmed, or its time ran out).
        if (checkout.state !== "awaiting_payment") order = await orders.get(order.id);
      }
    } catch (error) {
      if (!(error instanceof OrderApiError) || (error.status !== 401 && error.status !== 404 && error.status !== 409)) throw error;
      form = null;
    }
  }
  const eventId = await signedInEventId().catch(() => null);
  const galleryHref = eventId ? `/events/${eventId}` : null;
  const stuck = cannotContinue(order?.state === "awaiting_payment", form !== null, process.env.MARATHON_ENVIRONMENT);
  const thumbnails = form || stuck ? {} : await thumbnailsFor(order);
  const back = backLink(galleryHref);
  // P6-037: the trip rail sits beside a payment that can go ahead (both views carry the
  // screen's one lime button, so the rail marks the current step in ink).
  const onTrip = order?.state === "awaiting_payment" && !stuck;
  return (
    <>
      <PublicHeader />
      <main className="hm hm-co-page" id="main-content">
        <div className={onTrip ? "hm-container hm-co" : "hm-container hm-co hm-co--solo"}>
          <div className="hm-co__main">
            <h1 className="hm-co__h">Payment</h1>
            {order && form && order.state === "awaiting_payment" ? (
              <LeavingView
                orderId={order.id}
                action={form.action}
                fields={form.fields}
                label={orderLabel(order)}
                total={formatMinor(order.totalMinor, order.currency)}
                galleryHref={galleryHref}
              />
            ) : stuck ? (
              <section className="hm-co-state" aria-labelledby="stuck-title">
                <h2 id="stuck-title">This payment cannot be continued</h2>
                <p>
                  This payment cannot be reopened here. Nothing more is charged: the order ends by itself within about
                  20 minutes of when you started paying, and then you can choose your photos again.
                </p>
                <a className="hm-link hm-co-back" href={back.href}>{back.label}</a>
              </section>
            ) : (
              <PaymentView order={order} thumbnails={thumbnails} galleryHref={galleryHref} pay={payTestOrder} />
            )}
          </div>
          {onTrip ? <TripRail current={1} quiet heading="What happens next" /> : null}
        </div>
      </main>
      <PublicFooter />
    </>
  );
}
